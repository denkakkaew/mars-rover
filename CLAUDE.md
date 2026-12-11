# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Current state

This is a design-and-planning workspace for a proposed educational Mars rover robot, now with
two scaffolded project skeletons. The repository is under git on branch `main`, with `origin`
pointing at `https://github.com/denkakkaew/mars-rover`.

**An ESP32 exists and passed step 1.1 on 2026-08-13** — an ESP32-D0WD-V3 rev 3 (4 MB flash, no
PSRAM) on **COM3** via a Silicon Labs CP210x, confirming `board = esp32dev`. Uploads are clean
at both 460800 and 921600.

**The chassis kit and drivers exist too, and step 1.3 achieved first motion on 2026-08-13** —
three 130-class DC motors (**two drive, one steering**) and a 4.8 V bench pack. `config.h`
carries **real pins**, not placeholders.

**The chassis changed to an RC car on 2026-11-07 (firmware 0.3.0)**: the drive motor on a
**TFTH 40 A brushed ESC** (GPIO23 since 2026-11-08, was GPIO32) and the car's own **steering servo** (GPIO33), both on
50 Hz servo pulses, wired per [docs/esc-wiring.md](docs/esc-wiring.md). The L293D, the
DRV8833 and the spring-return steering motor are gone, and **steering is now proportional**
(`steerprop`). **GPIO27 was reported broken the same day**, joining GPIO26. Built and
host-tested; **not yet run on the car** — the bring-up is esc-wiring.md §4. The paragraph
below is the 0.2.x drive it replaced, kept for the GPIO26 history.

**The drive wiring was reworked on 2026-08-30 and now uses both driver chips at once**: the
two drive motors on an **L293D** (one motor per channel, direction inputs tied together in
the loom, both enables strapped to VCC) and the steering motor on the **DRV8833** (STBY
strapped to VCC). Neither chip gives the firmware an enable pin any more, so both are
sign-magnitude on their direction inputs. **The drive forward input moved GPIO26 → GPIO32**
in the same change: GPIO26 had degraded to 0.9 V driving forward where GPIO27 still metered a
clean 3.3 V driving back — a damaged output driver, not a firmware fault. **The camera pan/tilt servos (two D56MG) were wired on 2026-09-19 and
firmware 0.2.0 actuates them** — free-run test pending (docs/servo-wiring.md §6). Still **not**
procured: the camera, the sensing payload and the flight battery — and Phase 0 (the BOM and the power-budget decisions) is still unapproved, so
the pack in §3.3 of the power budget is a recommendation rather than a part.

**The mission was revised on 2026-07-27 (Revision 2): the robotic arm is gone, replaced by a
UHF RFID reader that identifies rocks in place, and the two cameras are reduced to one.** See
"Documents and their authority" below — several files in this repo still describe the old
Sample-Return mission.

**Phase S is complete (S.1–S.15).** It delivered the protocol contract, host-tested firmware
modules, a desktop simulator with tagged rocks, and a console that runs the whole
seek → scan → identify loop against that simulator with no hardware in existence. S.9–S.11
retargeted the Revision 1 work onto the revised mission; S.12–S.13 made the simulator honest
and gave the console fine-drive modes; **S.14–S.15 retargeted the protocol, firmware,
simulator and console onto the steered chassis chosen at 0.2, which is what protocol v2 is.**
Everything from Phase 0 onward is either your decisions or blocked on procurement.

**The sensing method was decided on 2026-09-14 at step 2.0: colour-and-size recognition on a
second **ESP32-CAM** at the front mounting point — not UHF RFID.** The mast camera is
unchanged, so the rover carries two camera boards; 2.0 put detection **on the detection board**
with the colour code → element lookup **console-side** in `compositions.json`. **Half of that
changed on 2026-09-26 at step 2.0e: detection now runs on the operator PC** (~1 ms per frame
against 2713 ms on the board), so the rover sends no `tag` frame. The console-side lookup is
unchanged and is now more, not less, consistent with where the work happens. The on-board
detector is built and parked. **The user closed 2.0's amendment review on 2026-09-26: camera,
no RFID** — all four drifts are accepted (IMPLEMENTATION_PLAN.md, the banner under 2.0's
decision block). Fiducial markers
(ArUco) are the recorded fallback, on an explicit trigger: **step 2.3 failing to reach ≥ 95%
correct class over 100 detections.** Steps 2.1–2.7 are replaced one-for-one; the RFID versions
are retained in the plan as history. **No protocol change** — the `tag` frame stays in the
contract, but nothing sends it and the console no longer displays it. The reasoning is at step 2.0 in
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) and the power consequences at §6.1–§6.2 of
[docs/power-budget.md](docs/power-budget.md).

⛔ **The proposal has not caught up.** [plan/storyboard-rev2.md](plan/storyboard-rev2.md) still
states UHF RFID as decided design in §3, §4.3, §5.2, §5.4, R2 and R7, so it is now *wrong* rather
than merely open. **Revision 3 is owed before Phase 2 restarts** — R7 retires, R2 becomes lighting
stability rather than tag orientation, and R8 improves because the second camera comes back.

Driving is still the primary line of work.

- [plan/](plan/) — the proposal documents (see next section)
- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) — the ordered build plan, in small steps
- [docs/protocol.md](docs/protocol.md) — the console↔rover message contract, **v2**
- [docs/console-layout.md](docs/console-layout.md) — screen regions, touch sizing, palette
- [docs/chassis-envelope.md](docs/chassis-envelope.md) — step 0.2's swept-circle arithmetic
  against the 1.4 m arena, why R5 did not discriminate between the skid-steer candidates, and
  **§8: what the steered chassis actually chosen changes** — the live section
- [docs/power-budget.md](docs/power-budget.md) — step 0.3's load table, four-rail plan and
  session energy estimate, **re-estimated 2026-08-18** against the DRV8833, three motors and
  four servos (its §0 tables what changed). **Awaiting your decisions (its §7).** Carries four
  open findings: F5 (the committed `BATTERY_DIVIDER_RATIO` would destroy the ADC pin), F6 (a
  held turn is a continuous stall at *full* rail voltage since 1.3 removed the steering PWM, so
  the driver runs out of thermal headroom), F8 (three motors, two bridges — the drive pair must
  share bridge A) and F9 (the L293D's 2 V drop was absorbing pack excess and limiting stall
  current, and the DRV8833 does neither)
- [docs/servo-wiring.md](docs/servo-wiring.md) — the camera pan/tilt: **two JX PDI-D56MG**
  on GPIO18/19, LEDC channels 2–3, their own regulated 5.0 V rail (**the D56MG maxes at
  5.5 V** — never the 6 V motor rail or an AA pack), 330 Ω series and 10 kΩ pull-down per
  signal. Rev B, 2026-09-19: **the mast no longer moves, so its servos are gone.** Wired and
  actuated (fw 0.2.0) the same day; its §6 is the free-run test, which is also where the
  travel limits and each axis's direction get confirmed
- [docs/esc-wiring.md](docs/esc-wiring.md) — **the drive wiring since 2026-11-07**: the
  RC-car chassis (TFTH 40 A brushed ESC on **GPIO23** since 2026-11-08, the car's steering
  servo on GPIO33, camera pan/tilt still GPIO18/19, 220 k / 22 k battery divider). GPIO26,
  GPIO27 and GPIO32 are all out of service. Implemented by firmware 0.3.0; its §4 is the bring-up, wheels off the
  ground. **Never flash 0.2.x onto this board with the ESC connected**: it puts 1.5 kHz PWM
  on GPIO32
- [docs/control-box.md](docs/control-box.md) — **the joystick control box, started
  2026-11-14 on branch `control-box`**: an Arduino Nano with two 5 kΩ joysticks (drive on
  A0/A1, camera on A2/A3; the sticks' push switches are not used), an input device for the *console* that never
  talks to the rover. Nano → USB serial → [tools/control_box.py](tools/control_box.py) →
  UDP `127.0.0.1:8766` → console. **Step CB.1 passed on the bench 2026-11-15** (COM7, no
  invert or swap flags needed). **CB.2, the console side
  ([console/scripts/control_box.gd](console/scripts/control_box.gd)), is built and
  simulator-tested; not yet driven on the car (CB.3).** Its sticks sum into `_held` /
  `_head_held` under `BOX`; 300 ms of silence is a release; after STOP or a link
  drop / connect / mismatch it must return to centre before it drives again
  (`_box_latched`); and unlike the keyboard it keeps driving when the window loses
  focus. **CB.4 (2026-12-11):** the operator station is down to one screen with no touch,
  so the box gains four push buttons on D2–D5: red STOP, and green ANALYSE / SPEED /
  CENTRE. The sticks' push switches stay unused. **CB.4a (the Nano line gains a sixth
  field; the bridge debounces the buttons) is flashed on COM7; the button bench check is
  pending. CB.4b (the datagram is `v:2` with a `buttons` list; `control_box.gd` emits
  `button_pressed` and `console.gd`'s `_on_box_button` calls the on-screen buttons'
  handlers) passed a scripted simulator run, 16/16; not yet tried with the real box.**
  A button acts on the press, never the hold; one held as the box appears is ignored
  until let go, except STOP. `drive` is updated before presses are emitted, so STOP and
  a push in one datagram latch rather than drive (docs/control-box-plan.md). `[env:controlbox]` is `atmelavr`, a
  different architecture from every other env, and `control_box.cpp` is excluded from
  `[env:esp32dev]` like the bench sketches. `python tools/test_control_box.py` is its
  host check
- [console/](console/) — Godot 4 touchscreen operator console
- [firmware/](firmware/) — PlatformIO / Arduino-ESP32 rover firmware

## Commands

Neither toolchain is on `PATH`; invoke both by full path as shown.

**Console** — Godot 4.6.3, installed at
`C:\Users\User\Programs\Godot_v4.6.33\Godot_v4.6.3-stable_win64_console.exe` (also exported as
`$GODOT_BIN` in the VS Code integrated terminal). Use the `_console` binary — the plain
`.exe` detaches from the terminal and prints nothing.

```powershell
& $env:GODOT_BIN --path console                      # open in the editor
& $env:GODOT_BIN --path console --headless --import  # reimport assets, validate project
& $env:GODOT_BIN --path console --headless --quit-after 60   # smoke-run the main scene
```

The headless `--quit-after` run is the cheapest check that scripts, node paths, and signal
connections are all still valid; it exits 0 and prints nothing when the scene is healthy.

**Firmware** — PlatformIO 6.1.19 installed via pip. `pio.exe` is *not* on `PATH`, so drive it
as a Python module:

```powershell
cd firmware
python -m platformio run                    # build (esp32dev; it is the default_env)
python -m platformio test -e native         # host unit tests — no board needed
python -m platformio run -t upload          # flash (add -t upload -t monitor to do both)
python -m platformio device monitor         # serial monitor, 115200
python -m platformio run -t clean
python -m platformio run -e bringup -t upload -t monitor   # step 1.1 board sanity
python -m platformio run -e wifiscan -t upload -t monitor  # steps 1.2/0.5 Wi-Fi survey
python -m platformio run -e motortest -t upload -t monitor # step 1.3 motor bench
python -m platformio run -e xiaocam -t upload -t monitor   # step 2.0b.1x camera bring-up
python -m platformio run -e xiaostream -t upload -t monitor # step 2.0b.2 Wi-Fi camera
python -m platformio run -e xiaodetect -t upload -t monitor # step 2.0e live detection
python -m platformio run -e controlbox -t upload           # step CB.1 joystick box (a Nano)
```

**Seven bench sketches sit alongside `main.cpp`, each in its own env, and they do not all
run on the same physical board.** Every environment excludes the others' sources via
`build_src_filter`, so nothing ever links two `setup()`s — and `camcheck` and `xiaocam`
additionally carry their own `board =`, because they are different silicon from the rover
controller and must never share a build with it.

- `[env:bringup]` → [src/bringup.cpp](firmware/src/bringup.cpp): blink, a serial identity
  block (chip model, MAC, reset reason) and a character echo, with **no Wi-Fi and no
  `secrets.h`**, so a board can be proven alive before credentials are true of anything. It
  uploads at 460800 rather than 921600 on purpose — a failed upload at the fast rate is
  indistinguishable from a dead board on a *first* flash.
- `[env:wifiscan]` → [src/wifi_scan.cpp](firmware/src/wifi_scan.cpp): continuous 2.4 GHz
  scan, also credential-free. It names the SSIDs actually on the air (so `secrets.h` gets the
  exact spelling) and reports non-overlapping channel load for step 0.5. Because beacon RSSI
  needs no association, **this is the instrument for 1.2's RSSI-through-glass survey** and can
  be run before the arena network exists.

- `[env:motortest]` → [src/motor_test.cpp](firmware/src/motor_test.cpp): since fw 0.3.0,
  the **ESC + steering bench** (docs/esc-wiring.md §4 steps 5–7). Drives through `lib/Drive`
  and `lib/RcMap`, so the cap and endpoints under test are the rover's, with no Wi-Fi and no
  console in the path. `e <µs>` / `t <µs>` send raw pulses, **bypassing the speed cap**, to
  find the ESC's start point and the steering end stops. Wheels off the ground.
- `[env:camcheck]` → [src/cam_check.cpp](firmware/src/cam_check.cpp): **ESP32-CAM**
  bring-up (step 2.0b.1) — identity, PSRAM, sensor PID and a base64 frame down the serial
  line, credential-free. **Built but never run**; that board is no longer the intended
  detector. Kept as a fallback and a second camera.
- `[env:xiaocam]` → [src/xiao_cam.cpp](firmware/src/xiao_cam.cpp): **XIAO ESP32S3 Sense**
  bring-up (step 2.0b.1x) — the same proof on the board received 2026-09-18, which is the
  one the detector is intended to ship on. Native USB, so no FTDI adapter and no GPIO0
  strap; if the port will not appear, hold BOOT, tap RESET, release BOOT. Its PSRAM is
  **OPI**, which is why `board_build.arduino.memory_type` must stay `qio_opi` — without it
  `psramFound()` reports false on good silicon, and the flag is not the fix.

- `[env:xiaostream]` → [src/xiao_stream.cpp](firmware/src/xiao_stream.cpp): the same XIAO
  board on Wi-Fi (step 2.0b.2) — MJPEG on **:81/stream**, and `/snap`, `/status`, `/lock`,
  `/control` on **:80**. **The only camera env that needs `secrets.h`.** Two servers on two
  ports is not cosmetic: an MJPEG handler never returns, so a single-threaded server with a
  stream open starves every control endpoint — that was measured here, and `/lock` timed
  out. Its `joinWiFi()` is a **bounded** join, like `main.cpp`'s since F7 was fixed. It
  announces itself by mDNS as **`rover-cam.local`** (since 2026-12-08), so the detector
  and `run-all.bat` reach it by name whatever DHCP address it holds.

- `[env:xiaodetect]` → [src/xiao_detect.cpp](firmware/src/xiao_detect.cpp): the trained
  FOMO detector running **on** the XIAO — ⏸ **built, parked 2026-09-26**, because inference
  moved to the host (see below). It builds and reaches inference; the heap fix in it has
  never been flashed and verified. Same camera and two-server split as `xiaostream`, plus an
  inference task on core 1 and a browser overlay at `/`. Also needs `secrets.h`. The model is
  `lib/EiRockModel`, an Edge Impulse export that is **generated and gitignored** apart from
  its hand-written `library.json`; that manifest is what makes PlatformIO compile the nested
  SDK and, via **both** `EI_CLASSIFIER_TFLITE_ENABLE_ESP_NN` and `..._ESP_NN_S3`, the
  ESP32-S3 vector kernels. With only the first flag the S3 assembly compiles to empty objects
  and the link fails on undefined `*_esp32s3` symbols. Two more traps are recorded in
  [vision/TRAINING.md](vision/TRAINING.md) §7.3: the ~300 KB tensor arena must go to PSRAM or
  it starves Wi-Fi and the camera driver into panics that never mention inference, and
  `heap_caps_aligned_alloc` must be freed with `heap_caps_aligned_free` or the next
  allocation dies inside `tlsf`.

Decode a dumped frame from either camera sketch with
[tools/cam_grab.py](tools/cam_grab.py) — `python tools/cam_grab.py --port COM7 --send d`.
A JPEG *length* proves the sensor is clocking pixels; only the image proves the picture is
in focus, exposed and the right way up.

**Rock detection runs on the host, decided 2026-09-26 (step 2.0e).** The board is a camera
and nothing more: `xiaostream` serves MJPEG, and [vision/detect_stream.py](vision/detect_stream.py)
pulls the stream, runs the FOMO model through `ai-edge-litert` and puts the element name on
screen. Measured **~1 ms per frame** on the host against a **2713 ms** Studio estimate on the
board, and a model change is a file swap rather than a reflash. **[vision/TRAINING.md](vision/TRAINING.md)
is the procedure**, end to end — shoot, auto-label, train, measure, run — with the real
numbers from the 2026-09-26 run in it. [vision/autolabel.py](vision/autolabel.py) is why
nobody draws boxes: it contrasts each rock session against the empty-floor session and writes
the boxes itself.

**One screen, started 2026-12-03 ([docs/single-screen-plan.md](docs/single-screen-plan.md)).**
`detect_stream.py --no-window --serve 8767` drops its OpenCV window and re-serves the
annotated frames (boxes and `OBJECT NN%` only, no banner) as MJPEG on
`127.0.0.1:8767/stream`, for a video panel inside the console. Loopback only — the rover's
control link is not in the path. **SV.1 (the detector side), SV.2 (the console's video
feed and panel) and SV.3 (the video-centre layout) are built**, awaiting the user's check
against the real camera. Since SV.3 the video fills the centre (1144 × 858 at 1920 × 1080)
between two fixed 340 px columns: every rover control on the left (drive, then the camera
stick) and analysis alone on the right. The nudge buttons are gone (2026-12-08);
console-layout.md §3 has the measurements. On Windows the detector's video port is bound
with `SO_EXCLUSIVEADDRUSE`, because `http.server`'s `SO_REUSEADDR` let a second detector
share :8767 and hand the console a dead stream. [console/scripts/video_feed.gd](console/scripts/video_feed.gd)
owns the video transport the way `rover_link.gd` owns the link: every socket read and JPEG
decode runs on a worker thread, because a main-thread stall delays the 150 ms drive repeat
(R1). It goes STALE after 1 s without a frame, and a stale picture is dimmed and labelled,
never shown as live. `run-all.bat` now starts the control box bridge (`tools/control_box.py`, on
`CONTROL_BOX_COM`, default COM7) and the detector minimised with `--no-window
--serve 8767`, so the console's video panel is the operator's only view.

This departed from step 2.0's original design (detection on the board, a colour code in a
`tag` frame). **Accepted 2026-09-26** with the other three drifts — the XIAO for the
ESP32-CAM, a bought board, a CNN for colour thresholds — when the user closed the review.

**Defect F7 is fixed** (2026-09-14): `main.cpp` joins Wi-Fi without blocking and retries in the
background, so a wrong password or an absent AP no longer hangs the board in `setup()`.

**Both boards are found by name, not address (2026-12-08).** The rover announces itself by
mDNS as **`rover.local`** (fw 0.3.1, `ROVER_HOSTNAME` in `config.h`) and takes a DHCP address
(fw 0.3.2 — `ROVER_STATIC_IP` is now empty; it was 192.168.1.50). The camera is
**`rover-cam.local`**. The console's committed `rover_url` is `ws://rover.local:81/` and
`run-all.bat`'s `CAMERA_URL` is `http://rover-cam.local`; `ROVER_URL` / `CAMERA_URL` still
override them. Godot caches a resolved hostname for the life of the process, so
`rover_link.gd` calls `IP.clear_cache()` before every reconnect, or a rover that came back on
a new lease would be dialled at its old one. Windows resolves `.local` itself, but not on a
network profile set to **Public**; set the Wi-Fi network to **Private**. **Windows itself
also holds a `.local` answer for about two minutes**, invisible to `ipconfig /displaydns`:
when the rover first moved .50 → .46 (2026-12-08), `ping rover.local` still said .50 while
the rover was answering mDNS queries with .46. The console's 2 s retry rides it out; a
"rover.local is at an address nothing answers on" is that, not a firmware fault. **Never
hand a `.local` name to `requests` per frame**: it asks for IPv6 too, the boards have none,
and Windows took **7.25 s** to give up on the AAAA answer, again each time the cache lapsed
(measured: 7–8 fps by name against 15 by IP). `detect_stream.py`'s `StreamSource` resolves
the name once, IPv4 only (`socket.gethostbyname`), uses the address, and re-resolves only
when `/snap` fails.

The first build downloads the Xtensa toolchain and the pinned libraries. Copy
`firmware/include/secrets.h.example` to `secrets.h` (gitignored) and fill in real Wi-Fi
credentials before flashing — the committed placeholder will not associate.

**`python -m platformio test -e native` is the cheapest check on the firmware** and the one
to run after touching `lib/Protocol`, `lib/Safety`, `lib/Aim` or `lib/RcMap` — it exercises the wire format and the
whole failsafe contract on the PC in about three seconds, with no ESP32 in the loop. It needs
a host compiler on `PATH`; this machine uses MinGW-w64 GCC from MSYS2 at
`C:\msys64\ucrt64\bin` (install packages with the full path `C:\msys64\usr\bin\pacman`, which
is deliberately kept off `PATH` so its Unix `find`/`sort` don't shadow the Windows ones).

Always pass `-e native` to `test`. A bare `pio test` would try to build a test runner for the
board; `test_ignore = *` on `[env:esp32dev]` blocks that, but the explicit flag is clearer.

**Fake rover** — [tools/fake_rover.py](tools/fake_rover.py) stands in for the ESP32 so the
console can be developed and demonstrated with no hardware. Install deps once with
`python -m pip install -r tools/requirements.txt`, then:

```powershell
python tools/fake_rover.py --view                  # ASCII arena, port 81
python tools/fake_rover.py --latency 250 --loss 5  # start with faults injected
python tools/fake_rover.py --caps drive,steerprop,mast,rfid   # pretend Phases 2-3 are built
python tools/fake_rover.py --caps drive,steer3     # the old three-position axle
python tools/fake_rover.py --caps drive            # no steering token: console must refuse
python tools/fake_rover.py --steer-lock 15         # a turning circle that does not fit
python tools/fake_rover.py --read-range 0.5 --flaky 20 --dead-tags E2801160600002
```

Its motion model is a **steered bicycle model** (S.15), not skid steer: yaw rate is
`v · tan(δ) / wheelbase`, so **a stationary rover cannot turn** — steering at zero throttle
swings the axle and moves nothing. `--wheelbase` and `--steer-lock` set the minimum turning
circle, which is what risk R5 now means, and the ASCII view reports whether a U-turn fits the
drivable width. At the default 0.155 m / 25° it needs 0.95 m of 1.30 m; at 15° of lock it does
not fit at all, so those two switches are worth turning before trusting the verdict.

It carries five **tagged rocks** in the arena and models UHF backscatter well enough to be
useful: RSSI rising with the fourth power of distance as the rover closes, an antenna beam
that stops hearing past ±60°, and reads that go ragged near the sensitivity floor rather than
cutting off cleanly. Driving past a rock loses the read, because the antenna faces forward.
`--dead-tags` simulates risk R7 — a tag killed during embedding, which reads exactly like a
tag out of range and is invisible to the console by design.

Point the console at it with `ROVER_URL` rather than editing the scene — the committed
default in `rover_link.gd` stays the real rover:

```powershell
$env:ROVER_URL = "ws://127.0.0.1:81/"
& $env:GODOT_BIN --path console
```

While it runs, type `help` + Enter for runtime switches: `lat <ms>`, `loss <pct>`, `drop`
(hard disconnect), `tlm on|off`, `ver <n>`, `batt <volts>`, `reset`, the RFID ones —
`rocks`, `kill <id>`, `revive <id>`, `range <m>`, `flaky <pct>`, `tag <id> [rssi]` — and the
drive-model ones: `surface`, `slip`, `drift <deg>`, `coast`, `breakaway`, `chassis`,
`wheelbase`, `lock <deg>`, `dressing`, `model`.

The simulator mirrors the firmware's strict parsing and failsafe deliberately — **it is a
second implementation of the same contract**, so a behaviour difference between it and
`lib/Protocol`/`lib/Safety` means one of them has a bug. Keep them in step when the protocol
changes.

All three are back in step at **v2** as of S.15. The simulator's `parse()` carries the retired
`l`/`r` rejection for exactly this reason — it is the second opinion on the firmware's.

## Documents and their authority

The `plan/` directory holds several renderings of the proposal at different stages of
revision, **and they are not all the same mission.** Precedence when they disagree:

1. **[plan/storyboard-rev2.md](plan/storyboard-rev2.md) — Revision 2, 2026-07-27. This is the
   current proposal, and the file to edit.** The mission is "seek → scan → identify": no
   robotic arm, one mast camera, a front-mounted UHF RFID reader, and a simulated
   elemental-composition readout on the console. It is a Markdown transcription of
   [plan/storyboard-exploration.docx](plan/storyboard-exploration.docx);
   [the Thai copy](plan/storyboard-exploration-th.docx) is a translation of the same revision,
   not a different document. **Both .docx files are now downstream of the Markdown** — edit
   the Markdown and re-export.
2. [plan/mars-rover](plan/mars-rover) — the original raw requirements from the customer
   (9 numbered items), plain text, no extension. Still the source of truth for the *frame* of
   the project, but **Revision 2 deliberately departs from items 1, 6, 7 and 8** (arm, two
   cameras, collect-and-carry, two monitors) after discussion with the client. Where the two
   conflict on those points, Revision 2 wins.
3. [plan/storyboard.md](plan/storyboard.md) — **Revision 1, superseded.** The Sample-Return
   concept with the arm and two cameras. Historical, except that Revision 2 explicitly carries
   its §2 project rationale forward unchanged. Do not implement from it.
4. [plan/storyboard.html](plan/storyboard.html) and `plan/storyboard.docx` — renderings of
   Revision 1 or earlier. Historical. `~$r-rover.docx` is a Word lock file, not content.

To read a `.docx` without Word — useful for checking the Markdown against the exported copy:

```powershell
python -c "import re,zipfile;x=zipfile.ZipFile('plan/storyboard-exploration.docx').read('word/document.xml').decode();x=x.replace('</w:p>','\n');print(re.sub('<[^>]+>','',x))"
```

[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) tracks Revision 2 and opens with a table of
exactly what changed.

The proposal is written for a non-technical employer/sponsor audience and is deliberately
careful about tense: it describes what the system is *designed to* do, never claims working
hardware, and explicitly omits costs and dates until Phase 0 is approved. Preserve that
framing when editing — do not let the storyboard read as a report of a completed build.

## Target architecture (Revision 2)

Two independent channels, and keeping them separate is still the central architectural
decision:

- **Control channel** — Godot touchscreen console → ESP32 over Wi-Fi (WebSocket), with
  Bluetooth as fallback. ESP32 drives **two drive motors and one steering motor** (steered
  chassis, chosen at step 0.2 — *not* skid steer; it cannot pivot in place) and **two**
  camera pan/tilt servos (D56MG; the mast no longer moves since 2026-09-19), and publishes telemetry back. **Since 2.0 the identification sensor is a
  second camera (a XIAO ESP32S3 Sense), not an RFID reader**, and since 2.0e its video is
  analysed on the operator PC — so identification never touches the control ESP32 at all.

  **Since 2026-11-07 (fw 0.3.0) this is an RC-car chassis**: one ESC and one steering
  servo, both on 50 Hz pulses (LEDC 0/1, timer 0). Stopping is a **held neutral pulse**,
  not an absence of pulses, and the failsafe **actively centres** the servo, because it has
  no return spring. The rest of this block is the 0.2.x drive it replaced.

  **Two driver chips, split by function** (2026-08-30). The **drive** motors are on an
  **L293D**, one motor per channel — front on output A, rear on output B — which is what
  finally answered power-budget F8: three motors no longer contend for two bridges. Their
  direction inputs are *tied together in the loom* (IN1+IN3, IN2+IN4), so both channels always
  take the same direction and duty; there is no independent control of the two drive wheels,
  and a steered chassis should not have any. The **steering** motor has the **DRV8833** to
  itself. `V_M` on the DRV8833 maxes at **10.8 V**, which still rules out a 3S pack.

  **Both L293D enables and the DRV8833's STBY are strapped to VCC**, so the firmware owns no
  enable pin on either chip and the PWM lives on the direction inputs. One consequence is
  worth holding onto: with the enable high an L293D has no high-impedance state, so a
  zero-throttle drive command **brakes** rather than coasts. The DRV8833's steering channel
  still coasts at centre, which is what lets the return spring recentre the axle.
- **Video channel** — the mast IP camera on its pan/tilt head → one monitor over Wi-Fi. It
  serves as both the survey view and, aimed forward and down, the driving view.

Video never shares the control channel, so streaming load cannot make driving laggy. Any
proposed change that merges them contradicts the design rationale in proposal §5.5 and risk R1.

**There is no robotic arm.** The front mounting point carries the **detection camera** — a
XIAO ESP32S3 Sense — where Revision 2 had put an RFID antenna. Its video goes to
`vision/detect_stream.py` on the operator PC, which tells the console what it sees over
`detection_api.gd`; the **console**, not the rover, turns a class label into a displayed
composition, so the lookup table can be edited without reflashing or retraining.

**One camera was a single point of vision** (risk R8) — if the mast head failed, the rover was
blind. That made mast pan/tilt reliability higher priority than in Revision 1, and the head
should still default to a forward-and-down driving position between surveys. **2.0 improves
this**: the detection board is a second camera with its own mount and supply, so either can
serve a degraded driving view. R8 is mitigated, not retired — the two are not interchangeable
(the detection camera is fixed and forward-facing, with no pan/tilt).

The arena is a sealed 1.4 m × 3.0 m glass box; the rover operates inside, the operator station
outside. The 1.4 m width constrains chassis footprint and turning radius (risk R5). Glass is
largely transparent to 2.4 GHz Wi-Fi, but that is a checkpoint to verify, not an assumption
(risk R6). **The UHF half of R6 is retired by 2.0** — nothing on the rover uses that band now.
What replaces it is not an RF question at all: the detection camera needs **stable arena
lighting and locked white balance**, and glass reflections are a new hazard for it.

## Control protocol

**[docs/protocol.md](docs/protocol.md) is the authoritative contract** — every message, field,
unit, and range, plus the failsafe rules. It is at **v2**. When code and that document
disagree, the code is wrong; changing the protocol means editing the document first, bumping
the version, and then changing every implementation. Its §8 tracks what is implemented versus
specified, and carries the open findings.

Retargeted to Revision 2 at step S.9 with **no version bump**: the `arm` command went, the
`tag` frame (§4.4) and the `rfid` reader-status field (§4.2) came in. §5.2 shows message by
message why none of that was breaking — the payoff of two S.2 decisions (unknown verbs are
non-fatal, capabilities are discovered in the handshake rather than hard-coded).

**Bumped to v2 at step S.14**, because step 0.2 chose a steered chassis — one throttle and one
steering angle, whatever the motor count behind them (the rear axle has two motors driven off
a single bridge, which the wire format neither knows nor needs to). `drive` is now throttle
plus steering; `l` and `r` are **retired**, and §5.1
explains why this one *was* breaking where S.9 was not: a v1 `drive` parses at a v2 rover as a
valid zero-throttle command, so the rover would sit armed and motionless while the operator
held FORWARD. Two defences, deliberately doubled up — the handshake refuses to arm a v1
console, and a retired `l`/`r` makes the frame malformed (§2.3a) so it does not refresh the
failsafe.

In short: JSON text frames over a WebSocket, ESP32 as server on port 81, console as client.
Console → rover carries a `cmd` discriminator, rover → console carries a `t`. `drive`,
`stop` and — since firmware 0.2.0 (2026-09-19) — `mast` are actuated. **`mast` is now the
camera pan/tilt head**: the mast no longer moves, but the verb and `caps` token kept the name
rather than break the wire (protocol §3.4).

```
{"cmd":"drive","fwd":0.6,"steer":-1.0}  # throttle + steering, -1.0 .. 1.0; steer < 0 = left
{"cmd":"mast","pan":0,"tilt":15}        # degrees
{"t":"tlm","battery_v":11.8,"mode":"safe","rssi":-58,"rfid":"ready"}   # every 500 ms
{"t":"tag","id":"E2801160600002","rssi":-47,"ts":184320}   # unsolicited, per read
```

**Since fw 0.3.0 steering is proportional (`steerprop`)** — a servo, mapped by `lib/RcMap`,
so small heading corrections exist again, and the failsafe commands centre explicitly. The
rest of this paragraph describes the 0.2.x three-position axle (`steer3`).

**Steering is three-position** — full lock or centre, no intermediate angle, with a spring
recentring it unpowered. `steer` stays a **float on the wire** and the firmware thresholds it
at ±0.5; which kind of steering a build has is advertised in the handshake `caps` as `steer3`
or `steerprop`, so a later proportional chassis needs no v3. Two consequences worth holding
onto: there is **no small heading correction** (only a full-lock tap the other way), and
**failing safe centres the steering for free**, so a rover that cuts out mid-turn coasts
straight instead of arcing into the glass (to be confirmed on the bench at 1.3).

Safety behaviours that are deliberate and must survive refactors:

- The firmware cuts the motors if no valid command arrives within `COMMAND_TIMEOUT_MS`, and on
  socket disconnect.
- **Nothing arms without a `hello` handshake on the current connection**, so an unidentified
  console gets no actuation at all.
- Re-arming requires a fresh command, so a reconnect can never resume the last throttle.
- The console's drive stick is hold-to-drive (lift off = release), and `rover_link.gd` **repeats the held
  command every 150 ms** — without that the failsafe cuts the motors mid-press. The repeat
  interval is chosen against `COMMAND_TIMEOUT_MS`; changing one means rechecking the other.
- The drive pad is disabled unless the link is live and telemetry fresh, so a dead console
  cannot look drivable. **Since 2026-11-07 STALE is a pause rather than a release**: nothing
  is sent while it lasts, but a thumb still on the drive stick is kept, and the stick's
  *current* position goes out as a fresh command when telemetry returns. Keys and buttons
  are still let go, and link-down / connecting / mismatch still drop everything.
- **The drive watchdog** (`driveWatchdogTask` in `main.cpp`, 2026-11-07) enforces
  `COMMAND_TIMEOUT_MS` on its own FreeRTOS task, above loopTask's priority, because
  `loop()` was measured blocking for up to 4.3 s inside a WiFiClient write — during which
  Safety never ran and an armed rover kept its last throttle. **Every write to `g_drive`
  goes through `driveSet()`/`driveStop()`** under its mutex; a new direct `g_drive.` call in
  `main.cpp` bypasses the watchdog's bookkeeping.
- Changed drive demands are rate-limited to 20/s (`DRIVE_MIN_INTERVAL_SEC` in
  `rover_link.gd`); the touch stick otherwise put 50–60 frames/s on the air. Releases,
  `stop` and the repeat are never held back.

A degraded link must never leave the rover driving into the glass. All of the firmware side is
covered by `test/test_safety` — change the logic and the tests should be what tells you.

**Control-latency target, agreed at S.7: 95th-percentile RTT ≤ 100 ms, hard ceiling 250 ms**
(docs/protocol.md §4.4). This is the pass/fail line for risk R1 at steps 1.8 and 3.3. The
console measures continuously and writes every sample to CSV — set `RTT_LOG` to choose the
file, otherwise it lands in the Godot user data folder and the path is printed at startup.
**Keep those CSVs**: 3.3's whole purpose is comparing its distribution against 1.8's.

## Code layout conventions

- [firmware/lib/PanTilt/](firmware/lib/PanTilt/) is the camera head's hardware half and
  [firmware/lib/Aim/](firmware/lib/Aim/) its decisions — travel limits, direction (the sign
  of `CAM_*_US_PER_DEG`), angle → pulse. `Aim` has no Arduino headers and is host-tested in
  `test/test_aim`, on the same split as Protocol/Safety. **The travel limits live twice**:
  `config.h` and `HEAD_PAN_LIMITS`/`HEAD_TILT_LIMITS` in `console.gd` (and the simulator's
  `HEAD_*_LIMITS`) — change them together.
- [firmware/lib/Drive/](firmware/lib/Drive/) takes its pins through the constructor rather
  than including `config.h`. Subsystem modules (arm, mast) should stay self-contained the same
  way — §2 of the proposal commits to each subsystem being liftable into a future prototype.
  Only [firmware/src/main.cpp](firmware/src/main.cpp) reads `config.h`.
- **[firmware/lib/Protocol/](firmware/lib/Protocol/) and
  [firmware/lib/Safety/](firmware/lib/Safety/) must not include any Arduino header.** That
  constraint is what lets them build and be tested on the host; `Safety` takes time as a
  parameter rather than calling `millis()`. Decisions belong in these modules, so put new
  logic here rather than in `main.cpp`, which is deliberately transport and glue only.
- `platformio.ini` pins `espressif32@^6.9.0` (arduino-esp32 2.0.x) because `Drive` uses the
  2.x LEDC API (`ledcSetup`/`ledcAttachPin`). Bumping to core 3.x requires switching to
  `ledcAttach`.
- **LEDC channels 0 and 1 are the drive** (since fw 0.3.0): **0 the ESC, 1 the steering
  servo**, sharing timer 0 at **50 Hz** / 16-bit. Channels 2 and 3 are the camera pan/tilt
  on timer 1 at 50 Hz. [firmware/lib/RcMap/](firmware/lib/RcMap/) makes the drive's
  decisions (deadband, speed cap `THROTTLE_LIMIT_*`, direction, steering trim). It has no
  Arduino headers and is host-tested in `test/test_rcmap`. `lib/Drive` only writes the
  pulses. **Direction lives in the endpoints**: if FORWARD reverses, swap `ESC_FORWARD_US` /
  `ESC_REVERSE_US`; if LEFT steers right, swap `STEER_LEFT_US` / `STEER_RIGHT_US`.
- **GPIO26, GPIO27 and GPIO32 are out of service.** GPIO26 metered 0.9 V driving forward on
  2026-08-30, a damaged output driver, and the drive moved to **GPIO32**, which emits nothing
  during boot (unlike GPIO12/GPIO14). GPIO27 was reported broken on 2026-11-07. **GPIO32
  measured 4.8 V with the ESC unplugged on 2026-11-08** — 5 V reaching it from the board
  wiring — and the ESC moved to **GPIO23**, on the other header row, **where it was confirmed
  working the same day; GPIO32 is recorded as broken.** All three failures sit
  on the same row, so suspect the board wiring there before blaming the silicon. Drive
  nothing on any of them. `[env:gpiotest]` (src/gpio_test.cpp) is the pin-health bench.
- `[env:esp32dev]` must exclude **every** bench sketch in `build_src_filter`. It was missing
  `xiao_detect.cpp` until 2026-11-07, which dragged the S3-only `lib/EiRockModel` into the
  rover build and broke it.
- [console/scripts/rover_link.gd](console/scripts/rover_link.gd) owns all transport concerns
  (connect, reconnect, handshake, JSON framing, the drive repeat, RTT probing); UI scripts
  call its methods and read its state, and never touch the socket. It exposes `is_linked()`
  and friends rather than making callers reach into its `State` enum.
- [console/scripts/video_feed.gd](console/scripts/video_feed.gd) owns the video transport the
  same way (SV.2), and [video_panel.gd](console/scripts/video_panel.gd) only displays it.
  **Every socket read and JPEG decode stays on its worker thread**: the drive repeat runs
  from `rover_link.gd`'s `_process`, so a main-thread stall is a late repeat (R1). The main
  thread only uploads the newest finished image. Measured: no change to the repeat gap or
  RTT p95 with the video on (single-screen-plan.md).
- The console assumes a **15.6" 1920×1080 touchscreen until step 0.4 picks one**, and audits
  every touch target against a 15 mm minimum at startup — see
  [docs/console-layout.md](docs/console-layout.md). The audit's millimetre figures are only
  valid from a *windowed* run at the target resolution; headless has no window and reports a
  square viewport, which the audit detects and warns about.
- Env vars drive the console for development, none of which change committed defaults:
  `ROVER_URL` (point at the simulator), `RTT_LOG` (latency CSV path), `CONSOLE_SHOT` /
  `CONSOLE_SHOT_DELAY` (capture a PNG after N seconds and exit), `COMPOSITION_TABLE`
  (alternative label→composition file), `DETECTION_API_PORT` / `DETECTION_API_BIND` (where
  the detector's API listens; default `127.0.0.1:8765`), `CONTROL_BOX_PORT` /
  `CONTROL_BOX_BIND` (where the joystick box's UDP listener binds; default
  `127.0.0.1:8766`), `VIDEO_URL` (the MJPEG stream the video panel shows; default
  `http://127.0.0.1:8767/stream`).
- [console/scripts/detection_api.gd](console/scripts/detection_api.gd) is the console's
  one inbound API, fed by [vision/detect_stream.py](vision/detect_stream.py), which only
  reports detections at or above `--min-confidence` (0.70). Two verbs:
  `POST /detection {"element","label","confidence"}` is **accepted and ignored**
  (`{"added": false}` always — the log records analyses, not sightings), and
  `POST /view {"detections":[...]}` is what is in frame right now, sent ~4×/s even when
  empty — it drives the live readout and is the detector's heartbeat (the DETECTOR chip
  goes amber 2 s after it stops). It never touches the rover link — detection stays off
  the control channel.
- **[console/data/compositions.json](console/data/compositions.json) maps detector class
  label → simulated elemental composition** (format 2, keyed under `labels`; format 1 was
  keyed by RFID EPC and is refused with a hint). Console-side on purpose, so an arena can be
  re-dressed without retraining or reflashing anything. A label with no entry is analysed
  as "Unclassified sample", flagged amber, with the label printed to stdout. Lookup order is
  `$COMPOSITION_TABLE` → `user://compositions.json` → the shipped `res://` copy. The
  percentages in it are **presets, not measurements** — the console has no spectrometer, and
  the file says so at the top. Keep it that way.
- **Detect → analyse → reveal (2026-10-08). No detector label and no manifest element is
  ever shown** — the video overlay says `OBJECT`, the console `OBJECT DETECTED` — because
  the model knows what a rock looks like, not what it is made of.
  [analysis_panel.gd](console/scripts/analysis_panel.gd) enables **ANALYSE** after **three
  consecutive `/view` snapshots agree on the same label** (Scene 6's "stable read … not an
  intermittent or dropped signal"); the operator presses it, the object must stay in view
  for `ANALYSIS_SEC` (3 s, simulated integration time), and only then does the report card
  name the sample and the log gain a row. Losing the object for 0.75 s mid-analysis
  interrupts it with no result. The report is held after the rock leaves view; only the
  live line clears.
  The simulator's RFID model (`tag` frames, `--dead-tags`) no longer reaches the screen.

## Work sequencing

Build phases 0–4 (§7) are gated: each has exit criteria that must clear before the next begins
— procurement → drive platform → manipulator → vision & console → full mission integration.
The 8-scene mission storyboard (§6) is the acceptance test for Phase 4. When adding scope or
proposing implementation work, place it in the right phase rather than flattening the plan, and
check whether it interacts with an existing risk (R1–R6, §8) before introducing a new one.

[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) breaks those phases into individually
reviewable steps. **Work one step at a time and stop at its review gate** — do not start the
next step, or fold two together, without the user's explicit go-ahead. Steps in "Phase S" are
the only ones that can proceed with no hardware; everything from Phase 1 onward is blocked on
procurement.
