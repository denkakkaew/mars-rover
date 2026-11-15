#!/usr/bin/env python3
"""Bridge between the joystick control box and the operator console (step CB.1).

The box is an Arduino Nano with two analog joysticks (firmware/src/control_box.cpp,
wiring in docs/control-box.md). A classic Nano is a USB-to-serial device, not a USB
gamepad, and Godot cannot open a serial port -- so this script sits between them:

    Nano --USB serial--> this script --UDP, loopback--> console

The Nano prints raw ADC counts. Everything that is a decision lives here, so none of it
needs a reflash: where each stick rests, the dead zone, the scaling to -1.0 .. 1.0 and
which way each axis runs.

It never talks to the rover. The console still owns the link, the command repeat and
every safety rule; this only tells it where the sticks are.

Usage:
    python tools/control_box.py --list                  # which COM ports exist
    python tools/control_box.py --port COM5 --print     # bench check: show values only
    python tools/control_box.py --port COM5             # run: feed the console
    python tools/control_box.py --demo                  # no box: synthetic sticks
    python tools/control_box.py --port COM5 --invert-throttle --invert-tilt

Keep your hands off both sticks while it starts: the first half second measures where
they rest. It refuses a rest position that is far from mid-travel or still moving, and
asks again, rather than treating a held stick as "centre" -- which would make a released
stick read as a command.

Each datagram is one JSON object, sent for every line the Nano prints (50 a second):

    {"v":1,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0]}

`drive` is (steer, throttle) and `head` is (pan, tilt), both x-right-positive and
y-up-positive, the same axes as the console's on-screen sticks. When the box is
unplugged or this script stops, the datagrams stop, and the console treats that silence
as both sticks released.

Needs pyserial (in tools/requirements.txt) unless --demo is used.
"""

from __future__ import annotations

import argparse
import json
import math
import socket
import sys
import time

PROTOCOL_VERSION = 1
DEFAULT_UDP_PORT = 8766
BAUD = 115200

ADC_MAX = 1023
ADC_MID = 512

# A stick at rest must read within this many counts of mid-travel. Thumbstick pots are
# rarely centred better than a few percent; this allows about 30%.
CENTRE_TOLERANCE = 160
# And must hold still: the spread of each axis over the calibration window.
CENTRE_MAX_SPREAD = 12
CALIBRATION_SAMPLES = 25  # half a second at 50 lines a second
# Opening the port resets a Nano; its bootloader then waits before the sketch starts.
SETTLE_SAMPLES = 10

AXES = ("steer", "throttle", "pan", "tilt")


def parse_line(line: str) -> tuple[int, int, int, int] | None:
    """One `J,...` line -> (steer, throttle, pan, tilt), or None.

    Strict on purpose: a line cut short by a cable knock must be dropped, not half-read
    as a full-deflection command.
    """
    parts = line.strip().split(",")
    if len(parts) != 5 or parts[0] != "J":
        return None
    try:
        values = [int(p) for p in parts[1:]]
    except ValueError:
        return None
    if any(v < 0 or v > ADC_MAX for v in values):
        return None
    return values[0], values[1], values[2], values[3]


def scale_axis(raw: int, centre: int, dead_zone: float) -> float:
    """Raw ADC count -> -1.0 .. 1.0, zero inside the dead zone.

    Each side of centre is scaled on its own, so an off-centre pot still reaches full
    deflection both ways. Outside the dead zone the scale restarts from zero rather than
    jumping to the dead-zone edge, the same shape as the console's on-screen stick.
    """
    if raw >= centre:
        span = ADC_MAX - centre
    else:
        span = centre
    if span <= 0:
        return 0.0
    value = max(-1.0, min(1.0, (raw - centre) / span))
    magnitude = abs(value)
    if magnitude <= dead_zone:
        return 0.0
    scaled = (magnitude - dead_zone) / (1.0 - dead_zone)
    return math.copysign(min(1.0, scaled), value)


def check_centres(samples: list[tuple[int, int, int, int]]) -> tuple[list[int], list[str]]:
    """Rest position of each axis from a window of samples, plus any reasons to refuse."""
    centres: list[int] = []
    problems: list[str] = []
    for index, name in enumerate(AXES):
        column = [s[index] for s in samples]
        centre = round(sum(column) / len(column))
        centres.append(centre)
        if max(column) - min(column) > CENTRE_MAX_SPREAD:
            problems.append(f"{name} is moving")
        elif abs(centre - ADC_MID) > CENTRE_TOLERANCE:
            problems.append(f"{name} rests at {centre}, far from {ADC_MID}")
    return centres, problems


class Mapper:
    """Raw readings -> the datagram's fields. Holds the calibration and the options."""

    def __init__(self, centres: list[int], dead_zone: float, invert: dict[str, bool],
                 swap_sticks: bool = False) -> None:
        self.centres = centres
        self.dead_zone = dead_zone
        self.invert = invert
        self.swap_sticks = swap_sticks

    def map(self, raw: tuple[int, int, int, int]) -> dict:
        values = []
        for index, name in enumerate(AXES):
            v = scale_axis(raw[index], self.centres[index], self.dead_zone)
            if self.invert.get(name) and v != 0.0:
                v = -v
            values.append(round(v, 3))
        drive, head = values[0:2], values[2:4]
        if self.swap_sticks:
            drive, head = head, drive
        return {"drive": drive, "head": head}


class Sender:
    def __init__(self, host: str, port: int, enabled: bool) -> None:
        self._target = (host, port)
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if enabled else None
        self._seq = 0

    def send(self, fields: dict) -> None:
        if self._socket is None:
            return
        self._seq += 1
        packet = {"v": PROTOCOL_VERSION, "seq": self._seq, **fields}
        try:
            self._socket.sendto(json.dumps(packet, separators=(",", ":")).encode(), self._target)
        except OSError:
            # Nobody listening is normal while the console is closed. Keep going, so the
            # console picks the box up whenever it starts.
            pass


def show(fields: dict) -> None:
    drive, head = fields["drive"], fields["head"]
    sys.stdout.write(
        "\rsteer %+5.2f  throttle %+5.2f  |  pan %+5.2f  tilt %+5.2f   "
        % (drive[0], drive[1], head[0], head[1]))
    sys.stdout.flush()


def list_ports() -> int:
    from serial.tools import list_ports as lp
    ports = list(lp.comports())
    if not ports:
        print("No serial ports found. Is the box plugged in?")
        return 1
    for port in ports:
        print(f"{port.device:8} {port.description}")
    return 0


def read_raw(ser) -> tuple[int, int, int, int] | None:
    """Next valid reading, or None if the line was a comment, garbage or a timeout."""
    line = ser.readline().decode("ascii", errors="replace")
    if not line:
        return None
    return parse_line(line)


def calibrate(ser) -> list[int]:
    """Blocks until both sticks have been seen at rest. Returns the four centres."""
    print("Calibrating: hands off both sticks...")
    settled = 0
    window: list[tuple[int, int, int, int]] = []
    last_complaint = 0.0
    while True:
        raw = read_raw(ser)
        if raw is None:
            continue
        if settled < SETTLE_SAMPLES:
            settled += 1
            continue
        window.append(raw)
        if len(window) < CALIBRATION_SAMPLES:
            continue
        centres, problems = check_centres(window)
        if not problems:
            print("Centres: " + ", ".join(f"{n} {c}" for n, c in zip(AXES, centres)))
            return centres
        if time.monotonic() - last_complaint > 1.0:
            print("  let go of the sticks (" + "; ".join(problems) + ")")
            last_complaint = time.monotonic()
        window.clear()


def run_serial(args, sender: Sender, invert: dict[str, bool]) -> int:
    import serial

    while True:
        try:
            with serial.Serial(args.port, BAUD, timeout=0.5) as ser:
                print(f"Opened {args.port}.")
                mapper = Mapper(calibrate(ser), args.dead_zone, invert, args.swap_sticks)
                print("Running. Ctrl+C to stop." if not args.print
                      else "Showing values only; nothing is sent. Ctrl+C to stop.")
                while True:
                    raw = read_raw(ser)
                    if raw is None:
                        continue
                    fields = mapper.map(raw)
                    sender.send(fields)
                    if args.print or args.verbose:
                        show(fields)
        except serial.SerialException as error:
            # Unplugged, or the port is held by the serial monitor. Datagrams have
            # stopped, so the console has already released both sticks. Try again, and
            # recalibrate when it comes back.
            print(f"\n{args.port}: {error}. Retrying in 1 s...")
            time.sleep(1.0)


def run_demo(args, sender: Sender) -> int:
    """Synthetic sticks, for testing the console with no box: 4 s forward while steering
    sweeps side to side, 2 s of both sticks released, and a slow camera pan throughout
    the driving part."""
    print("Demo: synthetic stick values. Ctrl+C to stop.")
    start = time.monotonic()
    while True:
        t = (time.monotonic() - start) % 6.0
        if t < 4.0:
            fields = {
                "drive": [round(math.sin(t * math.pi / 2.0) * 0.8, 3), 0.5],
                "head": [round(math.sin(t * math.pi / 2.0) * 0.5, 3), 0.0],
            }
        else:
            fields = {"drive": [0.0, 0.0], "head": [0.0, 0.0]}
        sender.send(fields)
        if args.print or args.verbose:
            show(fields)
        time.sleep(0.02)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Feed the joystick control box to the operator console.")
    parser.add_argument("--port", help="the box's serial port, e.g. COM5")
    parser.add_argument("--list", action="store_true", help="list serial ports and exit")
    parser.add_argument("--print", action="store_true",
                        help="bench check: show the values and send nothing")
    parser.add_argument("--verbose", action="store_true",
                        help="show the values while also sending them")
    parser.add_argument("--demo", action="store_true",
                        help="no box: send synthetic stick values")
    parser.add_argument("--dead-zone", type=float, default=0.08,
                        help="fraction of travel around centre that reads as zero (default 0.08)")
    parser.add_argument("--udp-host", default="127.0.0.1")
    parser.add_argument("--udp-port", type=int, default=DEFAULT_UDP_PORT)
    parser.add_argument("--swap-sticks", action="store_true",
                        help="use the A2/A3 stick to drive and the A0/A1 stick for the camera")
    for name in AXES:
        parser.add_argument(f"--invert-{name}", action="store_true",
                            help=f"reverse the {name} axis")
    args = parser.parse_args()

    if not 0.0 <= args.dead_zone < 0.5:
        parser.error("--dead-zone must be at least 0 and below 0.5")
    if args.list:
        return list_ports()
    if not args.demo and not args.port:
        parser.error("give --port COMx (see --list), or --demo")

    invert = {name: getattr(args, f"invert_{name}") for name in AXES}
    sender = Sender(args.udp_host, args.udp_port, enabled=not args.print)
    try:
        if args.demo:
            return run_demo(args, sender)
        return run_serial(args, sender, invert)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
