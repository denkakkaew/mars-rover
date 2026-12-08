# Control box plan — two physical joysticks on an Arduino Nano

Branch: `control-box`. Started 2026-11-14.
Wiring, formats and the bring-up procedure are in [control-box.md](control-box.md); this
file is the plan and its status.

## Status

| Step | What | Status |
|---|---|---|
| CB.1 | Box hardware proven on the bench | **Passed 2026-11-15.** COM7, no flags needed. |
| CB.2 | Console listens to the box, tested against the simulator | **Built 2026-11-15; automated simulator run passed. Waiting on your check with the real box (the gate below).** |
| CB.3 | On the car | Not started |

One step at a time: each stops at its gate and the next does not start without a
go-ahead.

## Goal

A control box on the operator's desk, connected to the operator PC by USB, with two
5 kΩ joysticks:

- **Drive joystick** — throttle and steering.
- **Camera joystick** — pan and tilt.

It does the same two jobs as the console's on-screen touch sticks, and works alongside
them and the keyboard.

The box is an **input device for the console**, not a second rover controller. It never
talks to the rover. The console still owns the link, the 150 ms command repeat, the rate
limit and every safety rule. Nothing changes in [protocol.md](protocol.md) or in the
rover firmware.

## How it connects

```
 joysticks ──analog──> Nano ──USB serial, 115200──> tools/control_box.py ──UDP 127.0.0.1:8766──> console
                       (reads 4 axes,               (finds rest position, dead zone,            (adds box input to
                        prints raw values)           scales to -1..1)                            touch sticks + keys)
```

- **No custom driver.** A classic Nano is a USB-to-serial device and appears in Windows
  as a COM port. A CH340 clone may need the standard WCH CH340 driver once.
- **The Nano needs a small sketch**, which only prints raw readings 50 times a second.
- **A Python bridge is needed** because Godot cannot open a serial port. Every decision
  (rest position, dead zone, scaling, axis direction) is in the bridge, so none of them
  needs a reflash.

Rejected: a virtual gamepad driver (vJoy) adds a driver install for no gain; a Godot
serial extension adds a third-party binary to the console.

## Wiring

| Signal | Nano pin | Meaning |
|---|---|---|
| Both joysticks +5V | 5V | supply (USB cable is the only supply, about 4 mA) |
| Both joysticks GND | GND | ground |
| Drive stick X | A0 | steering |
| Drive stick Y | A1 | throttle |
| Camera stick X | A2 | pan |
| Camera stick Y | A3 | tilt |

- **The joysticks' push switches are not used** (decided 2026-11-15). Leave the SW pin
  unconnected. STOP and CENTRE stay on the console's screen and keyboard.
- Optional 100 nF from each wiper to GND if readings jitter.
- **The drive joystick must spring back to centre.** Letting go is what stops the rover.

Full diagram: [control-box.md §2](control-box.md#2-wiring).

## Design decisions

1. **Box input joins the existing sum.** `console.gd` keeps held inputs in `_held`
   (drive) and `_head_held` (camera), keyed by source. The box adds a `BOX` entry to
   each, so `_apply_pad()`, `_process()`, `hold_drive()` and the STALE pause work
   unchanged, and the on-screen knobs mirror the box's command.
2. **The camera stick is a rate**, like the on-screen one: push to turn, let go to hold.
3. **Silence is a release.** No datagram for 300 ms (bridge closed, cable pulled, Nano
   hung) drops both `BOX` entries.
4. **Must return to centre to re-arm.** After the console's STOP, after the link drops or mismatches,
   and when the bridge first connects, the box's drive axis is ignored until it has read
   centre once. A stick held over during a reconnect must not resume the throttle.
   STALE stays a pause, as for the touch stick.
5. **The box works while the console window is not focused.** The focus rule exists
   because a held key's release never reaches an unfocused window; the box's releases
   always arrive, and the full-screen detector window is often in front while driving.
   (Since SV.2 on 2026-12-08 the detector runs with no window and its video is inside the
   console, but the rule stands for any other window taking focus.)
6. **Loopback only**, UDP port 8766, overridable with `CONTROL_BOX_PORT`.
7. **The bridge refuses a bad rest position.** At start-up it measures where the sticks
   rest and asks again if an axis is moving or far from mid-travel, so a held stick is
   never taken as "centre".

## Step CB.1 — box hardware proven on the bench

No console change.

Delivered:

- [firmware/src/control_box.cpp](../firmware/src/control_box.cpp) — the Nano sketch.
- `[env:controlbox]` in [firmware/platformio.ini](../firmware/platformio.ini)
  (`atmelavr`, `nanoatmega328`), and `control_box.cpp` excluded from `[env:esp32dev]`.
- [tools/control_box.py](../tools/control_box.py) — the bridge: `--list`, `--port`,
  `--print`, `--demo`, `--dead-zone`, `--invert-*`, `--swap-sticks`.
- [tools/test_control_box.py](../tools/test_control_box.py) — self-test for parsing,
  scaling and the calibration rules.
- [docs/control-box.md](control-box.md) — wiring, formats, bring-up.

Checked so far:

- `python -m platformio run -e controlbox` builds (2.6 KB of 30 KB flash).
- `python tools/test_control_box.py` — 11 passed.
- `python -m platformio run` (rover) still builds; `python -m platformio test -e native`
  — 122 passed (run from PowerShell).
- `python tools/control_box.py --demo --print` runs.

On the hardware, 2026-11-15:

- Flashed on COM7. All four axes rest near mid-travel and sweep -1 … +1 in the right
  direction, with **no `--invert-*` or `--swap-sticks` flags**.
- One fault found and fixed: throttle rested at about 890, a poor connection on the
  drive stick's throttle pot. The bridge's rest-position check refused it, as designed.

**Gate (yours):**

1. Wire the box.
2. `python tools/control_box.py --list` to find the port.
3. From `firmware/`: `python -m platformio run -e controlbox -t upload --upload-port COMx`
   ("not in sync" means change the board to `nanoatmega328new`).
4. Hands off the sticks: `python tools/control_box.py --port COMx --print`.
5. Each axis sweeps -1 … +1 and rests at 0. Note which
   `--invert-*` / `--swap-sticks` flags were needed.

## Step CB.2 — console integration, against the simulator

Delivered:

- `console/scripts/control_box.gd` — UDP listener (`PacketPeerUDP`),
  strict parsing, sequence check, 300 ms timeout. Signals: `drive_changed`,
  `head_changed`, `online_changed`.
- `console/scripts/console.gd` — create it beside `_detection_api`; handlers write the
  `BOX` entries; the re-centre latch in `_on_stop_pressed()` and `_refresh_drive_pad()`;
  focus-out keeps `BOX`; a CONTROL BOX chip next to DETECTOR in `_refresh_chips()`.
- `console/scenes/console.tscn` — the chip node.
- `docs/console-layout.md`, `docs/control-box.md`, `CLAUDE.md` — record the box, the env
  var and the rules.

Checked 2026-11-15 by a scripted run (fake rover with every command recorded, console
headless, synthetic datagrams), 11/11: at rest nothing moves; the box drives and
steers; centring sends a release; 300 ms of silence releases (measured 0.28 s); a
bridge restart and a link drop with the stick held both stay still until it is
centred; the camera pans and stops. The headless smoke run is clean. **Not covered by
it, so in the gate below:** STOP with the box held, focus loss, and the real box.

**Gate:** with `python tools/fake_rover.py --view`, the console on
`ROVER_URL=ws://127.0.0.1:81/`, and the bridge running (`--demo`, then the real box):

1. The box stick moves the rover in the ASCII arena, and the on-screen knob mirrors it.
2. Closing the bridge mid-drive stops the rover within about 300 ms.
3. `drop` in the simulator with the stick held over: after reconnect the rover does not
   move until the stick has been centred.
4. The console's STOP (button or SPACE) stops the rover even with the box stick held
   over, and the box needs a re-centre before it drives again.
5. The box still drives with another window focused.
6. `& $env:GODOT_BIN --path console --headless --quit-after 60` exits 0 with no output.

## Step CB.3 — on the car

Wheels off the ground first, then the arena. No code expected. This is where the axis
directions and the dead zone get their final values, and where the box is tried against
the real link's latency.

## Open items

- Which Nano bootloader the board has (decides `nanoatmega328` vs `nanoatmega328new`).
- Starting the bridge: by hand for now. Having the console launch it is a possible
  later convenience, not in this plan.
