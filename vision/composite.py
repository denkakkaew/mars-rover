#!/usr/bin/env python3
"""Paste rocks shot on a plain backdrop onto arena backgrounds -- FOMO training data.

The alternative to shooting every rock in the arena and auto-labelling it (autolabel.py).
Each rock is shot through the XIAO on a plain sheet -- white paper, or black cloth for a
pale rock -- where it can be cut out cleanly, and is then pasted onto pictures of the
arena at a size and place this script chooses. Two things come free with that:

  1. the box is exact, because the cut-out *is* the rock;
  2. every rock covers the same size range, which is what sank the 2026-09-26 run
     (TRAINING.md section 5.2) -- here the range is a flag, not a shooting discipline.

What it costs is realism, and the model will exploit any seam it can find. So the cut is
trimmed and feathered (no pale fringe), each rock gets a soft contact shadow (no floating),
and every finished frame is re-lit, re-noised and re-JPEG'd as a whole, so rock and
background carry the same camera artefacts.

Two rules that are not negotiable, and are why it refuses some arguments:

  * the backgrounds should be XIAO frames of the EMPTY ARENA (--bg), not the wallpaper's
    source picture. The picture (--bg-image) is accepted for a smoke test and warned about;
  * a composite is never a test frame. The 95% gate (IMPLEMENTATION_PLAN step 2.0) is
    measured on real photos of the rocks in the arena, so --out test... is refused.

    python vision/composite.py --list
    python vision/composite.py --bg 20261212-100000 \\
        --rock 20261212-101000=green-sharp --rock 20261212-102000=red-round

Output lands in vision/dataset/labelled/<out>/ (default "composite"):

    upload/                    flat folder + bounding_boxes.labels, for Edge Impulse
    _review/cutouts-*.jpg      rejected frames first, in red with the reason; then every
                               kept cut-out on dark grey, where a pale fringe would show
    _review/composites-*.jpg   a sample of finished frames with their boxes
    composite-report.json      every decision
"""

from __future__ import annotations

import argparse
import json
import math
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autolabel import IMAGE_SUFFIXES, OUT_ROOT, RAW, do_list  # noqa: E402

# --- cutting out -------------------------------------------------------------------------

# The backdrop is estimated per frame at 1/8 scale, so neither a moved camera nor a lamp
# that lights the sheet unevenly matters. A median this wide ignores anything smaller than
# about half its window; a second pass then repaints the found rock away and estimates
# again, which handles the rocks too big for the first pass.
BACKDROP_SCALE = 8
BACKDROP_KERNEL = 31

# A pixel is rock when it differs from the backdrop behind it by any of:
CHROMA_MIN = 14.0    # colour distance in Lab (a, b)
LIGHT_MIN = 30.0     # lighter than the backdrop by this much (a pale rock on black cloth)
SHADOW_DEPTH = 0.40  # darker than the backdrop by this fraction of it. Less is a shadow:
#                      grey-ish, darker paper, which must not be cut out with the rock.

# Cut-out size bounds, as a fraction of the source frame.
CUT_MIN_FRAC = 0.002
CUT_MAX_FRAC = 0.40

# A rock is compact: its area over its convex hull's area. A paper crease, a strip of
# shadow or the far edge of the sheet is not, and is dropped before anything is ranked.
SOLIDITY_MIN = 0.80

# --- pasting -----------------------------------------------------------------------------

# Rock size in the finished frame, as a fraction of the frame's area. 2026-09-26 measured
# rocks at 1-7% median and up to 24% close in; widen these to the rover's real working
# range (TRAINING.md 2.3) once it is known.
AREA_MIN = 0.005
AREA_MAX = 0.12

# Above this line (fraction of frame height) is the wall, not the floor: rocks are placed
# below it. Same value as autolabel.py's HIGH_IN_FRAME, for the same reason.
FLOOR_TOP = 0.30

MAX_UPSCALE = 1.8      # enlarging a small cut-out further than this just pastes blur
MAX_ROTATE_DEG = 12.0  # small only: the rock was lit from above, and its shading must agree

# --------------------------------------------------------------------------- sources


def frames_of(spec: str) -> list[Path]:
    """A raw session name, or any folder of images."""
    d = Path(spec)
    if not d.is_dir():
        d = RAW / spec
    if not d.is_dir():
        sys.exit("no such session or folder: %s\n  try: python vision/composite.py --list"
                 % spec)
    files = sorted(f for f in d.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES)
    if not files:
        sys.exit("no images in %s" % d)
    return files


def image_files(spec: str) -> list[Path]:
    p = Path(spec)
    if p.is_file():
        return [p]
    if p.is_dir():
        return sorted(f for f in p.iterdir() if f.suffix.lower() in IMAGE_SUFFIXES)
    sys.exit("no such image or folder: %s" % spec)


# --------------------------------------------------------------------------- cutting out


def foreground(img: np.ndarray, backdrop: np.ndarray, a: argparse.Namespace) -> np.ndarray:
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    ref = cv2.cvtColor(backdrop, cv2.COLOR_BGR2LAB).astype(np.float32)
    d_light = ref[..., 0] - lab[..., 0]          # > 0: darker than the backdrop
    d_chroma = np.hypot(lab[..., 1] - ref[..., 1], lab[..., 2] - ref[..., 2])
    darker = d_light > 0
    fg = ((d_chroma > a.chroma_min)
          | (~darker & (-d_light > a.light_min))
          | (darker & (d_light > a.shadow_depth * ref[..., 0])))
    return fg.astype(np.uint8)


def backdrop_estimate(img: np.ndarray, a: argparse.Namespace) -> np.ndarray:
    h, w = img.shape[:2]
    sw, sh = max(8, w // BACKDROP_SCALE), max(8, h // BACKDROP_SCALE)
    small = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
    k = min(BACKDROP_KERNEL, (min(sw, sh) // 2) * 2 - 1)
    first = cv2.resize(cv2.medianBlur(small, k), (w, h), interpolation=cv2.INTER_LINEAR)
    # Second pass: paint out whatever the first pass found and read the sheet again.
    fg = foreground(img, first, a).astype(np.float32)
    hole = (cv2.resize(fg, (sw, sh), interpolation=cv2.INTER_AREA) > 0.05).astype(np.uint8)
    hole = cv2.dilate(hole, np.ones((3, 3), np.uint8), iterations=2)
    if not hole.any():
        return first
    painted = cv2.inpaint(small, hole, 5, cv2.INPAINT_TELEA)
    return cv2.resize(painted, (w, h), interpolation=cv2.INTER_LINEAR)


def roi_box(shape: tuple, roi: tuple | None) -> tuple[int, int, int, int]:
    h, w = shape[:2]
    if not roi:
        return 0, 0, w, h
    return (int(roi[0] * w), int(roi[1] * h), int(roi[2] * w), int(roi[3] * h))


def cut_out(img: np.ndarray, a: argparse.Namespace) -> dict:
    """The rock as an RGB crop plus a 0/1 mask, or a reason it could not be taken.

    With --roi only that part of the frame is searched, so the room past the end of the
    sheet, and the sheet's own edges, never compete with the rock.
    """
    frame = float(img.shape[0] * img.shape[1])
    rx0, ry0, rx1, ry1 = roi_box(img.shape, a.roi)
    img = img[ry0:ry1, rx0:rx1]
    h, w = img.shape[:2]
    backdrop = backdrop_estimate(img, a)
    fg = foreground(img, backdrop, a)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))

    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    inner, edge, loose = [], 0, 0
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < CUT_MIN_FRAC * frame:
            continue
        # Anything touching the edge is either a cut-off rock or the room past the end of
        # the sheet. Neither is a clean cut-out.
        if x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:
            edge += 1
            continue
        blob = (labels[y:y + bh, x:x + bw] == i).astype(np.uint8)
        cnts, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        hull = cv2.contourArea(cv2.convexHull(np.vstack(cnts)))
        if hull <= 0 or area / hull < SOLIDITY_MIN:
            loose += 1
            continue
        inner.append((int(area), i))
    if not inner:
        if edge:
            why = ("only something at the edge stood out -- the rock is cut off" +
                   (", or --roi is too tight" if a.roi else
                    ", or the sheet does not fill the view (try --roi)"))
        elif loose:
            why = "only thin or ragged shapes stood out -- a crease or a shadow, not a rock"
        else:
            why = "nothing stood out from the sheet"
        return {"ok": False, "reason": why}
    inner.sort(reverse=True)
    area, idx = inner[0]
    if len(inner) > 1 and inner[1][0] > 0.5 * area:
        return {"ok": False, "reason": "two objects in view -- which is the rock?"}
    if area > CUT_MAX_FRAC * frame:
        return {"ok": False, "reason": "covers %.0f%% of the frame" % (100 * area / frame)}

    mask = (labels == idx).astype(np.uint8)
    # Fill holes: a specular highlight on the rock reads as "sheet-coloured".
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    mask = np.zeros_like(mask)
    cv2.drawContours(mask, contours, -1, 1, cv2.FILLED)
    # Trim the rim. The edge pixels are half rock, half sheet, and a pale fringe around
    # every rock is the easiest shortcut a detector could ever be offered.
    if a.erode > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * a.erode + 1, 2 * a.erode + 1))
        mask = cv2.erode(mask, k)
    if mask.sum() < CUT_MIN_FRAC * frame:
        return {"ok": False, "reason": "nothing left after trimming the edge"}

    x, y, bw, bh = cv2.boundingRect(mask)
    if max(bw, bh) > 4 * max(1, min(bw, bh)):
        return {"ok": False, "reason": "very elongated for a rock"}
    sheet = np.median(backdrop.reshape(-1, 3), axis=0)
    return {"ok": True, "rgb": img[y:y + bh, x:x + bw].copy(),
            "alpha": mask[y:y + bh, x:x + bw].astype(np.float32),
            "area_frac": float(mask.sum()) / frame, "sheet": sheet}


# --------------------------------------------------------------------------- pasting


class Backgrounds:
    """Arena frames are used nearly whole; a large picture is cropped many ways."""

    def __init__(self, frames: list[Path], images: list[Path], size: tuple[int, int],
                 cast: np.ndarray, zoom: float = 2.0):
        self.items = [("frame", f) for f in frames] + [("image", f) for f in images]
        self.size = size
        # A picture was not taken by the XIAO, so it lacks the board's colour cast, which
        # every rock carries. Give it the cast, or "tinted object on an untinted scene"
        # becomes the thing the model learns. Arena frames already have it.
        self.cast = cast.astype(np.float32)
        # A picture shows a whole landscape; the camera sees a patch of the print a few tens
        # of centimetres across. Zoom 2 crops half the picture's width, which makes its
        # pebbles twice as large next to a pasted rock.
        self.zoom = zoom
        self._cache: dict[Path, np.ndarray] = {}

    def sample(self, rng: random.Random) -> np.ndarray:
        kind, path = rng.choice(self.items)
        img = self._cache.get(path)
        if img is None:
            img = cv2.imread(str(path))
            if img is None:
                sys.exit("cannot read background %s" % path)
            self._cache[path] = img
        W, H = self.size
        ih, iw = img.shape[:2]
        cw = min(iw, ih * W / H)
        if kind == "frame":
            f = rng.uniform(0.8, 1.0)
        else:
            f = min(1.0, rng.uniform(0.85, 1.15) / self.zoom)
        cw *= f
        ch = cw * H / W
        x0 = rng.uniform(0, iw - cw)
        y0 = rng.uniform(0, ih - ch)
        crop = img[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
        out = cv2.resize(crop, (W, H), interpolation=cv2.INTER_AREA
                         if crop.shape[1] > W else cv2.INTER_LINEAR)
        if rng.random() < 0.5:
            out = out[:, ::-1]
        out = out.astype(np.float32)
        if kind == "image":
            out *= self.cast
        return out


def transform(cut: dict, target_px: float, rng: random.Random,
              a: argparse.Namespace) -> tuple[np.ndarray, np.ndarray]:
    rgb, alpha = cut["rgb"], cut["alpha"]
    if rng.random() < 0.5:
        rgb, alpha = rgb[:, ::-1], alpha[:, ::-1]
    s = min(math.sqrt(target_px / max(1.0, float(alpha.sum()))), MAX_UPSCALE)
    h, w = alpha.shape
    nw, nh = max(2, round(w * s)), max(2, round(h * s))
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
    rgb = cv2.resize(np.ascontiguousarray(rgb), (nw, nh), interpolation=interp)
    alpha = cv2.resize(np.ascontiguousarray(alpha), (nw, nh), interpolation=interp)

    ang = rng.uniform(-MAX_ROTATE_DEG, MAX_ROTATE_DEG)
    c, sn = abs(math.cos(math.radians(ang))), abs(math.sin(math.radians(ang)))
    rw, rh = int(nw * c + nh * sn) + 2, int(nw * sn + nh * c) + 2
    M = cv2.getRotationMatrix2D((nw / 2, nh / 2), ang, 1.0)
    M[0, 2] += rw / 2 - nw / 2
    M[1, 2] += rh / 2 - nh / 2
    rgb = cv2.warpAffine(rgb, M, (rw, rh), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
    alpha = cv2.warpAffine(alpha, M, (rw, rh), flags=cv2.INTER_LINEAR, borderValue=0)
    if a.feather > 0:
        alpha = cv2.GaussianBlur(alpha, (0, 0), a.feather)
    return rgb.astype(np.float32), np.clip(alpha, 0, 1)


def paste(canvas: np.ndarray, rgb: np.ndarray, alpha: np.ndarray, x0: int, y0: int,
          rng: random.Random) -> None:
    H, W = canvas.shape[:2]
    h, w = alpha.shape
    # Contact shadow: the rock's own silhouette, nudged down and blurred, darkening the
    # floor. Without it the rock floats, and "floats" is a feature the model can learn.
    layer = np.zeros((H, W), np.float32)
    dy = int(0.08 * h)
    ys, ye = y0 + dy, min(H, y0 + dy + h)
    if ye > ys:
        layer[ys:ye, x0:x0 + w] = alpha[:ye - ys]
    layer = cv2.GaussianBlur(layer, (0, 0), max(1.0, 0.10 * w))
    canvas *= (1.0 - rng.uniform(0.25, 0.55) * layer)[..., None]

    # The rock was lit by a different lamp on a different day: let it vary a little on
    # its own, before the whole frame is re-lit together.
    rgb = rgb * rng.uniform(0.88, 1.12) * np.array(
        [rng.uniform(0.96, 1.04) for _ in range(3)], np.float32)
    region = canvas[y0:y0 + h, x0:x0 + w]
    a3 = alpha[..., None]
    region[:] = region * (1 - a3) + rgb * a3


def finish(canvas: np.ndarray, rng: random.Random, nrng: np.random.Generator) -> bytes:
    """Re-light, re-noise and re-encode the frame as one, so the seams share artefacts."""
    canvas = canvas * rng.uniform(0.8, 1.2) * np.array(
        [rng.uniform(0.93, 1.07) for _ in range(3)], np.float32)
    sigma = rng.uniform(0, 4)
    if sigma > 0.5:
        canvas = canvas + nrng.normal(0, sigma, canvas.shape).astype(np.float32)
    if rng.random() < 0.3:
        canvas = cv2.GaussianBlur(canvas, (3, 3), 0.6)
    img = np.clip(canvas, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(55, 90)])
    if not ok:
        sys.exit("JPEG encode failed")
    return buf.tobytes()


def overlaps(b: tuple, others: list[tuple], margin: int = 6) -> bool:
    x, y, w, h = b
    return any(x < ox + ow + margin and ox < x + w + margin
               and y < oy + oh + margin and oy < y + h + margin
               for ox, oy, ow, oh in others)


def compose(primary: tuple, pool: list[tuple], bgs: Backgrounds, rng: random.Random,
            a: argparse.Namespace) -> tuple[np.ndarray, list[dict]]:
    canvas = bgs.sample(rng)
    H, W = canvas.shape[:2]
    extra = rng.randint(0, a.max_rocks - 1) if a.max_rocks > 1 else 0
    chosen = [primary] + [rng.choice(pool) for _ in range(extra)]
    placed: list[tuple] = []
    boxes = []
    floor = a.floor_top * H
    lo, hi = math.log(a.area_min), math.log(a.area_max)
    for n, (label, cut) in enumerate(chosen):
        for _ in range(25):
            # Perspective, roughly: a rock lower in the frame is nearer, so larger.
            t = rng.random()
            area = math.exp(lo + t * (hi - lo) + rng.gauss(0, 0.25))
            area = min(max(area, a.area_min * 0.7), a.area_max * 1.3)
            rgb, alpha = transform(cut, area * W * H, rng, a)
            h, w = alpha.shape
            if h >= H - floor or w >= W:
                continue
            cy = floor + t * (H - floor)
            y0 = int(min(max(cy - h / 2, floor - h / 2), H - h))
            y0 = max(0, y0)
            x0 = rng.randint(0, W - w)
            ys, xs = np.nonzero(alpha > 0.5)
            if not len(xs):
                continue
            box = (x0 + int(xs.min()), y0 + int(ys.min()),
                   int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1)
            if overlaps(box, placed):
                continue
            paste(canvas, rgb, alpha, x0, y0, rng)
            placed.append(box)
            boxes.append({"label": label, "x": box[0], "y": box[1],
                          "width": box[2], "height": box[3]})
            break
        else:
            if n == 0:
                return canvas, []
    return canvas, boxes


# --------------------------------------------------------------------------- review


def grid(tiles: list[np.ndarray], path: Path, cols: int = 5, rows: int = 4,
         tile: tuple[int, int] = (256, 192)) -> None:
    blank = np.zeros((tile[1], tile[0], 3), np.uint8)
    tiles = [cv2.resize(t, tile) for t in tiles] + [blank] * (cols * rows - len(tiles))
    sheet = np.vstack([np.hstack(tiles[r * cols:(r + 1) * cols]) for r in range(rows)])
    cv2.imwrite(str(path), sheet)


def cutout_sheets(rows: list[dict], label: str, out: Path) -> int:
    ordered = [r for r in rows if not r["ok"]] + [r for r in rows if r["ok"]]
    per = 20
    for s in range(0, len(ordered), per):
        tiles = []
        for r in ordered[s:s + per]:
            img = cv2.imread(r["path"])
            if r["ok"]:
                # The cut-out itself, centred on dark grey: a pale fringe left by the sheet
                # shows up here as a bright rim, which is what this sheet is for.
                rgb, al = r["rgb"], r["alpha"][..., None]
                h, w = al.shape[:2]
                img[:] = 40
                y0, x0 = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
                reg = img[y0:y0 + h, x0:x0 + w]
                reg[:] = (reg * (1 - al) + rgb * al).astype(np.uint8)
            else:
                cv2.putText(img, r["reason"][:48], (6, img.shape[0] - 12),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
                cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1),
                              (0, 0, 255), 6)
            cv2.putText(img, Path(r["path"]).stem[-4:], (6, 26),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 220, 0) if r["ok"]
                        else (0, 0, 255), 2)
            tiles.append(img)
        grid(tiles, out / ("cutouts-%s-%02d.jpg" % (label, s // per + 1)))
    return (len(ordered) + per - 1) // per


# --------------------------------------------------------------------------- main


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--list", action="store_true", help="show the raw sessions and stop")
    p.add_argument("--rock", action="append", default=[], metavar="SESSION=LABEL",
                   help="a rock shot on a plain sheet, and its class; repeatable. SESSION "
                        "is a raw session name or a folder of images")
    p.add_argument("--bg", action="append", default=[], metavar="SESSION",
                   help="XIAO frames of the EMPTY arena; repeatable. This is the "
                        "background that counts")
    p.add_argument("--bg-image", action="append", default=[], metavar="PATH",
                   help="a picture (or folder of them) to crop backgrounds from, e.g. the "
                        "wallpaper's source image. Smoke tests only")
    p.add_argument("--bg-zoom", type=float, default=2.0, metavar="Z",
                   help="how far --bg-image pictures are zoomed in: 2 shows half the "
                        "picture's width, so its ground texture is twice as large next to "
                        "the rocks (default 2.0). Arena frames are never zoomed: their "
                        "scale is already the camera's")
    p.add_argument("--out", default="composite", metavar="SPLIT",
                   help="output split under dataset/labelled (default: composite)")
    p.add_argument("--per-frame", type=int, default=2, metavar="N",
                   help="composites made from each cut-out (default 2)")
    p.add_argument("--max-rocks", type=int, default=2, metavar="N",
                   help="up to this many rocks per composite (default 2)")
    p.add_argument("--negatives", type=int, default=150, metavar="N",
                   help="empty background frames, box-free, so the model learns that the "
                        "wallpaper's printed rocks are not rocks (default 150)")
    p.add_argument("--area-min", type=float, default=AREA_MIN,
                   help="smallest rock, fraction of frame area (default %.3f)" % AREA_MIN)
    p.add_argument("--area-max", type=float, default=AREA_MAX,
                   help="largest rock, fraction of frame area (default %.2f)" % AREA_MAX)
    p.add_argument("--floor-top", type=float, default=FLOOR_TOP,
                   help="rocks sit below this fraction of frame height (default %.2f)"
                        % FLOOR_TOP)
    p.add_argument("--chroma-min", type=float, default=CHROMA_MIN,
                   help="cut-out: colour difference that counts as rock (default %.0f)"
                        % CHROMA_MIN)
    p.add_argument("--light-min", type=float, default=LIGHT_MIN,
                   help="cut-out: lighter-than-sheet that counts as rock (default %.0f)"
                        % LIGHT_MIN)
    p.add_argument("--shadow-depth", type=float, default=SHADOW_DEPTH,
                   help="cut-out: darker than this fraction of the sheet is rock, lighter "
                        "is shadow (default %.2f). Lower it for a pale grey rock"
                        % SHADOW_DEPTH)
    p.add_argument("--shadow-depth-for", action="append", default=[], metavar="LABEL=VALUE",
                   help="--shadow-depth for one rock only; repeatable. A pale or "
                        "sheet-coloured rock differs from the sheet only in brightness, "
                        "and needs a lower value than the rest")
    p.add_argument("--roi", metavar="X0,Y0,X1,Y1",
                   help="search for the rock only inside this box, as fractions of the "
                        "frame, e.g. 0.25,0.3,0.75,0.85. Use it when the sheet does not "
                        "fill the view")
    p.add_argument("--erode", type=int, default=2, metavar="PX",
                   help="trim this many pixels off every cut edge (default 2)")
    p.add_argument("--feather", type=float, default=0.8, metavar="PX",
                   help="soften the pasted edge by this blur sigma (default 0.8)")
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args(argv)

    if a.list:
        return do_list()
    if not a.rock or not (a.bg or a.bg_image):
        p.error("at least one --rock, and --bg or --bg-image, are required (or --list)")
    if a.out.lower().startswith("test"):
        p.error("composites must never be the test split: the gate is measured on real "
                "arena photos (TRAINING.md section 5). Pick another --out")
    if not 0 < a.area_min < a.area_max < 0.5:
        p.error("need 0 < --area-min < --area-max < 0.5")
    if a.roi:
        try:
            a.roi = tuple(float(v) for v in a.roi.split(","))
            assert len(a.roi) == 4 and 0 <= a.roi[0] < a.roi[2] <= 1 \
                and 0 <= a.roi[1] < a.roi[3] <= 1
        except (ValueError, AssertionError):
            p.error("--roi wants X0,Y0,X1,Y1 as fractions, X0<X1 and Y0<Y1")

    shadow_for = {}
    for spec in a.shadow_depth_for:
        try:
            label, value = spec.split("=", 1)
            shadow_for[label.strip()] = float(value)
        except ValueError:
            p.error("--shadow-depth-for wants LABEL=VALUE, got %r" % spec)

    rng = random.Random(a.seed)
    nrng = np.random.default_rng(a.seed)
    out = OUT_ROOT / a.out
    if out.exists():
        shutil.rmtree(out)
    (out / "upload").mkdir(parents=True)
    (out / "_review").mkdir()

    # ---- cut every rock out
    pool: list[tuple] = []
    sheets_seen: list[np.ndarray] = []
    by_label: dict[str, list] = {}
    report: dict = {"rocks": [], "settings": {k: v for k, v in vars(a).items()}}
    size = None
    print("cutting out")
    for spec in a.rock:
        if "=" not in spec:
            p.error("--rock wants SESSION=LABEL, got %r" % spec)
        session, label = (s.strip() for s in spec.split("=", 1))
        ra = argparse.Namespace(**vars(a))
        ra.shadow_depth = shadow_for.get(label, a.shadow_depth)
        rows = []
        for f in frames_of(session):
            img = cv2.imread(str(f))
            if img is None:
                rows.append({"path": str(f), "ok": False, "reason": "unreadable"})
                continue
            size = size or (img.shape[1], img.shape[0])
            r = cut_out(img, ra)
            r["path"] = str(f)
            rows.append(r)
            if r["ok"]:
                sheets_seen.append(r["sheet"])
                cut = {"rgb": r["rgb"], "alpha": r["alpha"]}
                pool.append((label, cut))
                by_label.setdefault(label, []).append(cut)
        kept = sum(r["ok"] for r in rows)
        sheets = cutout_sheets(rows, label + "-" + Path(session).name, out / "_review")
        print("  %-14s %4d cut out, %d rejected  (%d sheet(s))%s"
              % (label, kept, len(rows) - kept, sheets,
                 "  shadow-depth %.2f" % ra.shadow_depth if label in shadow_for else ""))
        report["rocks"].append({
            "session": session, "label": label, "kept": kept,
            "shadow_depth": ra.shadow_depth,
            "frames": [{"frame": Path(r["path"]).name, "ok": r["ok"],
                        "reason": r.get("reason", ""),
                        "area_pct": round(100 * r.get("area_frac", 0), 2)} for r in rows]})
    if not pool:
        sys.exit("no rock could be cut out -- open the cutouts sheets in %s"
                 % (out / "_review"))

    bg_frames = [f for s in a.bg for f in frames_of(s)]
    bg_images = [f for s in a.bg_image for f in image_files(s)]
    # The sheet is white, so whatever colour the board saw it as is the board's cast.
    sheet = np.median(np.array(sheets_seen), axis=0)
    cast = sheet / sheet.mean()
    if a.bg_zoom < 1:
        p.error("--bg-zoom must be 1 or more")
    bgs = Backgrounds(bg_frames, bg_images, size, cast, a.bg_zoom)
    print("\nbackgrounds: %d arena frame(s), %d picture(s)" % (len(bg_frames), len(bg_images)))
    if bg_images:
        print("  pictures tinted with the board's cast, B %.2f  G %.2f  R %.2f"
              % tuple(cast))
    report["cast_bgr"] = [round(float(v), 3) for v in cast]

    # ---- compose
    boxes: dict[str, list] = {}
    preview: list[np.ndarray] = []
    made, failed = 0, 0
    # The preview is spread across every rock, not filled by whichever came first.
    per_label_preview = max(2, 40 // len(by_label))
    for label, cuts in by_label.items():
        n = 0
        shown = 0
        for cut in cuts:
            for _ in range(a.per_frame):
                canvas, bx = compose((label, cut), pool, bgs, rng, a)
                if not bx:
                    failed += 1
                    continue
                n += 1
                name = "comp_%s_%04d.jpg" % (label, n)
                data = finish(canvas, rng, nrng)
                (out / "upload" / name).write_bytes(data)
                boxes[name] = bx
                made += 1
                if shown < per_label_preview and rng.random() < 0.15:
                    shown += 1
                    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                    for b in bx:
                        cv2.rectangle(img, (b["x"], b["y"]),
                                      (b["x"] + b["width"], b["y"] + b["height"]),
                                      (0, 220, 0), 2)
                        cv2.putText(img, b["label"], (b["x"], max(14, b["y"] - 4)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 220, 0), 1)
                    preview.append(img)
        print("  %-14s %4d composite frame(s)" % (label, n))

    for i in range(a.negatives):
        (out / "upload" / ("compbg_%04d.jpg" % (i + 1))).write_bytes(
            finish(bgs.sample(rng), rng, nrng))

    for s in range(0, len(preview), 20):
        grid(preview[s:s + 20], out / "_review" / ("composites-%02d.jpg" % (s // 20 + 1)))

    (out / "upload" / "bounding_boxes.labels").write_text(
        json.dumps({"version": 1, "type": "bounding-box-labels", "boundingBoxes": boxes},
                   indent=1) + "\n", encoding="utf-8")
    report["made"], report["failed_to_place"], report["negatives"] = made, failed, a.negatives
    (out / "composite-report.json").write_text(json.dumps(report, indent=1) + "\n",
                                               encoding="utf-8")

    print("\nupload folder: %s  (%d composites, %d empty backgrounds)"
          % (out / "upload", made, a.negatives))
    if failed:
        print("  %d composite(s) skipped: the rock would not fit the frame at the size "
              "drawn" % failed)
    print("check the red tiles first in %s" % (out / "_review"))
    if not bg_frames:
        print("\nWARNING: no --bg arena frames. These composites sit on a picture, not on "
              "the arena as the XIAO sees it through the glass. Fine for checking the "
              "pipeline; do not train the real model on them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
