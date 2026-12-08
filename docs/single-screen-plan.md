# Single-screen plan: the detector video inside the console

Started 2026-12-03. SV.1 and SV.2 are on `control-box`, committed after CB.2, because the new layout carries the CONTROL BOX chip.

## Status

| Step | What | Status |
|---|---|---|
| SV.1 | The detector serves its annotated video on loopback, with no window | **Built 2026-12-03, and the replayed-stills check passed. Your live-board check (the gate below) is still open.** |
| SV.2 | The console's video feed and video panel | **Built 2026-12-08 and simulator-tested, including the R1 check.** Reviewed together with SV.3. |
| SV.3 | The video-centre layout and the touch audit | **Built 2026-12-08, the same day, at your request, because SV.2's interim placement left the operator a 495 px picture. Waiting on your check (the gate at the end of SV.3).** |

These go one step at a time. Each stops at its gate, and the next does not start without a go-ahead.

## Goal

One screen. When this was written (2026-12-03) the console had no video at all, and the detector's picture lives in `vision/detect_stream.py`'s own full-screen OpenCV window, which sits on top of the console and fights it for focus. That fight is why `console.gd` keeps the control box driving when the console loses focus. The video moves *into* the console, as a large central panel.

## How it connects

```
XIAO :81/stream ──► detect_stream.py ──(POST /view, as today)──────────► console :8765
                     │  inference, mirror, boxes
                     └─► MJPEG on 127.0.0.1:8767/stream ──► video_feed.gd ──► VideoPanel
```

- **The detector keeps the camera.** It remains the only client of the XIAO stream. The console never pulls from the board, so the camera's bandwidth is not doubled.
- **The control channel is untouched.** The video runs from the operator PC to itself on loopback. The rover WebSocket carries what it always carried, so §5.5 and R1 still hold.
- **One new R1 hazard, which SV.2 must design out.** The 150 ms drive repeat runs in `rover_link.gd`'s `_process`, so a main-thread stall delays it. Every socket read and JPEG decode runs on a worker thread, and the main thread only swaps in a finished texture.

## Step SV.1: the detector serves the video ✅ built

New in `vision/detect_stream.py`:

- `--serve PORT` starts `FrameServer`, a `ThreadingHTTPServer` on **127.0.0.1 only**:
  - `/stream` is `multipart/x-mixed-replace`.
  - `/snap` returns the next frame, or 503 after 2 s.
  - It holds a single newest-frame slot, so a slow viewer skips frames rather than lagging.
  - It encodes only while someone is watching.
  - It never repeats a frame to look live. A quiet source sends a bare CRLF each second, which is how a viewer that has gone away gets noticed.
- `--no-window` drops the OpenCV window, and Ctrl+C quits. Replayed stills are paced at 15 fps in this mode, because with no `waitKey` they would busy-loop.
- `--jpeg-quality`, default 80.
- `draw()` split into `draw_boxes()` and `draw_chrome()`. The served frame gets **only the boxes and `OBJECT NN%`**. The banner and the fps footer become console widgets in SV.2. The detector's own window still shows everything.

`run-all.bat` is **deliberately unchanged** until SV.2. Switching it to `--no-window` now would leave the operator with no video anywhere.

**Checked 2026-12-03** against `vision/dataset/labelled` (`--no-window --serve 8767`):
- `/snap` returned 200, image/jpeg, 19 KB.
- `/stream` delivered 30 frames at 15.3 fps.
- An unknown path gave 404.
- The saved frames show boxes and captions with no banner.
- The port was freed on exit.
- `--bench 50` was unchanged: 1.3 ms of inference per frame.

**Gate (yours):**
1. `python vision/detect_stream.py --url <board> --no-window --serve 8767`, then open `http://127.0.0.1:8767/stream` in a browser. You should see live video with boxes and no banner.
2. Run `python vision/detect_stream.py --url <board>` with no new flags. The full-screen window must behave exactly as before.

## Step SV.2: the console video feed and panel ✅ built

- `console/scripts/video_feed.gd` owns all the video transport, as `rover_link.gd` owns the link:
  - The source is `VIDEO_URL`, default `http://127.0.0.1:8767/stream`. It takes any `http://` MJPEG URL, so the mast camera (step 3.1) can feed the same panel later.
  - A worker `Thread` reads with `StreamPeerTCP`, scans for `FFD8`/`FFD9`, and decodes only the newest complete JPEG with `Image.load_jpg_from_buffer`. It hands that image over under a `Mutex`. The main thread's only per-frame video work is the texture upload.
  - States:
    - OFFLINE: no connection. This also covers the retries every 1 s, so a refused connect does not flicker.
    - CONNECTING: the socket is open and the first frame is not in yet.
    - LIVE: a frame arrived within the last 1 s.
    - STALE: the socket is open but no frame has arrived for 1 s.
  - A socket that sends no byte at all for 3 s is dropped and redialled. The detector's 1 s CRLF keepalive stops a quiet source from tripping this, so the drop only catches a hung or half-open socket.
  - **A frozen frame never looks live.** On STALE the last frame is dimmed and labelled `VIDEO STALE`. On OFFLINE the frame is cleared and the panel shows `NO VIDEO · detector not running`, with the reason underneath.
- `console/scripts/video_panel.gd` is the `VideoPanel`: a black screen with the picture on it, aspect kept, and a notice over it when the picture is not live. Under it is a caption line:
  - The object line is `OBJECT DETECTED` / `N OBJECTS DETECTED` / `no object in view` / `DETECTOR OFFLINE`, from the same `/view` snapshots the analysis panel reads. It uses the analysis panel's 0.75 s and 2 s timeouts, so the two never disagree.
  - The feed's fps is on the right.
- **Where it sat in SV.2:** at the top of the left column, above the pan/tilt stick, as its own panel, at about 495 × 370. That was a poor interim: with `run-all.bat` switched in the same step, it was the operator's only view. SV.3 replaced it the same day.
- A VIDEO chip follows CONTROL BOX in the readiness row. It is amber when the video is not live, because the video is now the operator's only view.
- The firmware label at the end of that row now gives way, with an ellipsis and the full text on its tooltip. With VIDEO OFFLINE and the real rover's `[drive, steerprop, mast]`, the row was wider than the screen and pushed the whole layout sideways.
- `run-all.bat` starts the detector with `--no-window --serve 8767`, in a minimised window. Stop it with Ctrl+C there.

**Checked 2026-12-08** against `tools/fake_rover.py --caps drive,steerprop,mast` and the detector on `--source vision/dataset/labelled --no-window --serve 8767`, console windowed at 1920 × 1080:
- `--headless --quit-after 120` was silent apart from the headless-viewport note the touch audit always prints. All 10 controls clear 15 mm.
- LIVE at 14.5–15.0 fps, with boxes on the picture. The caption and the analysis panel agree on what is in view.
- Suspending the detector gave STALE after 1 s and OFFLINE after 3 s of silence.
- Killing the detector gave OFFLINE at once, with the reason shown under the notice.
- After restarting the detector, the panel was LIVE again within 1.3 s.
- **R1, 20 s each, holding a constant drive demand:**

  | | frame p99 / max | repeat gap p50 / p99 / max | RTT p95 |
  |---|---|---|---|
  | video LIVE | 12.6 / 14.4 ms | 155 / 157 / 158 ms | 12 ms |
  | video off | 13.0 / 15.0 ms | 155 / 158 / 158 ms | 12 ms |

  The video costs the drive repeat nothing measurable. This was on loopback with 640 × 480 stills at 15 fps. The same check against the live XIAO stream is part of the gate.

The gate for SV.2 is folded into SV.3's, below.

## Step SV.3: the video-centre layout ✅ built

```
┌ LINK · MODE · BATT · RSSI · RTT │ DRIVE PAN/TILT DETECTOR BOX VIDEO │ FW ┐  one row
├──────────┬────────────────────────────────────────┬──────────┤
│ DRIVE    │                                        │ ANALYSIS │
│  stick   │         VIDEO  ≈1150×864 (4:3)         │ status   │
│ STOP SPD │                                        │ ANALYSE  │
│ ARC L FWD│                                        │ report   │
│ BACK ARCR│                                        │ log(last)│
│          ├────────────────────────────────────────┤──────────│
│ key hint │ caption: OBJECT DETECTED · 14.8 fps    │ HEAD stk │
└──────────┴────────────────────────────────────────┴ CENTRE ──┘
 ≈340 px                                             ≈340 px
```

*That drawing is the plan as first written. What was built differs: see "As built" below.*

This layout assumes the control box is the main way to drive, so the on-screen sticks shrink. The nudge buttons become a 2×2 grid, because four across at about 340 px falls below the 83 px touch minimum. The touch audit must pass in a windowed 1920×1080 run.

**As built (2026-12-08)**, with the details in [console-layout.md](console-layout.md) §3:
- The left column (fixed 340 px) holds every rover control: drive on top (the stick, STOP and SPEED on one row, the steering line and the key hint), then the camera stick with CENTRE and the angles under it. **Both sticks are 260 px**, the same size.
- The video takes the whole centre. At 1920 × 1080 it draws a 640 × 480 frame at **1144 × 858**, with the caption line under it.
- The right column (also 340 px) is analysis alone: status, bar, ANALYSE, the report card and the last 5 log rows.
- **Changed after the first SV.3 review, at your request:** the four nudge buttons (FWD, BACK, ARC L, ARC R) are gone, and the camera control moved from under analysis to under drive. `rover_link.gd` still implements `nudge()`, but nothing on screen calls it. After the second review, STOP and SPEED went onto one row (SPEED as two lines at 20 px, so "PRECISION" fits) and the two sticks were made the same size.
- **Different from the drawing above: the top stays two rows.** In one row the worst-case texts need about 2,040 px. They are now 20 px text with tighter padding, 40 px a row, and the firmware label gives way with an ellipsis.
- The side panels use a smaller type scale (labels 20 px, buttons 24 px) from a sub-theme in `console.tscn`. STOP keeps 34 px.

**Checked 2026-12-08**, fullscreen at exactly 1920 × 1080, against the fake rover and the replayed stills:
- The touch audit passes: all 6 controls clear 15 mm (10 before the nudges were removed). The smallest are the 100 px buttons at 18.0 mm; both sticks are 46.8 mm.
- Nothing overflows the screen even in the worst case: a six-element report card, five log rows, "TELEMETRY STALE - DRIVE PAUSED", a lossy RTT, "PAN/TILT NOT FITTED", "VIDEO CONNECTING", "SPEED · PRECISION", and the steering warning. Re-checked after the nudges went and the camera moved.
- **Found and fixed on the way:** on Windows, a second detector could bind :8767 while the first still held it, because `http.server` sets `SO_REUSEADDR`. A `run-all.bat` detector left running with no camera then answered the console, which showed VIDEO STALE with nothing visibly wrong. The video server now binds with `SO_EXCLUSIVEADDRUSE`, so a second detector stops with "is another detector already running?".
- `--headless --quit-after 120` is silent apart from the headless-viewport note.
- **R1 again, with the bigger picture**, 20 s each:

  | | frame p99 / max | repeat gap p50 / p99 / max | RTT p95 |
  |---|---|---|---|
  | video LIVE | 11.8 / 13.6 ms | 156 / 156 / 157 ms | 12 ms |
  | video off | 11.9 / 14.2 ms | 156 / 157 / 158 ms | 12 ms |

**Gate (yours), for SV.2 and SV.3 together:**
1. With the XIAO streaming, run `run-all.bat`. The detector should start minimised, and the console's centre panel should go LIVE with boxes on the picture and the caption following what is in view.
2. Close the detector's minimised window. The panel should show `NO VIDEO · detector not running` straight away, and the VIDEO chip should go amber.
3. Drive the car (or the fake rover) with the video live, from the control box and from the screen. Check that the smaller on-screen sticks are still usable on the real touchscreen. Keep the RTT log and compare its p95 with a run without video; it should not move.
4. Look at the layout as a whole and tell me what to change.

## Verification for SV.2 and SV.3

- Run `--headless --quit-after 60`; it must stay silent.
- Run end to end with the fake rover, the detector on `--source … --no-window --serve 8767`, and the console windowed. Kill the detector and check that the panel shows STALE, then OFFLINE.
- **The R1 check:** compare the `RTT_LOG` CSVs with the video on and off. p95 must not move, and held-drive repeats must stay about 150 ms apart.

## Open items

- `plan/storyboard-rev2.md` §5.3 still says the camera streams to "its one monitor". That change belongs in the Revision 3 rewrite already owed, not in this branch.
