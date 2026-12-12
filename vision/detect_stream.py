#!/usr/bin/env python3
"""Live rock detection on the host, from the XIAO's Wi-Fi stream — step 2.0e (host side).

The board stays a camera. It serves MJPEG exactly as it does for capture (`xiaostream`,
step 2.0b.2), and everything else happens here, where a laptop CPU is roughly a hundred
times faster than the ESP32-S3 and a model can be swapped without reflashing anything.

    python vision/detect_stream.py --url http://rover-cam.local
    python vision/detect_stream.py --url http://rover-cam.local --threshold 0.7
    python vision/detect_stream.py --url http://rover-cam.local --no-console
    python vision/detect_stream.py --bench 200          # measure, no window
    python vision/detect_stream.py --source ./some/frames/   # replay stills, no board

It locks the camera's exposure and white balance at start (--no-lock to skip), because
the model was trained on locked frames; see StreamSource.lock.

WHAT IT EXPECTS. An Edge Impulse **TensorFlow Lite** export of a FOMO model, dropped in
vision/model/ as a .tflite file. Not the C++ or Arduino library — those are for the board.
The .tflite is the same trained model in a different wrapper, so no retraining is involved.

WHAT FOMO ACTUALLY OUTPUTS, because it is not a box. The model divides its input into a
grid -- 20x20 cells for a 160 px input -- and gives every cell a probability per class,
with channel 0 meaning "background". There are no box coordinates anywhere in the output.
What this script does is take the cells that are confidently some rock, join the ones that
touch into a single blob, and report each blob's centre. A rock that fills many cells and
a rock that fills one both come back as one point, which is what the mission needs: the
console wants to know which rock and roughly where, not its outline.

THE CENTRE CROP MATTERS. The model was trained with "fit shortest axis", so a 640x480
frame reaches it as the middle 480x480 scaled down. The outer 80 px columns are visible in
the video and invisible to the detector. Coordinates are mapped back to full-frame pixels
before anything is drawn, so the overlay lines up with the video.

ONLY CONFIDENT ROCKS COUNT. A detection whose best cell is under --min-confidence (70% by
default) is neither drawn nor reported. --threshold still decides which cells join a blob;
--min-confidence decides whether the blob as a whole is believed.

THE OVERLAY SAYS "OBJECT", NOT WHAT IT IS. The window labels every detection OBJECT and
never shows the class label or the manifest's element: the model knows what a rock looks
like, not what it is made of. Naming the sample is the console's job, and it does it only
after the operator presses ANALYSE (detect -> analyse -> reveal). The class names and
their manifest elements are still printed to the terminal at startup, for whoever is
checking the model.

THE CONSOLE IS TOLD. Every confident detection is POSTed to the operator console's
detection API (console/scripts/detection_api.gd, default http://127.0.0.1:8765). The
console accepts it and adds nothing: its session log records what the operator analysed,
not what the detector saw. The posts go from a background thread and each element is
re-sent at most every --report-every seconds, so a console that is closed or slow costs
the video nothing.

THE CONSOLE ALSO SEES WHAT IS IN VIEW. A snapshot of the current frame's confident
detections -- possibly none -- is POSTed to /view about --view-rate times a second. That
drives the analysis panel's live "object detected" readout, decides when ANALYSE can be
pressed and whether an analysis is still on target, and doubles as a heartbeat: the
console marks the detector offline when the snapshots stop. Only the newest snapshot is
ever queued, so a slow console sees the present rather than a backlog.

THE SENSOR IMAGE IS MIRRORED, AND ONLY THE WINDOW IS UN-MIRRORED. The XIAO's OV sensor
delivers a left-right mirror image, and vision/capture.py recorded the training set from
that same stream -- so the model was trained on mirrored pictures. The detector therefore
still sees the raw frame, exactly as in training, and only the displayed (and saved) frame
is flipped, with each detection's x mirrored to match. Fixing it on the board instead
(/control?var=hmirror) would un-mirror the model's input too, which means re-shooting the
dataset. --raw-view shows the sensor's own orientation.

THE WINDOW IS FULL SCREEN, AND NOTHING IS CROPPED. The frame is scaled to the largest size
that fits the screen with its aspect ratio kept, and the rest is black. On a 16:9 monitor a
4:3 frame fills the height with bars either side: the whole width of the picture stays on
screen, including the outer columns the detector never sees. --windowed (or f) gives the
old native-size window.

Keys in the window: q or Esc quits, s saves the current frame with its overlay (at the
camera's resolution, not the screen's), space pauses, f toggles full screen.

ONE SCREEN: THE CONSOLE CAN SHOW THE VIDEO INSTEAD. --serve PORT re-serves the annotated
frames as MJPEG on http://127.0.0.1:PORT/stream (and one frame at /snap), for the console's
video panel (console/scripts/video_feed.gd). Those frames carry the boxes and their
"OBJECT NN%" captions only: the banner and the fps footer are the console's to draw, next
to the rest of its status. They are encoded at the camera's resolution, and only while
someone is watching. The server listens on loopback only -- it is the operator PC talking
to itself, and the rover's control link is nowhere in the path. --no-window drops the
OpenCV window, so the console is the only thing on screen; Ctrl+C quits.

    python vision/detect_stream.py --url http://rover-cam.local --no-window --serve 8767

run-all.bat starts the detector exactly like that, minimised. Only one detector can hold the
port: a second one stops with "is another detector already running?" rather than silently
sharing it (Windows would otherwise allow that, and hand the console a dead stream).
"""

from __future__ import annotations

import argparse
import json
import queue
import socket
import sys
import threading
import time
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE / "model"
MANIFEST = HERE / "dataset" / "manifest.json"
SHOTS = HERE / "detections"

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# FOMO's channel 0 is "no rock here". It is a real class in the output even though it was
# never drawn as a box -- the empty-floor frames taught it.
BACKGROUND_CHANNEL = 0

WINDOW = "rock detection"

DEFAULT_CONSOLE = "http://127.0.0.1:8765"

# Stills have no camera to pace them; without a window's waitKey they would replay as fast
# as the CPU allows, which is a busy-loop rather than a test of anything.
REPLAY_FPS = 15.0


# --------------------------------------------------------------------------- model


class Fomo:
    """An Edge Impulse FOMO model, quantised or not, behind one predict() call."""

    def __init__(self, path: Path, labels: list[str]):
        from ai_edge_litert.interpreter import Interpreter

        self.interp = Interpreter(model_path=str(path))
        self.interp.allocate_tensors()
        self.inp = self.interp.get_input_details()[0]
        self.out = self.interp.get_output_details()[0]

        _, self.height, self.width, channels = self.inp["shape"]
        if channels != 3:
            sys.exit("this model wants %d input channels; only RGB is handled here"
                     % channels)

        self.labels = labels
        out_classes = int(self.out["shape"][-1])
        # The exported model carries no label names, so a mismatch here means the labels
        # came from the wrong training run -- worth catching now rather than seeing the
        # wrong element announced later.
        if len(labels) + 1 != out_classes:
            print("warning: model has %d output channels (background + %d classes) but "
                  "%d label(s) were supplied: %s"
                  % (out_classes, out_classes - 1, len(labels), ", ".join(labels)))
            while len(self.labels) < out_classes - 1:
                self.labels.append("class-%d" % (len(self.labels) + 1))

    def predict(self, rgb: np.ndarray) -> np.ndarray:
        """rgb is HxWx3 uint8 at the model's input size. Returns grid x grid x classes."""
        if self.inp["dtype"] == np.int8 or self.inp["dtype"] == np.uint8:
            scale, zero = self.inp["quantization"]
            # Edge Impulse's image block feeds pixels as 0..1, so the quantisation is
            # applied to that range, not to 0..255.
            x = (rgb.astype(np.float32) / 255.0) / scale + zero
            x = np.clip(np.round(x), -128 if self.inp["dtype"] == np.int8 else 0,
                        127 if self.inp["dtype"] == np.int8 else 255)
            x = x.astype(self.inp["dtype"])
        else:
            x = (rgb.astype(np.float32) / 255.0)

        self.interp.set_tensor(self.inp["index"], x[np.newaxis, ...])
        self.interp.invoke()
        y = self.interp.get_tensor(self.out["index"])[0]

        if self.out["dtype"] in (np.int8, np.uint8):
            scale, zero = self.out["quantization"]
            y = (y.astype(np.float32) - zero) * scale
        return y


# --------------------------------------------------------------------------- detections


def cells_to_blobs(grid: np.ndarray, threshold: float) -> list[dict]:
    """Group confident, touching cells of the same class into one detection each.

    FOMO fires on every cell the rock covers, so a near rock lights up a patch. Reporting
    those as separate detections would announce the same rock several times; joining them
    and taking the confidence-weighted centre gives one point per rock, which is what the
    console is going to act on.
    """
    best_class = grid.argmax(axis=-1)
    best_score = grid.max(axis=-1)
    hits = (best_class != BACKGROUND_CHANNEL) & (best_score >= threshold)
    if not hits.any():
        return []

    rows, cols = grid.shape[0], grid.shape[1]
    seen = np.zeros((rows, cols), bool)
    blobs = []

    for r in range(rows):
        for c in range(cols):
            if not hits[r, c] or seen[r, c]:
                continue
            klass = best_class[r, c]
            stack = [(r, c)]
            seen[r, c] = True
            members = []
            while stack:
                rr, cc = stack.pop()
                members.append((rr, cc, float(best_score[rr, cc])))
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        nr, nc = rr + dr, cc + dc
                        if 0 <= nr < rows and 0 <= nc < cols and not seen[nr, nc] \
                                and hits[nr, nc] and best_class[nr, nc] == klass:
                            seen[nr, nc] = True
                            stack.append((nr, nc))

            weight = sum(m[2] for m in members)
            cy = sum((m[0] + 0.5) * m[2] for m in members) / weight
            cx = sum((m[1] + 0.5) * m[2] for m in members) / weight
            blobs.append({
                "class": int(klass),
                "value": max(m[2] for m in members),
                "cx_cells": cx, "cy_cells": cy,
                "cells": len(members),
                "r0": min(m[0] for m in members), "r1": max(m[0] for m in members),
                "c0": min(m[1] for m in members), "c1": max(m[1] for m in members),
            })
    return blobs


def to_frame_coords(blob: dict, grid_rows: int, grid_cols: int,
                    crop_x: int, crop_y: int, crop_side: int) -> dict:
    """Grid cells -> pixels in the original frame, undoing the centre crop."""
    px = crop_side / grid_cols
    py = crop_side / grid_rows
    return {
        **blob,
        "cx": int(crop_x + blob["cx_cells"] * px),
        "cy": int(crop_y + blob["cy_cells"] * py),
        "x0": int(crop_x + blob["c0"] * px),
        "y0": int(crop_y + blob["r0"] * py),
        "x1": int(crop_x + (blob["c1"] + 1) * px),
        "y1": int(crop_y + (blob["r1"] + 1) * py),
    }


# --------------------------------------------------------------------------- frames


def centre_crop(frame: np.ndarray, size: int) -> tuple[np.ndarray, int, int, int]:
    """The same "fit shortest axis" the training images went through."""
    h, w = frame.shape[:2]
    side = min(h, w)
    x0 = (w - side) // 2
    y0 = (h - side) // 2
    square = frame[y0:y0 + side, x0:x0 + side]
    return cv2.resize(square, (size, size), interpolation=cv2.INTER_AREA), x0, y0, side


class StreamSource:
    """Frames from the board's MJPEG endpoint, with /snap as the fallback."""

    # How soon a failing /snap may look the camera's name up again. A lookup for a board
    # that is off can itself take seconds, so it is not repeated on every failed frame.
    RERESOLVE_SEC = 5.0

    def __init__(self, base_url: str, stream_port: int = 81, timeout: float = 5.0,
                 lock: bool = True):
        import requests
        from urllib.parse import urlsplit

        self.requests = requests
        base_url = base_url.rstrip("/")
        if "//" not in base_url:
            base_url = "http://" + base_url  # a bare "rover-cam.local" means the board
        parts = urlsplit(base_url)
        self.host = parts.hostname or ""
        self.scheme = parts.scheme or "http"
        self.port_part = ":%d" % parts.port if parts.port else ""
        self.path = parts.path
        self.stream_port = stream_port
        self.ip = None
        self.resolved_at = 0.0
        self._resolve()
        self.timeout = timeout
        self.resp = None
        self.buf = b""
        self.want_lock = lock
        self.down = False
        if lock:
            self.lock()
        self._open_stream()

    def _resolve(self) -> None:
        """Look the camera's name up once, IPv4 only, and use the address from then on.

        The board is normally named, as rover-cam.local (mDNS). Handing that name to
        requests on every /snap is slow on Windows: requests asks for IPv6 as well, the
        board has no IPv6 address, and the first lookup was measured taking 7.25 s while
        Windows waited for an AAAA answer that never comes. The answer is then cached for
        only a couple of minutes, so the stall comes back - measured as 7-8 fps by name
        against 15 fps by IP. gethostbyname asks for IPv4 alone. An IP literal passes
        straight through, and a name that will not resolve is kept as it is, so requests
        reports the failure in its own words.
        """
        self.resolved_at = time.monotonic()
        try:
            ip = socket.gethostbyname(self.host)
        except OSError:
            ip = self.host
        if ip != self.ip and ip != self.host:
            print("camera : %s is %s" % (self.host, ip))
        self.ip = ip
        self.stream_url = "%s://%s:%d/stream" % (self.scheme, ip, self.stream_port)
        self.control = "%s://%s%s%s" % (self.scheme, ip, self.port_part, self.path)
        self.snap_url = self.control + "/snap"

    def _status(self) -> dict:
        r = self.requests.get(self.control + "/status", timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def lock(self, reason: str = "") -> bool:
        """Freeze the sensor's gain, exposure and white balance, and check that it took.

        The model was trained on frames shot locked (vision/capture.py --lock), and a
        locked OV2640 sees colour very differently from an auto-white-balanced one: AWB
        off takes its gain stage with it, which is the heavy green cast every training
        frame carries. Left on auto, the board "corrects" that cast away, and yellow,
        orange-green and dark-green stop looking like what the model learned. The board
        boots unlocked, so this is done on every start rather than left to a curl that is
        easy to forget. The board's own read-back is what is trusted, not the 200.
        """
        try:
            self.requests.get(self.control + "/lock", timeout=self.timeout) \
                .raise_for_status()
            st = self._status()
        except Exception as e:  # noqa: BLE001
            print("camera : WARNING - could not lock the sensor (%s). Detections will be "
                  "taken on auto colour, which the model was not trained on." % e)
            return False
        if st.get("awb") == 0 and st.get("aec") == 0 and st.get("agc") == 0:
            print("camera : sensor locked (AGC/AEC/AWB off)%s"
                  % (" - " + reason if reason else ""))
            return True
        print("camera : WARNING - lock requested but the board still reports auto: "
              "awb=%s aec=%s agc=%s" % (st.get("awb"), st.get("aec"), st.get("agc")))
        return False

    def _recovered(self) -> None:
        """The camera answered again after failing. If it restarted, it came back on auto."""
        self.down = False
        if not self.want_lock:
            return
        try:
            st = self._status()
        except Exception:  # noqa: BLE001 - it will be checked again on the next recovery
            return
        if not st.get("locked") or st.get("awb") or st.get("aec") or st.get("agc"):
            self.lock("it came back unlocked, so it probably restarted")

    def _open_stream(self) -> None:
        try:
            self.resp = self.requests.get(self.stream_url, stream=True,
                                          timeout=self.timeout)
            self.resp.raise_for_status()
            print("stream: %s" % self.stream_url)
        except Exception as e:  # noqa: BLE001 - any failure falls back the same way
            print("stream unavailable (%s); falling back to %s" % (e, self.snap_url))
            self.resp = None

    def read(self):
        if self.resp is None:
            return self._read_snap()
        # MJPEG is just JPEGs separated by boundaries; scanning for the SOI/EOI markers is
        # more forgiving than parsing the multipart headers, and the board is the only
        # thing on the other end.
        try:
            for chunk in self.resp.iter_content(chunk_size=4096):
                self.buf += chunk
                start = self.buf.find(b"\xff\xd8")
                end = self.buf.find(b"\xff\xd9", start + 2)
                if start != -1 and end != -1:
                    jpg = self.buf[start:end + 2]
                    self.buf = self.buf[end + 2:]
                    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                    if img is not None:
                        return img
                if len(self.buf) > 4 * 1024 * 1024:
                    self.buf = b""  # desynchronised; start over rather than grow forever
        except Exception as e:  # noqa: BLE001
            print("stream dropped (%s); switching to /snap" % e)
            self.resp = None
        return self._read_snap()

    def _read_snap(self):
        try:
            r = self.requests.get(self.snap_url, timeout=self.timeout)
            r.raise_for_status()
            if self.down:
                self._recovered()
            return cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
        except Exception:  # noqa: BLE001
            self.down = True
            # The board may have come back on a new DHCP lease: look its name up again,
            # at most every RERESOLVE_SEC, so it is found without restarting the detector.
            if time.monotonic() - self.resolved_at >= self.RERESOLVE_SEC:
                self._resolve()
            return None

    def close(self):
        if self.resp is not None:
            self.resp.close()


class FolderSource:
    """Stills from disk, so the pipeline can be checked with no board on the network."""

    def __init__(self, path: Path, loop: bool = True, fps: float = 0.0):
        self.files = sorted(f for f in Path(path).rglob("*")
                            if f.suffix.lower() in IMAGE_SUFFIXES)
        if not self.files:
            sys.exit("no images under %s" % path)
        print("replaying %d frame(s) from %s" % (len(self.files), path))
        self.i = 0
        self.loop = loop
        self.period = 1.0 / fps if fps > 0 else 0.0
        self.next_at = 0.0

    def read(self):
        if self.period:
            wait = self.next_at - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.next_at = max(self.next_at, time.monotonic() - self.period) + self.period
        if self.i >= len(self.files):
            if not self.loop:
                return None
            self.i = 0
        img = cv2.imread(str(self.files[self.i]))
        self.i += 1
        return img

    def close(self):
        pass


# --------------------------------------------------------------------------- console


class ConsoleReporter:
    """Tells the operator console about detected elements, off the video thread.

    The console de-duplicates by name, so this only has to keep the chatter down: one
    rock in view is a detection on every frame, and there is no reason to send thirty
    identical posts a second. Each element is sent again after `every` seconds, which
    also covers a console that was started after the detector.
    """

    def __init__(self, base_url: str, every: float = 2.0, timeout: float = 0.5,
                 view_rate: float = 4.0):
        self.base = base_url.rstrip("/")
        self.url = self.base + "/detection"
        self.every = every
        self.timeout = timeout
        self.last_sent: dict[str, float] = {}
        self.q: queue.Queue = queue.Queue(maxsize=16)
        self.warned = False
        self.view_every = 1.0 / view_rate if view_rate > 0 else None
        self.last_view = -1e9
        self.view_q: queue.Queue = queue.Queue(maxsize=1)
        threading.Thread(target=self._run, daemon=True).start()
        if self.view_every:
            threading.Thread(target=self._run_view, daemon=True).start()
        print("console: reporting to %s" % self.url)

    def view(self, detections: list[dict]) -> None:
        """The current frame's confident detections, [] included, rate-limited."""
        if not self.view_every:
            return
        now = time.monotonic()
        if now - self.last_view < self.view_every:
            return
        self.last_view = now
        body = {"detections": detections}
        # Newest wins: drop an unsent snapshot rather than queue behind it.
        try:
            self.view_q.get_nowait()
        except queue.Empty:
            pass
        try:
            self.view_q.put_nowait(body)
        except queue.Full:
            pass

    def _run_view(self) -> None:
        url = self.base + "/view"
        while True:
            body = self.view_q.get()
            req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    r.read()
            except Exception:  # noqa: BLE001 - _run already says when the console is gone
                pass

    def report(self, element: str, label: str, confidence: float) -> None:
        now = time.monotonic()
        if now - self.last_sent.get(element, -1e9) < self.every:
            return
        self.last_sent[element] = now
        try:
            self.q.put_nowait({"element": element, "label": label,
                               "confidence": round(confidence, 3)})
        except queue.Full:
            pass  # the console is not keeping up; dropping beats stalling the video

    def _run(self) -> None:
        while True:
            body = self.q.get()
            req = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    reply = json.loads(r.read() or b"{}")
                if reply.get("added"):
                    print("console: added %s" % body["element"])
                self.warned = False
            except Exception as e:  # noqa: BLE001 - a missing console is not fatal
                if not self.warned:
                    print("console unreachable (%s); still detecting" % e)
                    self.warned = True


class _ExclusiveServer(ThreadingHTTPServer):
    """A server that refuses a port another process already holds.

    http.server sets SO_REUSEADDR, and on Windows that lets a second server bind a port that
    is already listening, with no error. Two detectors then share :8767, and the console can
    be handed to the one with no camera: it connects and gets no frames, which reads as
    VIDEO STALE with nothing wrong in sight (seen 2026-12-08, a run-all.bat detector left
    running beside a new one). SO_EXCLUSIVEADDRUSE makes the second bind fail, so the
    "already running" message below can actually appear. Elsewhere SO_REUSEADDR does not
    allow a double bind and only saves waiting out TIME_WAIT after a restart, so it stays.
    """

    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class FrameServer:
    """The annotated video as MJPEG on loopback, for the console's video panel.

    One slot holds the newest JPEG. Each viewer waits on it and is sent whatever is newest
    when it wakes, so a slow viewer skips frames rather than falling behind -- the console
    must see the present, exactly as with /view. Nothing is encoded while nobody watches.
    A detector that stops getting frames stops publishing, and the console sees the stream
    go quiet: it is never sent a repeated frame that would look live.
    """

    BOUNDARY = "frame"

    def __init__(self, port: int, quality: int = 80):
        self.quality = quality
        self.cond = threading.Condition()
        self.jpeg: bytes | None = None
        self.seq = 0
        self.viewers = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - the http.server naming
                path = self.path.split("?", 1)[0]
                if path == "/stream":
                    server._serve_stream(self)
                elif path == "/snap":
                    server._serve_snap(self)
                else:
                    self.send_error(404, "try /stream or /snap")

            def log_message(self, *args):  # one line per frame request is just noise
                pass

        try:
            self.httpd = _ExclusiveServer(("127.0.0.1", port), Handler)
        except OSError as e:
            sys.exit("cannot serve video on 127.0.0.1:%d (%s); is another detector "
                     "already running?" % (port, e))
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        print("video  : http://127.0.0.1:%d/stream" % port)

    def publish(self, frame) -> None:
        """Offer a frame to whoever is watching; free when nobody is."""
        if self.viewers == 0:  # an unlocked read is fine: a miss costs one frame
            return
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        if not ok:
            return
        with self.cond:
            self.jpeg = buf.tobytes()
            self.seq += 1
            self.cond.notify_all()

    def _next(self, after: int, timeout: float) -> tuple[int, bytes | None]:
        """The first frame newer than `after`, or (after, None) on timeout."""
        with self.cond:
            if self.cond.wait_for(lambda: self.seq != after, timeout=timeout):
                return self.seq, self.jpeg
            return after, None

    def _watching(self, delta: int) -> None:
        with self.cond:
            self.viewers += delta

    def _serve_stream(self, h: BaseHTTPRequestHandler) -> None:
        h.send_response(200)
        h.send_header("Content-Type",
                      "multipart/x-mixed-replace; boundary=%s" % self.BOUNDARY)
        h.send_header("Cache-Control", "no-store")
        h.send_header("Connection", "close")
        h.end_headers()
        self._watching(+1)
        # Start from the current frame, not the cached one: a frame left over from before
        # the camera went quiet must not open the stream looking live.
        with self.cond:
            seen = self.seq
        try:
            while True:
                seen, jpg = self._next(seen, timeout=1.0)
                if jpg is None:
                    # Quiet source; the console's staleness check reports that. A bare
                    # CRLF before the next boundary is legal MJPEG and is how a viewer
                    # that has gone away gets noticed instead of holding a thread forever.
                    h.wfile.write(b"\r\n")
                    h.wfile.flush()
                    continue
                h.wfile.write(b"--%s\r\nContent-Type: image/jpeg\r\nContent-Length: %d"
                              b"\r\n\r\n" % (self.BOUNDARY.encode(), len(jpg)))
                h.wfile.write(jpg)
                h.wfile.write(b"\r\n")
                h.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the viewer went away
        finally:
            self._watching(-1)

    def _serve_snap(self, h: BaseHTTPRequestHandler) -> None:
        self._watching(+1)
        try:
            with self.cond:
                seen = self.seq
            _, jpg = self._next(seen, timeout=2.0)
        finally:
            self._watching(-1)
        if jpg is None:
            h.send_error(503, "no frame in the last 2 s")
            return
        h.send_response(200)
        h.send_header("Content-Type", "image/jpeg")
        h.send_header("Content-Length", str(len(jpg)))
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        h.wfile.write(jpg)


# --------------------------------------------------------------------------- labels


def labels_file(model_path: Path) -> Path:
    """Where a model's class names live: beside it, same name, .labels."""
    return model_path.with_suffix(".labels")


def load_labels(explicit: str | None, model_path: Path) -> tuple[list[str], dict]:
    """Class names in the model's output order, and the label -> element mapping.

    A .tflite carries no class names, so they travel beside it: 6-rocks-fomo.tflite has
    6-rocks-fomo.labels, one name per line in the model's output order (background
    excluded; # starts a comment). Swapping the model then swaps the names with it, and
    nothing that starts the detector -- run-all.bat included -- needs editing. --labels
    still wins. The old guess from the training folders is the last resort, and says so,
    because it is only right for the model those folders trained.

    The element a rock stands for lives in the manifest, never in the model, for the same
    reason console/data/compositions.json is console-side: the arena can be re-dressed
    without retraining anything.
    """
    side = labels_file(model_path)
    if explicit:
        labels = [s.strip() for s in explicit.split(",") if s.strip()]
        print("labels : from --labels")
    elif side.exists():
        labels = [ln.split("#", 1)[0].strip()
                  for ln in side.read_text(encoding="utf-8").splitlines()]
        labels = [ln for ln in labels if ln]
        if not labels:
            sys.exit("%s is empty -- one class name per line, in the model's order" % side)
        print("labels : from %s" % side.name)
    else:
        labels = []
        train = HERE / "dataset" / "labelled" / "train"
        if train.is_dir():
            labels = sorted(d.name for d in train.iterdir()
                            if d.is_dir() and not d.name.startswith("_")
                            and d.name != "upload")
        if not labels:
            sys.exit("no class names for %s -- write them to %s, one per line in the "
                     "model's order, or pass --labels a,b" % (model_path.name, side))
        print("labels : WARNING - no %s, so guessing from the training folders (%s). "
              "That is only right for the model those folders trained." % (side.name, train))

    elements = {}
    if MANIFEST.exists():
        m = json.loads(MANIFEST.read_text(encoding="utf-8"))
        elements = {k: v.get("element", "") for k, v in m.get("labels", {}).items()}
    return labels, elements


def find_model(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            sys.exit("no such model: %s" % p)
        return p
    # Newest by modification time, as --model's help says. Sorting by name picked
    # rock-fomo.tflite over a newer 6-rocks-fomo.tflite, because "r" sorts after "6".
    found = sorted(MODEL_DIR.glob("*.tflite"), key=lambda f: f.stat().st_mtime) \
        if MODEL_DIR.is_dir() else []
    if not found:
        sys.exit("no .tflite in %s\n"
                 "  Edge Impulse -> Deployment -> TensorFlow Lite -> Build,\n"
                 "  then put the .tflite from the zip there." % MODEL_DIR)
    if len(found) > 1:
        print("several models in %s; using %s" % (MODEL_DIR, found[-1].name))
    return found[-1]


# --------------------------------------------------------------------------- drawing


def mirror_dets(dets: list[dict], width: int) -> list[dict]:
    """Detections in raw-frame pixels -> the same detections in a left-right flipped frame."""
    out = []
    for d in dets:
        out.append({**d,
                    "cx": width - 1 - d["cx"],
                    "x0": width - d["x1"],
                    "x1": width - d["x0"]})
    return out


def draw(frame, dets, fps, infer_ms, threshold):
    """Boxes plus the banner and footer: the detector's own window."""
    draw_boxes(frame, dets)
    return draw_chrome(frame, dets, fps, infer_ms, threshold)


def draw_boxes(frame, dets):
    """The boxes and their captions only: what the console's video panel is sent."""
    # Generic on purpose: the detector knows what an object looks like, not what it is
    # made of. Naming the sample is the console's job, after the operator analyses it.
    for d in dets:
        colour = (0, 255, 0)

        cv2.rectangle(frame, (d["x0"], d["y0"]), (d["x1"], d["y1"]), colour, 2)
        cv2.drawMarker(frame, (d["cx"], d["cy"]), colour, cv2.MARKER_CROSS, 22, 2)
        caption = "OBJECT %.0f%%" % (d["value"] * 100)
        y = max(d["y0"] - 8, 18)
        cv2.putText(frame, caption, (d["x0"], y), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, caption, (d["x0"], y), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                    colour, 2, cv2.LINE_AA)
    return frame


def draw_chrome(frame, dets, fps, infer_ms, threshold):
    """The banner and the fps footer, which the console draws for itself."""
    if dets:
        banner = "OBJECT DETECTED" if len(dets) == 1 else "%d OBJECTS DETECTED" % len(dets)
        colour = (0, 255, 0)
    else:
        banner = "no object in view"
        colour = (170, 170, 170)
    cv2.putText(frame, banner, (12, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(frame, banner, (12, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                colour, 2, cv2.LINE_AA)

    h = frame.shape[0]
    cv2.putText(frame, "%.1f fps | %.1f ms inference | min confidence %.0f%%"
                % (fps, infer_ms, threshold * 100), (12, h - 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(frame, "%.1f fps | %.1f ms inference | min confidence %.0f%%"
                % (fps, infer_ms, threshold * 100), (12, h - 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return frame


# --------------------------------------------------------------------------- window


def screen_size() -> tuple[int, int] | None:
    """The primary monitor in physical pixels, or None if it cannot be asked."""
    if sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32
        try:
            # Without this a scaled display (125%, 150%) reports its logical size, and the
            # letterboxed frame would be stretched again by Windows on the way out.
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001 - older Windows; the size is still usable
            pass
        w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        if w > 0 and h > 0:
            return w, h
    return None


def open_window(fullscreen: bool) -> tuple[int, int] | None:
    """(Re)create the video window; returns the canvas size to letterbox into, if any."""
    cv2.destroyAllWindows()
    if not fullscreen:
        cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
        return None
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(WINDOW, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    size = screen_size()
    if size is None:
        cv2.waitKey(1)  # let the window reach full screen before measuring it
        _, _, w, h = cv2.getWindowImageRect(WINDOW)
        size = (w, h) if w > 0 and h > 0 else None
    return size


def letterbox(frame, size: tuple[int, int] | None):
    """Scale to fit inside size with the aspect ratio kept; pad the rest with black."""
    if size is None:
        return frame
    sw, sh = size
    h, w = frame.shape[:2]
    scale = min(sw / w, sh / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    scaled = cv2.resize(frame, (nw, nh), interpolation=interp)
    canvas = np.zeros((sh, sw, 3), dtype=frame.dtype)
    x0, y0 = (sw - nw) // 2, (sh - nh) // 2
    canvas[y0:y0 + nh, x0:x0 + nw] = scaled
    return canvas


# --------------------------------------------------------------------------- main


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", help="board base URL, e.g. http://rover-cam.local")
    p.add_argument("--stream-port", type=int, default=81)
    p.add_argument("--no-lock", action="store_true",
                   help="leave the camera's auto exposure and white balance alone. By "
                        "default the sensor is locked at start, as the training frames "
                        "were, and locked again if the board comes back after a restart")
    p.add_argument("--source", help="a folder of stills instead of the board")
    p.add_argument("--model", help="path to the .tflite (default: newest in vision/model)")
    p.add_argument("--labels", help="comma-separated class names in the model's order "
                                    "(default: the model's .labels file beside it)")
    p.add_argument("--threshold", type=float, default=0.5,
                   help="confidence a cell needs to count (default 0.5)")
    p.add_argument("--min-confidence", type=float, default=0.7,
                   help="confidence a detection needs to be shown or reported "
                        "(default 0.7)")
    p.add_argument("--console", default=DEFAULT_CONSOLE,
                   help="operator console detection API (default %s)" % DEFAULT_CONSOLE)
    p.add_argument("--no-console", action="store_true",
                   help="detect and display only; tell the console nothing")
    p.add_argument("--report-every", type=float, default=2.0,
                   help="seconds before the same element is re-sent (default 2)")
    p.add_argument("--view-rate", type=float, default=4.0,
                   help="what-is-in-view snapshots sent to the console per second; "
                        "0 turns them off (default 4)")
    p.add_argument("--raw-view", action="store_true",
                   help="show the sensor's mirrored image as-is (default: flip the "
                        "window so left is left; detection is unaffected either way)")
    p.add_argument("--windowed", action="store_true",
                   help="a native-size window instead of full screen (f toggles)")
    p.add_argument("--serve", type=int, metavar="PORT",
                   help="also serve the annotated video as MJPEG on "
                        "http://127.0.0.1:PORT/stream, for the console (console uses 8767)")
    p.add_argument("--jpeg-quality", type=int, default=80,
                   help="JPEG quality of the served video, 1-100 (default 80)")
    p.add_argument("--no-window", action="store_true",
                   help="no OpenCV window: the console shows the video (use with "
                        "--serve); Ctrl+C quits")
    p.add_argument("--bench", type=int, metavar="N",
                   help="time N frames with no window, print the numbers, exit")
    args = p.parse_args(argv)

    if not args.url and not args.source:
        p.error("one of --url or --source is required")
    if args.no_window and not args.serve and not args.bench:
        print("warning: --no-window without --serve; the video goes nowhere")
    show_window = not args.no_window

    model_path = find_model(args.model)
    labels, elements = load_labels(args.labels, model_path)
    model = Fomo(model_path, labels)
    print("model  : %s, %dx%d input, classes: %s"
          % (model_path.name, model.width, model.height, ", ".join(model.labels)))
    for name in model.labels:
        print("         %-14s -> %s" % (name, elements.get(name) or "(no element set)"))

    replay_fps = REPLAY_FPS if not show_window and not args.bench else 0.0
    source = FolderSource(Path(args.source), fps=replay_fps) if args.source \
        else StreamSource(args.url, args.stream_port, lock=not args.no_lock)
    reporter = None if args.no_console or args.bench \
        else ConsoleReporter(args.console, args.report_every, view_rate=args.view_rate)
    server = FrameServer(args.serve, max(1, min(100, args.jpeg_quality))) \
        if args.serve and not args.bench else None

    recent = deque(maxlen=30)
    infer_recent = deque(maxlen=30)
    frames = 0
    paused = False
    last = None
    fullscreen = not args.windowed
    canvas = None
    window_open = False
    t_start = time.perf_counter()

    try:
        while True:
            if not paused or last is None:
                frame = source.read()
                if frame is None:
                    print("no frame; is the board reachable?")
                    time.sleep(0.5)
                    continue
                last = frame
            frame = last.copy()

            square, cx0, cy0, side = centre_crop(frame, model.width)
            rgb = cv2.cvtColor(square, cv2.COLOR_BGR2RGB)

            t0 = time.perf_counter()
            grid = model.predict(rgb)
            infer_ms = (time.perf_counter() - t0) * 1000.0
            infer_recent.append(infer_ms)

            blobs = cells_to_blobs(grid, args.threshold)
            dets = [to_frame_coords(b, grid.shape[0], grid.shape[1], cx0, cy0, side)
                    for b in blobs if b["value"] >= args.min_confidence]

            if reporter is not None:
                in_view = []
                for d in dets:
                    if 0 < d["class"] <= len(model.labels):
                        name = model.labels[d["class"] - 1]
                        element = elements.get(name) or name
                        reporter.report(element, name, d["value"])
                        in_view.append({"label": name, "element": element,
                                        "confidence": round(float(d["value"]), 3)})
                reporter.view(in_view)

            recent.append(time.perf_counter())
            fps = (len(recent) - 1) / (recent[-1] - recent[0]) if len(recent) > 1 else 0.0
            frames += 1

            if args.bench:
                if frames >= args.bench:
                    total = time.perf_counter() - t_start
                    print("\n%d frames in %.1f s" % (frames, total))
                    print("  end to end : %.1f fps" % (frames / total))
                    print("  inference  : %.1f ms mean, %.1f ms worst"
                          % (float(np.mean(infer_recent)), float(np.max(infer_recent))))
                    return 0
                continue

            # Flip for the operator only, after inference -- see the module docstring.
            if not args.raw_view:
                frame = cv2.flip(frame, 1)
                dets = mirror_dets(dets, frame.shape[1])
            draw_boxes(frame, dets)
            if server is not None:
                server.publish(frame)  # before the chrome: the console draws its own
            if not show_window:
                continue
            draw_chrome(frame, dets, fps, float(np.mean(infer_recent)), args.min_confidence)
            if not window_open:
                canvas = open_window(fullscreen)
                window_open = True
            cv2.imshow(WINDOW, letterbox(frame, canvas))

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord(" "):
                paused = not paused
            if key == ord("f"):
                fullscreen = not fullscreen
                window_open = False
            if key == ord("s"):
                SHOTS.mkdir(parents=True, exist_ok=True)
                out = SHOTS / time.strftime("detect_%Y%m%d-%H%M%S.jpg")
                cv2.imwrite(str(out), frame)
                print("saved %s" % out)
    except KeyboardInterrupt:
        pass
    finally:
        source.close()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
