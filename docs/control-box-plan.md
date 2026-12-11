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
| CB.4a | Buttons on the box: Nano and bridge, proven on the bench | **Built 2026-12-11; 21 bridge tests pass, both firmware builds pass. Flashed on COM7 2026-12-11. Waiting on your bench check with the buttons (the gate below).** |
| CB.4b | Buttons in the console, tested against the simulator | **Built 2026-12-11; scripted simulator run passed, 16/16. Waiting on your check with the real box (the gate below).** |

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
  **CB.4 (2026-12-11) keeps both switches unconnected.** It moves STOP, ANALYSE, SPEED
  and CENTRE onto four panel buttons instead.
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

## Step CB.4 — physical buttons on the box

**Why (2026-12-11):** the operator station is down to one screen, and it is **not a
touchscreen**. The sticks already do everything the touch sticks did, but the console's
four on-screen buttons — STOP, ANALYSE, SPEED and CENTRE (camera) — could only be reached
with the mouse or the keyboard. CB.4 puts all four on the box, so the operator can run
the whole mission with their hands on it.

CB.4 is independent of CB.3 and can come before it. It builds on CB.2's code, so CB.2's
gate should be signed off first. If CB.3 follows CB.4, it tries the buttons on the car as
well.

### The buttons

| Button | Colour | Nano pin | Does what the console already does for |
|---|---|---|---|
| **STOP** | **Red**, the largest on the box | D2 | the STOP button / SPACE |
| **ANALYSE** | Green | D3 | the ANALYSE button |
| **SPEED** | Green | D4 | the SPEED button (TRANSIT ↔ PRECISION) |
| **CENTRE** | Green | D5 | the CENTRE button / C (camera pan/tilt home) |

```
                                   USB to operator PC
                                       │
     DRIVE JOYSTICK            ┌───────┴────────┐
    ┌────────────────┐         │  ARDUINO NANO  │
    │ +5V ───────────┼──●──────┤ 5V          D5 ├───o  o───┐   CENTRE   (green)
    │ GND ───────────┼──┼──●───┤ GND         D4 ├───o  o───┤   SPEED    (green)
    │ VRx steer ─────┼──┼──┼───┤ A0          D3 ├───o  o───┤   ANALYSE  (green)
    │ VRy throttle ──┼──┼──┼───┤ A1          D2 ├───o  o───┤   STOP     (RED)
    │ SW  not wired  │  │  │   │            GND ├──────────┘
    └────────────────┘  │  │   │                │
                        │  │   │                │
     CAMERA JOYSTICK    │  │   │                │
    ┌────────────────┐  │  │   │                │
    │ +5V ───────────┼──┘  │   │                │
    │ GND ───────────┼─────┘   │                │
    │ VRx pan ───────┼─────────┤ A2             │
    │ VRy tilt ──────┼─────────┤ A3             │
    │ SW  not wired  │         └────────────────┘
    └────────────────┘

  ──o  o──  momentary push button, normally open (pressed = pin pulled to GND)
     ●      wires joined          ┼   wires cross, not joined
```

D5, D4, D3, D2 and GND are next to each other on the Nano's digital header, in that
order, so all four buttons and their shared GND wire fit on one short run. Every
button pin uses the Nano's internal pull-up, so there are no resistors.

- **Parts:** one red and three green **momentary, normally-open** pushbuttons. For STOP,
  ≥ 30 mm (an arcade button, or a momentary mushroom head); for the green ones, ≥ 24 mm.
  **STOP must not latch.** A twist-to-release emergency-stop head is the wrong part: the
  console treats STOP as a single press, and a latched head has no meaning to it.
- **Wiring:** one leg of each switch to its pin, the other to GND. The Nano's internal
  pull-ups are used (`INPUT_PULLUP`; pressed reads LOW), so no resistors are needed.
- **Both joysticks' push switches stay unconnected** (changed 2026-12-11 from the first
  draft, which put CENTRE on the camera stick's switch). A stick's switch is pressed by
  pushing down on the stick, so it goes off whenever the stick is pushed hard. A
  separate button cannot be pressed by accident while aiming.
- D0/D1 (the USB serial link) and D13 (the on-board LED, which defeats the pull-up) are
  avoided.
- **Label the red button STOP, not EMERGENCY STOP.** It works through the PC: if the PC,
  the bridge or the console hangs, pressing it does nothing. What stops the rover then is
  the firmware failsafe (`COMMAND_TIMEOUT_MS`), exactly as today. A STOP that works
  without the PC would have to cut the ESC's supply directly. That is separate wiring on
  the rover and is not part of this plan.

### Design decisions

8. **The Nano stays dumb.** It reports each button's raw level on every line and does no
   debouncing. As with the axes, every decision is in the bridge.
9. **The bridge debounces and stretches.** A button counts as pressed after two lines in
   a row agree (40 ms). Once pressed, it is reported for at least 100 ms (five
   datagrams), so one lost datagram cannot lose a press.
10. **The console acts on the press, never on the hold.** Holding a button does one
    thing, once. A second action needs a release and a fresh press. This matches the
    on-screen buttons and the keys, and means a stuck switch cannot repeat an action
    or lock the operator out.
11. **A button already held when the box appears is ignored until it is released.** This
    applies when the bridge first connects, and again after a 300 ms silence. The only
    exception is **STOP, which acts straight away**, because a stop that wasn't needed
    costs nothing.
12. **Silence releases every button and triggers nothing.** A cable pulled mid-press must
    not register a press or a release as an action.
13. **ANALYSE, SPEED and CENTRE obey the same gates as their on-screen buttons.** ANALYSE
    when its button is disabled does nothing. CENTRE when the head is unavailable does
    nothing. The box adds no new way round any rule.
14. **The bridge refuses to start with a button pressed.** During the hands-off rest
    measurement, a button reading pressed means a normally-closed switch, a pin shorted
    to GND or a hand on the box, and the bridge asks again, just as it does for an axis
    resting off-centre.

### Formats (the change from v1)

**Nano → bridge.** One field is added, four characters, `1` = pressed, in the order STOP,
ANALYSE, SPEED, CENTRE. The banner becomes `# control-box 2`.

```
J,<steer>,<throttle>,<pan>,<tilt>,<buttons>
J,512,498,510,505,0000        at rest
J,512,498,510,505,1000        STOP held
```

**Bridge → console (CB.4b).** `v` goes from 1 to 2, and `buttons` lists the buttons held right
now (empty at rest). A name the console does not know drops the datagram.

```json
{"v":2,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0],"buttons":[]}
{"v":2,"seq":1235,"drive":[0.0,0.0],"head":[0.0,0.0],"buttons":["stop"]}
```

The levels are sent, not "pressed" events, so a lost datagram cannot leave a button stuck
in either state. The console finds the presses itself.

**The two format changes land in different steps, each with both of its ends.** The
Nano's line changes in CB.4a, together with the bridge that reads it. The datagram
changes in CB.4b, together with the console that reads it. (The first draft of this plan
put the datagram in CB.4a too. That would have left the CB.2 console dropping every
datagram until CB.4b, so the box could not drive in between.) Between the two steps,
the bridge reads and shows the buttons but sends `v:1`, exactly as CB.2 expects.

**Mixing versions fails safe, and it is visible.** The bridge accepts only the six-field
line, and after CB.4b the console accepts only `v:2`. Each mismatch drops every line,
and nothing moves:

- A new Nano with the old bridge: the CONTROL BOX chip reads OFF.
- An old Nano with the new bridge: the bridge stops after ten CB.1 lines and says the
  Nano needs flashing.
- A new bridge with an old console: the chip reads OFF.

### CB.4a — Nano and bridge, on the bench

No console change.

To deliver:

- [firmware/src/control_box.cpp](../firmware/src/control_box.cpp): D2–D5 as
  `INPUT_PULLUP`, the sixth field, banner `# control-box 2`. Remove the "push switches are
  not used" comment.
- [tools/control_box.py](../tools/control_box.py): parse the six-field line and refuse
  the five-field one (naming the old sketch after ten in a row); debounce, stretch and
  the pressed-at-rest refusal; `--print` shows which buttons are held. The datagram was
  left at `v:1` in this step; CB.4b moved it to `v:2`.
- [tools/test_control_box.py](../tools/test_control_box.py) — new cases: the six-field
  line parses; the old five-field line, a seventh field, and any button character other
  than `0`/`1` are rejected; a one-line blip is not a press; a press survives as at least
  five datagrams; calibration refuses a button held at rest.
- [docs/control-box.md](control-box.md): §2 wiring and diagram, §3 formats, §4 bring-up
  table.

**Verify:** `python tools/test_control_box.py` passes; `python -m platformio run -e
controlbox` builds; `python -m platformio run` (the rover) still builds.

Checked 2026-12-11:

- `python tools/test_control_box.py` — 21 passed (11 before, plus 10 for the buttons
  and the old-sketch check).
- `python -m platformio run -e controlbox` builds: 2.6 KB of 30 KB flash.
- `python -m platformio run -e esp32dev` (the rover) still builds.
- `--demo --print` runs. A scripted serial feed with CENTRE held at start-up was
  refused ("CENTRE reads pressed") until it was released, and a three-line STOP tap
  showed for five lines.
- **Flashed on COM7, 2026-12-11** (2578 bytes verified). The box prints `# control-box 2`
  and the six-field line. At rest: `J,515,530,516,524,0000`, every axis near
  mid-travel and no button reading pressed. The button gate below is still to do.

To flash, from `firmware/`, with the box on COM7 and no serial monitor or bridge holding
the port:

```powershell
python -m platformio run -e controlbox -t upload --upload-port COM7
```

**Gate (yours), on the bench, with `python tools/control_box.py --port COM7 --print`:**

0. The sticks still pass CB.1's table, with the same (no) flags.
1. Hands off: the bridge starts, and no button shows.
2. Each of STOP, ANALYSE and SPEED shows while held, and only that one.
3. CENTRE shows while held, and only CENTRE.
4. Clicking either joystick shows nothing.
5. A quick tap on any button still shows. A button held down before the bridge starts
   makes it refuse and ask again.

### CB.4b — the console, against the simulator

To deliver:

- [tools/control_box.py](../tools/control_box.py): `"buttons"` and `v:2` in the
  datagram; `--demo-buttons` presses each button in turn, for testing the console without
  the box (off by default, so `--demo` alone never presses STOP).
- [console/scripts/control_box.gd](../console/scripts/control_box.gd): accept `v:2` only,
  require `buttons`, and keep the previous datagram's set. Emit `button_pressed(name)` on
  a press, and never on a hold, a release or a silence. Apply the held-at-appearance rule
  (decision 11).
- [console/scripts/console.gd](../console/scripts/console.gd): `stop` →
  `_on_stop_pressed()`; `speed` → `_on_speed_toggled()`; `centre` → `_centre_head()` if
  `_head_enabled()`, the same as the C key;
  `analyse` → the analysis panel.
- [console/scripts/analysis_panel.gd](../console/scripts/analysis_panel.gd): a public
  `request_analyse()` that does what a click on the button does, only when the button is
  enabled.
- `docs/control-box.md` §5, `docs/console-layout.md` (the operator no longer needs to
  reach the on-screen buttons; they stay for the mouse), and `CLAUDE.md`.

**Verify:** a scripted run with the fake rover and synthetic datagrams, like CB.2's:

- each button does its action once;
- a button held for 2 s does it once;
- a button held when the box appears does nothing until released, except STOP;
- silence mid-press does nothing;
- ANALYSE with nothing in view does nothing;
- a `v:1` datagram is dropped and the chip stays OFF.

The headless smoke run is clean.

Checked 2026-12-11 by a scripted run (the fake rover with every command recorded, the
console headless, synthetic datagrams), **16/16**:

- the box stick drives;
- STOP with the stick held sends `stop`, nothing drives after it, and driving resumes
  once the stick is centred;
- SPEED held for 2 s acts once, and moves the same push from 0.16 throttle (PRECISION)
  to 0.69 (TRANSIT);
- the camera stick pans, and CENTRE sends the head home;
- ANALYSE with nothing in view does nothing, and with a steady object starts an analysis;
- SPEED held as the box appears is ignored until let go; STOP held as it appears acts;
- silence mid-press gives one press and nothing on the drop;
- STOP and a stick push **in the same datagram** do not drive;
- `v:1` datagrams are dropped and the box stays offline.

The same-datagram check is load-bearing. Removing the extra latch in `_on_box_button`
made it fail: 8 drive frames went out after STOP. That case is why `control_box.gd`
updates `drive` before it emits presses, and emits presses before stick changes.

`python tools/test_control_box.py` — 23 passed. The headless import and the smoke run
are clean.

**Gate (yours):** with `python tools/fake_rover.py --view`, the console on
`ROVER_URL=ws://127.0.0.1:81/` and the real box:

1. Red STOP stops the rover with the drive stick held over, and the stick must be centred
   before it drives again, just as with SPACE.
2. SPEED toggles the on-screen button between TRANSIT and PRECISION.
3. With the detector running and a rock in view, ANALYSE starts an analysis once the
   on-screen button is lit, and does nothing before that.
4. CENTRE returns the camera head to its home position.
5. All four still work with another window focused.

## Open items

- Which Nano bootloader the board has (decides `nanoatmega328` vs `nanoatmega328new`).
- CB.4's parts: one red and three green momentary pushbuttons are still to be bought or
  found. CB.4a's code can be built and unit-tested before they arrive, but its gate
  cannot be run.
- Starting the bridge: by hand for now. Having the console launch it is a possible
  later convenience, not in this plan.
