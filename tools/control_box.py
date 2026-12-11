#!/usr/bin/env python3
"""Bridge between the joystick control box and the operator console (steps CB.1, CB.4).

The box is an Arduino Nano with two analog joysticks and four push buttons
(firmware/src/control_box.cpp, wiring in docs/control-box.md). A classic Nano is a USB-to-serial device, not a USB
gamepad, and Godot cannot open a serial port -- so this script sits between them:

    Nano --USB serial--> this script --UDP, loopback--> console

The Nano prints raw ADC counts and raw button levels. Everything that is a decision
lives here, so none of it needs a reflash: where each stick rests, the dead zone, the
scaling to -1.0 .. 1.0, which way each axis runs, and when a button counts as pressed.

It never talks to the rover. The console still owns the link, the command repeat and
every safety rule; this only tells it where the sticks are.

Usage:
    python tools/control_box.py --list                  # which COM ports exist
    python tools/control_box.py --port COM5 --print     # bench check: show values only
    python tools/control_box.py --port COM5             # run: feed the console
    python tools/control_box.py --demo                  # no box: synthetic sticks
    python tools/control_box.py --demo --demo-buttons   # ... and press each button in turn
    python tools/control_box.py --port COM5 --invert-throttle --invert-tilt

Keep your hands off both sticks while it starts: the first half second measures where
they rest. It refuses a rest position that is far from mid-travel or still moving, and
asks again, rather than treating a held stick as "centre" -- which would make a released
stick read as a command. It refuses a button that reads pressed in the same way: with
nobody touching the box, that is a normally-closed switch or a pin shorted to GND.

Buttons (STOP, ANALYSE, SPEED, CENTRE) are debounced -- two lines in a row must agree,
40 ms -- and a press is held for at least five lines, 100 ms, so a datagram lost on the
way cannot lose it.

Each datagram is one JSON object, sent for every line the Nano prints (50 a second):

    {"v":2,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0],"buttons":["stop"]}

`drive` is (steer, throttle) and `head` is (pan, tilt), both x-right-positive and
y-up-positive, the same axes as the console's on-screen sticks. `buttons` lists the
buttons held now, debounced, and is empty at rest: levels, not presses, so a lost
datagram cannot leave one stuck. The console finds the presses itself. When the box is
unplugged or this script stops, the datagrams stop, and the console treats that silence
as both sticks and every button released.

Version 2 since CB.4b, which added `buttons`. The console accepts only its own version,
so a bridge and a console out of step leave the box OFF rather than half-working.

Needs pyserial (in tools/requirements.txt) unless --demo is used.
"""

from __future__ import annotations

import argparse
import json
import math
import socket
import sys
import time

PROTOCOL_VERSION = 2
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
# In the order the Nano prints them (D2, D3, D4, D5).
BUTTONS = ("stop", "analyse", "speed", "centre")

# A button level must be the same on this many lines in a row before it counts (40 ms).
DEBOUNCE_LINES = 2
# A press is reported for at least this many lines (100 ms), however short the tap.
MIN_PRESS_LINES = 5

Axes = tuple[int, int, int, int]
Levels = tuple[bool, bool, bool, bool]


def parse_line(line: str) -> tuple[Axes, Levels] | None:
    """One `J,...` line -> ((steer, throttle, pan, tilt), (stop, analyse, speed, centre)),
    or None.

    Strict on purpose: a line cut short by a cable knock must be dropped, not half-read
    as a full-deflection command or a press.
    """
    parts = line.strip().split(",")
    if len(parts) != 6 or parts[0] != "J":
        return None
    try:
        values = [int(p) for p in parts[1:5]]
    except ValueError:
        return None
    if any(v < 0 or v > ADC_MAX for v in values):
        return None
    flags = parts[5]
    if len(flags) != len(BUTTONS) or any(c not in "01" for c in flags):
        return None
    levels = tuple(c == "1" for c in flags)
    return (values[0], values[1], values[2], values[3]), levels  # type: ignore[return-value]


def is_old_sketch_line(line: str) -> bool:
    """A CB.1 line (four axes, no buttons): the Nano has not been reflashed."""
    parts = line.strip().split(",")
    return len(parts) == 5 and parts[0] == "J"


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


def check_centres(samples: list[Axes]) -> tuple[list[int], list[str]]:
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


def check_buttons_released(samples: list[Levels]) -> list[str]:
    """Reasons to refuse: any button that read pressed during the hands-off window."""
    return [f"{name.upper()} reads pressed" for index, name in enumerate(BUTTONS)
            if any(s[index] for s in samples)]


class ButtonFilter:
    """Raw levels, one line at a time -> the buttons to report as held.

    Debounce: a level counts once DEBOUNCE_LINES lines in a row agree, so contact bounce
    and a one-line glitch are never a press. Stretch: a press is reported for at least
    MIN_PRESS_LINES lines, so the console sees it even if one datagram is lost.
    """

    def __init__(self) -> None:
        count = len(BUTTONS)
        self._last_raw = [False] * count
        self._agree = [0] * count
        self._debounced = [False] * count
        self._hold = [0] * count

    def update(self, levels: Levels) -> list[str]:
        held: list[str] = []
        for i, raw in enumerate(levels):
            self._agree[i] = self._agree[i] + 1 if raw == self._last_raw[i] else 1
            self._last_raw[i] = raw
            if self._agree[i] >= DEBOUNCE_LINES and raw != self._debounced[i]:
                self._debounced[i] = raw
                if raw:
                    self._hold[i] = MIN_PRESS_LINES
            if self._debounced[i] or self._hold[i] > 0:
                held.append(BUTTONS[i])
            if self._hold[i] > 0:
                self._hold[i] -= 1
        return held


class Mapper:
    """Raw readings -> the datagram's fields. Holds the calibration and the options."""

    def __init__(self, centres: list[int], dead_zone: float, invert: dict[str, bool],
                 swap_sticks: bool = False) -> None:
        self.centres = centres
        self.dead_zone = dead_zone
        self.invert = invert
        self.swap_sticks = swap_sticks

    def map(self, raw: Axes) -> dict:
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


def make_packet(seq: int, fields: dict, held: list[str]) -> bytes:
    """One datagram. `held` is in BUTTONS order, as ButtonFilter returns it."""
    packet = {"v": PROTOCOL_VERSION, "seq": seq, **fields, "buttons": list(held)}
    return json.dumps(packet, separators=(",", ":")).encode()


class Sender:
    def __init__(self, host: str, port: int, enabled: bool) -> None:
        self._target = (host, port)
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if enabled else None
        self._seq = 0

    def send(self, fields: dict, held: list[str]) -> None:
        if self._socket is None:
            return
        self._seq += 1
        try:
            self._socket.sendto(make_packet(self._seq, fields, held), self._target)
        except OSError:
            # Nobody listening is normal while the console is closed. Keep going, so the
            # console picks the box up whenever it starts.
            pass


def show(fields: dict, held: list[str] | None = None) -> None:
    drive, head = fields["drive"], fields["head"]
    line = ("\rsteer %+5.2f  throttle %+5.2f  |  pan %+5.2f  tilt %+5.2f"
            % (drive[0], drive[1], head[0], head[1]))
    if held is not None:
        # Every slot keeps its width, so the \r overwrite never leaves stale letters.
        line += "  | " + " ".join(name.upper() if name in held else "-" * len(name)
                                  for name in BUTTONS)
    sys.stdout.write(line + "   ")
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


class OldSketch(Exception):
    """The Nano is printing CB.1's four-axis line: it needs the CB.4a sketch."""


# CB.1 lines in a row before the bridge says so, so that one corrupted line is not taken
# for the old sketch.
OLD_SKETCH_LINES = 10


class LineReader:
    def __init__(self, ser) -> None:
        self._ser = ser
        self._old_lines = 0

    def read(self) -> tuple[Axes, Levels] | None:
        """Next valid reading, or None if the line was a comment, garbage or a timeout.

        Raises OldSketch after a run of CB.1 lines, which would otherwise be dropped in
        silence and leave the bridge waiting for ever.
        """
        line = self._ser.readline().decode("ascii", errors="replace")
        if not line:
            return None
        reading = parse_line(line)
        if reading is None and is_old_sketch_line(line):
            self._old_lines += 1
            if self._old_lines >= OLD_SKETCH_LINES:
                raise OldSketch()
        elif reading is not None:
            self._old_lines = 0
        return reading


def calibrate(reader: LineReader) -> list[int]:
    """Blocks until both sticks have been seen at rest and no button is pressed. Returns
    the four centres."""
    print("Calibrating: hands off both sticks and all buttons...")
    settled = 0
    window: list[Axes] = []
    levels: list[Levels] = []
    last_complaint = 0.0
    while True:
        reading = reader.read()
        if reading is None:
            continue
        if settled < SETTLE_SAMPLES:
            settled += 1
            continue
        window.append(reading[0])
        levels.append(reading[1])
        if len(window) < CALIBRATION_SAMPLES:
            continue
        centres, problems = check_centres(window)
        problems += check_buttons_released(levels)
        if not problems:
            print("Centres: " + ", ".join(f"{n} {c}" for n, c in zip(AXES, centres)))
            return centres
        if time.monotonic() - last_complaint > 1.0:
            print("  hands off the box (" + "; ".join(problems) + ")")
            last_complaint = time.monotonic()
        window.clear()
        levels.clear()


def run_serial(args, sender: Sender, invert: dict[str, bool]) -> int:
    import serial

    while True:
        try:
            with serial.Serial(args.port, BAUD, timeout=0.5) as ser:
                print(f"Opened {args.port}.")
                reader = LineReader(ser)
                mapper = Mapper(calibrate(reader), args.dead_zone, invert, args.swap_sticks)
                buttons = ButtonFilter()
                print("Running. Ctrl+C to stop." if not args.print
                      else "Showing values only; nothing is sent. Ctrl+C to stop.")
                while True:
                    reading = reader.read()
                    if reading is None:
                        continue
                    fields = mapper.map(reading[0])
                    held = buttons.update(reading[1])
                    sender.send(fields, held)
                    if args.print or args.verbose:
                        show(fields, held)
        except OldSketch:
            print(f"\n{args.port} is sending the old four-axis line (control-box 1), with no "
                  "buttons. Flash the Nano, from firmware/:\n"
                  f"  python -m platformio run -e controlbox -t upload --upload-port {args.port}")
            return 1
        except serial.SerialException as error:
            # Unplugged, or the port is held by the serial monitor. Datagrams have
            # stopped, so the console has already released both sticks. Try again, and
            # recalibrate when it comes back.
            print(f"\n{args.port}: {error}. Retrying in 1 s...")
            time.sleep(1.0)


# --demo-buttons: one button pressed for this long, every DEMO_BUTTON_EVERY seconds,
# in this order. STOP last, so the demo shows each other button before it stops the drive.
DEMO_BUTTON_ORDER = ("speed", "centre", "analyse", "stop")
DEMO_BUTTON_EVERY = 3.0
DEMO_BUTTON_HOLD = 0.2


def demo_buttons_at(elapsed: float) -> list[str]:
    """Which button the demo holds `elapsed` seconds in: a 0.2 s press every 3 s."""
    slot = int(elapsed // DEMO_BUTTON_EVERY)
    if slot == 0 or elapsed - slot * DEMO_BUTTON_EVERY >= DEMO_BUTTON_HOLD:
        return []  # nothing in the first 3 s, so the console sees the box come online clean
    return [DEMO_BUTTON_ORDER[(slot - 1) % len(DEMO_BUTTON_ORDER)]]


def run_demo(args, sender: Sender) -> int:
    """Synthetic sticks, for testing the console with no box: 4 s forward while steering
    sweeps side to side, 2 s of both sticks released, and a slow camera pan throughout
    the driving part. With --demo-buttons, also a short press of SPEED, CENTRE, ANALYSE
    and STOP in turn, one every 3 s."""
    print("Demo: synthetic stick values%s. Ctrl+C to stop."
          % (" and button presses" if args.demo_buttons else ""))
    start = time.monotonic()
    while True:
        elapsed = time.monotonic() - start
        t = elapsed % 6.0
        if t < 4.0:
            fields = {
                "drive": [round(math.sin(t * math.pi / 2.0) * 0.8, 3), 0.5],
                "head": [round(math.sin(t * math.pi / 2.0) * 0.5, 3), 0.0],
            }
        else:
            fields = {"drive": [0.0, 0.0], "head": [0.0, 0.0]}
        held = demo_buttons_at(elapsed) if args.demo_buttons else []
        sender.send(fields, held)
        if args.print or args.verbose:
            show(fields, held)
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
    parser.add_argument("--demo-buttons", action="store_true",
                        help="with --demo: also press SPEED, CENTRE, ANALYSE, STOP in turn")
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
    if args.demo_buttons and not args.demo:
        parser.error("--demo-buttons goes with --demo")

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
