"""Box rocks in arena photos: an existing model proposes, you check every one.

autolabel.py finds a rock by colour contrast against an empty-floor session. That works on
a plain floor and fails in the finished arena: the printed floor has boulders, cracks and
shadows of its own, the lamps leave glare, and the window frames are as distinctive as
any rock -- so its boxes land on all of those.

This uses what a trained model already knows instead. Each session holds one known rock,
so the question is not "what is here" but "where is the <label>": the model's channel for
that class is read over three square crops (left, centre, right, so a rock outside the
centre crop is still found), the strongest cell is the seed, and GrabCut tightens a box
around the rock from there.

The model is wrong sometimes -- the composite-trained one mistakes the printed boulders'
shadows for the black rock -- so nothing is trusted unseen. The review window shows every
frame with its proposed box:

    ENTER / SPACE   accept the box shown
    click           the rock is here: redraw the box around the click
    drag            draw the box by hand
    X               drop this frame (rock not visible, or not worth it)
    BACKSPACE       back one frame
    Q / ESC         save and quit; run the same command again to carry on

    python vision/modellabel.py --out arena --negatives 20261212-155040-train \\
        --rock 20261212-162726=dark-green --rock 20261212-170225=black ...
    python vision/modellabel.py --out arena            # resume the review
    python vision/modellabel.py --out arena --no-review   # just rewrite upload/

Output lands in vision/dataset/labelled/<out>/:

    modellabel.json      every frame, its box and whether you checked it -- the state
    upload/              images + bounding_boxes.labels for the Edge Impulse uploader
    _review/             contact sheets of the boxes that went into upload/

Only frames you accepted go into upload/ (and the --negatives frames, with no box).
--trust-auto also lets in unchecked proposals that passed the automatic checks; do not
use it for a rock the model is known to confuse.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autolabel import OUT_ROOT, RAW  # noqa: E402
from detect_stream import Fomo, find_model, load_labels  # noqa: E402

WIN = "modellabel"
SCALE = 1.5          # review window magnification of a 640x480 frame
BAR = 64             # height of the text bar above the frame, display pixels
SEED_MIN = 0.30      # below this the model has not really found the class
MIN_AREA = 150       # px^2; smaller boxes are noise, not a rock


# --------------------------------------------------------------------------- proposing


class Proposer:
    def __init__(self, model_path: Path):
        labels, _ = load_labels(None, model_path)
        self.labels = labels
        self.model = Fomo(model_path, list(labels))

    def locate(self, img: np.ndarray, label: str):
        """Strongest cell for this label over three square crops.

        Returns (score, cx, cy, seed rect x0,y0,x1,y1) in frame pixels.
        """
        k = self.labels.index(label) + 1
        h, w = img.shape[:2]
        side = min(h, w)
        best = None
        for x0 in sorted({0, (w - side) // 2, w - side}):
            sq = cv2.resize(img[0:side, x0:x0 + side], (self.model.width, self.model.height),
                            interpolation=cv2.INTER_AREA)
            g = self.model.predict(cv2.cvtColor(sq, cv2.COLOR_BGR2RGB))[..., k]
            r, c = np.unravel_index(g.argmax(), g.shape)
            p = float(g[r, c])
            if best is not None and p <= best[0]:
                continue
            cs = side / g.shape[0]
            hit = (g >= max(0.1, 0.3 * p)).astype(np.uint8)
            _, cc = cv2.connectedComponents(hit, connectivity=8)
            ys, xs = np.nonzero(cc == cc[r, c])
            # Two cells of margin: GrabCut needs floor inside its rectangle to learn from.
            rect = (x0 + (xs.min() - 2) * cs, (ys.min() - 2) * cs,
                    x0 + (xs.max() + 3) * cs, (ys.max() + 3) * cs)
            best = (p, int(x0 + (c + .5) * cs), int((r + .5) * cs), rect)
        return best


def grabcut_box(img: np.ndarray, cx: int, cy: int, rect) -> tuple[list[int], str] | None:
    """Tighten a box around the object nearest (cx, cy) inside rect.

    Returns ([x, y, w, h], problem) -- problem is "" when the box looks like a rock -- or
    None when nothing separable was found.
    """
    h, w = img.shape[:2]
    x0, y0 = max(0, int(rect[0])), max(0, int(rect[1]))
    x1, y1 = min(w, int(rect[2])), min(h, int(rect[3]))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    pad = max(x1 - x0, y1 - y0) // 2
    X0, Y0, X1, Y1 = max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)
    win = img[Y0:Y1, X0:X1]
    mask = np.zeros(win.shape[:2], np.uint8)
    bgm = np.zeros((1, 65), np.float64)
    fgm = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(win, mask, (x0 - X0, y0 - Y0, x1 - x0, y1 - y0), bgm, fgm, 5,
                    cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return None
    fg = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, cen = cv2.connectedComponentsWithStats(fg)
    px, py = cx - X0, cy - Y0
    best = None
    for i in range(1, n):
        if st[i, 4] < 30:
            continue
        d = np.hypot(cen[i, 0] - px, cen[i, 1] - py) - np.sqrt(st[i, 4])
        if best is None or d < best[0]:
            best = (d, i)
    if best is None:
        return None
    bx, by, bw, bh, _ = (int(v) for v in st[best[1]])
    box = [X0 + bx, Y0 + by, bw, bh]
    problem = ""
    if bw * bh >= 0.8 * (x1 - x0) * (y1 - y0):
        problem = "fills seed"       # nothing separated: GrabCut kept the whole rectangle
    elif box[0] <= 0 or box[1] <= 0 or box[0] + bw >= w or box[1] + bh >= h:
        problem = "at border"        # cut off by the frame, or not a rock at all
    elif bw * bh < MIN_AREA:
        problem = "tiny"
    return box, problem


def propose(prop: Proposer, path: Path, label: str) -> dict:
    img = cv2.imread(str(path))
    score, cx, cy, rect = prop.locate(img, label)
    got = grabcut_box(img, cx, cy, rect)
    if got is None:
        box, why = None, "nothing found"
    else:
        box, why = got
    if score < SEED_MIN:
        why = "model unsure (%.2f)" % score
    return {"file": path.relative_to(RAW).as_posix(), "label": label, "box": box,
            "why": why, "score": round(score, 3), "state": "auto"}


# --------------------------------------------------------------------------- review


class Review:
    def __init__(self, frames: list[dict], order: list[int], save):
        self.frames, self.order, self.save = frames, order, save
        self.pos = 0
        self.drag = None      # (x, y) press point, frame pixels
        self.live = None      # current drag rectangle while the button is down
        self.note = ""

    def frame(self) -> dict:
        return self.frames[self.order[self.pos]]

    def on_mouse(self, event, x, y, flags, _):
        fx, fy = int(x / SCALE), int((y - BAR) / SCALE)
        if event == cv2.EVENT_LBUTTONDOWN:
            self.drag = (fx, fy)
        elif event == cv2.EVENT_MOUSEMOVE and self.drag:
            self.live = (self.drag[0], self.drag[1], fx, fy)
        elif event == cv2.EVENT_LBUTTONUP and self.drag:
            sx, sy = self.drag
            self.drag, self.live = None, None
            f = self.frame()
            if abs(fx - sx) < 6 and abs(fy - sy) < 6:
                img = cv2.imread(str(RAW / f["file"]))
                # Start small and grow only while the rock fills the search square: a
                # near rock is big, but a large square on a far one takes in floor.
                got = None
                for half in (45, 70, 110):
                    got = grabcut_box(img, fx, fy, (fx - half, fy - half, fx + half, fy + half))
                    if got is None or got[1] != "fills seed":
                        break
                if got is None:
                    self.note = "could not separate a rock there -- drag a box instead"
                    return
                f["box"], f["why"] = got[0], ""
                self.note = "redrawn from your click -- ENTER to accept"
            else:
                x0, x1 = sorted((sx, fx))
                y0, y1 = sorted((sy, fy))
                f["box"], f["why"] = [x0, y0, x1 - x0, y1 - y0], ""
                self.note = "drawn by hand -- ENTER to accept"

    def render(self) -> np.ndarray:
        f = self.frame()
        img = cv2.imread(str(RAW / f["file"]))
        v = cv2.resize(img, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_LINEAR)
        if f["box"]:
            x, y, w, h = (int(c * SCALE) for c in f["box"])
            colour = ((0, 200, 0) if f["state"] == "checked"
                      else (0, 0, 255) if f["why"] else (0, 220, 255))
            cv2.rectangle(v, (x, y), (x + w, y + h), colour, 2)
        if self.live:
            x0, y0, x1, y1 = (int(c * SCALE) for c in self.live)
            cv2.rectangle(v, (x0, y0), (x1, y1), (255, 255, 0), 1)
        bar = np.zeros((BAR, v.shape[1], 3), np.uint8)
        done = sum(1 for fr in self.frames if fr["state"] != "auto")
        head = "%s   %d/%d in this pass   %d/%d reviewed   [%s]%s" % (
            f["label"], self.pos + 1, len(self.order), done, len(self.frames), f["state"],
            ("   " + f["why"]) if f["why"] else "")
        cv2.putText(bar, head, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        cv2.putText(bar, self.note or "ENTER accept   click rock   drag box   X drop   "
                    "BACKSPACE back   Q save+quit",
                    (8, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 220, 255), 1)
        return np.vstack([bar, v])

    def run(self) -> None:
        if not self.order:
            print("nothing to review")
            return
        cv2.namedWindow(WIN, cv2.WINDOW_AUTOSIZE)
        cv2.setMouseCallback(WIN, self.on_mouse)
        while True:
            cv2.imshow(WIN, self.render())
            key = cv2.waitKey(30)
            if key < 0:
                if cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1:
                    break
                continue
            key &= 0xFF
            f = self.frame()
            if key in (13, 10, 32):
                if not f["box"]:
                    self.note = "no box to accept -- click the rock, drag a box, or X"
                    continue
                f["state"], f["why"] = "checked", ""
                self.step(+1)
            elif key in (ord("x"), ord("X")):
                f["state"] = "dropped"
                self.step(+1)
            elif key == 8:
                self.step(-1)
            elif key in (ord("q"), ord("Q"), 27):
                break
            if self.pos >= len(self.order):
                break
        self.save()
        cv2.destroyAllWindows()

    def step(self, d: int) -> None:
        self.note = ""
        self.save()
        self.pos = max(0, self.pos + d)


# --------------------------------------------------------------------------- export


def export(out_dir: Path, state: dict, trust_auto: bool) -> None:
    up = out_dir / "upload"
    if up.exists():
        shutil.rmtree(up)
    up.mkdir(parents=True)
    rev = out_dir / "_review"
    if rev.exists():
        shutil.rmtree(rev)
    rev.mkdir()

    boxes = {}
    tiles: dict[str, list] = {}
    counts: dict[str, dict] = {}
    for f in state["frames"]:
        c = counts.setdefault(f["label"], {"in": 0, "dropped": 0, "unchecked": 0})
        ok = f["box"] and (f["state"] == "checked" or (trust_auto and f["state"] == "auto"
                                                        and not f["why"]))
        if f["state"] == "dropped":
            c["dropped"] += 1
            continue
        if not ok:
            c["unchecked"] += 1
            continue
        c["in"] += 1
        src = RAW / f["file"]
        shutil.copy2(src, up / src.name)
        x, y, w, h = f["box"]
        boxes[src.name] = [{"label": f["label"], "x": x, "y": y, "width": w, "height": h}]
        img = cv2.imread(str(src))
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 2)
        cv2.putText(img, src.stem[-4:], (6, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        tiles.setdefault(f["label"], []).append(cv2.resize(img, (256, 192)))

    n_neg = 0
    for sess in state.get("negatives", []):
        for p in sorted((RAW / sess).glob("*.jpg")):
            shutil.copy2(p, up / p.name)
            n_neg += 1

    (up / "bounding_boxes.labels").write_text(json.dumps(
        {"version": 1, "type": "bounding-box-labels", "boundingBoxes": boxes}, indent=1))

    for label, ts in tiles.items():
        for s in range(0, len(ts), 25):
            chunk = ts[s:s + 25] + [np.zeros_like(ts[0])] * (25 - len(ts[s:s + 25]))
            sheet = np.vstack([np.hstack(chunk[r * 5:r * 5 + 5]) for r in range(5)])
            cv2.imwrite(str(rev / ("%s-%02d.jpg" % (label, s // 25 + 1))), sheet)

    print("\n%-14s %5s %8s %10s" % ("label", "in", "dropped", "unchecked"))
    for label, c in counts.items():
        print("%-14s %5d %8d %10d" % (label, c["in"], c["dropped"], c["unchecked"]))
    print("\nupload folder: %s  (%d boxed, %d empty-floor negatives)" % (up, len(boxes), n_neg))
    if any(c["unchecked"] for c in counts.values()):
        print("unchecked frames are left out -- run the same command again to review them")


# --------------------------------------------------------------------------- main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="split under dataset/labelled")
    ap.add_argument("--rock", action="append", default=[], metavar="SESSION=LABEL",
                    help="a rock session and its class; repeatable. Only needed the first "
                         "time -- later runs resume from modellabel.json")
    ap.add_argument("--negatives", action="append", default=[], metavar="SESSION",
                    help="empty-floor session copied into upload/ with no boxes; repeatable")
    ap.add_argument("--model", help="tflite model to propose with (default: newest in "
                                    "vision/model)")
    ap.add_argument("--flagged-only", action="store_true",
                    help="review only proposals that failed the automatic checks")
    ap.add_argument("--no-review", action="store_true", help="skip the window; just export")
    ap.add_argument("--trust-auto", action="store_true",
                    help="export unchecked proposals that passed the automatic checks")
    args = ap.parse_args(argv)

    out_dir = OUT_ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / "modellabel.json"
    state = (json.loads(state_path.read_text()) if state_path.exists()
             else {"rocks": {}, "negatives": [], "frames": []})

    def save():
        state_path.write_text(json.dumps(state, indent=1))

    for n in args.negatives:
        if not (RAW / n).is_dir():
            sys.exit("no such session: %s" % n)
        if n not in state["negatives"]:
            state["negatives"].append(n)

    new = []
    for spec in args.rock:
        sess, _, label = spec.partition("=")
        if not label or not (RAW / sess).is_dir():
            sys.exit("bad --rock %r (want an existing SESSION=LABEL)" % spec)
        if sess not in state["rocks"]:
            state["rocks"][sess] = label
            new.append((sess, label))

    if new:
        model_path = Path(args.model) if args.model else find_model(None)
        print("proposing with %s" % model_path.name)
        prop = Proposer(model_path)
        for sess, label in new:
            if label not in prop.labels:
                sys.exit("the model has no class %r (it has: %s)"
                         % (label, ", ".join(prop.labels)))
            files = sorted((RAW / sess).glob("*.jpg"))
            got = [propose(prop, p, label) for p in files]
            state["frames"].extend(got)
            print("  %-14s %3d frames, %3d passed the automatic checks"
                  % (label, len(got), sum(1 for g in got if not g["why"])))
        save()

    if not state["frames"]:
        sys.exit("no frames yet -- give at least one --rock SESSION=LABEL")

    if not args.no_review:
        order = [i for i, f in enumerate(state["frames"]) if f["state"] == "auto"
                 and (f["why"] or not args.flagged_only)]
        print("reviewing %d frame(s)" % len(order))
        Review(state["frames"], order, save).run()

    export(out_dir, state, args.trust_auto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
