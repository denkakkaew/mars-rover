"""Turn the exported parts into files ready for a slicer.

Reads stl/*.stl (the model's own units, centimetres) and writes:

  print/parts/*.stl    one per part: millimetres, rotated for the bed, sitting on Z = 0
  print/plates/*.3mf   the same parts laid out by filament colour, one file per plate

Run after export_stl() and export_fit_test():

    python prepare_print.py [--bed 220]

Parts are only ever rotated, never mirrored, so left and right stay left and right.
"""
import argparse
import csv
import glob
import os
import struct
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SCALE = 10.0               # the model reads as centimetres
GAP, MARGIN = 6.0, 5.0     # mm between parts, and in from the edge of the bed
DENSITY = 1.24             # PLA, g/cm3. PETG is 1.27: near enough for a filament estimate.

# Which face of the model ends up on top, so the part's visible face prints upward.
FACE_UP = {"+Z": np.eye(3),
           "-Y": np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float),
           "+Y": np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float),
           "-X": np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float),
           "+X": np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]], float)}

# prefix -> (plate, the face that goes up); the longest matching prefix wins
PARTS = {
    "rover_tub_print": ("tub", "+Z"),
    "rover_lid_print": ("lid", "+Z"),
    "fit_test_tub": ("fit_test", "+Z"),
    "fit_test_lid": ("fit_test", "+Z"),
    "rover_electronics_tray": ("charcoal", "+Z"),
    "vent_": ("charcoal", "+Z"),
    "led_window": ("charcoal", "-Y"),
    "tail_housing_": ("charcoal", "-Y"),
    "arm_FL": ("charcoal", "-X"), "arm_RL": ("charcoal", "-X"),
    "arm_FR": ("charcoal", "+X"), "arm_RR": ("charcoal", "+X"),
    "tab_": ("copper", "+Z"),
    "side_badge_L": ("copper", "-X"), "side_badge_R": ("copper", "+X"),
    "corner_plate_R": ("copper", "-Y"), "corner_plate_F": ("copper", "+Y"),
    "pivot_block_L": ("copper", "-X"), "pivot_block_R": ("copper", "+X"),
    "tail_lens_": ("red", "-Y"),
    "pivot_cap_FL": ("cream", "-X"), "pivot_cap_RL": ("cream", "-X"),
    "pivot_cap_FR": ("cream", "+X"), "pivot_cap_RR": ("cream", "+X"),
}


def read_stl(path):
    data = open(path, "rb").read()
    count = struct.unpack("<I", data[80:84])[0]
    record = np.dtype([("normal", "<3f4"), ("tri", "<9f4"), ("attr", "<u2")])
    return np.frombuffer(data, record, count, 84)["tri"].reshape(-1, 3, 3).astype(float)


def write_stl(path, tris):
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, length, out=np.zeros_like(normals), where=length > 0)
    with open(path, "wb") as f:
        f.write(os.path.basename(path).encode()[:79].ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        record = np.zeros(len(tris), np.dtype([("n", "<3f4"), ("t", "<9f4"), ("a", "<u2")]))
        record["n"], record["t"] = normals, tris.reshape(-1, 9)
        f.write(record.tobytes())


def index(tris):
    """Shared vertices and faces; points that land on the same spot become one vertex."""
    verts, faces = np.unique(np.round(tris.reshape(-1, 3), 4), axis=0, return_inverse=True)
    return verts, faces.reshape(-1, 3)


def open_edges(faces):
    """Edges that do not have exactly one face either side."""
    edges = np.sort(np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])), axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return int((counts % 2 != 0).sum()), int((counts > 2).sum())


def prepare(path):
    name = os.path.splitext(os.path.basename(path))[0]
    key = max((k for k in PARTS if name.startswith(k)), key=len, default=None)
    if key is None:
        raise SystemExit(f"no print settings for {name}: add it to PARTS")
    plate, up = PARTS[key]
    tris = read_stl(path) @ FACE_UP[up].T * SCALE
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    tris = tris - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]

    verts, faces = index(tris)
    a, b, c = (verts[faces[:, k]] for k in range(3))
    cross = np.cross(b - a, c - a)
    area = np.linalg.norm(cross, axis=1) / 2
    down = (cross[:, 2] / np.maximum(2 * area, 1e-12) < -0.7071) & ((a[:, 2] + b[:, 2] + c[:, 2]) / 3 > 0.3)
    holes, pinched = open_edges(faces)
    return dict(name=name, plate=plate, tris=tris, verts=verts, faces=faces, size=hi - lo,
                volume=np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6000.0,
                overhang=area[down].sum() / 100.0, holes=holes, pinched=pinched)


def arrange(parts, bed):
    """Shelf-pack the plate's parts, largest first. Returns (x, y) of each part's centre."""
    usable, placed = bed - 2 * MARGIN, []
    x, y, row = 0.0, 0.0, 0.0
    for part in sorted(parts, key=lambda p: -p["size"][1]):
        w, d = part["size"][:2]
        if w > usable or d > usable:
            raise SystemExit(f"{part['name']} ({w:.0f} x {d:.0f} mm) does not fit a {bed:.0f} mm bed")
        if x + w > usable:
            x, y, row = 0.0, y + row + GAP, 0.0
        if y + d > usable:
            raise SystemExit(f"plate {part['plate']} overflows a {bed:.0f} mm bed at {part['name']}")
        placed.append((part, MARGIN + x + w / 2, MARGIN + y + d / 2))
        x, row = x + w + GAP, max(row, d)
    return placed


def write_3mf(path, placed):
    objects, items = [], []
    for k, (part, x, y) in enumerate(placed, 1):
        vertices = "".join(f'<vertex x="{a:.4f}" y="{b:.4f}" z="{c:.4f}"/>' for a, b, c in part["verts"])
        triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in part["faces"])
        objects.append(f'<object id="{k}" type="model" name="{part["name"]}"><mesh>'
                       f'<vertices>{vertices}</vertices><triangles>{triangles}</triangles></mesh></object>')
        items.append(f'<item objectid="{k}" transform="1 0 0 0 1 0 0 0 1 {x:.3f} {y:.3f} 0"/>')
    model = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<resources>{"".join(objects)}</resources><build>{"".join(items)}</build></model>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bed", type=float, default=220.0, help="square bed size, mm")
    args = parser.parse_args()

    out = os.path.join(HERE, "print")
    os.makedirs(os.path.join(out, "parts"), exist_ok=True)
    os.makedirs(os.path.join(out, "plates"), exist_ok=True)
    parts = [prepare(p) for p in sorted(glob.glob(os.path.join(HERE, "stl", "*.stl")))]

    for part in parts:
        write_stl(os.path.join(out, "parts", f"{part['name']}.stl"), part["tris"])

    print(f"{'part':26s}{'plate':10s}{'size mm':>20s}{'cm3':>8s}{'g max':>7s}{'overhang cm2':>14s}  mesh")
    for part in parts:
        size = " x ".join(f"{s:.1f}" for s in part["size"])
        mesh = "ok" if not part["holes"] else f"{part['holes']} OPEN"
        mesh += f", {part['pinched']} pinched" if part["pinched"] else ""
        print(f"{part['name']:26s}{part['plate']:10s}{size:>20s}{part['volume']:8.1f}"
              f"{part['volume'] * DENSITY:7.0f}{part['overhang']:14.1f}  {mesh}")

    with open(os.path.join(out, "parts.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["part", "plate", "x_mm", "y_mm", "z_mm", "volume_cm3", "max_grams"])
        for part in parts:
            w.writerow([part["name"], part["plate"], *(round(float(s), 1) for s in part["size"]),
                        round(float(part["volume"]), 1), round(float(part["volume"]) * DENSITY)])

    print()
    for plate in dict.fromkeys(p["plate"] for p in parts):
        group = [p for p in parts if p["plate"] == plate]
        placed = arrange(group, args.bed)
        path = os.path.join(out, "plates", f"plate_{plate}.3mf")
        write_3mf(path, placed)
        grams = sum(p["volume"] for p in group) * DENSITY
        print(f"plate_{plate}.3mf: {len(group)} parts, up to {grams:.0f} g")


if __name__ == "__main__":
    main()
