# Single-screen plan: the detector video inside the console

Started 2026-12-03. The branch is not chosen yet: it will be `single-screen`, cut once CB.2 is committed, because the new layout carries the CONTROL BOX chip.

## Status

| Step | What | Status |
|---|---|---|
| SV.1 | The detector serves its annotated video on loopback, with no window | **Built 2026-12-03, and the replayed-stills check passed. Waiting on your check (the gate below).** |
| SV.2 | The console's video feed and video panel | Not started |
| SV.3 | The video-centre layout and the touch audit | Not started |

These go one step at a time. Each stops at its gate, and the next does not start without a go-ahead.

## Goal

One screen. Today the console has no video at all, and the detector's picture lives in `vision/detect_stream.py`'s own full-screen OpenCV window, which sits on top of the console and fights it for focus. That fight is why `console.gd` keeps the control box driving when the console loses focus. The video moves *into* the console, as a large central panel.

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

## Step SV.2: the console video feed and panel

- `console/scripts/video_feed.gd` owns all the video transport, as `rover_link.gd` owns the link:
  - The source is `VIDEO_URL`, default `http://127.0.0.1:8767/stream`. It takes any MJPEG URL, so the mast camera (step 3.1) can feed the same panel later.
  - A worker `Thread` reads with `StreamPeerTCP`, scans for `FFD8`/`FFD9`, decodes with `Image.load_jpg_from_buffer`, and keeps the newest image under a `Mutex`.
  - States: OFFLINE → CONNECTING → LIVE → STALE (no frame for 1 s). It reconnects every 1 s.
  - **A frozen frame never looks live.** On STALE the last frame is dimmed and labelled `VIDEO STALE`. On OFFLINE the panel shows `NO VIDEO · detector not running`.
- A `VideoPanel` (a `TextureRect` with aspect kept) goes in today's layout, with a caption line underneath: the `OBJECT DETECTED` / `no object in view` banner, from the existing `/view` snapshots, plus the feed's fps.
- A VIDEO chip goes in the readiness row.
- `run-all.bat` changes to `--no-window --serve 8767`, in a minimised window.

## Step SV.3: the video-centre layout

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

This layout assumes the control box is the main way to drive, so the on-screen sticks shrink. The nudge buttons become a 2×2 grid, because four across at about 340 px falls below the 83 px touch minimum. The touch audit must pass in a windowed 1920×1080 run.

## Verification for SV.2 and SV.3

- Run `--headless --quit-after 60`; it must stay silent.
- Run end to end with the fake rover, the detector on `--source … --no-window --serve 8767`, and the console windowed. Kill the detector and check that the panel shows STALE, then OFFLINE.
- **The R1 check:** compare the `RTT_LOG` CSVs with the video on and off. p95 must not move, and held-drive repeats must stay about 150 ms apart.

## Open items

- `plan/storyboard-rev2.md` §5.3 still says the camera streams to "its one monitor". That change belongs in the Revision 3 rewrite already owed, not in this branch.
