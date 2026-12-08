"""Rover body module for the ZLL SG202 MAX: parametric Blender build script.

Recreates the vehicle in multiview_0..3_*.jpeg (the Nano Banana reference set):
an equipment deck with a front-right camera mast and pan/tilt head, two fender
arms per side, copper fittings, over a stand-in of the host car.

Run inside Blender 4.2+ (Scripting tab, or through the Blender MCP):

    exec(open(r"<repo>/cad/rover-body/build_body.py").read())

Re-running rebuilds everything from the parameters below; nothing is edited by
hand in the .blend. Afterwards:

    render_views()   # four PNGs from the same angles as the multiview images
    export_stl()     # one STL per printable part, in millimetres

Units are millimetres: the scene is set to 1 unit = 1 mm. Axes: +X forward,
+Y left, +Z up, ground at Z = 0, car centred on the origin.

Printing: the deck prints upside down (top face on the bed, open side up), so
every top-surface detail is recessed, never raised, and it needs no supports.
Fender arms print flat on their outer face. Colour comes from separate parts
(copper fittings, dark inserts) rather than from a multi-material printer.

Where the four reference images disagree, views 0, 2 and 3 win over view 1:
they agree on the mast at the front-right, and view 2 is the only close look at
the rear face.
"""
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

# ---------------------------------------------------------------------------
# Host car. Retailer figures (Banggood listing), NOT measured. Replace them
# with measurements before printing anything.
# ---------------------------------------------------------------------------
CAR_LENGTH = 240.0
CAR_WIDTH = 154.0
WHEELBASE = 145.5
TYRE_D = 61.0
TYRE_W = 26.0              # guess; no listing gives it
TRACK = CAR_WIDTH - TYRE_W  # tyre centre to tyre centre
TYRE_UP_TRAVEL = 14.0      # guess; how far a tyre rises at full bump

# ---------------------------------------------------------------------------
# Deck: the "warm electronics box"
# ---------------------------------------------------------------------------
DECK_L, DECK_W, DECK_H = 155.0, 96.0, 40.0
# The deck sits between the tyres, its underside just above their tops, as in the
# reference. That does NOT clear a fully bumped tyre at full lock: check the steering
# sweep on the real car before printing (see the TYRE_UP_TRAVEL note).
DECK_Z = TYRE_D + 5.0
TOP_Z = DECK_Z + DECK_H
WALL = 2.4
CH_CORNER, CH_TOP, CH_BOTTOM = 16.0, 3.0, 10.0

GROOVE_W, GROOVE_D = 0.8, 0.6            # panel lines
BORDER_INSET = 4.0                       # border line, in from the edge of the flat top
SEAM_X = (-DECK_L / 6, DECK_L / 6)                   # cross panel lines, continued down both sides
SCREW_D, SCREW_DEPTH, SCREW_INSET = 2.4, 1.0, 3.5
VENT_L, VENT_W, VENT_RIBS = 38.0, 14.0, 5
VENTS = [(0.0, 21.0), (0.0, -21.0), (-49.5, 21.0), (-49.5, -21.0)]
TAB_L, TAB_W, TAB_POCKET = 14.0, 5.0, 1.0
TABS = [(-54.0, 35.0), (-54.0, -35.0)]
INSERT_POCKET, INSERT_FIT = 2.0, 0.15    # dark grille inserts sit in pockets this deep
ACCESS_X, ACCESS_L, ACCESS_H = -6.0, 30.0, 21.0   # side access panels, both sides
SIDE_MID_Z = (DECK_Z + CH_BOTTOM + TOP_Z - CH_TOP) / 2

TAIL_Y, TAIL_W, TAIL_H = 24.0, 14.0, 14.0         # rear tail-light windows (through)
WINDOW_W, WINDOW_H = 30.0, 10.0                    # rear LED window (through)

BRACKET_Y = DECK_W / 2 - 22.0            # copper corner brackets, front and rear
BRACKET_W, BRACKET_D, BRACKET_PROUD = 10.0, 10.0, 1.5
BRACKET_Z0, BRACKET_Z1 = DECK_Z - 13.0, DECK_Z + 11.0
BRACKET_BOLT_Z = DECK_Z + 5.0            # bracket to deck, through the bottom chamfer
BRACKET_POST_Z = DECK_Z - 7.0            # bracket to car: the hole the body clip will use

SKIRT_X0, SKIRT_X1 = -24.0, 18.0         # copper blocks under each side carry the pivots
SKIRT_Y_IN, SKIRT_Z0 = 36.0, DECK_Z - 20.0
SKIRT_Y_OUT = DECK_W / 2 + 1.5

# ---------------------------------------------------------------------------
# Fender arms: two per side, each from a low pivot up and over its wheel
# ---------------------------------------------------------------------------
FENDER_T, FENDER_BAR = 14.0, 14.0        # thickness (Y), bar depth (XZ profile)
FENDER_Y_IN = SKIRT_Y_OUT
PIVOT_X, PIVOT_Z, PIVOT_R = 9.0, DECK_Z - 15.0, 6.5
ARM_RISE = (36.0, 89.0)                  # where the arm stops climbing
ARM_TIP = (74.0, 89.0)                   # end of the flat run over the wheel
ARM_LIP = (82.0, 79.0)                  # down-turned lip
CAP_R, CAP_T = 5.5, 2.0
M3_HOLE = 3.2

# ---------------------------------------------------------------------------
# Mast and pan/tilt head (front-right)
# ---------------------------------------------------------------------------
MAST, MAST_FIT, MAST_WALL = 18.0, 0.4, 2.0
MAST_X, MAST_Y = DECK_L / 2 - 18.0, -(DECK_W / 2 - 26.0)
MAST_H = 74.0                            # above the deck top
SOCKET_WALL, SOCKET_DEPTH = 2.4, 22.0
MAST_SLOT_W = 5.0
COLLAR, COLLAR_T = 26.0, 4.0             # copper collar at the mast base
PAN_RING, PAN_RING_T = 22.0, 4.0         # copper ring at the mast top
YOKE_PLATE_T, YOKE_ARM_T, YOKE_ARM_D = 3.0, 3.0, 11.0
HEAD_D, HEAD_W, HEAD_H = 22.0, 24.0, 19.0
CABLE_SLOT_Y, CABLE_SLOT_W = MAST_Y + 8.0, 5.0   # where the cable enters the deck front

MAST_TOP_Z = TOP_Z + MAST_H
TILT_Z = MAST_TOP_Z + PAN_RING_T + YOKE_PLATE_T + HEAD_H / 2 + 2.0

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
BODY, MAST_COLL, HW, REF, CUTS, STAGE = "RoverBody", "RoverMast", "Hardware", "REF_car", "_cutters", "_stage"

# Camera directions (from the car toward the eye) matching the multiview set.
VIEWS = {
    "view_0": (0.50, 0.80, 0.42),     # front-left
    "view_1": (-0.72, 0.62, 0.42),    # rear-left
    "view_2": (-0.88, -0.40, 0.36),   # rear-right
    "view_3": (0.80, -0.50, 0.42),    # front-right
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def collection(name, hidden=False):
    coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if coll.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(coll)
    coll.hide_viewport = hidden
    coll.hide_render = hidden
    return coll


def clear_collection(name):
    coll = bpy.data.collections.get(name)
    if not coll:
        return
    for ob in list(coll.objects):
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if data is not None and data.users == 0:
            if isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
            elif isinstance(data, bpy.types.Curve):
                bpy.data.curves.remove(data)


def object_from_bm(bm, name, coll, mat=None):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    ob = bpy.data.objects.new(name, mesh)
    coll.objects.link(ob)
    if mat:
        mesh.materials.append(mat)
    return ob


def bm_box(bm, centre, size):
    verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
    bmesh.ops.scale(bm, vec=size, verts=verts)
    bmesh.ops.translate(bm, vec=centre, verts=verts)
    return verts


def bm_span(bm, lo, hi):
    """Axis-aligned box from corner lo to corner hi."""
    return bm_box(bm, [(a + b) / 2 for a, b in zip(lo, hi)], [b - a for a, b in zip(lo, hi)])


def bm_rbox(bm, centre, size, radius, axis="Z", segments=3):
    """Box with its edges along `axis` rounded."""
    verts = bm_box(bm, centre, size)
    vset = set(verts)
    k = "XYZ".index(axis)
    edges = [e for e in bm.edges if e.verts[0] in vset and e.verts[1] in vset
             and abs(e.verts[0].co[k] - e.verts[1].co[k]) > 1e-4]
    bmesh.ops.bevel(bm, geom=edges + list(vset), offset=radius, segments=segments,
                    affect="EDGES", profile=0.5)


def bm_chamfer_all(bm, verts, offset):
    vset = set(verts)
    edges = [e for e in bm.edges if e.verts[0] in vset and e.verts[1] in vset]
    bmesh.ops.bevel(bm, geom=edges + list(vset), offset=offset, segments=1, affect="EDGES", profile=0.5)


def bm_cyl(bm, centre, radius, depth, axis="Z", segments=32):
    verts = bmesh.ops.create_cone(bm, cap_ends=True, segments=segments,
                                  radius1=radius, radius2=radius, depth=depth)["verts"]
    if axis == "Y":
        bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "X"))
    elif axis == "X":
        bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "Y"))
    bmesh.ops.translate(bm, vec=centre, verts=verts)
    return verts


def bm_bar(bm, p0, p1, width, z0, z1):
    """Groove-style bar in plan from p0 to p1 (x, y), spanning z0..z1."""
    d = Vector(p1) - Vector(p0)
    verts = bm_box(bm, (0, 0, 0), (d.length + width, width, z1 - z0))
    bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.atan2(d.y, d.x), 3, "Z"))
    mid = (Vector(p0) + Vector(p1)) / 2
    bmesh.ops.translate(bm, vec=(mid.x, mid.y, (z0 + z1) / 2), verts=verts)


def boolean(ob, operand, operation, transfer=False):
    mod = ob.modifiers.new(f"{operation.lower()}_{operand.name}", "BOOLEAN")
    mod.operation = operation
    mod.object = operand
    solvers = [i.identifier for i in mod.bl_rna.properties["solver"].enum_items]
    mod.solver = "EXACT" if "EXACT" in solvers else solvers[0]
    if hasattr(mod, "use_self"):
        mod.use_self = True   # cutters overlap each other
    if transfer and hasattr(mod, "material_mode"):
        mod.material_mode = "TRANSFER"   # cut faces take the cutter's (dark) material
    return mod


def material(name, rgb, roughness, metallic=0.0, emission=0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    for key in ("Emission Color", "Emission"):
        if key in bsdf.inputs and bsdf.inputs[key].type == "RGBA":
            bsdf.inputs[key].default_value = (*rgb, 1.0)
            break
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = emission
    mat.diffuse_color = (*rgb, 1.0)
    return mat


def chamfered_box_bm(length, width, height, corner, top, bottom):
    """Closed box, bottom at Z = 0, chamfered on its vertical, top and bottom edges."""
    bm = bmesh.new()
    bm_box(bm, (0, 0, height / 2), (length, width, height))
    eps = 1e-4

    def bevel(edges, offset):
        geom = list(edges) + list({v for e in edges for v in e.verts})
        bmesh.ops.bevel(bm, geom=geom, offset=offset, segments=1, affect="EDGES", profile=0.5)

    bevel([e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > eps], corner)
    bevel([e for e in bm.edges if all(abs(v.co.z - height) < eps for v in e.verts)], top)
    if bottom > 0:
        bevel([e for e in bm.edges if all(abs(v.co.z) < eps for v in e.verts)], bottom)
    return bm


def top_octagon(inset):
    """Outline of the deck's flat top, shrunk by `inset`: (half-length, half-width, corner leg)."""
    shrink = 2 - math.sqrt(2)   # a 45-degree chamfer's legs shorten by this per unit of inset
    a = DECK_L / 2 - CH_TOP - inset
    b = DECK_W / 2 - CH_TOP - inset
    c = CH_CORNER - shrink * (CH_TOP + inset)
    return a, b, c


def octagon_points(a, b, c):
    return [(a, -b + c), (a, b - c), (a - c, b), (-a + c, b),
            (-a, b - c), (-a, -b + c), (-a + c, -b), (a - c, -b)]


def inside_octagon(x, y, a, b, c, margin):
    ax, ay = abs(x), abs(y)
    return ax <= a - margin and ay <= b - margin and (a - ax) + (b - ay) >= c + margin * math.sqrt(2)


# ---------------------------------------------------------------------------
# Deck
# ---------------------------------------------------------------------------
def build_deck(body, cuts, mats):
    bm = chamfered_box_bm(DECK_L, DECK_W, DECK_H, CH_CORNER, CH_TOP, CH_BOTTOM)
    bmesh.ops.translate(bm, vec=(0, 0, DECK_Z), verts=bm.verts)
    deck = object_from_bm(bm, "deck", body, mats["white"])

    # Hollow it with a smaller copy. A Solidify self-intersects at the chamfer junctions
    # and the booleans then leave open edges.
    # The inner box drops `sink` below the underside to open it, and its bottom chamfer is
    # lengthened to stay parallel to the outer one, so the wall is WALL thick there too.
    shrink = (2 - math.sqrt(2)) * WALL
    sink = 1.0
    bm = chamfered_box_bm(DECK_L - 2 * WALL, DECK_W - 2 * WALL, DECK_H - WALL + sink,
                          CH_CORNER - shrink, CH_TOP - shrink,
                          CH_BOTTOM + sink + WALL * (math.sqrt(2) - 1))
    bmesh.ops.translate(bm, vec=(0, 0, DECK_Z - sink), verts=bm.verts)
    boolean(deck, object_from_bm(bm, "cut_cavity", cuts), "DIFFERENCE")

    outer = MAST + MAST_FIT + 2 * SOCKET_WALL
    bm2 = bmesh.new()
    bm_box(bm2, (MAST_X, MAST_Y, TOP_Z - SOCKET_DEPTH / 2 - WALL / 2), (outer, outer, SOCKET_DEPTH))
    boolean(deck, object_from_bm(bm2, "cut_socket", cuts), "UNION")

    bm = bmesh.new()
    dz0, dz1 = TOP_Z - GROOVE_D, TOP_Z + 1.0

    # Border line around the flat top, and the 3 x 2 panel grid inside it.
    a, b, c = top_octagon(BORDER_INSET)
    pts = octagon_points(a, b, c)
    for p0, p1 in zip(pts, pts[1:] + pts[:1]):
        bm_bar(bm, p0, p1, GROOVE_W, dz0, dz1)
    for x in SEAM_X:
        bm_bar(bm, (x, -b), (x, b), GROOVE_W, dz0, dz1)
    bm_bar(bm, (-a, 0), (a, 0), GROOVE_W, dz0, dz1)

    # The cross lines run on down both sides.
    side_z0, side_z1 = DECK_Z + CH_BOTTOM, TOP_Z - CH_TOP
    for x in SEAM_X:
        for s in (1, -1):
            bm_span(bm, (x - GROOVE_W / 2, s * DECK_W / 2 - GROOVE_D if s > 0 else -DECK_W / 2 - 1.0, side_z0),
                    (x + GROOVE_W / 2, DECK_W / 2 + 1.0 if s > 0 else -DECK_W / 2 + GROOVE_D, side_z1))

    # Pockets for the dark grille inserts and the copper tabs.
    for vx, vy in VENTS:
        bm_rbox(bm, (vx, vy, TOP_Z - INSERT_POCKET / 2 + 0.5),
                (VENT_L + 2 * INSERT_FIT, VENT_W + 2 * INSERT_FIT, INSERT_POCKET + 1.0), 2.0)
    for tx, ty in TABS:
        bm_box(bm, (tx, ty, TOP_Z - TAB_POCKET / 2 + 0.5),
               (TAB_L + 2 * INSERT_FIT, TAB_W + 2 * INSERT_FIT, TAB_POCKET + 1.0))

    # Screw heads: inset from every panel corner, and at the middle of each long edge.
    keep_out = [(vx, vy, VENT_L / 2 + 2.5, VENT_W / 2 + 2.5) for vx, vy in VENTS]
    keep_out += [(tx, ty, TAB_L / 2 + 2.5, TAB_W / 2 + 2.5) for tx, ty in TABS]
    keep_out.append((MAST_X, MAST_Y, COLLAR / 2 + 2.0, COLLAR / 2 + 2.0))
    xs = [-a, SEAM_X[0], SEAM_X[1], a]
    ys = [-b, 0.0, b]
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            for x in (x0 + SCREW_INSET, (x0 + x1) / 2, x1 - SCREW_INSET):
                for y in (y0 + SCREW_INSET, y1 - SCREW_INSET):
                    if not inside_octagon(x, y, a, b, c, SCREW_INSET - 0.5):
                        continue
                    if any(abs(x - kx) < hx and abs(y - ky) < hy for kx, ky, hx, hy in keep_out):
                        continue
                    bm_cyl(bm, (x, y, TOP_Z - SCREW_DEPTH / 2 + 0.5), SCREW_D / 2, SCREW_DEPTH + 1.0, segments=12)

    # Access panel on each side: a groove outline with six screws.
    for s in (1, -1):
        face = s * DECK_W / 2
        y_lo, y_hi = (face - GROOVE_D, face + 1.0) if s > 0 else (face - 1.0, face + GROOVE_D)
        x0, x1 = ACCESS_X - ACCESS_L / 2, ACCESS_X + ACCESS_L / 2
        z0, z1 = SIDE_MID_Z - ACCESS_H / 2, SIDE_MID_Z + ACCESS_H / 2
        for z in (z0, z1):
            bm_span(bm, (x0, y_lo, z - GROOVE_W / 2), (x1, y_hi, z + GROOVE_W / 2))
        for x in (x0, x1):
            bm_span(bm, (x - GROOVE_W / 2, y_lo, z0), (x + GROOVE_W / 2, y_hi, z1))
        for x in (x0 + 3.5, x1 - 3.5):
            for z in (z0 + 3.5, SIDE_MID_Z, z1 - 3.5):
                bm_cyl(bm, (x, face, z), SCREW_D / 2, 2 * SCREW_DEPTH, axis="Y", segments=12)

    # Rear face: two tail-light windows and the LED window, through the wall.
    rx0, rx1 = -DECK_L / 2 - 1.0, -DECK_L / 2 + WALL + 1.0
    for s in (1, -1):
        bm_span(bm, (rx0, s * TAIL_Y - TAIL_W / 2, SIDE_MID_Z - TAIL_H / 2),
                (rx1, s * TAIL_Y + TAIL_W / 2, SIDE_MID_Z + TAIL_H / 2))
    bm_span(bm, (rx0, -WINDOW_W / 2, SIDE_MID_Z - WINDOW_H / 2 + 1.0),
            (rx1, WINDOW_W / 2, SIDE_MID_Z + WINDOW_H / 2 + 1.0))

    # Front face: the slot the camera cable drops into, below the mast.
    fx0, fx1 = DECK_L / 2 - WALL - 1.0, DECK_L / 2 + 1.0
    bm_span(bm, (fx0, CABLE_SLOT_Y - CABLE_SLOT_W / 2, TOP_Z - CH_TOP - 20.0),
            (fx1, CABLE_SLOT_Y + CABLE_SLOT_W / 2, TOP_Z - CH_TOP - 3.0))

    # Mast bore, and the bolt holes for the corner brackets.
    bore = MAST + MAST_FIT
    bm_box(bm, (MAST_X, MAST_Y, TOP_Z - SOCKET_DEPTH / 2), (bore, bore, SOCKET_DEPTH + 4.0))
    for sx in (1, -1):
        for sy in (1, -1):
            bm_cyl(bm, (sx * (DECK_L / 2 - CH_BOTTOM / 2 - 2.0), sy * BRACKET_Y, BRACKET_BOLT_Z),
                   1.6, CH_BOTTOM + 8.0, axis="X", segments=16)

    boolean(deck, object_from_bm(bm, "cut_deck", cuts, mats["groove"]), "DIFFERENCE", transfer=True)
    return deck


def deck_outer_solid(cuts):
    bm = chamfered_box_bm(DECK_L, DECK_W, DECK_H, CH_CORNER, CH_TOP, CH_BOTTOM)
    bmesh.ops.translate(bm, vec=(0, 0, DECK_Z), verts=bm.verts)
    return object_from_bm(bm, "cut_deck_outer", cuts)


def build_inserts(body, hw, mats):
    for i, (vx, vy) in enumerate(VENTS):
        bm = bmesh.new()
        bm_rbox(bm, (vx, vy, TOP_Z - INSERT_POCKET / 2 - 0.3), (VENT_L, VENT_W, INSERT_POCKET), 2.0)
        grille = object_from_bm(bm, f"vent_{i + 1}", body, mats["charcoal"])
        bm = bmesh.new()
        pitch = VENT_W / (VENT_RIBS + 1)
        for k in range(VENT_RIBS):
            y = vy - VENT_W / 2 + pitch * (k + 0.5) + pitch / 2
            bm_box(bm, (vx, y, TOP_Z - 0.3), (VENT_L - 5.0, pitch * 0.5, 2.2))
        boolean(grille, object_from_bm(bm, f"cut_vent_{i + 1}", bpy.data.collections[CUTS]), "DIFFERENCE")

    for i, (tx, ty) in enumerate(TABS):
        bm = bmesh.new()
        h = TAB_POCKET + 0.6
        bm_box(bm, (tx, ty, TOP_Z - TAB_POCKET + h / 2), (TAB_L, TAB_W, h))
        object_from_bm(bm, f"tab_{i + 1}", body, mats["copper"])

    # Tail lights: dark housing in the window, two red lenses each.
    face = -DECK_L / 2
    for s, side in ((1, "L"), (-1, "R")):
        bm = bmesh.new()
        bm_rbox(bm, (face + 0.5, s * TAIL_Y, SIDE_MID_Z), (WALL + 2.0, TAIL_W - 0.3, TAIL_H - 0.3), 1.5, axis="X")
        object_from_bm(bm, f"tail_housing_{side}", body, mats["dark"])
        bm = bmesh.new()
        for dz in (-3.0, 3.0):
            bm_box(bm, (face - 2.0, s * TAIL_Y, SIDE_MID_Z + dz), (0.8, TAIL_W - 5.0, 4.0))
        object_from_bm(bm, f"tail_lens_{side}", hw, mats["red"])

    # LED window: a dark plate set back in its opening, LEDs standing proud of it.
    bm = bmesh.new()
    bm_box(bm, (face + 0.6 + WALL / 2, 0, SIDE_MID_Z + 1.0), (WALL, WINDOW_W - 0.3, WINDOW_H - 0.3))
    object_from_bm(bm, "led_window", body, mats["dark"])
    for k, key in enumerate(("led_blue", "led_blue", "led_green", "led_red", "led_blue")):
        bm = bmesh.new()
        bm_box(bm, (face + 0.4, -10.0 + 5.0 * k, SIDE_MID_Z + 1.0), (0.8, 2.6, 2.0))
        object_from_bm(bm, f"led_{k + 1}", hw, mats[key])


def build_brackets(body, cuts, outer, mats):
    for sx, end in ((1, "F"), (-1, "R")):
        for sy, side in ((1, "L"), (-1, "R")):
            name = f"bracket_{end}{side}"
            face = sx * DECK_L / 2
            bm = bmesh.new()
            x_out = face + sx * BRACKET_PROUD
            x_in = face - sx * BRACKET_D
            verts = bm_span(bm, (min(x_in, x_out), sy * BRACKET_Y - BRACKET_W / 2, BRACKET_Z0),
                            (max(x_in, x_out), sy * BRACKET_Y + BRACKET_W / 2, BRACKET_Z1))
            bm_chamfer_all(bm, verts, 0.8)
            ob = object_from_bm(bm, name, body, mats["copper"])
            boolean(ob, outer, "DIFFERENCE")
            bm = bmesh.new()
            for z in (BRACKET_BOLT_Z, BRACKET_POST_Z):
                bm_cyl(bm, (face, sy * BRACKET_Y, z), 1.6, 2 * BRACKET_D + 4.0, axis="X", segments=16)
                bm_cyl(bm, (face + sx * BRACKET_PROUD, sy * BRACKET_Y, z), 2.6, 1.6, axis="X", segments=20)
            boolean(ob, object_from_bm(bm, f"cut_{name}", cuts, mats["groove"]), "DIFFERENCE", transfer=True)


def build_skirts(body, cuts, mats):
    for s, side in ((1, "L"), (-1, "R")):
        bm = bmesh.new()
        y0, y1 = sorted((s * SKIRT_Y_IN, s * SKIRT_Y_OUT))
        verts = bm_span(bm, (SKIRT_X0, y0, SKIRT_Z0), (SKIRT_X1, y1, DECK_Z))
        bm_chamfer_all(bm, verts, 1.2)
        ob = object_from_bm(bm, f"skirt_{side}", body, mats["copper"])
        bm = bmesh.new()
        for x in (-PIVOT_X, PIVOT_X):
            bm_cyl(bm, (x, s * (SKIRT_Y_IN + SKIRT_Y_OUT) / 2, PIVOT_Z), M3_HOLE / 2,
                   SKIRT_Y_OUT - SKIRT_Y_IN + 2.0, axis="Y", segments=16)
        boolean(ob, object_from_bm(bm, f"cut_skirt_{side}", cuts), "DIFFERENCE")


# ---------------------------------------------------------------------------
# Fender arms
# ---------------------------------------------------------------------------
def thick_polyline(points, half_width):
    """Mitred outline of a polyline, as one closed polygon."""
    pts = [Vector(p) for p in points]
    upper, lower = [], []
    for i, p in enumerate(pts):
        d_in = (p - pts[i - 1]).normalized() if i > 0 else None
        d_out = (pts[i + 1] - p).normalized() if i < len(pts) - 1 else None
        normals = [Vector((-d.y, d.x)) for d in (d_in, d_out) if d is not None]
        miter = sum(normals, Vector((0, 0))).normalized()
        scale = 1.0 / max(miter.dot(normals[0]), 0.3)
        upper.append(p + miter * half_width * scale)
        lower.append(p - miter * half_width * scale)
    return upper + lower[::-1]


def extrude_outline(outline, y0, y1):
    bm = bmesh.new()
    near = [bm.verts.new((x, y0, z)) for x, z in outline]
    far = [bm.verts.new((x, y1, z)) for x, z in outline]
    bm.faces.new(near)
    bm.faces.new(far[::-1])
    for i in range(len(outline)):
        j = (i + 1) % len(outline)
        bm.faces.new((near[i], near[j], far[j], far[i]))
    return bm


def build_fenders(body, hw, cuts, mats):
    for s, side in ((1, "L"), (-1, "R")):
        y_in, y_out = s * FENDER_Y_IN, s * (FENDER_Y_IN + FENDER_T)
        for e, end in ((1, "F"), (-1, "R")):
            name = f"arm_{end}{side}"
            path = [(e * PIVOT_X, PIVOT_Z), (e * ARM_RISE[0], ARM_RISE[1]),
                    (e * ARM_TIP[0], ARM_TIP[1]), (e * ARM_LIP[0], ARM_LIP[1])]
            arm = object_from_bm(extrude_outline(thick_polyline(path, FENDER_BAR / 2), y_in, y_out),
                                 name, body, mats["charcoal"])
            bm = bmesh.new()
            bm_cyl(bm, (e * PIVOT_X, (y_in + y_out) / 2, PIVOT_Z), PIVOT_R, FENDER_T, axis="Y")
            boolean(arm, object_from_bm(bm, f"cut_{name}_boss", cuts), "UNION")
            bm = bmesh.new()
            bm_cyl(bm, (e * PIVOT_X, (y_in + y_out) / 2, PIVOT_Z), M3_HOLE / 2, FENDER_T + 4.0, axis="Y", segments=16)
            boolean(arm, object_from_bm(bm, f"cut_{name}_hole", cuts), "DIFFERENCE")

            bm = bmesh.new()
            bm_cyl(bm, (e * PIVOT_X, y_out + s * CAP_T / 2, PIVOT_Z), CAP_R, CAP_T, axis="Y")
            cap = object_from_bm(bm, f"pivot_cap_{end}{side}", body, mats["lightgrey"])
            bm = bmesh.new()
            bm_cyl(bm, (e * PIVOT_X, y_out + s * CAP_T, PIVOT_Z), 1.7, CAP_T + 1.0, axis="Y", segments=16)
            boolean(cap, object_from_bm(bm, f"cut_cap_{end}{side}", cuts, mats["dark"]), "DIFFERENCE", transfer=True)


# ---------------------------------------------------------------------------
# Mast and pan/tilt head
# ---------------------------------------------------------------------------
def build_mast(mast_coll, hw, cuts, mats):
    bm = bmesh.new()
    z0 = TOP_Z - SOCKET_DEPTH + 1.0
    bm_box(bm, (MAST_X, MAST_Y, (z0 + MAST_TOP_Z) / 2), (MAST, MAST, MAST_TOP_Z - z0))
    mast = object_from_bm(bm, "mast", mast_coll, mats["white"])
    bm = bmesh.new()
    inner = MAST - 2 * MAST_WALL
    bm_box(bm, (MAST_X, MAST_Y, (z0 + MAST_TOP_Z) / 2), (inner, inner, MAST_TOP_Z - z0 + 2.0))
    # Cable slot down the front face, and the seam between the two printed halves.
    slot_z0, slot_z1 = TOP_Z + 7.0, MAST_TOP_Z - 6.0
    bm_span(bm, (MAST_X + MAST / 2 - MAST_WALL - 1.0, MAST_Y - MAST_SLOT_W / 2, slot_z0),
            (MAST_X + MAST / 2 + 1.0, MAST_Y + MAST_SLOT_W / 2, slot_z1))
    seam_z = TOP_Z + MAST_H * 0.55
    bm_span(bm, (MAST_X - MAST / 2 - 1.0, MAST_Y - MAST / 2 - 1.0, seam_z - GROOVE_W / 2),
            (MAST_X - MAST / 2 + GROOVE_D, MAST_Y + MAST / 2 + 1.0, seam_z + GROOVE_W / 2))
    bm_span(bm, (MAST_X + MAST / 2 - GROOVE_D, MAST_Y - MAST / 2 - 1.0, seam_z - GROOVE_W / 2),
            (MAST_X + MAST / 2 + 1.0, MAST_Y + MAST / 2 + 1.0, seam_z + GROOVE_W / 2))
    bm_span(bm, (MAST_X - MAST / 2 - 1.0, MAST_Y - MAST / 2 - 1.0, seam_z - GROOVE_W / 2),
            (MAST_X + MAST / 2 + 1.0, MAST_Y - MAST / 2 + GROOVE_D, seam_z + GROOVE_W / 2))
    bm_span(bm, (MAST_X - MAST / 2 - 1.0, MAST_Y + MAST / 2 - GROOVE_D, seam_z - GROOVE_W / 2),
            (MAST_X + MAST / 2 + 1.0, MAST_Y + MAST / 2 + 1.0, seam_z + GROOVE_W / 2))
    boolean(mast, object_from_bm(bm, "cut_mast", cuts, mats["groove"]), "DIFFERENCE", transfer=True)

    def ring(name, size, thick, z_base, hole, mat):
        bm = bmesh.new()
        verts = bm_box(bm, (MAST_X, MAST_Y, z_base + thick / 2), (size, size, thick))
        bm_chamfer_all(bm, verts, 0.8)
        ob = object_from_bm(bm, name, mast_coll, mat)
        bm = bmesh.new()
        bm_box(bm, (MAST_X, MAST_Y, z_base + thick / 2), (hole, hole, thick + 2.0))
        boolean(ob, object_from_bm(bm, f"cut_{name}", cuts), "DIFFERENCE")
        return ob

    ring("mast_collar", COLLAR, COLLAR_T, TOP_Z, MAST + MAST_FIT, mats["copper"])
    bm = bmesh.new()
    verts = bm_box(bm, (MAST_X, MAST_Y, MAST_TOP_Z + PAN_RING_T / 2), (PAN_RING, PAN_RING, PAN_RING_T))
    bm_chamfer_all(bm, verts, 0.8)
    object_from_bm(bm, "pan_ring", mast_coll, mats["copper"])

    # Yoke: base plate and two arms carrying the head on the tilt axis.
    yz0 = MAST_TOP_Z + PAN_RING_T
    arm_y = HEAD_W / 2 + 1.0 + YOKE_ARM_T / 2
    bm = bmesh.new()
    verts = bm_box(bm, (MAST_X, MAST_Y, yz0 + YOKE_PLATE_T / 2), (YOKE_ARM_D + 4.0, 2 * arm_y + YOKE_ARM_T, YOKE_PLATE_T))
    bm_chamfer_all(bm, verts, 0.6)
    for s in (1, -1):
        verts = bm_span(bm, (MAST_X - YOKE_ARM_D / 2, MAST_Y + s * arm_y - YOKE_ARM_T / 2, yz0 + YOKE_PLATE_T - 0.5),
                        (MAST_X + YOKE_ARM_D / 2, MAST_Y + s * arm_y + YOKE_ARM_T / 2, TILT_Z + 4.0))
        bm_chamfer_all(bm, verts, 0.6)
        bm_cyl(bm, (MAST_X, MAST_Y + s * (arm_y + YOKE_ARM_T / 2 - 0.5), TILT_Z), YOKE_ARM_D / 2, YOKE_ARM_T + 1.0, axis="Y")
    yoke = object_from_bm(bm, "yoke", mast_coll, mats["charcoal"])
    # Tilt servo pod on the left arm, with its output hub.
    bm = bmesh.new()
    pod_y = MAST_Y + arm_y + YOKE_ARM_T / 2 + 5.0
    verts = bm_box(bm, (MAST_X - 2.0, pod_y - 1.0, TILT_Z - 2.0), (13.0, 8.0, 17.0))
    bm_chamfer_all(bm, verts, 1.5)
    object_from_bm(bm, "tilt_pod", mast_coll, mats["charcoal"])
    bm = bmesh.new()
    bm_cyl(bm, (MAST_X, pod_y + 3.5, TILT_Z), 3.8, 2.0, axis="Y")
    object_from_bm(bm, "tilt_hub", hw, mats["dark"])
    bm = bmesh.new()
    bm_cyl(bm, (MAST_X, MAST_Y - arm_y - YOKE_ARM_T / 2 - 1.0, TILT_Z), 3.5, 2.0, axis="Y")
    object_from_bm(bm, "tilt_hub_R", hw, mats["dark"])

    # Head: a chamfered box with the lens on its front face.
    bm = bmesh.new()
    verts = bm_box(bm, (MAST_X, MAST_Y, TILT_Z), (HEAD_D, HEAD_W, HEAD_H))
    bm_chamfer_all(bm, verts, 2.0)
    head = object_from_bm(bm, "head", mast_coll, mats["white"])
    bm = bmesh.new()
    lx = MAST_X + HEAD_D / 2
    bm_cyl(bm, (lx + 0.5, MAST_Y, TILT_Z + 1.0), 7.1, 2.0, axis="X")
    boolean(head, object_from_bm(bm, "cut_head", cuts, mats["groove"]), "DIFFERENCE", transfer=True)
    bm = bmesh.new()
    bm_cyl(bm, (lx + 1.0, MAST_Y, TILT_Z + 1.0), 7.0, 4.0, axis="X", segments=40)
    bezel = object_from_bm(bm, "lens_bezel", mast_coll, mats["charcoal"])
    bm = bmesh.new()
    bm_cyl(bm, (lx + 3.0, MAST_Y, TILT_Z + 1.0), 4.9, 2.0, axis="X", segments=40)
    boolean(bezel, object_from_bm(bm, "cut_bezel", cuts), "DIFFERENCE")
    bm = bmesh.new()
    bm_cyl(bm, (lx + 1.5, MAST_Y, TILT_Z + 1.0), 4.9, 2.0, axis="X", segments=40)
    object_from_bm(bm, "lens_glass", hw, mats["glass"])


def build_cable(hw, mats):
    """Camera cable: out of the tilt pod, down the mast slot, into the deck's front face."""
    pod_y = MAST_Y + HEAD_W / 2 + 1.0 + 2 * YOKE_ARM_T + 5.0
    front = MAST_X + MAST / 2
    pts = [
        (MAST_X - 8.0, pod_y, TILT_Z - 12.0),
        (MAST_X - 4.0, pod_y + 2.0, MAST_TOP_Z - 6.0),
        (MAST_X + 4.0, MAST_Y + MAST / 2 + 3.0, MAST_TOP_Z - 14.0),
        (front - 1.5, MAST_Y, MAST_TOP_Z - 12.0),
        (front - 2.0, MAST_Y, TOP_Z + 12.0),
        (front + 3.0, MAST_Y + 3.0, TOP_Z + 4.0),
        (DECK_L / 2 + 2.0, CABLE_SLOT_Y, TOP_Z - CH_TOP - 4.0),
        (DECK_L / 2 - 4.0, CABLE_SLOT_Y, TOP_Z - CH_TOP - 14.0),
    ]
    curve = bpy.data.curves.new("cable", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 1.4
    curve.bevel_resolution = 3
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(pts) - 1)
    for bp, p in zip(spline.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    ob = bpy.data.objects.new("cable", curve)
    hw.objects.link(ob)
    curve.materials.append(mats["rubber"])


# ---------------------------------------------------------------------------
# Stand-in car (not printed)
# ---------------------------------------------------------------------------
def build_reference_car(ref, mats):
    """Stand-in for the SG202 MAX, from the retailer figures. Not printed."""
    r = TYRE_D / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            tag = f"{'F' if sx > 0 else 'R'}{'L' if sy > 0 else 'R'}"
            c = Vector((sx * WHEELBASE / 2, sy * TRACK / 2, r))
            bm = bmesh.new()
            bm_cyl(bm, c, r - 3.5, TYRE_W - 2.0, axis="Y", segments=48)
            lugs = 18
            for k in range(lugs):
                for off in (-1, 1):
                    ang = 2 * math.pi * (k + (0.5 if off > 0 else 0.0)) / lugs
                    rot = Matrix.Rotation(ang, 3, "Y")
                    # tread block, running onto the shoulder
                    verts = bm_box(bm, (0, off * TYRE_W * 0.24, r - 2.2), (8.0, TYRE_W * 0.46, 5.0))
                    bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=rot)
                    bmesh.ops.translate(bm, vec=c, verts=verts)
                    verts = bm_box(bm, (0, off * (TYRE_W / 2 - 1.0), r - 6.0), (6.0, 2.5, 7.0))
                    bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=rot)
                    bmesh.ops.translate(bm, vec=c, verts=verts)
            object_from_bm(bm, f"ref_tyre_{tag}", ref, mats["rubber"])
            face = sy * (TYRE_W / 2 + 0.3)
            bm = bmesh.new()
            bm_cyl(bm, (c.x, c.y + face - sy * 1.5, c.z), 18.5, 3.0, axis="Y", segments=40)
            object_from_bm(bm, f"ref_rim_{tag}", ref, mats["rim"])
            bm = bmesh.new()
            for k in range(6):
                ang = 2 * math.pi * k / 6
                bm_cyl(bm, (c.x + 11.5 * math.cos(ang), c.y + face, c.z + 11.5 * math.sin(ang)),
                       3.6, 1.2, axis="Y", segments=16)
            bm_cyl(bm, (c.x, c.y + face + sy * 0.6, c.z), 5.5, 1.6, axis="Y", segments=6)
            object_from_bm(bm, f"ref_spokes_{tag}", ref, mats["dark"])

    for sx in (-1, 1):
        for sy in (-1, 1):
            p0 = Vector((sx * (WHEELBASE / 2 - 8.0), sy * 36.0, r + 4.0))
            p1 = Vector((sx * (WHEELBASE / 2 - 26.0), sy * 32.0, DECK_Z - 2.0))
            axis = (p1 - p0).normalized()
            u = axis.orthogonal().normalized()
            v = axis.cross(u)
            turns, steps = 9, 9 * 16
            curve = bpy.data.curves.new(f"ref_spring_{sx}{sy}", "CURVE")
            curve.dimensions = "3D"
            curve.bevel_depth = 0.7
            spline = curve.splines.new("POLY")
            spline.points.add(steps)
            for k in range(steps + 1):
                t = k / steps
                ang = 2 * math.pi * turns * t
                p = p0.lerp(p1, 0.12 + 0.76 * t) + (u * math.cos(ang) + v * math.sin(ang)) * 5.0
                spline.points[k].co = (*p, 1.0)
            ob = bpy.data.objects.new(curve.name, curve)
            ref.objects.link(ob)
            curve.materials.append(mats["steel"])

    bm = bmesh.new()
    for sx in (-1, 1):
        x = sx * WHEELBASE / 2
        bm_cyl(bm, (x, 0, r), 5.0, TRACK - TYRE_W, axis="Y")
        bm_cyl(bm, (x, 0, r), 12.0, 22.0, axis="Y")
    for sy in (-1, 1):
        bm_span(bm, (-CAR_LENGTH / 2 + 25.0, sy * 18.0 - 2.0, 26.0), (CAR_LENGTH / 2 - 25.0, sy * 18.0 + 2.0, 48.0))
    bm_span(bm, (-40.0, -16.0, 30.0), (40.0, 16.0, 52.0))          # battery / ESC tray
    bm_span(bm, (WHEELBASE / 2 - 2.0, -12.0, 40.0), (WHEELBASE / 2 + 22.0, 12.0, 62.0))  # steering servo
    object_from_bm(bm, "ref_chassis", ref, mats["dark"])

    bm = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            p0 = Vector((sx * (WHEELBASE / 2 - 8.0), sy * 38.0, r + 4.0))
            p1 = Vector((sx * (WHEELBASE / 2 - 30.0), sy * 34.0, DECK_Z - 4.0))
            d = p1 - p0
            verts = bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=4.0, radius2=4.0,
                                          depth=d.length)["verts"]
            rot = d.to_track_quat("Z", "Y").to_matrix()
            bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=rot)
            bmesh.ops.translate(bm, vec=(p0 + p1) / 2, verts=verts)
            q0 = Vector((sx * (WHEELBASE / 2 - 4.0), sy * 24.0, r - 8.0))
            q1 = Vector((sx * 18.0, sy * 16.0, 30.0))
            d = q1 - q0
            verts = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=1.8, radius2=1.8,
                                          depth=d.length)["verts"]
            bmesh.ops.rotate(bm, verts=verts, cent=(0, 0, 0), matrix=d.to_track_quat("Z", "Y").to_matrix())
            bmesh.ops.translate(bm, vec=(q0 + q1) / 2, verts=verts)
    bm_cyl(bm, (WHEELBASE / 2 + 12.0, 0, r - 4.0), 1.8, TRACK - TYRE_W - 10.0, axis="Y", segments=12)  # tie rod
    object_from_bm(bm, "ref_links", ref, mats["steel"])


# ---------------------------------------------------------------------------
# Scene
# ---------------------------------------------------------------------------
def setup_scene():
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.001
    scene.unit_settings.length_unit = "MILLIMETERS"
    for name in ("Cube", "Light", "Camera", "preview_sun", "preview_cam"):
        ob = bpy.data.objects.get(name)
        if ob and (name != "Cube" or len(ob.data.vertices) == 8):
            bpy.data.objects.remove(ob, do_unlink=True)
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.clip_start, space.clip_end = 0.5, 20000.0


def setup_stage(stage, mats):
    """White studio like the reference images: floor, key light, camera. Display only."""
    scene = bpy.context.scene
    bm = bmesh.new()
    bm_box(bm, (0, 0, -0.5), (4000.0, 4000.0, 1.0))
    floor = object_from_bm(bm, "floor", stage, mats["floor"])
    floor.hide_render = True

    sun = bpy.data.objects.new("key_sun", bpy.data.lights.new("key_sun", "SUN"))
    stage.objects.link(sun)
    sun.data.energy = 2.0
    sun.data.angle = math.radians(25)
    sun.rotation_euler = (math.radians(35), 0.0, math.radians(30))

    cam = bpy.data.objects.new("preview_cam", bpy.data.cameras.new("preview_cam"))
    stage.objects.link(cam)
    cam.data.lens = 85
    cam.data.clip_start, cam.data.clip_end = 1.0, 20000.0
    scene.camera = cam
    aim_camera(VIEWS["view_0"])

    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    nodes = world.node_tree.nodes
    nodes.clear()
    bg, out = nodes.new("ShaderNodeBackground"), nodes.new("ShaderNodeOutputWorld")
    world.node_tree.links.new(bg.outputs[0], out.inputs["Surface"])
    bg.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    bg.inputs["Strength"].default_value = 0.95
    scene.render.film_transparent = True   # composited onto white afterwards
    transforms = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    if "Standard" in transforms:
        scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0


def aim_camera(direction, distance=760.0, target=(0.0, 0.0, 104.0)):
    cam = bpy.context.scene.camera
    d = Vector(direction).normalized()
    cam.location = Vector(target) + d * distance
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()


def build_materials():
    return {
        "white": material("print_offwhite", (0.86, 0.82, 0.73), 0.7),
        "groove": material("groove_shadow", (0.28, 0.27, 0.25), 0.8),
        "dark": material("print_darkgrey", (0.05, 0.05, 0.055), 0.6),
        "charcoal": material("print_charcoal", (0.10, 0.10, 0.105), 0.55),
        "copper": material("print_copper", (0.78, 0.47, 0.24), 0.45, metallic=0.2),
        "lightgrey": material("print_lightgrey", (0.85, 0.84, 0.80), 0.5),
        "red": material("lens_red", (0.85, 0.02, 0.02), 0.3, emission=2.0),
        "led_blue": material("led_blue", (0.05, 0.35, 1.0), 0.3, emission=4.0),
        "led_green": material("led_green", (0.1, 0.9, 0.3), 0.3, emission=4.0),
        "led_red": material("led_red", (1.0, 0.1, 0.05), 0.3, emission=4.0),
        "glass": material("lens_glass", (0.01, 0.01, 0.02), 0.05),
        "rubber": material("ref_rubber", (0.025, 0.022, 0.02), 0.9),
        "rim": material("ref_rim", (0.10, 0.10, 0.11), 0.45, metallic=0.3),
        "steel": material("ref_steel", (0.6, 0.6, 0.62), 0.3, metallic=1.0),
        "floor": material("stage_floor", (1.0, 1.0, 1.0), 0.9),
    }


def build():
    setup_scene()
    for name in (BODY, MAST_COLL, HW, REF, CUTS, STAGE):
        clear_collection(name)
    body, mast, hw, ref = collection(BODY), collection(MAST_COLL), collection(HW), collection(REF)
    cuts, stage = collection(CUTS, hidden=True), collection(STAGE)
    mats = build_materials()
    setup_stage(stage, mats)

    build_deck(body, cuts, mats)
    outer = deck_outer_solid(cuts)
    build_inserts(body, hw, mats)
    build_brackets(body, cuts, outer, mats)
    build_skirts(body, cuts, mats)
    build_fenders(body, hw, cuts, mats)
    build_mast(mast, hw, cuts, mats)
    build_cable(hw, mats)
    build_reference_car(ref, mats)
    print(f"deck {DECK_L} x {DECK_W} x {DECK_H} mm, underside Z={DECK_Z}, top Z={TOP_Z}, "
          f"head top Z={TILT_Z + HEAD_H / 2:.0f}")


def render_views(out_dir=None, size=1024):
    out_dir = out_dir or os.path.join(HERE, "renders")
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    scene.render.resolution_x = scene.render.resolution_y = size
    for name, direction in VIEWS.items():
        aim_camera(direction)
        scene.render.filepath = os.path.join(out_dir, f"{name}.png")
        bpy.ops.render.render(write_still=True)
        print("wrote", scene.render.filepath)
    aim_camera(VIEWS["view_0"])


def export_stl(out_dir=None):
    """Write each printable part, modifiers applied, as its own STL in millimetres."""
    out_dir = out_dir or os.path.join(HERE, "stl")
    os.makedirs(out_dir, exist_ok=True)
    for coll in (BODY, MAST_COLL):
        for ob in bpy.data.collections[coll].objects:
            bpy.ops.object.select_all(action="DESELECT")
            ob.select_set(True)
            bpy.context.view_layer.objects.active = ob
            path = os.path.join(out_dir, f"{ob.name}.stl")
            bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True,
                                  apply_modifiers=True, global_scale=1.0)
            print("wrote", path)


build()
