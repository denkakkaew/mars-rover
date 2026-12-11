# Console layout and touch sizing

Companion to [protocol.md](protocol.md). That file says what the console *says*; this one
says how it is *laid out*, and why the regions are the size they are.

Written at step S.8. **Superseded in part by step 3.5**, which retunes all of this against
the real touchscreen once one exists — at which point the assumption below becomes a
measurement.

---

## 1. The display assumption

**No display has been chosen.** The panel is picked in step 0.4 as part of the bill of
materials. Everything here assumes:

| | Value |
|---|---|
| Panel | 15.6″ diagonal, 16:9 |
| Resolution | 1920 × 1080 |
| Active area | 13.60″ × 7.65″ (345 × 194 mm) |
| Density | **5.56 px/mm** (≈141 ppi) |

Derivation, so it can be redone for a different panel: a 16:9 rectangle with a 15.6″
diagonal is 15.6 × 16/√(16²+9²) = 13.60″ wide. The diagonal in pixels is
√(1920² + 1080²) = 2203 px, over 15.6″ × 25.4 = 396.2 mm, giving 5.56 px/mm.

The assumption lives in two constants in [console.gd](../console/scripts/console.gd) —
`ASSUMED_DIAGONAL_IN` and the project viewport size. **Changing the panel means changing
those and re-reading the audit**, not hunting through the scene.

## 2. Touch targets

**Minimum 15 mm = 83 px.** Fifteen millimetres is about the smallest target an adult
fingertip hits reliably *without looking* — and the operator will be looking at the camera
monitors, not at the console, for most of a mission run.

The console audits every interactive control against this at startup and prints the result,
so a bad layout reports itself rather than being discovered on the bench:

```
Touch audit — assuming 15.6" 1920x1080 panel, 5.56 px/mm, 83 px minimum
    viewport actually 1920 x 1080
    DriveStick  260 x  260 px    46.8 x  46.8 mm   ok
    HeadStick   260 x  260 px    46.8 x  46.8 mm   ok
    Stop        150 x  100 px    27.0 x  18.0 mm   ok
    SpeedMode   150 x  100 px    27.0 x  18.0 mm   ok
    MastCentre  149 x  100 px    26.8 x  18.0 mm   ok
    Analyse     308 x  100 px    55.4 x  18.0 mm   ok
    all 6 controls clear 15 mm
```

That is the SV.3 layout, fullscreen at 1920 × 1080 (2026-12-08).

**The drive and camera controls are thumbsticks, not button grids** (branch `ui-improve`,
[virtual_joystick.gd](../console/scripts/virtual_joystick.gd)). A stick is audited on the
diameter of its drawn circle, not the rectangle it sits in. The smallest targets are now
the 100 px rows (STOP, SPEED, CENTRE, ANALYSE) at 18.0 mm — 1.2× the minimum on their
short axis.

The audit warns and marks its own figures untrustworthy if the viewport is not the assumed
size — which is what happens in a headless run, where there is no window and the viewport
comes out square (1920 × 1920). **Millimetre figures are only meaningful from a run at the
target resolution.** On a 1080-line monitor, `--resolution 1920x1080` is not quite that:
Windows trims the window to fit its title bar, and the `expand` stretch aspect widens the
canvas to about 1954 × 1080. Use `--fullscreen` for exact figures.

## 3. Region map

**The video is the centre of the screen** (step SV.3, 2026-12-08,
[single-screen-plan.md](single-screen-plan.md)). Measured fullscreen at 1920 × 1080:

```
+------------------------------------------------------------------------------+
| link · mode · battery · rssi · rtt/p95                                        |  40 px
| SUBSYSTEMS  drive · pan/tilt · detector · control box · video   fw / caps …  |  40 px
+----------+------------------------------------------------+------------------+
| DRIVE    |                                                | ANALYSIS         |
|  stick   |                                                |  status, bar     |
|  260 px  |              VIDEO  1144 x 858                 |  [ ANALYSE ]     |
|[STOP][SPD]             (640 x 480 at 4:3)                |  report card     |
| key hint |                                                |                  |
+----------+                                                |                  |
| CAMERA   |                                                |                  |
|  stick   |                                                |  session log     |
|  260 px  |                                                |  (last 5)        |
|[CENTRE] pan/tilt | OBJECT DETECTED              15.2 fps  |                  |
+----------+------------------------------------------------+------------------+
   340 px                    expands                           340 px
```

- **The side columns are fixed at 340 px** (`custom_minimum_size`) and the video takes
  everything else, so a wider screen widens the picture rather than the controls.
- **The control box is meant to be the main way to drive**, so the on-screen sticks are
  smaller. **Both are 260 px, the same size on purpose** (the user's request, 2026-12-08),
  which is what the left column's height allows with CENTRE under the camera stick: 515 +
  419 px of the 960 available. Both are still well over the 83 px minimum.
- **The left column holds every rover control**: drive on top, then the camera pan/tilt
  stick with CENTRE and the pan/tilt angles on a row under it. The right column is analysis alone. Both moved there
  at the user's request on 2026-12-08.
- **There are no nudge buttons** (FWD, BACK, ARC L, ARC R, step S.13), also removed at the
  user's request on 2026-12-08. Proportional steering since fw 0.3.0 makes small
  corrections with the stick, and the control box is the main way to drive.
  `rover_link.gd` still implements `nudge()`; nothing on screen calls it.
- **STOP and SPEED share one row**, 150 px each. SPEED is two lines, "SPEED" over the mode,
  at 20 px: "PRECISION" measures 104 px in the console font against the 110 px the button
  leaves for text. STOP keeps 34 px.
- **The two top rows stay two rows.** The plan drew them as one, but their worst-case texts
  ("TELEMETRY STALE - DRIVE PAUSED", "PAN/TILT NOT FITTED", "VIDEO CONNECTING", a lossy RTT)
  add up to about 2,040 px at a readable size. They are 20 px text with tighter padding
  instead, 40 px each. The firmware label at the end of the second row gives way with an
  ellipsis.
- **The side panels use a smaller type scale**: labels 20 px and buttons 24 px, from a
  sub-theme in `console.tscn`. STOP keeps 34 px and ANALYSE 30.
- The video has its own panel, not part of the pan/tilt one, because the pan/tilt panel dims
  whenever the rover link is down and the video does not depend on the rover. A picture more
  than 1 s old is dimmed and labelled VIDEO STALE; with no stream the panel says NO VIDEO.

The worst case fits with no overflow: a six-element report card, a full session log, and
the longest texts in both top rows.

**Both sticks are game-style: a fixed base and a knob that springs back to centre.**
Output is x right / y up, -1..1, with a dead zone so a resting thumb commands nothing, and
the disc is stretched onto the square so a corner gives full throttle *and* full lock.

- **Drive stick** — up/down is throttle (proportional, then shaped by the speed mode in
  `rover_link.gd`), left/right is steering. Dashed guides mark ±0.5, where the rover's
  three-position steering snaps to full lock. Lifting off, or the dead zone, is a release
  (one zero-throttle frame), never a held zero.
- **Camera stick** — deflection is a *rate*: the head turns at up to 40 °/s scaled by how
  far the stick is pushed, and holds where it is let go. A small push is a fine aim.
- The keyboard still works and sums with the sticks; a held key is mirrored on the knob in
  green, so it gets the same on-screen confirmation a thumb does.
- **The physical joystick box** (step CB.2, [control-box.md](control-box.md) §5) sums the
  same way and is mirrored the same way. Its CONTROL BOX chip sits after DETECTOR in the
  subsystems row. Unlike the keyboard it keeps driving when the window loses focus, and
  after STOP or a link loss it must return to centre before it drives again.
- **The box has its own STOP, ANALYSE, SPEED and CENTRE buttons** (step CB.4,
  2026-12-11), because the operator station is now one screen with **no touch**. The
  operator need not reach the on-screen buttons at all. They stay, for the mouse and as
  the display of each button's state (ANALYSE lit, SPEED's mode), and they still sit in
  the touch audit in case a touchscreen returns.

**The analysis panel is mostly a display**: its one control is the ANALYSE button, sized
like the others (100 px tall) and covered by the startup touch audit. It held the arm controls until proposal
Revision 2 removed the manipulator (step S.9); the region survived the mission change intact,
which is the payoff for reserving space by *area* rather than by widget.

| Region | Contents | Arrives at |
|---|---|---|
| Drive | drive stick (throttle + steer), stop, speed | **live** (nudges removed 2026-12-08) |
| Camera pan/tilt | pan/tilt stick (rate), centre | **live** (fw 0.2.0) |
| Analysis | detection readout, ANALYSE, composition report card, session log | **live** (camera, 2026-09-26; analyse step 2026-10-08) |

### The analysis panel

Fed by the host-side camera detector ([vision/detect_stream.py](../vision/detect_stream.py))
through [detection_api.gd](../console/scripts/detection_api.gd), never by the rover. Four
stacked blocks, top to bottom, matching the order the operator needs them in Scenes 5 → 8:

1. **Detection readout**: a status line, a bar and a percentage, from the `POST /view`
   snapshots the detector sends about 4 times a second. The bar shows detection confidence,
   or analysis progress while an analysis runs. The fill is **coloured** as well as sized,
   because the operator is watching the camera monitor rather than this panel, and green in
   peripheral vision means "stop, there is something to analyse".
2. **ANALYSE**: enabled once the same object has held for 3 snapshots.
3. **Report card**: the sample name, its mineral class, then its elements by mass fraction,
   largest first, from `compositions.json` keyed by the detector label. It is filled only
   when an analysis completes.
4. **Session log**: most recent first, five rows shown, one row per analysed sample. The
   heading counts them all.

**Detect → analyse → reveal (2026-10-08).** The detector only knows what an object *looks*
like, so **no detector label and no manifest element ever reaches the screen**. The video
overlay says `OBJECT`, and the console says `OBJECT DETECTED`. The sample is named only
after the operator presses ANALYSE and holds the object in view for 3 s, which simulates
instrument integration time. That is the order a real rover works in, and it gives Scene 6
a deliberate operator action.

| State | Shows |
|---|---|
| Detector not running | `DETECTOR OFFLINE`, grey; DETECTOR chip amber |
| Looking, nothing there | `NO OBJECT IN VIEW`, empty grey bar |
| Object seen, not yet stable | `OBJECT DETECTED · acquiring`, amber bar, ANALYSE disabled |
| Same label for 3 snapshots | `OBJECT DETECTED · ready to analyse`, green bar, ANALYSE enabled |
| ANALYSE pressed | `ANALYSING OBJECT · hold position`, amber bar fills over 3 s, card says "analysis in progress" |
| Object lost for > 0.75 s mid-analysis | `ANALYSIS INTERRUPTED · object left view` for 3 s; no result, nothing logged |
| Analysis complete | report card filled, log entry; `ANALYSED · <sample>` while it stays in view |
| Object gone after an analysis | `OUT OF VIEW · last result held`: the bar falls but the result stays |
| Label not in the table | analysed as "Unclassified sample" in amber; the label goes to the console's output, not the screen |

A running analysis follows its own object. A second, more confident rock drifting into frame
does not interrupt it, and `POST /detection` is accepted but ignored, because the log
records analyses rather than sightings.

Holding the result is deliberate. Clearing the readout the instant the rover rolls away
would throw away Scene 7 just as the operator starts reading it; but leaving the *bar* up
would claim a rock that is gone. The two are separated on purpose.

The readiness row reports DRIVE and PAN/TILT from the handshake's `caps`, and DETECTOR from
the detector's own heartbeat — it runs on this PC, not on the rover, so no `caps` token could
describe it. DETECTOR is amber rather than red when offline: the rover is fine, the detector
is usually just not started, but nothing gets identified without it. VIDEO is amber when
it is not live for the same reason, and because since SV.2 it is the operator's only view of
the arena. The firmware label at the end of the row is cut with an ellipsis when the chips
need the room, with the full text on its tooltip.

## 4. Palette

Dark ground, bright text — not the reverse. The console sits beside a lit glass box, and a
light UI throws reflections onto the very monitors the operator is reading.

| Role | Colour | Used for |
|---|---|---|
| Ready | `#3ddc84` | link established, subsystem ready, RTT within target |
| Warn | `#ffb300` | safe mode after a trip, stale telemetry, RTT over target |
| Fault | `#ff5252` | link down, protocol mismatch, RTT over ceiling, critical battery |
| Idle | `#78909c` | not fitted, no data yet |
| Ground | `#0b0f14` | page background |
| Panel | `#151b23` | panel fill, on a `#2a3542` border |

**State is never carried by colour alone.** The link strip changes its wording as well as
its colour, chips read READY / NO DATA / NOT FITTED in text, and a disabled button changes
its border and fill together. Roughly one man in twelve cannot separate the green and amber
used above.

Two related decisions, both made because a warning that is always on is a warning nobody
reads:

- **`MODE SAFE` is grey, not amber, before the rover has ever been armed.** At rest that is
  simply where a healthy rover sits. It turns amber only once the failsafe has actually
  taken it out of drive.
- **A subsystem the rover never advertised reads NOT FITTED in grey**, not a red fault.
  During Phases S and 1 only the drive exists.

## 5. Multi-touch

Each stick tracks its own finger by touch index from `_input` rather than relying on the
GUI's single mouse focus, so one thumb on the drive stick and the other on the camera stick
do not contend, and a second finger landing on a stick already held is ignored. With
`emulate_touch_from_mouse` on, the mouse is touch index 0, so the bench and the panel take
the same path.

**This has not been confirmed on real hardware, because there is no touchscreen yet.** It
is confirmed at step 3.5, on the actual panel, along with the DPI retune. What *is* handled:

- Hold-to-drive throughout: press starts the repeat, release ends it.
- Losing window focus mid-press releases the held command. Without that, alt-tabbing while
  driving would leave the 150 ms repeat running against a rover nobody is watching.
- A control that becomes disabled while held is released explicitly, because a disabled
  `Button` never emits `button_up` — and a stick disabled under the finger emits `released`
  itself. STOP (button or SPACE) also releases the drive stick, so a thumb still on it cannot
  re-arm the rover.

## 6. Regenerating the screenshots

```powershell
python tools/fake_rover.py --port 8330
$env:ROVER_URL = "ws://127.0.0.1:8330/"
$env:CONSOLE_SHOT = "C:\path\to\console.png"
& $env:GODOT_BIN --path console --resolution 1920x1080
```

`CONSOLE_SHOT` captures the window after four seconds — long enough for the link to come up
— and exits. Needs a real window; there is nothing to capture headless. Add
`--caps drive,mast,arm` or `--protocol-version 2` to the simulator to photograph the other
states.
