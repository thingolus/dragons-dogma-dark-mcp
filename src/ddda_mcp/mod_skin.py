"""Skinned MOD v212 writer: new weighted geometry on a shipped creature's skeleton.

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis of shipped creature models and in-game trials
(docs/MONSTERS.md).

The writer keeps a donor model's header, bone section, groups and material
names and emits one mesh in the 28-byte skinned vertex format 0x14d40020:
three signed 16-bit position components, the first weight as a signed
16-bit value, normal and tangent bytes, four bone indices, a half-float UV
pair and two more half-float weights. The position scale is not in the
header: it is the scale of the donor's inverse bind matrices, which stay
unchanged, so positions are written against it.
"""

import math
import struct

from .common import ToolFailure
from .mod_mesh import mesh_strip, parse_mod, strip_triangles
from .mod_write import _byte, _unit, same_triangles, stitched_strips, triangles_to_strip

SKIN_FORMAT = 0x14D40020
SKIN_STRIDE = 28
UNDRAWN_WORD = 0xE6C8


def invalid(message):
    raise ToolFailure("model_layout", message)


def _matrix(raw, at):
    values = struct.unpack_from("<16f", raw, at)
    return [list(values[4 * r : 4 * r + 4]) for r in range(4)]


def _times(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def skeleton(raw):
    """Bones of a creature model: joint number, parent, bind position and the position scale and origin."""
    parse_mod(raw)
    count = struct.unpack_from("<H", raw, 6)[0]
    start = struct.unpack_from("<I", raw, 0x24)[0]
    groups_off = struct.unpack_from("<I", raw, 0x28)[0]
    if not 1 <= count <= 255 or start != 0x84 or start + 152 * count + 256 != groups_off:
        invalid("The model has no bone section in the reviewed layout.")
    bones, world = [], []
    for index in range(count):
        joint, parent = raw[start + 24 * index], raw[start + 24 * index + 1]
        local = _matrix(raw, start + 24 * count + 64 * index)
        if parent != 255 and parent >= index:
            invalid("A bone comes before its parent.")
        world.append(local if parent == 255 else _times(local, world[parent]))
        bones.append(
            {
                "bone": index,
                "joint": joint,
                "parent": None if parent == 255 else parent,
                "position": list(world[index][3][:3]),
            }
        )
    # inverse bind = (stored position -> model position) then (model -> bone); with no bind rotation the
    # product with the bone's world matrix is that first step alone: a uniform scale and an origin
    first = _times(_matrix(raw, start + 88 * count), world[0])
    scale = first[0][0]
    if not (math.isfinite(scale) and scale > 0):
        invalid("The position scale of the bones is not usable.")
    plain = [[scale if r == c else 0.0 for c in range(4)] for r in range(3)] + [[*first[3][:3], 1.0]]
    for index in range(count):
        product = _times(_matrix(raw, start + 88 * count + 64 * index), world[index])
        if any(
            abs(product[r][c] - plain[r][c]) > max(1e-2, scale * 1e-4) for r in range(4) for c in range(4)
        ):
            invalid("The bones do not share one position scale and origin.")
    return {"bones": bones, "scale": scale, "origin": list(first[3][:3])}


def encode_skin_vertex(position, normal, uv, weights, scale, origin, tangent=None):
    """One 28-byte skinned vertex. `weights` is one to four (bone index, weight) pairs."""
    weights = sorted(((int(b), float(w)) for b, w in weights if w > 0), key=lambda item: -item[1])
    if not 1 <= len(weights) <= 4 or not all(0 <= b <= 255 for b, _w in weights):
        invalid("A vertex needs one to four weighted bones.")
    total = sum(w for _b, w in weights)
    weights = [(b, w / total) for b, w in weights]
    quantised = [round((position[k] - origin[k]) / scale * 32767.0) for k in range(3)]
    if not all(-32768 <= q <= 32767 for q in quantised):
        invalid("A vertex lies outside the range the donor skeleton's position scale allows.")
    normal = _unit(normal)
    if tangent is None:
        axis = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 0.0, 1.0)
        dot = sum(a * n for a, n in zip(axis, normal, strict=True))
        tangent = _unit(tuple(a - dot * n for a, n in zip(axis, normal, strict=True)))
    indices = [b for b, _w in weights] + [weights[0][0]] * (4 - len(weights))
    values = [w for _b, w in weights] + [0.0] * (4 - len(weights))
    return (
        struct.pack("<3hh", *quantised, round(values[0] * 32767.0))
        + bytes([_byte(normal[0]), _byte(normal[1]), _byte(normal[2]), 0xFE])
        + bytes([_byte(tangent[0]), _byte(tangent[1]), _byte(tangent[2]), 0xFE])
        + bytes(indices)
        + struct.pack("<2e", *uv)
        + struct.pack("<2e", values[1], values[2])
    )


def default_template(model):
    """The mesh new geometry copies its material and part group from: the body, as far as files tell.

    Part groups other than the lowest one can be switched off (armour pieces, damage states): in
    game, new geometry in such a group was not drawn (GEN5). The goblin and the cyclops each also
    carry a whole-body mesh under the entry word 0xe6c8: new geometry copied from the cyclops's was
    not drawn while the creature fought (COL1, COL4). So the largest skinned mesh of the lowest part
    group that has another entry word is taken.
    """
    usable = [m for m in model["meshes"] if m["format"] == SKIN_FORMAT and m["stride"] == SKIN_STRIDE]
    drawn = [m for m in usable if m["flags"] != UNDRAWN_WORD]
    usable = drawn or usable
    if not usable:
        return None
    lowest = min(m["group"] for m in usable)
    return max((m for m in usable if m["group"] == lowest), key=lambda m: m["vertex_count"])


def build_skinned_mod(donor_raw, vertices, triangles, template_mesh=None):
    """A copy of the donor creature model whose only mesh is the given weighted geometry.

    `vertices` are dicts with position, normal, uv and weights (bone index, weight pairs on the
    donor's bones). The template mesh (default_template unless named) supplies the material,
    part group and the unexplained entry words; the new mesh is drawn at every distance.
    """
    donor = parse_mod(donor_raw)
    rig = skeleton(donor_raw)
    bones = rig["bones"]
    groups_off, materials_off, mesh_off, vbuf_off, _ibuf_off, end_off = struct.unpack_from(
        "<6I", donor_raw, 0x28
    )
    envelopes = struct.unpack_from("<I", donor_raw, 0x80)[0]
    if vbuf_off != mesh_off + 48 * donor["mesh_count"] + 144 * envelopes or len(donor_raw) != end_off + 4:
        invalid("Donor model does not use the reviewed creature layout.")
    usable = [m for m in donor["meshes"] if m["format"] == SKIN_FORMAT and m["stride"] == SKIN_STRIDE]
    if template_mesh is None:
        source = default_template(donor)
    else:
        source = next((m for m in usable if m["mesh"] == template_mesh), None)
    if source is None:
        invalid("No template mesh in the skinned vertex format.")
    if not 3 <= len(vertices) <= 65535 or not 1 <= len(triangles) <= 300000:
        invalid("A creature mesh takes 3-65535 vertices and 1-300000 triangles.")
    for tri in triangles:
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(vertices) for i in tri):
            invalid("Triangles need three distinct in-range vertex indices.")
    records, touched = [], {}
    for vertex in vertices:
        position = [float(c) for c in vertex["position"]]
        if not all(math.isfinite(c) for c in position):
            invalid("Vertex positions must be finite.")
        for bone, weight in vertex["weights"]:
            if not 0 <= bone < len(bones):
                invalid(f"Bone {bone} is not in the donor skeleton.")
            if weight > 0:
                touched.setdefault(int(bone), []).append(position)
        records.append(
            encode_skin_vertex(
                position, vertex["normal"], vertex["uv"], vertex["weights"], rig["scale"], rig["origin"]
            )
        )
    strip = triangles_to_strip([tuple(t) for t in triangles])
    vbuf = b"".join(records)
    ibuf, _starts = stitched_strips([strip])

    entry = bytearray(donor_raw[mesh_off + 48 * source["mesh"] : mesh_off + 48 * source["mesh"] + 48])
    struct.pack_into("<H", entry, 2, len(vertices))
    entry[7] = 0xFF  # every level of detail
    struct.pack_into("<3I", entry, 12, 0, 0, SKIN_FORMAT)
    struct.pack_into("<3I", entry, 24, 0, len(strip), 0)
    entry[37] = len(touched)
    struct.pack_into("<2H", entry, 40, 0, len(vertices) - 1)

    table = bytearray()
    for bone in sorted(touched):
        at = bones[bone]["position"]
        points = [[p[k] - at[k] for k in range(3)] for p in touched[bone]]
        lo = [min(p[k] for p in points) for k in range(3)]
        hi = [max(p[k] for p in points) for k in range(3)]
        center = [(lo[k] + hi[k]) / 2 for k in range(3)]
        half = [(hi[k] - lo[k]) / 2 for k in range(3)]
        radius = max(math.dist(center, p) for p in points)
        record = bytearray(144)
        struct.pack_into("<I", record, 0, bone)
        record[4:16] = b"\xcd" * 12
        struct.pack_into("<4f", record, 16, *center, radius)
        struct.pack_into("<4f", record, 32, *lo, 0.0)
        struct.pack_into("<4f", record, 48, *hi, 0.0)
        struct.pack_into("<4f", record, 64, 1.0, 0.0, 0.0, 0.0)
        struct.pack_into("<4f", record, 80, 0.0, 1.0, 0.0, 0.0)
        struct.pack_into("<4f", record, 96, 0.0, 0.0, 1.0, 0.0)
        struct.pack_into("<4f", record, 112, *center, 1.0)
        struct.pack_into("<4f", record, 128, *half, 0.0)
        table += record

    head = bytearray(donor_raw[:mesh_off])
    new_vbuf = mesh_off + 48 + len(table)
    struct.pack_into("<H", head, 8, 1)
    struct.pack_into("<5I", head, 12, len(vertices), len(ibuf) // 2, len(triangles), len(vbuf), 0)
    struct.pack_into("<3I", head, 0x34, new_vbuf, new_vbuf + len(vbuf), new_vbuf + len(vbuf) + len(ibuf))
    struct.pack_into("<I", head, 0x80, len(touched))
    raw = bytes(head) + bytes(entry) + bytes(table) + vbuf + ibuf + b"\0" * 4

    check = parse_mod(raw)
    mesh = check["meshes"][0]
    if not same_triangles(strip_triangles(mesh_strip(raw, check, mesh)), [tuple(t) for t in triangles]):
        invalid("Written model does not read back to the same triangles.")
    return raw
