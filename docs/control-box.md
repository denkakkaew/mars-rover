# Control box — two joysticks and four buttons on an Arduino Nano

A physical control box for the operator: one joystick drives the rover (throttle +
steering), the other aims the camera (pan + tilt), and four push buttons do STOP,
ANALYSE, SPEED and CENTRE. It plugs into the operator PC with a USB cable.

**Status: step CB.1 passed on the bench, 2026-11-15.** The box is on **COM7**; all four
axes rest near mid-travel and sweep -1 … +1 the right way round, **with no `--invert-*`
or `--swap-sticks` flags**.

**Step CB.2 — the console listens to the box — is built and tested against the
simulator, 2026-11-15** (§5). Not yet driven on the car (CB.3).

**Step CB.4 — four buttons — is built, 2026-12-11** ([control-box-plan.md](control-box-plan.md)).
CB.4a (Nano and bridge) is flashed on COM7; its button bench check is pending. CB.4b
(the console) passed a scripted simulator run, 16/16; not yet tried with the real box.

The bring-up found one fault, now fixed: the throttle axis rested at about 890 instead
of 512, a poor connection on the drive stick's throttle pot. The bridge refused to
calibrate against it, which is what that check is for.

The box is an **input device for the console**. It never talks to the rover: the console
still owns the link, the 150 ms command repeat and every safety rule, and nothing in
[protocol.md](protocol.md) or the rover firmware changes.

## 1. How it reaches the console

```
 joysticks ──analog──> Nano ──USB serial──> tools/control_box.py ──UDP, loopback──> console
```

A classic Nano (ATmega328P) cannot be a USB gamepad. Its USB chip (CH340 on clones,
FT232 on genuine boards) is a USB-to-serial converter, so the box appears in Windows as
a **COM port**. No custom driver is needed; a CH340 clone may need the standard WCH
CH340 driver installed once. Godot cannot open a serial port, so a small Python bridge
reads the port and hands the stick positions to the console.

| Part | File | Job |
|---|---|---|
| Nano sketch | [firmware/src/control_box.cpp](../firmware/src/control_box.cpp) | read 4 axes and 4 buttons, print raw values |
| Bridge | [tools/control_box.py](../tools/control_box.py) | find each stick's rest position, dead zone, scale to -1 … 1, debounce the buttons, send to the console |
| Console listener | [console/scripts/control_box.gd](../console/scripts/control_box.gd) | receive the datagrams, report each stick and whether the box is live (§5) |

The Nano is deliberately dumb: every decision is in the bridge, so changing the dead
zone, reversing an axis or retuning the debounce never needs a reflash.

## 2. Wiring

Each joystick is two 5 kΩ potentiometers. All four
pots sit across the Nano's own 5 V pin, so the USB cable is the only supply (about 4 mA
in total). The four buttons are momentary and normally open, each between its pin and
GND (CB.4a).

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

  Each pot:  +5V ──[ 5 kΩ track ]── GND,  wiper ──> analog pin
  Optional:  100 nF from each wiper (A0–A3) to GND, at the Nano, if readings jitter.
```

| Signal | Nano pin | Meaning |
|---|---|---|
| Drive stick X | A0 | steering |
| Drive stick Y | A1 | throttle |
| Camera stick X | A2 | pan |
| Camera stick Y | A3 | tilt |
| STOP button (red) | D2 | pressed = LOW |
| ANALYSE button (green) | D3 | pressed = LOW |
| SPEED button (green) | D4 | pressed = LOW |
| CENTRE button (green) | D5 | pressed = LOW |

- The Nano has one 5 V pin and two GND pins; join both joysticks' supply wires to them.
- **The buttons need no resistors.** The sketch turns on the Nano's internal pull-ups,
  so a pin reads HIGH at rest and LOW when its button is pressed. D5, D4, D3, D2 and GND
  sit next to each other on the digital header, so one GND wire daisy-chains through the
  second leg of all four buttons.
- **Momentary buttons only.** STOP must not latch: a twist-to-release emergency-stop head
  is the wrong part. And it is not an emergency stop: it acts through the PC, so if the
  PC hangs it does nothing, and the rover's own command timeout is what stops it.
- **The joysticks' push switches (SW) are not used.** Leave both unconnected. Pushing
  down hard on a stick would press them by accident.
- An axis that runs backwards once the stick is mounted is fixed with a bridge flag
  (§4), not by rewiring.
- **The drive joystick must spring back to centre.** Hold-to-drive depends on it: let go
  and the rover stops. A stick that stays where it is put is not safe for throttle.

## 3. Formats

**Nano → bridge**, 115200 baud, one line 50 times a second (`# control-box 2`, since
CB.4a):

```
J,<steer>,<throttle>,<pan>,<tilt>,<buttons>
J,512,498,510,505,0000        at rest
J,512,498,510,505,1000        STOP held
```

Axes are raw ADC counts, 0–1023, about 512 at rest. `<buttons>` is four characters, `1`
= pressed, in the order STOP, ANALYSE, SPEED, CENTRE, raw and undebounced. Lines
starting with `#` are comments. The bridge drops any line that is not exactly this
shape, so a line cut short by a cable knock is never half-read as a command or a press.
CB.1's five-field line (no buttons) is refused too: after ten in a row the bridge stops
and says the Nano needs flashing.

The bridge debounces each button (two lines in a row must agree, 40 ms) and reports a
press for at least five lines (100 ms), so one lost datagram cannot lose it.

**Bridge → console**, one UDP datagram per line, to `127.0.0.1:8766`:

```json
{"v":2,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0],"buttons":[]}
{"v":2,"seq":1235,"drive":[0.0,0.0],"head":[0.0,0.0],"buttons":["stop"]}
```

`drive` is (steer, throttle) and `head` is (pan, tilt), each -1.0 … 1.0, x positive
right and y positive up — the same axes as the on-screen sticks. When the box is
unplugged or the bridge stops, the datagrams stop, and the console treats that silence
as both sticks and every button released (§5). `buttons` lists the buttons held now,
debounced, in the order `stop`, `analyse`, `speed`, `centre`, and is empty at rest. It
carries levels, not presses, so a lost datagram cannot leave a button stuck; the console
finds the presses itself.

`v` is 2 since CB.4b, which added `buttons`. The console accepts only its own version,
so a bridge and a console out of step leave the box OFF rather than half-working.
`python tools/control_box.py --demo --demo-buttons` adds a short press of SPEED, CENTRE,
ANALYSE and STOP in turn, one every 3 s, for testing the console with no box.

## 4. Bring-up (the CB.1 gate)

1. Wire the box per §2 and plug it in.
2. Find its port: `python tools/control_box.py --list`. It is the one described as
   CH340 or USB Serial, not a Bluetooth link.
3. Flash the Nano, from `firmware/`:
   `python -m platformio run -e controlbox -t upload --upload-port COMx`
   If it fails with "not in sync", the board has the newer bootloader: change
   `board = nanoatmega328` to `nanoatmega328new` in `[env:controlbox]` and retry.
4. **Hands off both sticks and all buttons**, then:
   `python tools/control_box.py --port COMx --print`
   The first half second measures where the sticks rest. If it keeps saying "hands off
   the box" with nobody touching it, it names what it objects to: an axis resting far
   from mid-travel (a wiper on the wrong pin, or a missing 5 V or GND), or a button that
   "reads pressed" (a normally-closed switch, or that pin shorted to GND).
5. Check, one stick, one direction and one button at a time:

| Move | Expect |
|---|---|
| nothing | all four values 0.00 and steady |
| drive stick right / left | `steer` +1.00 / -1.00 |
| drive stick forward / back | `throttle` +1.00 / -1.00 |
| camera stick right / left | `pan` +1.00 / -1.00 |
| camera stick forward / back | `tilt` +1.00 / -1.00 |
| nothing pressed | `---- ------- ----- ------` |
| hold STOP / ANALYSE / SPEED / CENTRE | that name, and only that one, while held |
| a quick tap on any button | its name still shows, briefly |
| push down on either stick | no button shows |

Fixes, all on the bridge's command line:

- A sign is wrong: `--invert-steer`, `--invert-throttle`, `--invert-pan`, `--invert-tilt`.
- The sticks are the wrong way round: `--swap-sticks`.
- X and Y are exchanged on one stick: swap that stick's two wiper wires at the Nano.
- A value flickers at rest: raise `--dead-zone` (default 0.08), or fit the 100 nF
  capacitors.
- A button shows under the wrong name: its wire is on the wrong pin (D2 STOP, D3
  ANALYSE, D4 SPEED, D5 CENTRE). Move the wire; there is no flag for this.
- A button never shows: a broken wire, or its second leg is not on GND.

Write down the flags that make the table true; they are the box's calibration and CB.2
will use the same command line.

`python tools/test_control_box.py` checks the bridge's parsing, scaling and calibration
rules with no box attached. `python tools/control_box.py --demo` sends synthetic stick
values, for testing the console side without the box.

Close the PlatformIO serial monitor before starting the bridge: only one program can
hold the COM port.

## 5. In the console (step CB.2)

[console/scripts/control_box.gd](../console/scripts/control_box.gd) listens for the
bridge's datagrams; [console.gd](../console/scripts/console.gd) turns them into input.

**`run-all.bat` starts the bridge** (since 2026-12-11), minimised, on `CONTROL_BOX_COM`
(default COM7), so the box works whenever the station is launched that way. Started any
other way, run the bridge in a second terminal:

```powershell
python tools/control_box.py --port COM7
```

**Nothing works without the bridge.** If the CONTROL BOX chip reads OFF, the bridge is
not running, is still calibrating (hands off), or is a different version from the
console.

The order does not matter: the bridge keeps sending whether or not the console is
listening. The **CONTROL BOX** chip in the subsystems row reads LIVE while datagrams
arrive and OFF otherwise (grey, not amber: the box is optional).

How the console treats the box:

- **It sums with everything else.** The box's sticks sit beside the touch sticks and the
  keys, under their own entry, so a box stick plus an arrow key adds up exactly like two
  keys. Both on-screen knobs mirror the box's command in green.
- **Drive** is the same as the on-screen stick: up/down is throttle, shaped by the speed
  mode; left/right is steering. Centre is a release. The command repeat, the 20/s rate
  limit and the STALE pause apply unchanged.
- **Camera** is a rate, as on screen: the head turns at up to 40 °/s while held over and
  stays where it is let go.
- **Silence is a release.** No valid datagram for 300 ms (bridge closed, cable pulled,
  Nano hung) releases both sticks and turns the chip OFF.
- **Must return to centre to drive again** after the console's STOP, after the rover link
  drops, connects or mismatches, and when the box first appears. A stick held over
  through any of those is ignored until it has been centred, so a reconnect can never
  resume a throttle.
- **It keeps working when the console window loses focus**, unlike the keyboard: the
  keyboard's releases never reach an unfocused window, but the box's always arrive. This
  was written when the detector's full-screen window was often in front while driving.
  Since SV.2 (2026-12-08, [single-screen-plan.md](single-screen-plan.md)) `run-all.bat`
  starts the detector with no window and the video is in the console, but the rule still
  covers any other window taking focus. Closing the console still lets go of everything.
- **The buttons do exactly what their on-screen buttons do**, under the same
  conditions (CB.4b):

  | Box button | Same as | Does nothing when |
  |---|---|---|
  | STOP (red) | STOP / SPACE | never: it always sends `stop` |
  | ANALYSE | the ANALYSE button | that button is not lit (nothing steady in view, or an analysis running) |
  | SPEED | the SPEED button | never: it always toggles TRANSIT ↔ PRECISION |
  | CENTRE | CENTRE / C | the link is not live, or the rover has no `mast` |

- **A button acts on the press, once.** Holding it does nothing more; a second action
  needs a release and a fresh press.
- **A button already held when the box appears is ignored until it is let go**, so a
  bridge restart with a hand on SPEED does not toggle it. STOP is the exception and
  acts at once, because a stop that was not needed costs nothing.
- **STOP latches the drive stick** exactly as the console's STOP does: it must return
  to centre before it drives again, even if the push arrived in the same datagram as the
  STOP.
- **Silence lets go of every button and does nothing else.** A cable pulled mid-press
  is not a press.

Datagrams are strict: wrong version, missing fields, values outside -1 … 1, a button
name the console does not know (or one listed twice) or an old sequence number are
dropped, never half-used. The listener binds to `127.0.0.1:8766`;
`CONTROL_BOX_PORT` and `CONTROL_BOX_BIND` override it (match `--udp-port` on the bridge).
