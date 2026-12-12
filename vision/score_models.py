"""Score one or more models on the same held-out split, the way the console sees them.

Edge Impulse's Model testing scores each model inside its own project. To compare two
models trained on different data, they need the same test frames and the same rule, so
this runs every model over one split's upload/ folder and counts, per boxed rock:

    correct       a detection of the right class whose centre is on the rock's box
    wrong class   the strongest detection on the box is another rock
    missed        nothing on the box
    outside crop  the box lies wholly in the 80 px side columns the model never sees
                  ("Fit shortest axis") -- not counted either way

and, per empty-floor frame, whether anything was reported at all. A detection is what
detect_stream.py would report: cells above --threshold joined into a blob, and the blob
at or above --min-confidence.

    python vision/score_models.py --split test-arena vision/model/a.tflite vision/model/b.tflite

Each model's class names come from its .labels file, as the detector reads them.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from autolabel import OUT_ROOT  # noqa: E402
from detect_stream import (Fomo, cells_to_blobs, centre_crop, load_labels,  # noqa: E402
                           to_frame_coords)

MARGIN = 6   # px of slack around a box when deciding a centre is "on" the rock


def score(model_path: Path, up: Path, threshold: float, min_conf: float) -> None:
    labels, _ = load_labels(None, model_path)
    m = Fomo(model_path, list(labels))
    boxes = json.loads((up / "bounding_boxes.labels").read_text())["boundingBoxes"]
    per: dict[str, Counter] = defaultdict(Counter)
    confusions: Counter = Counter()
    stray = 0

    for f in sorted(up.glob("*.jpg")):
        img = cv2.imread(str(f))
        sq, x0, y0, side = centre_crop(img, m.width)
        g = m.predict(cv2.cvtColor(sq, cv2.COLOR_BGR2RGB))
        dets = [to_frame_coords(b, g.shape[0], g.shape[1], x0, y0, side)
                for b in cells_to_blobs(g, threshold)]
        dets = [d for d in dets if d["value"] >= min_conf]

        if f.name not in boxes:
            per["(empty floor)"]["clean" if not dets else "false alarm"] += 1
            continue

        used = set()
        for b in boxes[f.name]:
            lab = b["label"]
            if b["x"] + b["width"] <= x0 or b["x"] >= x0 + side:
                per[lab]["outside crop"] += 1
                continue
            on = [i for i, d in enumerate(dets)
                  if b["x"] - MARGIN <= d["cx"] <= b["x"] + b["width"] + MARGIN
                  and b["y"] - MARGIN <= d["cy"] <= b["y"] + b["height"] + MARGIN]
            used.update(on)
            if not on:
                per[lab]["missed"] += 1
                continue
            top = labels[dets[max(on, key=lambda i: dets[i]["value"])]["class"] - 1]
            if top == lab:
                per[lab]["correct"] += 1
            else:
                per[lab]["wrong class"] += 1
                confusions["%s -> %s" % (lab, top)] += 1
        stray += len(dets) - len(used)

    rock_labels = sorted(k for k in per if k != "(empty floor)")
    right = sum(per[k]["correct"] for k in rock_labels)
    total = sum(per[k]["correct"] + per[k]["missed"] + per[k]["wrong class"]
                for k in rock_labels)
    empty = per["(empty floor)"]
    print("\n=== %s" % model_path.name)
    print("rocks named correctly  %d/%d = %.1f%%" % (right, total, 100 * right / max(total, 1)))
    print("empty floor, clean     %d/%d" % (empty["clean"], sum(empty.values())))
    print("stray detections on rock frames  %d" % stray)
    for k in rock_labels:
        print("  %-14s %s" % (k, ", ".join("%s %d" % kv for kv in sorted(per[k].items()))))
    if confusions:
        print("  confusions: %s" % ", ".join("%s (%d)" % kv for kv in confusions.items()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("models", nargs="+", help=".tflite files, each with its .labels beside it")
    ap.add_argument("--split", default="test", help="labelled split to score on (default: test)")
    ap.add_argument("--threshold", type=float, default=0.5,
                    help="per-cell threshold, as detect_stream.py (default 0.5)")
    ap.add_argument("--min-confidence", type=float, default=0.7,
                    help="a blob must reach this to count as reported (default 0.7)")
    args = ap.parse_args(argv)

    up = OUT_ROOT / args.split / "upload"
    if not (up / "bounding_boxes.labels").exists():
        sys.exit("no %s -- build the split first" % (up / "bounding_boxes.labels"))
    for m in args.models:
        score(Path(m), up, args.threshold, args.min_confidence)
    return 0


if __name__ == "__main__":
    sys.exit(main())
