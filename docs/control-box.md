# Control box — two joysticks on an Arduino Nano

A physical control box for the operator: one joystick drives the rover (throttle +
steering), the other aims the camera (pan + tilt). It plugs into the operator PC with a
USB cable.

**Status: step CB.1 passed on the bench, 2026-11-15.** The box is on **COM7**; all four
axes rest near mid-travel and sweep -1 … +1 the right way round, **with no `--invert-*`
or `--swap-sticks` flags**. The console does not listen to the box yet (that is step
CB.2).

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
| Nano sketch | [firmware/src/control_box.cpp](../firmware/src/control_box.cpp) | read 4 axes, print raw values |
| Bridge | [tools/control_box.py](../tools/control_box.py) | find each stick's rest position, dead zone, scale to -1 … 1, send to the console |
| Console listener | `console/scripts/control_box.gd` | **step CB.2, not written yet** |

The Nano is deliberately dumb: every decision is in the bridge, so changing the dead
zone or reversing an axis never needs a reflash.

## 2. Wiring

Each joystick is two 5 kΩ potentiometers. All four
pots sit across the Nano's own 5 V pin, so the USB cable is the only supply (about 4 mA
in total).

```
                         ARDUINO NANO
                      ┌────────────────┐
   DRIVE JOYSTICK     │                │      CAMERA JOYSTICK
  ┌──────────────┐    │                │    ┌──────────────┐
  │ +5V ─────────┼────┤ 5V          5V ├────┼───────── +5V │
  │ GND ─────────┼────┤ GND        GND ├────┼───────── GND │
  │ VRx (steer) ─┼────┤ A0          A2 ├────┼─── VRx (pan) │
  │ VRy (thrott.)┼────┤ A1          A3 ├────┼── VRy (tilt) │
  └──────────────┘    │                │    └──────────────┘
                      │   USB (mini-B) │──── cable ───> operator PC
                      └────────────────┘

  Each pot:  +5V ──[ 5 kΩ track ]── GND,  wiper ──> analog pin
  Optional:  100 nF from each wiper (A0–A3) to GND, at the Nano, if readings jitter.
```

| Signal | Nano pin | Meaning |
|---|---|---|
| Drive stick X | A0 | steering |
| Drive stick Y | A1 | throttle |
| Camera stick X | A2 | pan |
| Camera stick Y | A3 | tilt |

- The Nano has one 5 V pin and two GND pins; join both joysticks' supply wires to them.
- **The joysticks' push switches (SW) are not used.** Leave that pin unconnected. STOP
  and CENTRE stay on the console's screen and keyboard.
- An axis that runs backwards once the stick is mounted is fixed with a bridge flag
  (§4), not by rewiring.
- **The drive joystick must spring back to centre.** Hold-to-drive depends on it: let go
  and the rover stops. A stick that stays where it is put is not safe for throttle.

## 3. Formats

**Nano → bridge**, 115200 baud, one line 50 times a second:

```
J,<steer>,<throttle>,<pan>,<tilt>
J,512,498,510,505
```

Axes are raw ADC counts, 0–1023, about 512 at rest. Lines
starting with `#` are comments. The bridge drops any line that is not exactly this
shape, so a line cut short by a cable knock is never half-read as a command.

**Bridge → console**, one UDP datagram per line, to `127.0.0.1:8766`:

```json
{"v":1,"seq":1234,"drive":[0.0,0.62],"head":[-0.3,0.0]}
```

`drive` is (steer, throttle) and `head` is (pan, tilt), each -1.0 … 1.0, x positive
right and y positive up — the same axes as the on-screen sticks. When the box is
unplugged or the bridge stops, the datagrams stop; the console is to treat that silence
as both sticks released (CB.2).

## 4. Bring-up (the CB.1 gate)

1. Wire the box per §2 and plug it in.
2. Find its port: `python tools/control_box.py --list`. It is the one described as
   CH340 or USB Serial, not a Bluetooth link.
3. Flash the Nano, from `firmware/`:
   `python -m platformio run -e controlbox -t upload --upload-port COMx`
   If it fails with "not in sync", the board has the newer bootloader: change
   `board = nanoatmega328` to `nanoatmega328new` in `[env:controlbox]` and retry.
4. **Hands off both sticks**, then:
   `python tools/control_box.py --port COMx --print`
   The first half second measures where the sticks rest. If it keeps saying "let go of
   the sticks" with nobody touching them, an axis is resting far from mid-travel — a
   wiring fault (a wiper on the wrong pin, or a missing 5 V or GND).
5. Check, one stick and one direction at a time:

| Move | Expect |
|---|---|
| nothing | all four values 0.00 and steady |
| drive stick right / left | `steer` +1.00 / -1.00 |
| drive stick forward / back | `throttle` +1.00 / -1.00 |
| camera stick right / left | `pan` +1.00 / -1.00 |
| camera stick forward / back | `tilt` +1.00 / -1.00 |

Fixes, all on the bridge's command line:

- A sign is wrong: `--invert-steer`, `--invert-throttle`, `--invert-pan`, `--invert-tilt`.
- The sticks are the wrong way round: `--swap-sticks`.
- X and Y are exchanged on one stick: swap that stick's two wiper wires at the Nano.
- A value flickers at rest: raise `--dead-zone` (default 0.08), or fit the 100 nF
  capacitors.

Write down the flags that make the table true; they are the box's calibration and CB.2
will use the same command line.

`python tools/test_control_box.py` checks the bridge's parsing, scaling and calibration
rules with no box attached. `python tools/control_box.py --demo` sends synthetic stick
values, for testing the console side without the box.

Close the PlatformIO serial monitor before starting the bridge: only one program can
hold the COM port.
