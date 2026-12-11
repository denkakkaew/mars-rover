"""Details, colour and a stand-in chassis for the hand-modelled rover body.

Takes the object "mar-rover-body" (mar-rover-body.stl, measured from the real car)
and produces, without changing its outer size:

  PRINT_body       rover_tub_print and rover_lid_print: the body, hollow and split at
                   Z = 13, plus the replaceable electronics tray
  PRINT_inserts    coloured parts that drop into the body's pockets
  PRINT_fenders    optional fender arms that sit against the body's sides
  NOT_PRINTED      wheels, chassis and a preview camera head, never exported

Run inside Blender with that object in the scene:

    exec(open(r"<repo>/cad/rover-body/detail_body.py").read())

Then render_views() for the four reference angles and export_stl() for the STLs.

Rules this script keeps, so the print still fits the car:
- The source mesh is never edited. It is hidden in _source and copied each run;
  clean_copy() repairs that copy's normals without moving a vertex.
- The outside only ever loses material. Everything added (bosses, the lid's locating
  lip) is inside the shell, so its bounding box, feet and the socket at the top of the
  pole stay exactly as modelled. build() raises if the bounding box moves.
- Inserts sit below the surface of their pockets, so they add no size either.

Units are the model's own, which read as centimetres: Z = 0 is the ground, +Y is
forward, +X is right. Nothing here rescales them, so an STL exported from this
file has the same numbers as mar-rover-body.stl.

The chassis is a look-alike from retailer figures (240 x 154 mm, 145.5 mm
wheelbase, 61 mm tyres) styled on the reference images. It is not measured.
"""
import itertools
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

SOURCE = "mar-rover-body"
PRINT_BODY, PRINT_TUB, PRINT_LID = "rover_body_print", "rover_tub_print", "rover_lid_print"
COLL_SOURCE, COLL_BODY, COLL_INSERTS = "_source", "PRINT_body", "PRINT_inserts"
COLL_FENDERS, COLL_CAR, COLL_STAGE = "PRINT_fenders", "NOT_PRINTED", "_stage"

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()

# ---------------------------------------------------------------------------
# The body as modelled. Read from the mesh; these are not design choices.
# ---------------------------------------------------------------------------
X_MAX = 13.949
LENGTH = 20.0
CX, CY = X_MAX / 2, LENGTH / 2
DECK_Z, HUMP_Z, UNDERSIDE_Z, FOOT_Z = 14.0, 15.1, 7.0, 4.006
SIDE_Z0, SIDE_Z1 = 8.5, 13.0

UP = Vector((0, 0, 1))
LEFT, RIGHT = Vector((-1, 0, 0)), Vector((1, 0, 0))
FRONT, REAR = Vector((0, 1, 0)), Vector((0, -1, 0))
SLOPE_L = Vector((-2.1, 0, 1.485)).normalized()
SLOPE_R = Vector((2.1, 0, 1.485)).normalized()
SLOPE_F = Vector((0, 1.0, 0.707)).normalized()
SLOPE_B = Vector((0, -1.0, 1.0)).normalized()
CHAMFER_L = Vector((-1, 0, -1)).normalized()
CHAMFER_R = Vector((1, 0, -1)).normalized()

# ---------------------------------------------------------------------------
# Details. Sizes are chosen to survive a 0.4 mm nozzle: nothing under 0.8 mm wide.
# ---------------------------------------------------------------------------
GROOVE_W, GROOVE_D = 0.08, 0.06
FIT = 0.015                    # clearance per side around every insert
SEAM_Y = (7.6, 14.2)           # panel seams that wrap over the body
SEAM_Z = 9.7                   # seam around the front and rear faces
SCREW_R, SCREW_D, SOCKET_R, SOCKET_D = 0.12, 0.05, 0.065, 0.12

VENT_DEPTH = 0.25
VENT_RIBS = 6
HUMP_VENTS = [(4.0, 4.9), (X_MAX - 4.0, 4.9)]
DECK_VENTS = [(3.95, 12.05), (X_MAX - 3.95, 12.05)]
VENT_SIZE_HUMP, VENT_SIZE_DECK = (2.0, 4.0), (2.0, 3.0)
TABS = [(2.3, 4.9), (X_MAX - 2.3, 4.9)]
TAB_SIZE, TAB_DEPTH = (0.5, 1.8), 0.12

ACCESS_Y0, ACCESS_Y1, ACCESS_Z0, ACCESS_Z1 = 8.6, 13.2, 9.2, 12.2
LOUVRE_Y0, LOUVRE_Y1, BADGE_Y0, BADGE_Y1 = 2.4, 6.9, 14.9, 17.8   # side panels, same height
BADGE_Z, BADGE_SIZE = 10.8, (1.8, 0.5)
TAIL_X, TAIL_W, TAIL_H, LIGHT_Z = 3.0, 2.2, 1.6, 11.4
WINDOW_W, WINDOW_H, POCKET_DEPTH = 4.9, 1.4, 0.3
PLATE_X, PLATE_Z, PLATE_W, PLATE_H, PLATE_DEPTH = 2.3, 8.35, 1.3, 1.6, 0.15
CABLE_X = 10.24                # under the channel on the pole's front face

# ---------------------------------------------------------------------------
# Shell. The split is the edge where the flat sides meet the shoulder, so the join
# runs along a line already in the body. The lid carries the deck, hump and pole.
# ---------------------------------------------------------------------------
SPLIT_Z = 13.0
WALL, FLOOR = 0.25, 0.3
RAMP_Y = 9.395                 # where the inset ramp meets the inset deck
LAND_D, LIP_D0, LIP_D1 = 0.95, 0.75, 0.95   # inset from the plan outline
LIP_TOP, FIT_LIP = 13.35, 0.02
POCKET_BACKING = 0.2           # solid left behind a pocket deeper than the wall

# The camera wire runs down a square hole in the middle of the pole. A servo in the socket
# covers the top of it, so an entry lets wires in from the gap under the socket's overhang.
POLE_X, POLE_Y, POLE_SIZE, POLE_WALL = 10.242, 16.493, 1.6, 0.3
POLE_ENTRY_W, POLE_ENTRY_Z0, POLE_ENTRY_Z1 = 0.8, 15.98, 16.5

# M3 cap screws into brass heat-set inserts. Heads sit 3.2 mm below the surface.
BOSS_R, PILLAR_R = 0.6, 0.5
HEAD_R, HEAD_D, CLEAR_R = 0.3, 0.32, 0.17
INSERT_R, INSERT_D, TIP_R, TIP_Z = 0.2, 0.6, 0.16, 12.0
LID_SCREWS = [(x, y, top)
              for left, y, top in ((2.45, 2.9, HUMP_Z), (2.45, 7.0, HUMP_Z), (1.55, 13.0, DECK_Z), (2.0, 18.4, DECK_Z))
              for x in (left, X_MAX - left)]

# Battery bay under the hump, sized for the 2S 2200 mAh pack: about 105-115 x 35 x 18 mm.
BAY_W, BAY_Y0, BAY_Y1, BAY_RAIL, BAY_TOP = 4.0, 0.8, 12.4, 0.25, 7.9
STRAP_YS, STRAP_L, STRAP_W, STRAP_X = (3.6, 9.6), 2.2, 0.4, 2.55
FLOOR_SLOT = (9.4, 11.0, 10.7, 12.6)    # the car's ESC and servo leads come up here

# Tray under the deck, screwed to four posts. Reprint it when the electronics change.
# The posts are tall so the buck converters fit on the floor beneath it.
TRAY_Y0, TRAY_Y1, TRAY_W, TRAY_Z, TRAY_T = 12.7, 19.1, 8.0, 9.3, 0.25
TRAY_POSTS = [(CX + sx * 3.6, y) for sx in (-1, 1) for y in (13.1, 18.7)]
POST_R, POST_HOLE_R, POST_HOLE_D = 0.4, 0.125, 0.7

# ---------------------------------------------------------------------------
# Fender arms (separate parts, never part of the body)
# ---------------------------------------------------------------------------
FENDER_T = 0.7                 # keeps them inside the width of the tyres
FENDER_BAR = 1.2
ARM_PATH = [(0.9, 5.6), (3.9, 9.6), (6.9, 9.6), (8.0, 8.7)]  # offset from CY, and Z

# ---------------------------------------------------------------------------
# Stand-in car
# ---------------------------------------------------------------------------
CAR_LENGTH, CAR_WIDTH, WHEELBASE = 24.0, 15.4, 14.55
TYRE_R, TYRE_W = 3.05, 2.6     # tyre width is a guess; no listing gives it
TRACK_HALF = (CAR_WIDTH - TYRE_W) / 2
AXLE_Z = TYRE_R
AXLE_F, AXLE_R = CY + WHEELBASE / 2, CY - WHEELBASE / 2

VIEWS = {                      # eye direction from the car, as in the multiview images
    "view_0": (-0.80, 0.50, 0.42),   # front-left
    "view_1": (-0.62, -0.72, 0.42),  # rear-left
    "view_2": (0.40, -0.88, 0.36),   # rear-right
    "view_3": (0.50, 0.80, 0.42),    # front-right
}


# ---------------------------------------------------------------------------
# Scene and mesh helpers
# ---------------------------------------------------------------------------
def collection(name, hidden=False):
    coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if coll.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(coll)
    coll.hide_viewport = coll.hide_render = hidden
    return coll


def clear_collection(name):
    coll = bpy.data.collections.get(name)
    if not coll:
        return
    for ob in list(coll.objects):
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if isinstance(data, bpy.types.Mesh) and data.users == 0:
            bpy.data.meshes.remove(data)
        elif isinstance(data, bpy.types.Curve) and data.users == 0:
            bpy.data.curves.remove(data)


def to_object(bm, name, coll, mat=None):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    ob = bpy.data.objects.new(name, mesh)
    coll.objects.link(ob)
    if mat:
        mesh.materials.append(mat)
    return ob


def frame(origin, u, n):
    """Matrix for a local frame: X along u, Z along n."""
    n = Vector(n).normalized()
    u = (Vector(u) - n * Vector(u).dot(n)).normalized()
    v = n.cross(u)
    o = Vector(origin)
    return Matrix(((u.x, v.x, n.x, o.x), (u.y, v.y, n.y, o.y),
                   (u.z, v.z, n.z, o.z), (0, 0, 0, 1)))


def stamp(bm, mesh, matrix):
    """Add a copy of mesh to bm, transformed by matrix.

    The copy moves before it joins bm: bmesh reuses freed vertex slots, so the new
    vertices are not reliably the last ones in bm.verts.
    """
    placed = mesh.copy()
    placed.transform(matrix)
    bm.from_mesh(placed)
    bpy.data.meshes.remove(placed)


def box_mesh(size, radius=0.0, chamfer=0.0, segments=3):
    """Unit-centred box; radius rounds its Z edges, chamfer takes off every edge."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if radius > 0:
        edges = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 1e-6]
        bmesh.ops.bevel(bm, geom=edges + list(bm.verts), offset=radius, segments=segments,
                        affect="EDGES", profile=0.5)
    if chamfer > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges) + list(bm.verts), offset=chamfer, segments=1,
                        affect="EDGES", profile=0.5)
    mesh = bpy.data.meshes.new("_tmp")
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def box(bm, centre, size, u=(1, 0, 0), n=(0, 0, 1), radius=0.0, chamfer=0.0):
    mesh = box_mesh(size, radius, chamfer)
    stamp(bm, mesh, frame(centre, u, n))
    bpy.data.meshes.remove(mesh)


def span(bm, lo, hi, chamfer=0.0):
    box(bm, [(a + b) / 2 for a, b in zip(lo, hi)], [b - a for a, b in zip(lo, hi)], chamfer=chamfer)


def cyl(bm, p0, p1, radius, segments=24, radius2=None):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    verts = bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=radius,
                                  radius2=radius if radius2 is None else radius2,
                                  depth=d.length)["verts"]
    bmesh.ops.transform(bm, matrix=frame((p0 + p1) / 2, d.orthogonal(), d), verts=verts)


def ball(bm, centre, radius, scale=(1, 1, 1)):
    verts = bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=14, radius=radius)["verts"]
    bmesh.ops.scale(bm, vec=scale, verts=verts)
    bmesh.ops.translate(bm, vec=centre, verts=verts)


def rod(bm, p0, p1, radius, end_radius=None, ends=None):
    """A steel rod; optional rod-end balls go into the separate ends bmesh."""
    cyl(bm, p0, p1, radius, segments=12)
    if ends is not None:
        ball(ends, p0, end_radius)
        ball(ends, p1, end_radius)


def revolve(bm, profile, segments=64, smooth=True):
    """Spin a closed (radius, x) profile around the X axis."""
    rings = []
    for k in range(segments):
        a = 2 * math.pi * k / segments
        rings.append([bm.verts.new((x, r * math.cos(a), r * math.sin(a))) for r, x in profile])
    for k in range(segments):
        ring, nxt = rings[k], rings[(k + 1) % segments]
        for i in range(len(profile)):
            j = (i + 1) % len(profile)
            bm.faces.new((ring[i], nxt[i], nxt[j], ring[j])).smooth = smooth


def bake(ob):
    """Apply every modifier, so the result no longer depends on the cutters."""
    dg = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    old = ob.data
    ob.modifiers.clear()
    ob.data = mesh
    if old.users == 0:
        bpy.data.meshes.remove(old)


def loose_parts(bm):
    """Vertex groups of each connected piece of bm."""
    seen, parts = set(), []
    for start in bm.verts:
        if start in seen:
            continue
        seen.add(start)
        stack, part = [start], []
        while stack:
            v = stack.pop()
            part.append(v)
            for e in v.link_edges:
                other = e.other_vert(v)
                if other not in seen:
                    seen.add(other)
                    stack.append(other)
        parts.append(part)
    return parts


def subtract(ob, bm, mat=None, operation="DIFFERENCE"):
    """Cut bm out of ob. Cut faces take mat, or stay in ob's first material without one.

    Each loose piece becomes its own object, because the solvers only give a watertight
    result from overlapping cutters when they arrive as a collection of separate solids.
    """
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    temp = bpy.data.collections.new("_cut_tmp")
    bpy.context.scene.collection.children.link(temp)
    for part in loose_parts(bm):
        index = {v: i for i, v in enumerate(part)}
        faces = {f for v in part for f in v.link_faces}
        mesh = bpy.data.meshes.new("_cut")
        mesh.from_pydata([tuple(v.co) for v in part], [], [[index[v] for v in f.verts] for f in faces])
        mesh.update()
        if mat:
            mesh.materials.append(mat)
        temp.objects.link(bpy.data.objects.new("_cut", mesh))
    bm.free()

    mod = ob.modifiers.new("cut", "BOOLEAN")
    mod.operation = operation
    mod.operand_type = "COLLECTION"
    mod.collection = temp
    mod.solver = "MANIFOLD"
    mod.material_mode = "TRANSFER" if mat else "INDEX"
    bake(ob)

    for cutter in list(temp.objects):
        mesh = cutter.data
        bpy.data.objects.remove(cutter, do_unlink=True)
        bpy.data.meshes.remove(mesh)
    bpy.data.collections.remove(temp)


def unite(ob, bm):
    subtract(ob, bm, operation="UNION")


def tidy(ob):
    """Drop the zero-area slivers the solvers leave, which slicers report as bad edges."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bmesh.ops.dissolve_degenerate(bm, dist=0.003, edges=bm.edges[:])
    bmesh.ops.delete(bm, geom=[e for e in bm.edges if e.is_wire], context="EDGES")
    bm.to_mesh(ob.data)
    bm.free()


def clean_copy(source):
    """Copy of the source mesh that boolean solvers accept, with no vertex moved.

    The exported STL has inward-facing triangles under the pole's overhang, and two
    zero-area slivers closing a T-junction on the same edge. A slicer shrugs at both;
    Manifold refuses the whole mesh and Exact leaves open edges.
    """
    bm = bmesh.new()
    bm.from_mesh(source)
    while True:
        slivers = [f for f in bm.faces if f.calc_area() < 1e-7]
        if not slivers:
            break
        face = slivers[0]
        longest = max(face.edges, key=lambda e: e.calc_length())
        lone = next(v for v in face.verts if v not in longest.verts)
        a, b = longest.verts
        fac = (lone.co - a.co).length / (b.co - a.co).length
        _, new_vert = bmesh.utils.edge_split(longest, a, fac)
        new_vert.co = lone.co.copy()
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(PRINT_BODY)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def material(name, rgb, roughness, metallic=0.0, emission=0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = emission
    mat.diffuse_color = (*rgb, 1.0)
    return mat


def layer_lines(mat, pitch=0.07):
    """Faint horizontal ridges, like the print lines in the reference. Display only."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for node in list(nt.nodes):
        if node.type in ("TEX_COORD", "SEPXYZ", "MATH", "BUMP"):
            nt.nodes.remove(node)
    coords, split = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ")
    wave, bump = nt.nodes.new("ShaderNodeMath"), nt.nodes.new("ShaderNodeBump")
    scale = nt.nodes.new("ShaderNodeMath")
    scale.operation, wave.operation = "MULTIPLY", "SINE"
    scale.inputs[1].default_value = 2 * math.pi / pitch
    nt.links.new(coords.outputs["Object"], split.inputs[0])
    nt.links.new(split.outputs["Z"], scale.inputs[0])
    nt.links.new(scale.outputs[0], wave.inputs[0])
    nt.links.new(wave.outputs[0], bump.inputs["Height"])
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.01
    nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    return mat


def build_materials():
    return {
        "white": layer_lines(material("rover_offwhite", (0.86, 0.78, 0.62), 0.58)),
        "groove": material("rover_groove", (0.09, 0.09, 0.09), 0.8),
        "dark": material("rover_darkgrey", (0.035, 0.035, 0.04), 0.55),
        "charcoal": material("rover_charcoal", (0.09, 0.09, 0.095), 0.5),
        "copper": material("rover_copper", (0.62, 0.29, 0.11), 0.42, metallic=0.2),
        "cap": material("rover_cap", (0.86, 0.83, 0.74), 0.45),
        "red": material("rover_lens_red", (0.55, 0.004, 0.004), 0.22, emission=0.15),
        "led_blue": material("led_blue", (0.05, 0.3, 1.0), 0.3, emission=5.0),
        "led_green": material("led_green", (0.1, 0.9, 0.3), 0.3, emission=4.0),
        "led_red": material("led_red", (1.0, 0.08, 0.04), 0.3, emission=4.0),
        "led_white": material("led_white", (0.9, 0.95, 1.0), 0.3, emission=3.0),
        "glass": material("lens_glass", (0.005, 0.005, 0.01), 0.04),
        "rubber": material("car_rubber", (0.016, 0.015, 0.014), 0.82),
        "rim": material("car_rim", (0.06, 0.06, 0.065), 0.36, metallic=0.6),
        "black": material("car_black", (0.012, 0.012, 0.013), 0.5),
        "steel": material("car_steel", (0.72, 0.72, 0.74), 0.24, metallic=1.0),
        "alu": material("car_alu", (0.5, 0.5, 0.52), 0.35, metallic=1.0),
        "label": material("car_label", (0.62, 0.45, 0.14), 0.4),
        "brass": material("hw_brass", (0.72, 0.5, 0.16), 0.32, metallic=1.0),
        "pcb": material("pcb_green", (0.02, 0.16, 0.08), 0.45),
        "buck": material("pcb_blue", (0.02, 0.07, 0.3), 0.45),
        "pack": material("pack_wrap", (0.04, 0.12, 0.28), 0.5),
        "floor": material("stage_floor", (1.0, 1.0, 1.0), 0.9),
    }


# ---------------------------------------------------------------------------
# Body: everything here only removes material
# ---------------------------------------------------------------------------
def mirror(x):
    return X_MAX - x


def groove(bm, p0, p1, n, width=GROOVE_W, depth=GROOVE_D):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    # Reaches 0.2 into the air above the surface, and no further, so it cannot catch
    # anything standing on the deck.
    box(bm, (p0 + p1) / 2 + Vector(n).normalized() * (0.2 - depth) / 2,
        (d.length + width, width, depth + 0.2), u=d, n=n)


def path(bm, points, n, closed=False):
    pts = list(points) + ([points[0]] if closed else [])
    for a, b in zip(pts, pts[1:]):
        groove(bm, a, b, n)


def pocket(bm, centre, u, n, size_u, size_v, depth, radius=0.0):
    n = Vector(n).normalized()
    box(bm, Vector(centre) + n * (0.2 - depth) / 2, (size_u, size_v, depth + 0.2), u=u, n=n, radius=radius)


def screw(bm, p, n):
    n = Vector(n).normalized()
    p = Vector(p)
    cyl(bm, p - n * SCREW_D, p + n * 0.2, SCREW_R, segments=16)
    cyl(bm, p - n * SOCKET_D, p + n * 0.2, SOCKET_R, segments=6)


def wrapped_seams(bm):
    """Seams up each side, over the shoulder and onto the top, all one continuous line."""
    flat_x = 1.0                       # where the deck border line runs
    for y, shoulder_x, top_z, top_x in ((SEAM_Y[0], 1.485, HUMP_Z, 1.8), (SEAM_Y[1], 0.707, DECK_Z, flat_x)):
        for s, side, slope, chamfer in ((False, LEFT, SLOPE_L, CHAMFER_L), (True, RIGHT, SLOPE_R, CHAMFER_R)):
            m = mirror if s else float
            # Stops at x = 1.2 on the bottom chamfer so it never reaches the feet.
            groove(bm, (m(1.2), y, 7.3), (m(0.0), y, SIDE_Z0), chamfer)
            groove(bm, (m(0.0), y, SIDE_Z0), (m(0.0), y, SIDE_Z1), side)
            groove(bm, (m(0.0), y, SIDE_Z1), (m(shoulder_x), y, top_z), slope)
            groove(bm, (m(shoulder_x), y, top_z), (m(top_x), y, top_z), UP)
    groove(bm, (1.8, SEAM_Y[0], HUMP_Z), (mirror(1.8), SEAM_Y[0], HUMP_Z), UP)
    groove(bm, (flat_x, SEAM_Y[1], DECK_Z), (mirror(flat_x), SEAM_Y[1], DECK_Z), UP)


def top_panels(bm):
    # Hump border, cut at the corners like the body's own outline.
    x0, x1, y0, y1, c = 1.8, mirror(1.8), 2.4, 8.2, 0.5
    path(bm, [((x0 + c), y0, HUMP_Z), ((x1 - c), y0, HUMP_Z), (x1, y0 + c, HUMP_Z), (x1, y1 - c, HUMP_Z),
              (x1 - c, y1, HUMP_Z), (x0 + c, y1, HUMP_Z), (x0, y1 - c, HUMP_Z), (x0, y0 + c, HUMP_Z)], UP, closed=True)
    # Deck border.
    x0, x1, y0, y1, c = 1.0, mirror(1.0), 9.9, 18.9, 0.7
    path(bm, [(x0, y0, DECK_Z), (x1, y0, DECK_Z), (x1, y1 - c, DECK_Z), (x1 - c, y1, DECK_Z),
              (x0 + c, y1, DECK_Z), (x0, y1 - c, DECK_Z)], UP, closed=True)
    # Centre line: down the front, over the deck, stopping at the ramp; then across the
    # hump and down the rear as far as the LED window.
    groove(bm, (CX, 9.9, DECK_Z), (CX, 18.9, DECK_Z), UP)
    groove(bm, (CX, 18.9, DECK_Z), (CX, 19.293, DECK_Z), UP)
    groove(bm, (CX, 19.293, DECK_Z), (CX, 20.0, SIDE_Z1), SLOPE_F)
    groove(bm, (CX, 20.0, SIDE_Z1), (CX, 20.0, UNDERSIDE_Z), FRONT)
    groove(bm, (CX, 2.4, HUMP_Z), (CX, 8.2, HUMP_Z), UP)
    groove(bm, (CX, 2.4, HUMP_Z), (CX, 2.1, HUMP_Z), UP)
    groove(bm, (CX, 2.1, HUMP_Z), (CX, 0.0, SIDE_Z1), SLOPE_B)
    groove(bm, (CX, 0.0, SIDE_Z1), (CX, 0.0, LIGHT_Z + WINDOW_H / 2), REAR)
    groove(bm, (CX, 0.0, SEAM_Z), (CX, 0.0, UNDERSIDE_Z), REAR)

    for x, y in HUMP_VENTS:
        pocket(bm, (x, y, HUMP_Z), (1, 0, 0), UP, VENT_SIZE_HUMP[0] + 2 * FIT, VENT_SIZE_HUMP[1] + 2 * FIT, VENT_DEPTH, 0.15)
    for x, y in DECK_VENTS:
        pocket(bm, (x, y, DECK_Z), (1, 0, 0), UP, VENT_SIZE_DECK[0] + 2 * FIT, VENT_SIZE_DECK[1] + 2 * FIT, VENT_DEPTH, 0.15)
    for x, y in TABS:
        pocket(bm, (x, y, HUMP_Z), (1, 0, 0), UP, TAB_SIZE[0] + 2 * FIT, TAB_SIZE[1] + 2 * FIT, TAB_DEPTH)

    # The outer columns of the hump and the front corners are real screws now: see
    # LID_SCREWS. The other heads stay dummies, cut 1.2 mm into the wall.
    hump_rows = [(x, y) for y in (2.62, 7.25) for x in (4.4, 6.55, 7.4, 9.55)]
    hump_rows += [(x, y) for x in (6.55, 7.4) for y in (3.9, 5.9)]
    deck_rows = [(x, y) for y in (10.2, 13.9) for x in (1.4, 3.95, 6.55, 7.4, 10.0, 12.55)]
    deck_rows += [(1.4, 12.05), (12.55, 12.05), (6.55, 12.05), (7.4, 12.05)]
    deck_rows += [(x, 14.55) for x in (1.4, 3.95, 6.55, 7.4, 12.55)]
    deck_rows += [(x, 18.5) for x in (3.95, 6.55, 7.4, 10.0)]
    deck_rows += [(1.4, 16.5), (6.55, 16.5), (7.4, 16.5), (12.55, 16.5)]
    for x, y in hump_rows:
        screw(bm, (x, y, HUMP_Z), UP)
    for x, y in deck_rows:
        screw(bm, (x, y, DECK_Z), UP)


def side_panel(recess, bm, x, n, y0, y1, z0, z1, rows):
    """A recessed plate with a groove round it and screws in `rows` rows up each end."""
    ym, zm = (y0 + y1) / 2, (z0 + z1) / 2
    pocket(recess, (x, ym, zm), FRONT, n, y1 - y0, z1 - z0, 0.05, 0.2)
    path(bm, [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], n, closed=True)
    for y in (y0 + 0.35, y1 - 0.35):
        for k in range(rows):
            screw(bm, (x, y, z0 + 0.35 + (z1 - z0 - 0.7) * k / (rows - 1)), n)


def side_panels(recess, bm):
    z0, z1 = ACCESS_Z0, ACCESS_Z1
    for x, n in ((0.0, LEFT), (X_MAX, RIGHT)):
        side_panel(recess, bm, x, n, ACCESS_Y0, ACCESS_Y1, z0, z1, 3)
        side_panel(recess, bm, x, n, LOUVRE_Y0, LOUVRE_Y1, z0, z1, 2)
        side_panel(recess, bm, x, n, BADGE_Y0, BADGE_Y1, z0, z1, 2)
        for k in range(6):
            z = z0 + 0.5 + 0.4 * k
            groove(bm, (x, LOUVRE_Y0 + 0.75, z), (x, LOUVRE_Y1 - 0.75, z), n, width=0.14, depth=0.15)
        pocket(bm, (x, (BADGE_Y0 + BADGE_Y1) / 2, BADGE_Z), FRONT, n,
               BADGE_SIZE[0] + 2 * FIT, BADGE_SIZE[1] + 2 * FIT, TAB_DEPTH)


def end_faces(bm):
    # A band round both end faces, level with the top of the copper corner plates.
    for y, n in ((0.0, REAR), (LENGTH, FRONT)):
        groove(bm, (1.55, y, SEAM_Z), (mirror(1.55), y, SEAM_Z), n)
        for x in (PLATE_X, mirror(PLATE_X)):
            pocket(bm, (x, y, PLATE_Z), RIGHT, n, PLATE_W + 2 * FIT, PLATE_H + 2 * FIT, PLATE_DEPTH, 0.1)

    # Rear: tail lights, LED window, and a ribbed panel below them.
    for x in (TAIL_X, mirror(TAIL_X)):
        pocket(bm, (x, 0.0, LIGHT_Z), RIGHT, REAR, TAIL_W + 2 * FIT, TAIL_H + 2 * FIT, POCKET_DEPTH, 0.15)
    pocket(bm, (CX, 0.0, LIGHT_Z), RIGHT, REAR, WINDOW_W + 2 * FIT, WINDOW_H + 2 * FIT, POCKET_DEPTH, 0.1)
    for x in (1.95, 4.0, 5.95, 8.0, 9.95, 12.0):
        screw(bm, (x, 0.0, 10.15), REAR)
    for k in range(5):
        z = 7.9 + 0.3 * k
        groove(bm, (4.25, 0.0, z), (mirror(4.25), 0.0, z), REAR, width=0.14, depth=0.12)

    # Front: the slot the camera cable drops into.
    pocket(bm, (CABLE_X, LENGTH, 11.55), RIGHT, FRONT, 0.5, 2.3, 0.3, 0.2)
    for x in (1.95, 4.0, 5.95, 8.0, 12.0):
        screw(bm, (x, LENGTH, 12.6), FRONT)


def pole_details(bm):
    # Below the servo socket only: above Z = 16.7 the walls are 2.6 mm thin.
    y = 17.293
    for p0, p1, n in (((9.442, y, 15.9), (11.042, y, 15.9), FRONT),
                      ((9.442, 15.693, 15.9), (11.042, 15.693, 15.9), REAR),
                      ((9.442, 15.693, 15.9), (9.442, y, 15.9), LEFT),
                      ((11.042, 15.693, 15.9), (11.042, y, 15.9), RIGHT)):
        groove(bm, p0, p1, n)


def paint_faces(mesh, copper_index):
    """Colour the parts of the model that are copper in the reference: feet and collars."""
    eps = 1e-3
    for poly in mesh.polygons:
        cos = [mesh.vertices[i].co for i in poly.vertices]
        foot = all(c.z <= UNDERSIDE_Z + eps for c in cos) and any(c.z < UNDERSIDE_Z - eps for c in cos)
        collar = all(8.88 < c.x < 11.6 and 15.13 < c.y < 17.85 and 14.0 - eps <= c.z <= 14.5 + eps for c in cos)
        rim = all(c.z >= 18.7 - eps for c in cos)
        if foot or collar or rim:
            poly.material_index = copper_index


def plane(a, b, c, inset=0.0):
    """(normal, distance) of the plane through three points, normal pointing out of the body."""
    a, b, c = Vector(a), Vector(b), Vector(c)
    n = (b - a).cross(c - a).normalized()
    if n.dot(Vector((CX, CY, 10.0)) - a) > 0:
        n = -n
    return n, n.dot(a) - inset


def flat(n, p, inset=0.0):
    return n, n.dot(Vector(p)) - inset


def pair(a, b, c, inset=WALL):
    """A plane and its mirror image across the body's centre line."""
    flip = [(mirror(x), y, z) for x, y, z in (a, b, c)]
    return [plane(a, b, c, inset), plane(*flip, inset)]


def cell_planes():
    """The outer faces inset by the wall, as two convex cells.

    Two, because the only concave edge on the hull is where the ramp lands on the deck.
    The numbers are the body's own vertices.
    """
    walls = [flat(LEFT, (0, 0, 0), WALL), flat(RIGHT, (X_MAX, 0, 0), WALL), flat(REAR, (0, 0, 0), WALL),
             flat(FRONT, (0, LENGTH, 0), WALL), flat(-UP, (0, 0, UNDERSIDE_Z), FLOOR)]
    walls += pair((1.5, 0, 7), (1.5, 20, 7), (0, 1.5, 8.5))        # bottom chamfer
    walls += pair((1.5, 0, 13), (0, 1.5, 13), (0, 1.5, 8.5))       # rear corner
    walls += pair((1.5, 20, 13), (0, 18.5, 13), (0, 18.5, 8.5))    # front corner
    walls += pair((0, 1.5, 13), (0, 18.5, 13), (0.707, 1.5, 14))   # shoulder

    rear = walls + [flat(UP, (0, 0, HUMP_Z), WALL), flat(FRONT, (0, RAMP_Y, 0)),
                    plane((1.5, 0, 13), (mirror(1.5), 0, 13), (1.207, 1, 14), WALL),
                    plane((1.485, 8.5, 15.1), (mirror(1.485), 8.5, 15.1), (0.707, 9.5, 14), WALL)]
    rear += pair((0, 1.5, 13), (1.5, 0, 13), (1.207, 1, 14))
    rear += pair((0.707, 1.5, 14), (1.207, 1, 14), (1.485, 2.1, 15.1))

    front = walls + [flat(UP, (0, 0, DECK_Z), WALL), flat(REAR, (0, RAMP_Y - 0.1, 0)),
                     plane((1.5, 20, 13), (mirror(1.5), 20, 13), (1.5, 19.293, 14), WALL)]
    front += pair((0, 18.5, 13), (1.5, 20, 13), (0.707, 18.5, 14))
    return rear, front


def convex_cell(planes):
    """The solid inside every (normal, distance) plane, from the corners where three meet."""
    corners = []
    for (n0, d0), (n1, d1), (n2, d2) in itertools.combinations(planes, 3):
        m = Matrix((n0, n1, n2))
        if abs(m.determinant()) < 1e-6:
            continue
        p = m.inverted() @ Vector((d0, d1, d2))
        # Vectors are single precision: anything tighter throws away real corners.
        if all(n.dot(p) <= d + 1e-4 for n, d in planes):
            corners.append(p)
    bm = bmesh.new()
    for p in corners:
        bm.verts.new(p)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    hull = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    spare = [v for v in hull["geom_unused"] + hull["geom_interior"] if isinstance(v, bmesh.types.BMVert)]
    bmesh.ops.delete(bm, geom=spare, context="VERTS")
    return bm


def carve(ob, keeps):
    """Hollow ob, leaving whatever keeps(bm) puts in the way."""
    cavity = bmesh.new()
    for planes in cell_planes():
        cell = to_object(convex_cell(planes), "_cell", bpy.context.scene.collection)
        keep = bmesh.new()
        keeps(keep)
        subtract(cell, keep)
        mesh = cell.data
        cavity.from_mesh(mesh)
        bpy.data.objects.remove(cell, do_unlink=True)
        bpy.data.meshes.remove(mesh)
    subtract(ob, cavity)


def plan_outline(inset):
    """The body's octagonal plan at the split, inset with mitred corners."""
    pts = [Vector(p) for p in ((1.5, 0), (mirror(1.5), 0), (X_MAX, 1.5), (X_MAX, 18.5),
                               (mirror(1.5), LENGTH), (1.5, LENGTH), (0, 18.5), (0, 1.5))]
    out = []
    for prev, p, nxt in zip(pts[-1:] + pts[:-1], pts, pts[1:] + pts[:1]):
        a, b = (p - prev).normalized(), (nxt - p).normalized()
        n0, n1 = Vector((-a.y, a.x)), Vector((-b.y, b.x))
        out.append(p + (n0 + n1) * inset / (1 + n0.dot(n1)))
    return out


def plan_ring(bm, section):
    """Sweep a closed (inset, z) section round the plan outline."""
    loops = [[bm.verts.new((*p, z)) for p in plan_outline(d)] for d, z in section]
    for k, loop in enumerate(loops):
        nxt = loops[(k + 1) % len(loops)]
        for i in range(len(loop)):
            j = (i + 1) % len(loop)
            bm.faces.new((loop[i], loop[j], nxt[j], nxt[i]))


def bay_rails():
    """Low walls that stop the pack sliding: (lo, hi) corners, as span() takes them."""
    x0, x1, y0, y1 = CX - BAY_W / 2, CX + BAY_W / 2, BAY_Y0, BAY_Y1
    r, z0, z1 = BAY_RAIL, UNDERSIDE_Z - 0.1, BAY_TOP
    return (((x0 - r, y0 + 1.0, z0), (x0, y1 - 1.0, z1)), ((x1, y0 + 1.0, z0), (x1 + r, y1 - 1.0, z1)),
            ((CX - 1.2, y0 - r, z0), (CX + 1.2, y0, z1)), ((CX - 1.2, y1, z0), (CX + 1.2, y1 + r, z1)))


def tub_keeps(bm):
    # A shelf all round the rim, chamfered underneath so it prints without support.
    plan_ring(bm, [(0.1, SPLIT_Z - 0.85), (LAND_D, SPLIT_Z), (LAND_D, SPLIT_Z + 0.5), (0.1, SPLIT_Z + 0.5)])
    for x, y, _ in LID_SCREWS:
        cyl(bm, (x, y, UNDERSIDE_Z - 0.1), (x, y, SPLIT_Z + 0.5), BOSS_R, segments=32)
        wall = 0.6 if x < CX else X_MAX - 0.6
        span(bm, (min(x, wall), y - 0.15, UNDERSIDE_Z - 0.1), (max(x, wall), y + 0.15, SPLIT_Z + 0.5))
    # The tail lights and LED window are deeper than the wall.
    span(bm, (1.7, -0.1, LIGHT_Z - 1.0), (mirror(1.7), POCKET_DEPTH + POCKET_BACKING, LIGHT_Z + 1.0))
    # So are the louvres and corner plates, near enough: they would leave 1 mm.
    t = 0.4
    for x0, x1 in ((-0.1, t), (mirror(t), X_MAX + 0.1)):
        span(bm, (x0, LOUVRE_Y0, ACCESS_Z0), (x1, LOUVRE_Y1, ACCESS_Z1))
    for y0, y1 in ((-0.1, t), (LENGTH - t, LENGTH + 0.1)):
        for x in (PLATE_X, mirror(PLATE_X)):
            span(bm, (x - PLATE_W / 2 - 0.1, y0, PLATE_Z - PLATE_H / 2 - 0.1),
                 (x + PLATE_W / 2 + 0.1, y1, PLATE_Z + PLATE_H / 2 + 0.1))
    for lo, hi in bay_rails():
        span(bm, lo, hi)
    for x, y in TRAY_POSTS:
        cyl(bm, (x, y, UNDERSIDE_Z - 0.1), (x, y, TRAY_Z), POST_R, segments=24)


def lid_keeps(bm):
    # A band inside the rim for the tub's lip to nest in, which is what locates the lid.
    inner = LIP_D0 - FIT_LIP
    plan_ring(bm, [(0.1, SPLIT_Z - 0.5), (inner, SPLIT_Z - 0.5), (inner, LIP_TOP + 0.05), (0.1, LIP_TOP + 0.05 + inner - 0.1)])
    for x, y, top in LID_SCREWS:
        cyl(bm, (x, y, SPLIT_Z - 0.5), (x, y, top + 0.1), PILLAR_R, segments=32)
    # A doubler under the pole, which would otherwise carry the camera on a 2.5 mm deck.
    span(bm, (8.4, 14.7, 13.2), (12.1, 18.3, DECK_Z + 0.1))
    for vents, size, z in ((HUMP_VENTS, VENT_SIZE_HUMP, HUMP_Z), (DECK_VENTS, VENT_SIZE_DECK, DECK_Z)):
        for x, y in vents:
            w, h = size[0] / 2 + 0.25, size[1] / 2 + 0.25
            span(bm, (x - w, y - h, z - VENT_DEPTH - POCKET_BACKING), (x + w, y + h, z + 0.1))


def tub_cuts():
    bm = bmesh.new()
    for x, y, _ in LID_SCREWS:
        cyl(bm, (x, y, SPLIT_Z + 0.1), (x, y, SPLIT_Z - INSERT_D), INSERT_R, segments=24)
        cyl(bm, (x, y, SPLIT_Z), (x, y, TIP_Z), TIP_R, segments=24)
    for x, y in TRAY_POSTS:
        cyl(bm, (x, y, TRAY_Z + 0.1), (x, y, TRAY_Z - POST_HOLE_D), POST_HOLE_R, segments=16)
    floor = (UNDERSIDE_Z - 0.2, UNDERSIDE_Z + FLOOR + 0.2)
    for y in STRAP_YS:
        for x in (CX - STRAP_X, CX + STRAP_X):
            box(bm, (x, y, sum(floor) / 2), (STRAP_L, STRAP_W, floor[1] - floor[0]), u=FRONT, radius=0.12)
    x0, y0, x1, y1 = FLOOR_SLOT
    box(bm, ((x0 + x1) / 2, (y0 + y1) / 2, sum(floor) / 2), (x1 - x0, y1 - y0, floor[1] - floor[0]), radius=0.3)
    # A second way in: a wire through here stays put when the lid lifts.
    pocket(bm, (CABLE_X, LENGTH, 11.55), RIGHT, FRONT, 0.5, 2.3, 1.0, 0.2)
    return bm


def lid_cuts():
    bm = bmesh.new()
    for x, y, top in LID_SCREWS:
        cyl(bm, (x, y, SPLIT_Z - 0.1), (x, y, top - HEAD_D + 0.05), CLEAR_R, segments=24)
    # The vents breathe: a window under each one, leaving a ledge for its insert.
    for vents, size, z in ((HUMP_VENTS, VENT_SIZE_HUMP, HUMP_Z), (DECK_VENTS, VENT_SIZE_DECK, DECK_Z)):
        for x, y in vents:
            box(bm, (x, y, z - 0.5), (size[0] - 0.4, size[1] - 0.4, 0.8), radius=0.1)
    half = POLE_SIZE / 2 - POLE_WALL
    span(bm, (POLE_X - half, POLE_Y - half, SPLIT_Z + 0.1), (POLE_X + half, POLE_Y + half, 16.8))
    span(bm, (POLE_X - POLE_ENTRY_W / 2, 15.5, POLE_ENTRY_Z0), (POLE_X + POLE_ENTRY_W / 2, POLE_Y, POLE_ENTRY_Z1))
    return bm


def counterbores():
    bm = bmesh.new()
    for x, y, top in LID_SCREWS:
        cyl(bm, (x, y, top - HEAD_D), (x, y, top + 0.2), HEAD_R, segments=32)
    return bm


def split(ob):
    """Cut ob at SPLIT_Z into the tub it stays as, and a new lid."""
    lid = ob.copy()
    lid.data = ob.data.copy()
    ob.users_collection[0].objects.link(lid)
    ob.name, ob.data.name, lid.name, lid.data.name = PRINT_TUB, PRINT_TUB, PRINT_LID, PRINT_LID
    above, below = bmesh.new(), bmesh.new()
    span(above, (-5, -5, SPLIT_Z), (20, 25, 30))
    span(below, (-5, -5, 0), (20, 25, SPLIT_Z))
    subtract(ob, above)
    subtract(lid, below)
    return ob, lid


def build_body(body, mats):
    source = bpy.data.objects[SOURCE]
    mesh = clean_copy(source.data)
    mesh.materials.append(mats["white"])
    mesh.materials.append(mats["copper"])
    paint_faces(mesh, 1)
    ob = bpy.data.objects.new(PRINT_BODY, mesh)
    body.objects.link(ob)

    recess, detail = bmesh.new(), bmesh.new()
    wrapped_seams(detail)
    top_panels(detail)
    side_panels(recess, detail)
    end_faces(detail)
    pole_details(detail)
    subtract(ob, recess)
    subtract(ob, detail, mats["groove"])

    tub, lid = split(ob)
    carve(tub, tub_keeps)
    carve(lid, lid_keeps)

    # The lip stands on the tub, so both halves print with their visible edge clean.
    lip = bmesh.new()
    plan_ring(lip, [(LIP_D0, SPLIT_Z - 0.1), (LIP_D1, SPLIT_Z - 0.1), (LIP_D1, LIP_TOP),
                    (LIP_D0 + 0.1, LIP_TOP), (LIP_D0, LIP_TOP - 0.1)])
    unite(tub, lip)
    subtract(tub, tub_cuts())
    subtract(lid, lid_cuts())
    subtract(lid, counterbores(), mats["groove"])
    tidy(tub)
    tidy(lid)
    return tub, lid


# ---------------------------------------------------------------------------
# Inserts: every one finishes below the surface of its pocket
# ---------------------------------------------------------------------------
def build_vent(name, x, y, z, size, coll, mats):
    bm = bmesh.new()
    box(bm, (x, y, z - 0.02 - (VENT_DEPTH - 0.02) / 2), (size[0], size[1], VENT_DEPTH - 0.02), radius=0.15)
    vent = to_object(bm, name, coll, mats["charcoal"])
    bm = bmesh.new()
    pitch = size[0] / (VENT_RIBS + 1)
    for k in range(VENT_RIBS):
        box(bm, (x - size[0] / 2 + pitch * (k + 1), y, z - 0.15), (pitch * 0.52, size[1] - 0.45, 0.5))
    subtract(vent, bm, mats["black"])


def build_inserts(coll, not_printed, mats):
    k = 1
    for x, y in HUMP_VENTS:
        build_vent(f"vent_{k}", x, y, HUMP_Z, VENT_SIZE_HUMP, coll, mats)
        k += 1
    for x, y in DECK_VENTS:
        build_vent(f"vent_{k}", x, y, DECK_Z, VENT_SIZE_DECK, coll, mats)
        k += 1
    for k, (x, y) in enumerate(TABS, 1):
        bm = bmesh.new()
        h = TAB_DEPTH - 0.02
        box(bm, (x, y, HUMP_Z - 0.02 - h / 2), (*TAB_SIZE, h), chamfer=0.02)
        to_object(bm, f"tab_{k}", coll, mats["copper"])

    for tag, x, n in (("L", 0.0, LEFT), ("R", X_MAX, RIGHT)):
        bm = bmesh.new()
        h = TAB_DEPTH - 0.02
        box(bm, (x - n.x * (0.02 + h / 2), (BADGE_Y0 + BADGE_Y1) / 2, BADGE_Z), (*BADGE_SIZE, h),
            u=FRONT, n=n, chamfer=0.02)
        to_object(bm, f"side_badge_{tag}", coll, mats["copper"])

    for tag, x in (("L", TAIL_X), ("R", mirror(TAIL_X))):
        bm = bmesh.new()
        d = POCKET_DEPTH - 0.02
        box(bm, (x, 0.02 + d / 2, LIGHT_Z), (TAIL_W, TAIL_H, d), n=FRONT, radius=0.15)
        housing = to_object(bm, f"tail_housing_{tag}", coll, mats["dark"])
        bm = bmesh.new()
        for dz in (-0.38, 0.38):
            box(bm, (x, 0.02, LIGHT_Z + dz), (TAIL_W - 0.5, 0.56, 0.2), n=FRONT, radius=0.06)
        subtract(housing, bm, mats["black"])
        bm = bmesh.new()
        for dz in (-0.38, 0.38):
            box(bm, (x, 0.09, LIGHT_Z + dz), (TAIL_W - 0.55, 0.51, 0.1), n=FRONT, radius=0.05)
        to_object(bm, f"tail_lens_{tag}", coll, mats["red"])

    bm = bmesh.new()
    d = POCKET_DEPTH - 0.08
    box(bm, (CX, 0.08 + d / 2, LIGHT_Z), (WINDOW_W, WINDOW_H, d), n=FRONT, radius=0.1)
    to_object(bm, "led_window", coll, mats["dark"])
    for k, (key, x, z) in enumerate((("led_blue", -1.7, 0.2), ("led_blue", -1.2, 0.2), ("led_green", -0.5, 0.2),
                                     ("led_red", 0.3, 0.2), ("led_blue", 1.2, 0.2), ("led_white", -1.2, -0.25),
                                     ("led_green", 0.3, -0.25), ("led_red", 1.7, -0.25)), 1):
        bm = bmesh.new()
        box(bm, (CX + x, 0.06, LIGHT_Z + z), (0.3, 0.2, 0.05), n=FRONT)
        to_object(bm, f"led_{k}", not_printed, mats[key])

    for y, tag, n in ((PLATE_DEPTH, "R", REAR), (LENGTH - PLATE_DEPTH, "F", FRONT)):
        for x, side in ((PLATE_X, "L"), (mirror(PLATE_X), "R")):
            bm = bmesh.new()
            d = PLATE_DEPTH - 0.02
            box(bm, (x, y + n.y * d / 2, PLATE_Z), (PLATE_W, PLATE_H, d), u=RIGHT, n=n, radius=0.1)
            plate = to_object(bm, f"corner_plate_{tag}{side}", coll, mats["copper"])
            bm = bmesh.new()
            face_y = y + n.y * d
            for z in (PLATE_Z - 0.42, PLATE_Z + 0.42):
                cyl(bm, (x, face_y + n.y * 0.05, z), (x, face_y - n.y * 0.06, z), 0.17, segments=20)
            subtract(plate, bm, mats["dark"])


def build_tray(coll, mats):
    """Printed separately: a hole grid for zip ties or standoffs, and four M3 fixings."""
    y = (TRAY_Y0 + TRAY_Y1) / 2
    bm = bmesh.new()
    box(bm, (CX, y, TRAY_Z + TRAY_T / 2), (TRAY_W, TRAY_Y1 - TRAY_Y0, TRAY_T), radius=0.3)
    tray = to_object(bm, "rover_electronics_tray", coll, mats["dark"])
    holes = bmesh.new()
    z0, z1 = TRAY_Z - 0.1, TRAY_Z + TRAY_T + 0.1
    for i in range(-3, 4):
        for j in range(-2, 3):
            cyl(holes, (CX + i, y + j, z0), (CX + i, y + j, z1), 0.17, segments=16)
    for px, py in TRAY_POSTS:
        cyl(holes, (px, py, z0), (px, py, z1), CLEAR_R, segments=16)
    subtract(tray, holes)


def build_internals(coll, mats):
    """What the bays are for, to prove the fit. Sizes are typical, not bought parts."""
    pack_y, bottom = (BAY_Y0 + BAY_Y1) / 2, UNDERSIDE_Z + FLOOR
    bm = bmesh.new()
    box(bm, (CX, pack_y, bottom + 0.9), (3.5, 11.0, 1.8), radius=0.2)
    to_object(bm, "preview_battery_2S_2200", coll, mats["pack"])

    deck = TRAY_Z + TRAY_T
    y = (TRAY_Y0 + TRAY_Y1) / 2
    pcb, buck, metal = bmesh.new(), bmesh.new(), bmesh.new()
    box(pcb, (CX - 1.7, y, deck + 0.9), (2.8, 5.5, 0.16))           # ESP32 devkit on headers
    box(metal, (CX - 1.7, y + 1.6, deck + 1.05), (1.6, 1.8, 0.14))
    for dy in (-1.5, 1.3):                                          # motor drivers
        box(pcb, (CX + 2.0, y + dy, deck + 0.3), (3.0, 2.0, 0.16))
    for dx in (-2.3, 0.0, 2.3):                                     # the three bucks, under the tray
        box(buck, (CX + dx, y, bottom + 0.7), (2.1, 4.3, 1.4))
    to_object(pcb, "preview_boards", coll, mats["pcb"])
    to_object(buck, "preview_bucks", coll, mats["buck"])
    to_object(metal, "preview_esp_can", coll, mats["alu"])


def build_hardware(coll, mats):
    """The eight M3 screws and their inserts, placed. Not printed: these are bought."""
    screws, inserts = bmesh.new(), bmesh.new()
    for x, y, top in LID_SCREWS:
        seat = top - HEAD_D
        length = 1.2 if top == DECK_Z else 2.5
        cyl(screws, (x, y, seat), (x, y, seat + 0.3), 0.275, segments=24)
        cyl(screws, (x, y, seat), (x, y, seat - length), 0.15, segments=16)
        cyl(inserts, (x, y, SPLIT_Z), (x, y, SPLIT_Z - INSERT_D + 0.1), INSERT_R, segments=24)
    to_object(screws, "hw_lid_screws", coll, mats["black"])
    to_object(inserts, "hw_heat_set_inserts", coll, mats["brass"])


# ---------------------------------------------------------------------------
# Fender arms
# ---------------------------------------------------------------------------
def mitred_outline(points, half_width):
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


def filleted(points, radius, steps=8):
    """Polyline with its inner corners rounded."""
    pts = [Vector(p) for p in points]
    out = [pts[0]]
    for a, p, b in zip(pts, pts[1:], pts[2:]):
        t = min(radius, (a - p).length * 0.45, (b - p).length * 0.45)
        p0, p1 = p + (a - p).normalized() * t, p + (b - p).normalized() * t
        for k in range(steps + 1):
            u = k / steps
            out.append(p0.lerp(p, u).lerp(p.lerp(p1, u), u))
    out.append(pts[-1])
    return out


def build_fenders(coll, mats):
    for side, x0, x1, block_x0, block_x1 in (("L", -FENDER_T, 0.0, 0.0, 1.5),
                                             ("R", X_MAX, X_MAX + FENDER_T, X_MAX - 1.5, X_MAX)):
        cap_x = x0 if side == "L" else x1
        out = -1 if side == "L" else 1
        for end, e in (("F", 1), ("R", -1)):
            name = f"arm_{end}{side}"
            outline = mitred_outline(filleted([(CY + e * dy, z) for dy, z in ARM_PATH], 1.1), FENDER_BAR / 2)
            bm = bmesh.new()
            near = [bm.verts.new((x0, y, z)) for y, z in outline]
            far = [bm.verts.new((x1, y, z)) for y, z in outline]
            bm.faces.new(near)
            bm.faces.new(far[::-1])
            for i in range(len(outline)):
                j = (i + 1) % len(outline)
                bm.faces.new((near[i], near[j], far[j], far[i]))
            py, pz = CY + e * ARM_PATH[0][0], ARM_PATH[0][1]
            arm = to_object(bm, name, coll, mats["charcoal"])
            boss = bmesh.new()
            cyl(boss, (x0, py, pz), (x1, py, pz), 0.72)
            unite(arm, boss)
            hole = bmesh.new()
            cyl(hole, (x0 - 0.1, py, pz), (x1 + 0.1, py, pz), 0.17, segments=16)
            subtract(arm, hole, mats["dark"])

            bm = bmesh.new()
            cyl(bm, (cap_x, py, pz), (cap_x + out * 0.14, py, pz), 0.52, segments=32)
            cap = to_object(bm, f"pivot_cap_{end}{side}", coll, mats["cap"])
            bm = bmesh.new()
            cyl(bm, (cap_x + out * 0.2, py, pz), (cap_x - out * 0.1, py, pz), 0.17, segments=16)
            subtract(cap, bm, mats["dark"])

        # Copper block from the foot out to the pivots, as in the reference.
        bm = bmesh.new()
        span(bm, (block_x0, CY - 2.2, 4.8), (block_x1, CY + 2.2, 6.6), chamfer=0.06)
        to_object(bm, f"pivot_block_{side}", coll, mats["copper"])


# ---------------------------------------------------------------------------
# Wheels
# ---------------------------------------------------------------------------
def lug_mesh(tangential, axial, height):
    return box_mesh((tangential, axial, height), chamfer=0.05)


def tyre_mesh():
    bm = bmesh.new()
    revolve(bm, [(1.75, -1.15), (2.15, -1.27), (2.5, -1.27), (2.68, -1.08), (2.77, -0.75),
                 (2.77, 0.75), (2.68, 1.08), (2.5, 1.27), (2.15, 1.27), (1.75, 1.15)])
    block = lug_mesh(0.66, 0.98, 0.42)
    shoulder = lug_mesh(0.5, 0.42, 0.62)
    centre = lug_mesh(0.42, 0.3, 0.3)
    count = 20
    for k in range(count):
        for row in (-1, 1):
            a = 2 * math.pi * (k + (0.5 if row > 0 else 0.0)) / count
            radial = Vector((0, math.cos(a), math.sin(a)))
            tangent = Vector((0, -math.sin(a), math.cos(a)))
            axis = Vector((1, 0, 0))
            skew = math.radians(20) * row
            t2 = tangent * math.cos(skew) - axis * math.sin(skew)
            stamp(bm, block, frame(axis * row * 0.62 + radial * (TYRE_R - 0.21), t2, radial))
            stamp(bm, shoulder, frame(axis * row * 1.1 + radial * (TYRE_R - 0.34), tangent, radial))
            a2 = a + math.pi / count
            r2 = Vector((0, math.cos(a2), math.sin(a2)))
            t3 = Vector((0, -math.sin(a2), math.cos(a2)))
            stamp(bm, centre, frame(axis * row * 0.12 + r2 * (TYRE_R - 0.16), t3, r2))
    for mesh in (block, shoulder, centre):
        bpy.data.meshes.remove(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("wheel_tyre")
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def rim_mesh():
    """Six-spoke beadlock rim, outer face toward +X."""
    bm = bmesh.new()
    revolve(bm, [(1.5, -1.1), (1.98, -1.1), (1.98, -0.92), (1.76, -0.84), (1.76, 0.86),
                 (2.02, 0.98), (2.02, 1.24), (1.8, 1.24), (1.62, 1.04), (1.5, 0.8)], smooth=False)
    cyl(bm, (0.5, 0, 0), (1.05, 0, 0), 0.62, segments=32, radius2=0.5)
    spoke = box_mesh((1.3, 0.56, 0.3), chamfer=0.06)
    for k in range(6):
        a = 2 * math.pi * k / 6
        radial = Vector((0, math.cos(a), math.sin(a)))
        stamp(bm, spoke, frame(Vector((0.86, 0, 0)) + radial * 1.08, radial, (1, 0, 0)))
    bpy.data.meshes.remove(spoke)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("wheel_rim")
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def hardware_mesh():
    """Wheel nut, brake disc and the beadlock bolts."""
    bm = bmesh.new()
    cyl(bm, (0.95, 0, 0), (1.2, 0, 0), 0.32, segments=6)
    cyl(bm, (-0.2, 0, 0), (-0.05, 0, 0), 1.45, segments=48)
    for k in range(12):
        a = 2 * math.pi * k / 12
        c = Vector((1.24, 1.91 * math.cos(a), 1.91 * math.sin(a)))
        cyl(bm, c - Vector((0.03, 0, 0)), c + Vector((0.05, 0, 0)), 0.06, segments=6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("wheel_hardware")
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def build_wheels(coll, mats):
    parts = ((tyre_mesh(), mats["rubber"]), (rim_mesh(), mats["rim"]), (hardware_mesh(), mats["black"]))
    for tag, x, y in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F), ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        for mesh, mat in parts:
            if not mesh.materials:
                mesh.materials.append(mat)
            ob = bpy.data.objects.new(f"{mesh.name}_{tag}", mesh)
            coll.objects.link(ob)
            ob.location = (CX + x * TRACK_HALF, y, AXLE_Z)
            if x < 0:
                ob.rotation_euler = (0, 0, math.pi)


# ---------------------------------------------------------------------------
# Chassis
# ---------------------------------------------------------------------------
def spring(name, p0, p1, radius, coll, mat, turns=8):
    p0, p1 = Vector(p0), Vector(p1)
    axis = (p1 - p0).normalized()
    u = axis.orthogonal().normalized()
    v = axis.cross(u)
    steps = turns * 18
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.052
    curve.bevel_resolution = 2
    spline = curve.splines.new("POLY")
    spline.points.add(steps)
    for k in range(steps + 1):
        t = k / steps
        a = 2 * math.pi * turns * t
        p = p0.lerp(p1, t) + (u * math.cos(a) + v * math.sin(a)) * radius
        spline.points[k].co = (*p, 1.0)
    curve.materials.append(mat)
    ob = bpy.data.objects.new(name, curve)
    coll.objects.link(ob)


def build_chassis(coll, mats):
    black, steel, rod_ends = bmesh.new(), bmesh.new(), bmesh.new()
    copper, alu, label = bmesh.new(), bmesh.new(), bmesh.new()

    # Side rails, with lightening windows.
    profile = [(-0.6, 2.6), (1.2, 1.7), (5.0, 1.5), (15.0, 1.5), (18.8, 1.7), (20.6, 2.6),
               (20.6, 3.4), (18.6, 3.75), (1.4, 3.75), (-0.6, 3.4)]
    for tag, x in (("L", CX - 2.5), ("R", CX + 2.5)):
        bm = bmesh.new()
        near = [bm.verts.new((x - 0.15, y, z)) for y, z in profile]
        far = [bm.verts.new((x + 0.15, y, z)) for y, z in profile]
        bm.faces.new(near)
        bm.faces.new(far[::-1])
        for i in range(len(profile)):
            j = (i + 1) % len(profile)
            bm.faces.new((near[i], near[j], far[j], far[i]))
        rail = to_object(bm, f"rail_{tag}", coll, mats["black"])
        bm = bmesh.new()
        for y0, y1 in ((3.0, 5.6), (6.2, 9.0), (11.0, 13.8), (14.4, 17.0)):
            box(bm, (x, (y0 + y1) / 2, 2.6), (y1 - y0, 0.95, 0.6), u=FRONT, n=RIGHT, radius=0.22)
        subtract(rail, bm, mats["black"])

    # The plate the body's feet land on: its top is exactly at their undersides.
    box(black, (CX, CY, FOOT_Z - 0.15), (X_MAX - 2.4, 8.6, 0.3), radius=0.8)
    box(black, (CX, CY, 1.45), (5.6, 12.4, 0.3), radius=0.6)

    # Shock towers, kept under the body's underside at Z = 7.
    for y in (4.4, 15.6):
        verts = [(-3.7, 6.5), (3.7, 6.5), (2.7, 3.7), (-2.7, 3.7)]
        bm = bmesh.new()
        near = [bm.verts.new((CX + x, y - 0.15, z)) for x, z in verts]
        far = [bm.verts.new((CX + x, y + 0.15, z)) for x, z in verts]
        bm.faces.new(near)
        bm.faces.new(far[::-1])
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new((near[i], near[j], far[j], far[i]))
        tower = to_object(bm, f"shock_tower_{'F' if y > CY else 'R'}", coll, mats["black"])
        bm = bmesh.new()
        for sx in (-1, 1):
            cyl(bm, (CX + sx * 1.2, y - 0.3, 5.3), (CX + sx * 1.2, y + 0.3, 5.3), 0.55, segments=24)
        subtract(tower, bm, mats["black"])

    # Gearbox, motor with a finned heatsink, ESC and battery in the space under the body.
    box(black, (CX, CY - 0.6, 2.75), (3.0, 3.4, 2.0), chamfer=0.12)
    motor_x = CX + 0.85
    cyl(alu, (motor_x, CY + 1.1, 2.75), (motor_x, CY + 4.0, 2.75), 1.14, segments=32)
    for k in range(9):
        y = CY + 1.25 + k * 0.32
        cyl(alu, (motor_x, y, 2.75), (motor_x, y + 0.13, 2.75), 1.32, segments=32)
    box(black, (CX + 0.6, CY - 1.9, 4.85), (5.6, 2.9, 1.65), chamfer=0.1)
    box(label, (CX + 0.6, CY - 1.9, 5.68), (4.2, 1.9, 0.02))
    box(black, (CX - 0.2, CY + 2.0, 4.65), (4.0, 2.7, 1.2), chamfer=0.08)
    for k in range(7):
        x = CX - 1.5 + k * 0.44
        box(alu, (x, CY + 2.0, 5.42), (0.22, 2.3, 0.36))

    # Axles, hubs, knuckles.
    for tag, y in (("F", AXLE_F), ("R", AXLE_R)):
        toward = -1 if y > CY else 1
        cyl(black, (CX - 5.0, y, AXLE_Z), (CX + 5.0, y, AXLE_Z), 0.42, segments=24)
        ball(black, (CX, y, AXLE_Z), 1.08, (1.0, 1.0, 0.98))
        cyl(black, (CX, y + toward * 0.9, AXLE_Z), (CX, y + toward * 1.25, AXLE_Z), 0.55, segments=24)
        for k in range(8):
            a = 2 * math.pi * k / 8
            cyl(steel, (CX + 0.8 * math.cos(a), y - toward * 1.1, AXLE_Z + 0.8 * math.sin(a)),
                (CX + 0.8 * math.cos(a), y - toward * 0.98, AXLE_Z + 0.8 * math.sin(a)), 0.07, segments=6)
        for sx in (-1, 1):
            box(black, (CX + sx * 5.0, y, AXLE_Z), (0.8, 1.1, 1.5), chamfer=0.12)
            cyl(steel, (CX + sx * 5.2, y, AXLE_Z), (CX + sx * TRACK_HALF, y, AXLE_Z), 0.2, segments=16)
            # Four links back to the chassis, with rod ends.
            rod(steel, (CX + sx * 3.1, y + toward * 0.5, 2.3), (CX + sx * 2.5, CY - toward * 3.0, 2.2),
                0.11, 0.2, rod_ends)
            rod(steel, (CX + sx * 1.2, y + toward * 0.5, 3.75), (CX + sx * 2.3, CY - toward * 3.4, 3.55),
                0.09, 0.17, rod_ends)
            # Coil-over shock from axle to tower.
            top = Vector((CX + sx * 3.1, 4.4 if toward > 0 else 15.6, 6.15))
            bottom = Vector((CX + sx * 3.75, y + toward * 0.75, 3.15))
            mid = bottom.lerp(top, 0.62)
            cyl(black, bottom, mid, 0.28, segments=16)
            cyl(steel, mid, top, 0.1, segments=12)
            ball(rod_ends, top, 0.2)
            ball(rod_ends, bottom, 0.2)
            cyl(copper, bottom.lerp(top, 0.14), bottom.lerp(top, 0.19), 0.47, segments=20)
            cyl(copper, bottom.lerp(top, 0.86), bottom.lerp(top, 0.91), 0.47, segments=20)
            spring(f"spring_{tag}{'L' if sx < 0 else 'R'}", bottom.lerp(top, 0.19), bottom.lerp(top, 0.86),
                   0.41, coll, mats["steel"])
        # Drive shaft from the gearbox.
        end = Vector((CX, y + toward * 1.25, AXLE_Z))
        start = Vector((CX - 1.0, CY + 1.1, 2.75)) if toward < 0 else Vector((CX, CY - 2.3, 2.75))
        rod(steel, start, end, 0.14, 0.26, rod_ends)

    # Steering: servo on the front axle, horn, drag link and tie rod.
    sy = AXLE_F + 1.3
    box(black, (CX + 0.8, sy, 4.9), (2.3, 1.2, 2.2), chamfer=0.07)
    box(label, (CX + 0.8, sy + 0.61, 4.9), (1.5, 0.9, 0.02), n=FRONT)
    cyl(black, (CX + 1.5, sy + 0.6, 5.25), (CX + 1.5, sy + 0.82, 5.25), 0.34, segments=24)
    box(black, (CX + 1.5, sy + 0.88, 4.3), (0.42, 2.1, 0.14), u=RIGHT, n=FRONT, chamfer=0.03)
    rod(steel, (CX + 1.5, sy + 0.92, 3.4), (CX + 4.6, AXLE_F + 1.25, 2.75), 0.09, 0.18, rod_ends)
    rod(steel, (CX - 4.7, AXLE_F + 1.25, 2.6), (CX + 4.7, AXLE_F + 1.25, 2.6), 0.13, 0.2, rod_ends)
    for sx in (-1, 1):
        box(black, (CX + sx * 4.75, AXLE_F + 0.62, 2.65), (0.34, 1.35, 0.28), chamfer=0.04)

    # Bumpers with the car's LED lights.
    lights = bmesh.new()
    leds = {"led_white": bmesh.new(), "led_blue": bmesh.new()}
    for tag, y0, y1, e in (("F", 21.1, CAR_LENGTH - 2.0, 1), ("R", -2.0, -1.1, -1)):
        ym = (y0 + y1) / 2
        box(black, (CX, ym, 2.75), (7.6, y1 - y0, 1.05), radius=0.3)
        for x in (-2.0, 2.0):
            rod(black, (CX + x, ym, 2.75), (CX + x * 1.2, 20.3 if e > 0 else -0.3, 2.95), 0.16)
        face = y1 if e > 0 else y0
        for x in (-2.9, 2.9):
            cyl(lights, (CX + x, face, 2.75), (CX + x, face + e * 0.1, 2.75), 0.36, segments=24)
            cyl(leds["led_white"], (CX + x, face + e * 0.1, 2.75), (CX + x, face + e * 0.14, 2.75), 0.26, segments=24)
        for x in (-1.2, 1.2):
            cyl(lights, (CX + x, face, 2.75), (CX + x, face + e * 0.08, 2.75), 0.24, segments=16)
            cyl(leds["led_blue"], (CX + x, face + e * 0.08, 2.75), (CX + x, face + e * 0.12, 2.75), 0.15, segments=16)

    to_object(black, "chassis_black", coll, mats["black"])
    to_object(steel, "chassis_steel", coll, mats["steel"])
    to_object(rod_ends, "chassis_rod_ends", coll, mats["black"])
    to_object(copper, "chassis_copper", coll, mats["copper"])
    to_object(alu, "chassis_aluminium", coll, mats["alu"])
    to_object(label, "chassis_labels", coll, mats["label"])
    to_object(lights, "bumper_light_housings", coll, mats["alu"])
    for key, bm in leds.items():
        to_object(bm, f"bumper_{key}", coll, mats[key])


def build_preview_head(coll, mats):
    """Servo and camera head on the pole's socket. A look-alike, not a designed part."""
    x, y = CABLE_X, 16.0
    charcoal, white, copper = bmesh.new(), bmesh.new(), bmesh.new()
    span(charcoal, (9.72, 14.97, 16.72), (10.76, 17.01, 19.1))
    box(copper, (x, y, 19.2), (2.0, 2.0, 0.22), chamfer=0.04)
    box(charcoal, (x, y, 19.4), (3.2, 1.9, 0.22), chamfer=0.03)
    tilt_z = 20.6
    for s in (-1, 1):
        box(charcoal, (x + s * 1.5, y, 20.0), (0.22, 1.7, 1.25), chamfer=0.03)
        cyl(charcoal, (x + s * 1.38, y, tilt_z), (x + s * 1.66, y, tilt_z), 0.85, segments=32)
    box(charcoal, (x + 1.95, y - 0.1, 20.4), (0.75, 1.3, 1.7), chamfer=0.1)
    cyl(charcoal, (x + 2.3, y, tilt_z), (x + 2.5, y, tilt_z), 0.42, segments=24)
    box(white, (x, y, tilt_z), (2.5, 2.4, 2.0), chamfer=0.18)
    for dx, dz in ((-0.95, 0.72), (0.95, 0.72), (-0.95, -0.72), (0.95, -0.72)):
        cyl(charcoal, (x + dx, y + 1.19, tilt_z + dz), (x + dx, y + 1.22, tilt_z + dz), 0.07, segments=8)
    cyl(charcoal, (x, y + 1.15, tilt_z + 0.05), (x, y + 1.42, tilt_z + 0.05), 0.82, segments=48)
    glass = bmesh.new()
    cyl(glass, (x, y + 1.3, tilt_z + 0.05), (x, y + 1.44, tilt_z + 0.05), 0.56, segments=48)
    to_object(charcoal, "head_dark", coll, mats["charcoal"])
    to_object(white, "head_shell", coll, mats["white"])
    to_object(copper, "head_pan_ring", coll, mats["copper"])
    to_object(glass, "head_lens", coll, mats["glass"])

    pts = [(x + 2.1, y - 0.7, 19.7), (x + 2.2, y - 0.9, 18.2), (x + 1.2, 14.4, 17.0),
           (POLE_X + 0.5, 15.0, 16.45), (POLE_X, 15.5, 16.24), (POLE_X, 16.1, 16.2),
           (POLE_X, POLE_Y, 15.6), (POLE_X, POLE_Y, 14.2), (POLE_X, POLE_Y, 13.0),
           (POLE_X + 0.1, 16.0, 11.4), (POLE_X - 0.4, 15.6, 10.4)]
    curve = bpy.data.curves.new("camera_cable", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.11
    curve.bevel_resolution = 3
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(pts) - 1)
    for bp, p in zip(spline.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    curve.materials.append(mats["rubber"])
    coll.objects.link(bpy.data.objects.new("camera_cable", curve))


# ---------------------------------------------------------------------------
# Stage
# ---------------------------------------------------------------------------
def setup_stage(stage, mats):
    scene = bpy.context.scene
    for name in ("Light", "Camera"):     # the file's defaults sit inside the car at this scale
        ob = bpy.data.objects.get(name)
        if ob:
            ob.hide_render = True
            ob.hide_set(True)

    bm = bmesh.new()
    box(bm, (CX, CY, -0.05), (600.0, 600.0, 0.1))
    floor = to_object(bm, "floor", stage, mats["floor"])
    floor.is_shadow_catcher = True

    ring = [(f"ring_{az}", 0.4, 60, (62, 0, az)) for az in (45, 135, 225, 315)]
    for name, energy, angle, rot in [("key", 0.25, 60, (20, 0, 200))] + ring:
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        stage.objects.link(sun)
        sun.data.energy = energy
        sun.data.angle = math.radians(angle)
        sun.rotation_euler = [math.radians(a) for a in rot]

    cam = bpy.data.objects.new("preview_cam", bpy.data.cameras.new("preview_cam"))
    stage.objects.link(cam)
    cam.data.lens = 85
    cam.data.clip_start, cam.data.clip_end = 0.5, 2000.0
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
    bg.inputs["Strength"].default_value = 0.62
    scene.render.film_transparent = True
    transforms = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    if "Standard" in transforms:
        scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.8
    for screen in bpy.data.screens:         # show the colours as soon as the file opens
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.shading.type = "MATERIAL"


def aim_camera(direction, distance=86.0, target=(CX, CY, 10.2)):
    cam = bpy.context.scene.camera
    d = Vector(direction).normalized()
    cam.location = Vector(target) + d * distance
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def bounds(mesh):
    cos = [v.co for v in mesh.vertices]
    return [(min(c[i] for c in cos), max(c[i] for c in cos)) for i in range(3)]


def build():
    source = bpy.data.objects[SOURCE]
    for name in (COLL_BODY, COLL_INSERTS, COLL_FENDERS, COLL_CAR, COLL_STAGE):
        clear_collection(name)
    for name in ("wheel_tyre", "wheel_rim", "wheel_hardware"):
        mesh = bpy.data.meshes.get(name)
        if mesh and mesh.users == 0:
            bpy.data.meshes.remove(mesh)

    src_coll = collection(COLL_SOURCE)
    if source.name not in src_coll.objects:
        src_coll.objects.link(source)
        for coll in list(source.users_collection):
            if coll is not src_coll:
                coll.objects.unlink(source)
    src_coll.hide_viewport = src_coll.hide_render = True

    body, inserts = collection(COLL_BODY), collection(COLL_INSERTS)
    fenders, car = collection(COLL_FENDERS), collection(COLL_CAR)
    stage = collection(COLL_STAGE)
    mats = build_materials()
    setup_stage(stage, mats)

    tub, lid = build_body(body, mats)
    build_tray(body, mats)
    build_inserts(inserts, car, mats)
    build_fenders(fenders, mats)
    build_wheels(car, mats)
    build_chassis(car, mats)
    build_preview_head(car, mats)
    build_internals(car, mats)
    build_hardware(car, mats)

    before = bounds(source.data)
    after = [(min(a[0], b[0]), max(a[1], b[1])) for a, b in zip(bounds(tub.data), bounds(lid.data))]
    drift = max(abs(a - b) for pa, pb in zip(before, after) for a, b in zip(pa, pb))
    if drift > 1e-4:
        raise RuntimeError(f"body bounding box moved by {drift}: {before} -> {after}")
    print(f"body size unchanged: {[round(b - a, 3) for a, b in after]} (drift {drift:.6f})")


def render_views(out_dir=None, size=1024, samples=48, views=None):
    out_dir = out_dir or os.path.join(HERE, "renders")
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    engine = scene.render.engine
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = size
    for name in views or VIEWS:
        aim_camera(VIEWS[name])
        scene.render.filepath = os.path.join(out_dir, f"{name}.png")
        bpy.ops.render.render(write_still=True)
        print("wrote", scene.render.filepath)
    scene.render.engine = engine
    aim_camera(VIEWS["view_0"])


def lid_parts():
    """Everything that comes away with the lid."""
    names = [PRINT_LID, "hw_lid_screws", "head_dark", "head_shell", "head_pan_ring", "head_lens"]
    return [bpy.data.objects[n] for n in names] + [ob for ob in bpy.data.collections[COLL_INSERTS].objects
                                                   if ob.name.startswith(("vent_", "tab_"))]


def render_open(out_dir=None, size=1024, samples=48):
    """Lid lifted, the open tub, the lid's underside, and a section through the pole."""
    out_dir = out_dir or os.path.join(HERE, "renders")
    os.makedirs(out_dir, exist_ok=True)
    scene = bpy.context.scene
    engine = scene.render.engine
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = size
    cable, floor = bpy.data.objects["camera_cable"], bpy.data.objects["floor"]
    lid = lid_parts()
    rest = [ob for ob in scene.objects
            if ob not in lid and ob is not cable and ob is not floor and ob.type in ("MESH", "CURVE")]
    internals = [ob for ob in rest if ob.name.startswith(("preview_", "hw_heat", PRINT_TUB, "rover_electronics"))]

    def shot(name, direction, target, distance, visible):
        for ob in rest + lid + [cable]:
            ob.hide_render = ob not in visible
        aim_camera(direction, distance, target)
        scene.render.filepath = os.path.join(out_dir, f"{name}.png")
        bpy.ops.render.render(write_still=True)
        print("wrote", scene.render.filepath)

    for ob in lid:
        ob.location.z += 9.0
    shot("open_lifted", (-0.62, -0.72, 0.5), (CX, CY, 13.0), 110.0, rest + lid)
    for ob in lid:
        ob.location.z -= 9.0
    shot("open_tub", (-0.3, -0.42, 0.86), (CX, CY, 9.0), 74.0, internals)
    floor.hide_render = True
    shot("open_lid_under", (0.42, -0.5, -0.76), (CX, CY, 15.0), 74.0, lid)
    floor.hide_render = False

    cut = []
    for ob in (bpy.data.objects[PRINT_TUB], bpy.data.objects[PRINT_LID]):
        half = ob.copy()
        half.data = ob.data.copy()
        half.hide_render = False
        ob.users_collection[0].objects.link(half)
        bm = bmesh.new()
        span(bm, (CABLE_X, -5, 0), (30, 25, 30))
        subtract(half, bm)
        cut.append(half)
    keep = [ob for ob in rest if ob.name.startswith(("preview_", "rover_electronics"))]
    shot("section_pole", (1.0, -0.12, 0.08), (CX, CY, 11.0), 74.0, cut + keep + [cable])
    for half in cut:
        mesh = half.data
        bpy.data.objects.remove(half, do_unlink=True)
        bpy.data.meshes.remove(mesh)

    for ob in rest + lid + [cable]:
        ob.hide_render = False
    scene.render.engine = engine
    aim_camera(VIEWS["view_0"])


def export_fit_test(out_dir=None):
    """The front-left corner of both halves: a boss, insert hole, lip and rim to try first."""
    out_dir = out_dir or os.path.join(HERE, "stl")
    os.makedirs(out_dir, exist_ok=True)
    for name, source, z0, z1 in (("fit_test_tub", PRINT_TUB, 11.6, 14.0), ("fit_test_lid", PRINT_LID, 12.0, 15.0)):
        ob = bpy.data.objects[source]
        part = ob.copy()
        part.data = ob.data.copy()
        part.name = name
        ob.users_collection[0].objects.link(part)
        bm = bmesh.new()
        span(bm, (-1, 15.5, z0), (4.5, 21, z1))
        temp = to_object(bm, "_coupon", bpy.context.scene.collection)
        mod = part.modifiers.new("cut", "BOOLEAN")
        mod.operation, mod.object, mod.solver = "INTERSECT", temp, "MANIFOLD"
        bake(part)
        tidy(part)
        mesh = temp.data
        bpy.data.objects.remove(temp, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        bpy.ops.object.select_all(action="DESELECT")
        part.select_set(True)
        bpy.context.view_layer.objects.active = part
        path_out = os.path.join(out_dir, f"{name}.stl")
        bpy.ops.wm.stl_export(filepath=path_out, export_selected_objects=True,
                              apply_modifiers=True, global_scale=1.0, use_scene_unit=False)
        print("wrote", path_out, [round(b - a, 2) for a, b in bounds(part.data)])
        mesh = part.data
        bpy.data.objects.remove(part, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def export_stl(out_dir=None):
    """One STL per printed part. Numbers match mar-rover-body.stl: no unit conversion."""
    out_dir = out_dir or os.path.join(HERE, "stl")
    os.makedirs(out_dir, exist_ok=True)
    for name in (COLL_BODY, COLL_INSERTS, COLL_FENDERS):
        for ob in bpy.data.collections[name].objects:
            bpy.ops.object.select_all(action="DESELECT")
            ob.select_set(True)
            bpy.context.view_layer.objects.active = ob
            path_out = os.path.join(out_dir, f"{ob.name}.stl")
            bpy.ops.wm.stl_export(filepath=path_out, export_selected_objects=True,
                                  apply_modifiers=True, global_scale=1.0, use_scene_unit=False)
            print("wrote", path_out)


build()
