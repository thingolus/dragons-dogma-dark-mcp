"""Static MOD v212 writer: replace a donor model's geometry (map editor M4).

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis (docs/MAP_EDITOR_RESEARCH.md).

The writer keeps a donor model's header template, groups and material names
and emits one mesh in the reviewed terrain vertex format 0x5e7f202c
(28 bytes: f32 position, normal bytes, tangent bytes, two half-float UV
pairs). Block sizes, the header triangle count and the per-mesh envelope
layout were verified on shipped models. The result reparses with the
reader; whether the engine renders it is unverified until a native trial.
"""

import math
import struct

from .common import ToolFailure
from .mod_mesh import mesh_positions, mesh_strip, parse_mod, strip_triangles

FORMAT = 0x5E7F202C
STRIDE = 28
# Float-position vertex formats: the normal is three bytes at +12 as
# (b - 127) / 127 in all nine; True where a tangent in the same encoding
# follows at +16 (byte 19 is a handedness flag, 254 or 0), False where UVs
# start there. From a local survey of stored bytes against normals computed
# from the triangles (docs/MAP_EDITOR_RESEARCH.md).
NORMAL_FORMATS = {
    0x5E7F202C: True,
    0xD8297028: True,
    0x49B4F029: True,
    0xAFA6302D: True,
    0x9399C033: True,
    0x926FD02E: True,
    0x747D1031: True,
    0xA7D7D036: False,
    0x207D6037: False,
}


def invalid(message):
    raise ToolFailure("model_layout", message)


def _unit(v):
    length = math.sqrt(sum(c * c for c in v))
    return tuple(c / length for c in v) if length > 1e-12 else (0.0, 1.0, 0.0)


def _byte(component):
    return max(0, min(254, round(component * 127.0 + 127.0)))


# Vertex formats the writers can emit, with their record size. All start with
# a float position and four normal bytes; 5e7f202c continues with a tangent
# and the UV pair twice, d8297028 with a tangent and one UV pair, a7d7d036
# with one UV pair only (docs/MAP_EDITOR_RESEARCH.md, vertex format surveys).
WRITABLE = {FORMAT: STRIDE, 0xD8297028: 24, 0xA7D7D036: 20}


def _template(donor, template_mesh, fallback=False):
    """Mesh that supplies material and entry words for new geometry, and the format to write."""

    def usable(mesh):
        return WRITABLE.get(mesh["format"]) == mesh["stride"]

    meshes = donor["meshes"]
    if template_mesh is not None:
        chosen = next((m for m in meshes if m["mesh"] == template_mesh and usable(m)), None)
        if chosen is None:
            invalid("The requested template mesh does not exist or is not in a writable vertex format.")
        return chosen, chosen["format"]
    for wanted in WRITABLE:
        chosen = next((m for m in meshes if m["format"] == wanted and usable(m)), None)
        if chosen is not None:
            return chosen, wanted
    if fallback and meshes:
        return meshes[0], FORMAT
    invalid("No template mesh in a writable vertex format.")


def writable_format(donor_raw, template_mesh=None, fallback=True):
    """Vertex format new geometry gets in this donor: the template mesh's own format.

    Without a template the first mesh in the 28-byte format is used, then the
    first in another writable format. `fallback` allows a donor without any
    writable mesh (the 28-byte format with its first mesh's material).
    """
    return _template(parse_mod(donor_raw), template_mesh, fallback)[1]


def template_extra(donor_raw, template_mesh=None, fallback=True):
    """The usual fourth normal byte of the template mesh's vertices (its median), or 0xFF.

    Shipped ground stores a per-vertex value there (mostly 51 to 63 on walked-on terrain); its
    meaning is unknown, so new ground takes the template's usual value rather than 0xFF.
    """
    donor = parse_mod(donor_raw)
    source, vertex_format = _template(donor, template_mesh, fallback)
    if source is None or source.get("format") != vertex_format or vertex_format not in WRITABLE:
        return 0xFF
    stride = WRITABLE[vertex_format]
    base = donor["vbuf_off"] + source["vertex_start"] + source["min_vertex"] * stride
    values = sorted(donor_raw[base + i * stride + 15] for i in range(source["vertex_count"]))
    return values[len(values) // 2] if values else 0xFF


def encode_vertex(position, normal, uv=(0.0, 0.0), tangent=None, extra=0xFF, vertex_format=FORMAT):
    """One vertex record in a writable format. `extra` is the fourth normal byte, whose meaning is unknown."""
    if vertex_format not in WRITABLE:
        invalid("Vertex format is not writable.")
    normal = _unit(normal)
    if tangent is None:
        axis = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 0.0, 1.0)
        dot = sum(a * n for a, n in zip(axis, normal, strict=True))
        tangent = _unit(tuple(a - dot * n for a, n in zip(axis, normal, strict=True)))
    try:
        packed_uv = struct.pack("<2e", *uv)
        packed_position = struct.pack("<3f", *position)
    except (OverflowError, struct.error) as exc:
        raise ToolFailure("model_layout", "Vertex position or UV is out of range.") from exc
    packed_normal = bytes([_byte(normal[0]), _byte(normal[1]), _byte(normal[2]), extra])
    if vertex_format == 0xA7D7D036:
        return packed_position + packed_normal + packed_uv
    packed_tangent = bytes([_byte(tangent[0]), _byte(tangent[1]), _byte(tangent[2]), 0xFE])
    return (
        packed_position + packed_normal + packed_tangent + packed_uv * (2 if vertex_format == FORMAT else 1)
    )


def smooth_normals(positions, triangles):
    accum = [[0.0, 0.0, 0.0] for _ in positions]
    for a, b, c in triangles:
        pa, pb, pc = positions[a], positions[b], positions[c]
        u = [pb[k] - pa[k] for k in range(3)]
        v = [pc[k] - pa[k] for k in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        for index in (a, b, c):
            for k in range(3):
                accum[index][k] += n[k]
    return [_unit(n) for n in accum]


def _rotations(tri):
    a, b, c = tri
    return ((a, b, c), (b, c, a), (c, a, b))


def same_triangles(left, right):
    """Whether two triangle lists hold the same triangles in the same order and winding."""
    return len(left) == len(right) and all(
        tuple(a) in _rotations(tuple(b)) for a, b in zip(left, right, strict=True)
    )


def triangles_to_strip(triangles):
    """One triangle strip for the triangles, in their order and winding.

    A triangle that shares the right edge with the one before continues the
    strip with one index (a regular grid row takes two indices per quad);
    otherwise two or three joining indices start a new run on an even slot.
    strip_triangles reads the triangles back, each possibly rotated.
    """
    strip, k, count = [], 0, len(triangles)
    while k < count:
        start = tuple(triangles[k])
        if k + 1 < count:
            for r in _rotations(start):
                if any(q[0] == r[1] and q[2] == r[2] for q in _rotations(tuple(triangles[k + 1]))):
                    start = r
                    break
        if strip:
            strip += [strip[-1], start[0]]
            if len(strip) % 2:
                strip.append(start[0])
        strip += start
        k += 1
        while k < count:
            slot = len(strip) - 2
            u, v = strip[-2], strip[-1]
            w = None
            for q in _rotations(tuple(triangles[k])):
                if (q[0] == u and q[1] == v) if slot % 2 == 0 else (q[0] == u and q[2] == v):
                    w = q[2] if slot % 2 == 0 else q[1]
                    break
            if w is None:
                break
            strip.append(w)
            k += 1
    return strip


def stitched_strips(strips):
    """One index buffer from several strips, joined the way shipped models join them.

    After each strip its last index is repeated (twice after an odd-length
    strip, so every strip starts on an even slot), followed by the first
    index of the next strip, or zero after the last one. No mesh draws
    these joining slots. Returns the packed buffer and each strip's first
    slot.
    """
    out, starts = [], []
    for number, strip in enumerate(strips):
        starts.append(len(out))
        out += strip
        out += [strip[-1]] * (2 if len(strip) % 2 else 1)
        out.append(strips[number + 1][0] if number + 1 < len(strips) else 0)
    return struct.pack(f"<{len(out)}H", *out), starts


def build_static_mod(donor_raw, vertex_records, triangles, template_mesh=None):
    """Serialize one mesh into a copy of the donor's structure.

    vertex_records are records in the template mesh's vertex format (see
    writable_format and encode_vertex). The template mesh supplies
    material, group, LOD and the unexplained mesh-entry words, so the
    material's shader already expects this vertex layout. A donor without
    any mesh in a writable format gets the 28-byte format with its first
    mesh's material, which may not render correctly.
    """
    donor = parse_mod(donor_raw)
    groups_off, materials_off, mesh_off, vbuf_off, _ibuf_off, end_off = struct.unpack_from(
        "<6I", donor_raw, 0x28
    )
    if (
        groups_off != 0x84
        or vbuf_off != mesh_off + 192 * donor["mesh_count"]
        or len(donor_raw) != end_off + 4
    ):
        invalid("Donor model does not use the reviewed static layout.")
    if not donor["meshes"]:
        invalid("Donor model has no usable mesh.")
    if not 3 <= len(vertex_records) <= 65535 or not 1 <= len(triangles) <= 300000:
        invalid("Static models support 3-65535 vertices and 1-300000 triangles.")
    source, vertex_format = _template(donor, template_mesh, fallback=True)
    stride = WRITABLE[vertex_format]
    if any(len(record) != stride for record in vertex_records):
        invalid(f"Vertex records must be {stride} bytes for the template mesh's vertex format.")
    for tri in triangles:
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(vertex_records) for i in tri):
            invalid("Triangles need three distinct in-range vertex indices.")
    positions = [struct.unpack_from("<3f", record) for record in vertex_records]
    if not all(math.isfinite(c) for p in positions for c in p):
        invalid("Vertex positions must be finite.")
    lo = [min(p[k] for p in positions) for k in range(3)]
    hi = [max(p[k] for p in positions) for k in range(3)]
    center = [(lo[k] + hi[k]) / 2 for k in range(3)]
    radius = max(math.dist(center, p) for p in positions)
    half = [(hi[k] - lo[k]) / 2 for k in range(3)]
    strip = triangles_to_strip(triangles)
    vbuf = b"".join(vertex_records)
    ibuf, _starts = stitched_strips([strip])
    index_total = len(ibuf) // 2

    entry = bytearray(donor_raw[mesh_off + 48 * source["mesh"] : mesh_off + 48 * source["mesh"] + 48])
    struct.pack_into("<H", entry, 2, len(vertex_records))
    entry[10] = stride
    struct.pack_into("<3I", entry, 12, 0, 0, vertex_format)
    struct.pack_into("<3I", entry, 24, 0, len(strip), 0)
    entry[36:40] = b"\x00\x01\x01\x00"
    struct.pack_into("<2H", entry, 40, 0, len(vertex_records) - 1)

    envelope = bytearray(144)
    struct.pack_into("<I", envelope, 0, 0xFF)
    envelope[4:16] = b"\xcd" * 12
    struct.pack_into("<4f", envelope, 16, *center, radius)
    struct.pack_into("<4f", envelope, 32, *lo, 0.0)
    struct.pack_into("<4f", envelope, 48, *hi, 0.0)
    struct.pack_into("<4f", envelope, 64, 1.0, 0.0, 0.0, 0.0)
    struct.pack_into("<4f", envelope, 80, 0.0, 1.0, 0.0, 0.0)
    struct.pack_into("<4f", envelope, 96, 0.0, 0.0, 1.0, 0.0)
    struct.pack_into("<4f", envelope, 112, *center, 1.0)
    struct.pack_into("<4f", envelope, 128, *half, 0.0)

    groups = bytearray(donor_raw[groups_off:materials_off])
    for index in range(donor["group_count"]):
        if struct.unpack_from("<I", groups, 32 * index)[0] == source["group"]:
            struct.pack_into("<4f", groups, 32 * index + 16, *center, radius)
    materials = donor_raw[materials_off:mesh_off]

    header = bytearray(donor_raw[:0x84])
    new_mesh_off = 0x84 + len(groups) + len(materials)
    new_vbuf_off = new_mesh_off + 192
    new_ibuf_off = new_vbuf_off + len(vbuf)
    new_end_off = new_ibuf_off + len(ibuf)
    struct.pack_into("<H", header, 8, 1)
    struct.pack_into("<5I", header, 12, len(vertex_records), index_total, len(triangles), len(vbuf), 0)
    struct.pack_into(
        "<6I", header, 0x28, 0x84, 0x84 + len(groups), new_mesh_off, new_vbuf_off, new_ibuf_off, new_end_off
    )
    struct.pack_into("<4f", header, 0x40, *center, radius)
    struct.pack_into("<4f", header, 0x50, *lo, 0.0)
    struct.pack_into("<4f", header, 0x60, *hi, 0.0)
    struct.pack_into("<I", header, 0x80, 1)
    raw = bytes(header) + bytes(groups) + materials + bytes(entry) + bytes(envelope) + vbuf + ibuf + b"\0" * 4

    verified = parse_mod(raw)
    mesh = verified["meshes"][0]
    decoded = mesh_positions(raw, verified, mesh)
    rebuilt = strip_triangles(mesh_strip(raw, verified, mesh))
    if len(decoded) != len(vertex_records) or not same_triangles(rebuilt, triangles):
        invalid("Written model does not read back to the same geometry.")
    return raw


def offset_mesh(raw, mesh_index, offset):
    """Translate one float-position mesh in place; nothing else in the file moves.

    Only the mesh's own vertex positions, its envelope bounds and the model
    bounds (grown to include the moved mesh) change. Refused when another
    mesh shares the same vertices, so no other geometry moves by accident.
    """
    from .mod_mesh import F32_POSITION_FORMATS

    model = parse_mod(raw)
    if len(offset) != 3 or not all(math.isfinite(c) for c in offset):
        invalid("Offset needs three finite components.")
    target = next((m for m in model["meshes"] if m["mesh"] == mesh_index), None)
    if target is None or target["format"] not in F32_POSITION_FORMATS:
        invalid("Select a mesh in a float-position vertex format.")
    start = target["vertex_start"] + target["min_vertex"] * target["stride"]
    end = target["vertex_start"] + (target["max_vertex"] + 1) * target["stride"]
    for other in model["meshes"]:
        if other["mesh"] == mesh_index:
            continue
        a = other["vertex_start"] + other["min_vertex"] * other["stride"]
        b = other["vertex_start"] + (other["max_vertex"] + 1) * other["stride"]
        if a < end and start < b:
            invalid("Another mesh shares these vertices; moving them would move it too.")
    mesh_off = struct.unpack_from("<I", raw, 0x30)[0]
    if model["vbuf_off"] != mesh_off + 192 * model["mesh_count"]:
        invalid("Model does not use the reviewed static layout.")
    result = bytearray(raw)
    base = model["vbuf_off"] + target["vertex_start"]
    moved = []
    for index in range(target["min_vertex"], target["max_vertex"] + 1):
        at = base + index * target["stride"]
        position = struct.unpack_from("<3f", raw, at)
        new = tuple(position[k] + offset[k] for k in range(3))
        struct.pack_into("<3f", result, at, *new)
        moved.append(new)
    lo = [min(p[k] for p in moved) for k in range(3)]
    hi = [max(p[k] for p in moved) for k in range(3)]
    envelope = mesh_off + 48 * model["mesh_count"] + 144 * mesh_index
    for at in (envelope + 16, envelope + 32, envelope + 48, envelope + 112):
        values = struct.unpack_from("<3f", raw, at)
        struct.pack_into("<3f", result, at, *(values[k] + offset[k] for k in range(3)))
    box_min = [min(model["box_min"][k], lo[k]) for k in range(3)]
    box_max = [max(model["box_max"][k], hi[k]) for k in range(3)]
    center = [(box_min[k] + box_max[k]) / 2 for k in range(3)]
    struct.pack_into("<4f", result, 0x40, *center, math.dist(center, box_max))
    struct.pack_into("<3f", result, 0x50, *box_min)
    struct.pack_into("<3f", result, 0x60, *box_max)
    result = bytes(result)
    verified = parse_mod(result)
    for before, after in zip(model["meshes"], verified["meshes"], strict=True):
        if mesh_strip(raw, model, before) != mesh_strip(result, verified, after):
            invalid("Index data changed while moving a mesh.")
    return result


def deform_heights(raw, delta, gradient_step=4.0):
    """Shift vertex heights of a static-layout model in place by delta(x, y, z).

    Every mesh, material, strip, UV and vertex format is kept; only the y of
    vertices where delta is non-zero changes. Moved vertices also get their
    normal bytes, and tangent bytes where the format has them, sheared to
    match (their stored length is kept). Bounds are refitted only for
    meshes, groups and the model when a vertex moved, so a delta that is
    zero everywhere returns the input unchanged. Returns (bytes, stats).
    Synthetic until a native trial.
    """
    from .mod_mesh import F32_POSITION_FORMATS

    model = parse_mod(raw)
    count = model["mesh_count"]
    groups_off, materials_off, mesh_off, vbuf_off, _ibuf_off, _end_off = struct.unpack_from("<6I", raw, 0x28)
    if (
        groups_off != 0x84
        or groups_off + 32 * model["group_count"] > materials_off
        or vbuf_off != mesh_off + 192 * count
        or struct.unpack_from("<I", raw, 0x80)[0] != count
        or len(model["meshes"]) != count
        or any(m["stride"] < 12 for m in model["meshes"])
    ):
        raise ToolFailure("model_unsupported", "Model does not use the reviewed static layout.")
    if any(m["format"] not in F32_POSITION_FORMATS for m in model["meshes"]):
        raise ToolFailure("model_unsupported", "Model has meshes without float positions.")
    out = bytearray(raw)
    done = {}
    stats = {"vertices": 0, "moved": 0, "largest_raise": 0.0, "largest_drop": 0.0}
    changed_meshes, stale_normals, sheared = [], 0, 0
    old_lo, old_hi = [math.inf] * 3, [-math.inf] * 3
    new_lo, new_hi = [math.inf] * 3, [-math.inf] * 3
    mesh_points = {}
    for mesh in model["meshes"]:
        base = vbuf_off + mesh["vertex_start"]
        points, touched = [], False
        for index in range(mesh["min_vertex"], mesh["max_vertex"] + 1):
            at = base + index * mesh["stride"]
            if at not in done:
                x, y, z = struct.unpack_from("<3f", raw, at)
                if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                    invalid("Nonfinite vertex position.")
                shift = float(delta(x, y, z))
                if not math.isfinite(shift) or abs(shift) > 1e6 or abs(y + shift) > 1e7:
                    invalid("Height change is not a finite, bounded number.")
                moved = shift != 0.0 and struct.pack("<f", y + shift) != struct.pack("<f", y)
                if moved:
                    struct.pack_into("<f", out, at + 4, y + shift)
                    stats["moved"] += 1
                    stats["largest_raise"] = max(stats["largest_raise"], shift)
                    stats["largest_drop"] = max(stats["largest_drop"], -shift)
                    has_tangent = NORMAL_FORMATS.get(mesh["format"])
                    if has_tangent is not None and mesh["stride"] >= (20 if has_tangent else 16):
                        gx = (delta(x + gradient_step, y, z) - delta(x - gradient_step, y, z)) / (
                            2 * gradient_step
                        )
                        gz = (delta(x, y, z + gradient_step) - delta(x, y, z - gradient_step)) / (
                            2 * gradient_step
                        )
                        # A change that depends on the height itself (levelling) also
                        # scales the existing slope by 1 + d(delta)/dy.
                        keep = 1.0 + (delta(x, y + gradient_step, z) - delta(x, y - gradient_step, z)) / (
                            2 * gradient_step
                        )
                        keep = max(0.0, min(2.0, keep))
                        normal = [(raw[at + 12 + k] - 127.0) / 127.0 for k in range(3)]
                        new_normal = [
                            keep * normal[0] - gx * normal[1],
                            normal[1],
                            keep * normal[2] - gz * normal[1],
                        ]
                        vectors = [(12, normal, new_normal)]
                        if has_tangent:
                            tangent = [(raw[at + 16 + k] - 127.0) / 127.0 for k in range(3)]
                            new_tangent = [
                                tangent[0],
                                keep * tangent[1] + gx * tangent[0] + gz * tangent[2],
                                tangent[2],
                            ]
                            vectors.append((16, tangent, new_tangent))
                        for offset, old, new in vectors:
                            old_length = math.sqrt(sum(c * c for c in old))
                            new_length = math.sqrt(sum(c * c for c in new))
                            if old_length > 1e-6 and new_length > 1e-6:
                                for k in range(3):
                                    out[at + offset + k] = _byte(new[k] * old_length / new_length)
                        sheared += 1
                    else:
                        stale_normals += 1
                done[at] = ((x, y, z), struct.unpack_from("<3f", out, at), moved)
                stats["vertices"] += 1
            before, after, moved = done[at]
            touched = touched or moved
            points.append(after)
            for k in range(3):
                old_lo[k], old_hi[k] = min(old_lo[k], before[k]), max(old_hi[k], before[k])
                new_lo[k], new_hi[k] = min(new_lo[k], after[k]), max(new_hi[k], after[k])
        mesh_points[mesh["mesh"]] = points
        if touched:
            changed_meshes.append(mesh)
    for mesh in changed_meshes:
        points = mesh_points[mesh["mesh"]]
        lo = [min(p[k] for p in points) for k in range(3)]
        hi = [max(p[k] for p in points) for k in range(3)]
        center = [(lo[k] + hi[k]) / 2 for k in range(3)]
        envelope = mesh_off + 48 * count + 144 * mesh["mesh"]
        struct.pack_into("<4f", out, envelope + 16, *center, max(math.dist(center, p) for p in points))
        struct.pack_into("<3f", out, envelope + 32, *lo)
        struct.pack_into("<3f", out, envelope + 48, *hi)
        struct.pack_into("<4f", out, envelope + 64, 1.0, 0.0, 0.0, 0.0)
        struct.pack_into("<4f", out, envelope + 80, 0.0, 1.0, 0.0, 0.0)
        struct.pack_into("<4f", out, envelope + 96, 0.0, 0.0, 1.0, 0.0)
        struct.pack_into("<4f", out, envelope + 112, *center, 1.0)
        struct.pack_into("<3f", out, envelope + 128, *((hi[k] - lo[k]) / 2 for k in range(3)))
    if changed_meshes:
        for index in range(model["group_count"]):
            at = groups_off + 32 * index
            group = struct.unpack_from("<I", raw, at)[0]
            if not any(m["group"] == group for m in changed_meshes):
                continue
            points = [p for m in model["meshes"] if m["group"] == group for p in mesh_points[m["mesh"]]]
            sphere = struct.unpack_from("<4f", raw, at + 16)
            if any(math.dist(sphere[:3], p) > sphere[3] for p in points):
                lo = [min(p[k] for p in points) for k in range(3)]
                hi = [max(p[k] for p in points) for k in range(3)]
                center = [(lo[k] + hi[k]) / 2 for k in range(3)]
                struct.pack_into("<4f", out, at + 16, *center, max(math.dist(center, p) for p in points))
        tight = all(
            abs(model["box_min"][k] - old_lo[k]) <= 0.05 and abs(model["box_max"][k] - old_hi[k]) <= 0.05
            for k in range(3)
        )
        box_min = new_lo if tight else [min(model["box_min"][k], new_lo[k]) for k in range(3)]
        box_max = new_hi if tight else [max(model["box_max"][k], new_hi[k]) for k in range(3)]
        struct.pack_into("<3f", out, 0x50, *box_min)
        struct.pack_into("<3f", out, 0x60, *box_max)
        everything = [p for points in mesh_points.values() for p in points]
        sphere = model["sphere"]
        if any(math.dist(sphere[:3], p) > sphere[3] for p in everything):
            center = [(box_min[k] + box_max[k]) / 2 for k in range(3)]
            struct.pack_into("<4f", out, 0x40, *center, max(math.dist(center, p) for p in everything))
    result = bytes(out)
    verified = parse_mod(result)
    for before, after in zip(model["meshes"], verified["meshes"], strict=True):
        if mesh_strip(raw, model, before) != mesh_strip(result, verified, after):
            invalid("Index data changed while moving vertices.")
    stats["meshes"] = count
    stats["meshes_changed"] = len(changed_meshes)
    stats["normals_sheared"] = sheared
    stats["moved_with_stale_normals"] = stale_normals
    return result, stats


def add_material_name(raw, name):
    """Add a material name to a model's material list; returns (raw, material index).

    No mesh uses it yet. The mesh table and buffers move down by one 128-byte name.
    """
    model = parse_mod(raw)
    groups_off, materials_off, mesh_off, vbuf_off, ibuf_off, end_off = struct.unpack_from("<6I", raw, 0x28)
    count = model["material_count"]
    if groups_off != 0x84 or mesh_off != materials_off + 128 * count or len(raw) != end_off + 4:
        invalid("Model does not use the reviewed static layout.")
    try:
        encoded = name.encode("ascii")
    except UnicodeError:
        encoded = b""
    if not 1 <= len(encoded) <= 127 or name in model["materials"] or count >= 0xFFF:
        invalid("A material name is 1-127 ASCII characters and new to the model.")
    header = bytearray(raw[:0x84])
    struct.pack_into("<H", header, 10, count + 1)
    struct.pack_into("<4I", header, 0x30, mesh_off + 128, vbuf_off + 128, ibuf_off + 128, end_off + 128)
    out = bytes(header) + raw[0x84:mesh_off] + encoded.ljust(128, b"\0") + raw[mesh_off:]
    check = parse_mod(out)
    if check["materials"] != model["materials"] + [name] or check["mesh_count"] != model["mesh_count"]:
        invalid("Model did not read back with one more material name.")
    return out, count


def append_static_mesh(donor_raw, vertex_records, triangles, template_mesh=None, foreign=None):
    """Add one mesh to a multi-mesh model, leaving every existing mesh's bytes unchanged.

    With foreign = (other model bytes, its mesh number, material index in this model), the entry
    words and vertex format come from that other model's mesh and the mesh gets the named
    material; group and LOD still come from the template mesh of this model.

    The new mesh copies material, group, LOD and unexplained entry words from
    a template mesh (default: the first mesh already in a writable format)
    and is written in that mesh's vertex format, with its own vertex-buffer
    region and strip appended at the end.
    The strip is joined to the previous one as in shipped models (see
    stitched_strips); only the joining slots after the donor's last strip
    are rewritten.
    """
    donor = parse_mod(donor_raw)
    count = donor["mesh_count"]
    groups_off, materials_off, mesh_off, vbuf_off, ibuf_off, end_off = struct.unpack_from(
        "<6I", donor_raw, 0x28
    )
    if groups_off != 0x84 or vbuf_off != mesh_off + 192 * count or len(donor_raw) != end_off + 4:
        invalid("Donor model does not use the reviewed static layout.")
    if struct.unpack_from("<I", donor_raw, 0x80)[0] != count:
        invalid("Donor header mesh count word differs from its mesh table.")
    template, vertex_format = _template(donor, template_mesh, fallback=foreign is not None)
    template_entry = donor_raw[mesh_off + 48 * template["mesh"] : mesh_off + 48 * template["mesh"] + 48]
    if foreign is not None:
        other_raw, other_mesh, material = foreign
        other = parse_mod(other_raw)
        source, vertex_format = _template(other, other_mesh)
        if not 0 <= material < donor["material_count"]:
            invalid("The material index is not in the model's material list.")
        other_mesh_off = struct.unpack_from("<I", other_raw, 0x30)[0]
        foreign_entry = bytearray(other_raw[other_mesh_off + 48 * source["mesh"] :][:48])
        own = struct.unpack_from("<I", template_entry, 4)[0]
        struct.pack_into("<I", foreign_entry, 4, (own & 0xFF000FFF) | (material << 12))
        template_entry = bytes(foreign_entry)
    stride = WRITABLE[vertex_format]
    if not 3 <= len(vertex_records) <= 65535 or not 1 <= len(triangles) <= 300000:
        invalid("Static meshes support 3-65535 vertices and 1-300000 triangles.")
    if any(len(record) != stride for record in vertex_records):
        invalid(f"Vertex records must be {stride} bytes for the template mesh's vertex format.")
    for tri in triangles:
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(vertex_records) for i in tri):
            invalid("Triangles need three distinct in-range vertex indices.")
    positions = [struct.unpack_from("<3f", record) for record in vertex_records]
    if not all(math.isfinite(c) for p in positions for c in p):
        invalid("Vertex positions must be finite.")
    lo = [min(p[k] for p in positions) for k in range(3)]
    hi = [max(p[k] for p in positions) for k in range(3)]
    center = [(lo[k] + hi[k]) / 2 for k in range(3)]
    radius = max(math.dist(center, p) for p in positions)
    half = [(hi[k] - lo[k]) / 2 for k in range(3)]

    old_vbuf = donor_raw[vbuf_off:ibuf_off]
    old_ibuf = donor_raw[ibuf_off:end_off]
    strip = triangles_to_strip(triangles)
    used = len(old_ibuf) // 2
    if len(donor["meshes"]) == count:
        used = max(m["face_position"] + m["face_count"] for m in donor["meshes"])
    if used < 1:
        invalid("Donor model has no strip to join the new mesh to.")
    last = struct.unpack_from("<H", old_ibuf, 2 * (used - 1))[0]
    joint = [last] * (2 if used % 2 else 1) + [strip[0]]
    face_position = used + len(joint)
    tail, _starts = stitched_strips([strip])
    new_ibuf = old_ibuf[: 2 * used] + struct.pack(f"<{len(joint)}H", *joint) + tail
    new_vbuf = old_vbuf + b"".join(vertex_records)

    entry = bytearray(template_entry)
    struct.pack_into("<H", entry, 2, len(vertex_records))
    entry[10] = stride
    struct.pack_into("<3I", entry, 12, 0, len(old_vbuf), vertex_format)
    struct.pack_into("<3I", entry, 24, face_position, len(strip), 0)
    entry[38] = min(count + 1, 255)
    struct.pack_into("<2H", entry, 40, 0, len(vertex_records) - 1)

    envelope = bytearray(144)
    struct.pack_into("<I", envelope, 0, 0xFF)
    envelope[4:16] = b"\xcd" * 12
    struct.pack_into("<4f", envelope, 16, *center, radius)
    struct.pack_into("<4f", envelope, 32, *lo, 0.0)
    struct.pack_into("<4f", envelope, 48, *hi, 0.0)
    struct.pack_into("<4f", envelope, 64, 1.0, 0.0, 0.0, 0.0)
    struct.pack_into("<4f", envelope, 80, 0.0, 1.0, 0.0, 0.0)
    struct.pack_into("<4f", envelope, 96, 0.0, 0.0, 1.0, 0.0)
    struct.pack_into("<4f", envelope, 112, *center, 1.0)
    struct.pack_into("<4f", envelope, 128, *half, 0.0)

    entries = donor_raw[mesh_off : mesh_off + 48 * count] + bytes(entry)
    envelopes = donor_raw[mesh_off + 48 * count : vbuf_off] + bytes(envelope)
    header = bytearray(donor_raw[:0x84])
    new_vbuf_off = mesh_off + len(entries) + len(envelopes)
    new_ibuf_off = new_vbuf_off + len(new_vbuf)
    new_end_off = new_ibuf_off + len(new_ibuf)
    old_tris = struct.unpack_from("<I", donor_raw, 0x14)[0]
    struct.pack_into("<H", header, 8, count + 1)
    struct.pack_into(
        "<4I",
        header,
        12,
        donor["vertex_total"] + len(vertex_records),
        len(new_ibuf) // 2,
        old_tris + len(triangles),
        len(new_vbuf),
    )
    struct.pack_into("<3I", header, 0x34, new_vbuf_off, new_ibuf_off, new_end_off)
    box_min = [min(donor["box_min"][k], lo[k]) for k in range(3)]
    box_max = [max(donor["box_max"][k], hi[k]) for k in range(3)]
    box_center = [(box_min[k] + box_max[k]) / 2 for k in range(3)]
    box_radius = math.dist(box_center, box_max)
    struct.pack_into("<4f", header, 0x40, *box_center, box_radius)
    struct.pack_into("<3f", header, 0x50, *box_min)
    struct.pack_into("<3f", header, 0x60, *box_max)
    struct.pack_into("<I", header, 0x80, count + 1)
    raw = (
        bytes(header) + donor_raw[groups_off:mesh_off] + entries + envelopes + new_vbuf + new_ibuf + b"\0" * 4
    )

    verified = parse_mod(raw)
    if verified["mesh_count"] != count + 1:
        invalid("Appended model did not read back with one more mesh.")
    for before, after in zip(donor["meshes"], verified["meshes"], strict=False):
        if (
            mesh_strip(donor_raw, donor, before) != mesh_strip(raw, verified, after)
            or before["format"] != after["format"]
        ):
            invalid("An existing mesh changed while appending.")
    added = verified["meshes"][-1]
    if not same_triangles(strip_triangles(mesh_strip(raw, verified, added)), triangles):
        invalid("Appended mesh does not read back to the same triangles.")
    if len(mesh_positions(raw, verified, added)) != len(vertex_records):
        invalid("Appended mesh does not read back to the same vertices.")
    return raw


COMPONENT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
MAX_GLTF = 64 * 1024 * 1024


def remove_static_mesh(raw, mesh_index):
    """Drop one mesh from a multi-mesh model: its entry, bounds record, vertices and strip.

    Shipped static models store each mesh's vertices as one run, in mesh
    order; meshes of one format share a block and index into it. The
    vertex buffer is closed up, later meshes of the same block are
    re-indexed, later blocks move down, and the index buffer is rebuilt
    from the remaining strips, so every remaining mesh decodes to the same
    vertices and triangles as before. Group and material tables and the
    model bounds are left as they are (quantized vertex formats depend on
    the bounds), also where nothing uses an entry any more.
    """
    model = parse_mod(raw)
    count = model["mesh_count"]
    groups_off, _materials_off, mesh_off, vbuf_off, ibuf_off, end_off = struct.unpack_from("<6I", raw, 0x28)
    if groups_off != 0x84 or vbuf_off != mesh_off + 192 * count or len(raw) != end_off + 4:
        invalid("Model does not use the reviewed static layout.")
    if struct.unpack_from("<I", raw, 0x80)[0] != count:
        invalid("Header mesh count word differs from the mesh table.")
    meshes = model["meshes"]
    if len(meshes) != count or any(m["vertex_base"] for m in meshes):
        invalid("Models with empty mesh entries or more than 65,536 vertices per block are not supported.")
    if count < 2:
        invalid("The last mesh of a model cannot be removed.")
    target = next((m for m in meshes if m["mesh"] == mesh_index), None)
    if target is None:
        invalid("The mesh to remove does not exist.")

    def span(mesh):
        first = mesh["vertex_start"] + mesh["min_vertex"] * mesh["stride"]
        return first, mesh["vertex_start"] + (mesh["max_vertex"] + 1) * mesh["stride"]

    cut_from, cut_to = span(target)
    cut = cut_to - cut_from
    dropped = target["vertex_count"]
    if cut != dropped * target["stride"] or dropped > model["vertex_total"]:
        invalid("The mesh's vertex count differs from its index range or the model's total.")
    entries = bytearray(raw[mesh_off : mesh_off + 48 * count])
    kept, strips, before = [], [], {}
    for mesh in meshes:
        if mesh is target:
            continue
        first, last = span(mesh)
        strip = list(mesh_strip(raw, model, mesh))
        if not strip:
            invalid("A mesh without a strip cannot be carried over.")
        before[mesh["mesh"]] = (raw[vbuf_off + first : vbuf_off + last], tuple(strip))
        at = 48 * mesh["mesh"]
        if last <= cut_from:
            pass
        elif first < cut_to:
            invalid("Another mesh shares vertices with the mesh to remove.")
        elif mesh["vertex_offset"] >= cut_to:
            struct.pack_into("<I", entries, at + 16, mesh["vertex_offset"] - cut)
        elif (
            mesh["vertex_offset"] == target["vertex_offset"]
            and mesh["stride"] == target["stride"]
            and mesh["vertex_position"] >= dropped
        ):
            strip = [index - dropped for index in strip]
            struct.pack_into("<I", entries, at + 12, mesh["vertex_position"] - dropped)
            struct.pack_into(
                "<2H", entries, at + 40, mesh["min_vertex"] - dropped, mesh["max_vertex"] - dropped
            )
        else:
            invalid("The vertex blocks of this model are not laid out in the reviewed way.")
        kept.append(mesh)
        strips.append(strip)
    new_ibuf, starts = stitched_strips(strips)
    for mesh, start in zip(kept, starts, strict=True):
        struct.pack_into("<I", entries, 48 * mesh["mesh"] + 24, start)
    # Byte 38 numbers the meshes 1..n in some other order in every shipped
    # model; keep it a numbering without a hole.
    numbers = [entries[48 * k + 38] for k in range(count)]
    if sorted(numbers) == list(range(1, count + 1)):
        for k in range(count):
            if numbers[k] > numbers[mesh_index]:
                entries[48 * k + 38] = numbers[k] - 1
    del entries[48 * mesh_index : 48 * mesh_index + 48]
    envelopes = bytearray(raw[mesh_off + 48 * count : vbuf_off])
    del envelopes[144 * mesh_index : 144 * mesh_index + 144]
    old_vbuf = raw[vbuf_off:ibuf_off]
    new_vbuf = old_vbuf[:cut_from] + old_vbuf[cut_to:]
    gone = len(strip_triangles(mesh_strip(raw, model, target)))

    header = bytearray(raw[:0x84])
    new_vbuf_off = mesh_off + len(entries) + len(envelopes)
    new_ibuf_off = new_vbuf_off + len(new_vbuf)
    new_end_off = new_ibuf_off + len(new_ibuf)
    struct.pack_into("<H", header, 8, count - 1)
    struct.pack_into(
        "<4I",
        header,
        12,
        model["vertex_total"] - dropped,
        len(new_ibuf) // 2,
        max(model["edge_total"] - gone, 0),
        len(new_vbuf),
    )
    struct.pack_into("<3I", header, 0x34, new_vbuf_off, new_ibuf_off, new_end_off)
    struct.pack_into("<I", header, 0x80, count - 1)
    out = (
        bytes(header)
        + raw[0x84:mesh_off]
        + bytes(entries)
        + bytes(envelopes)
        + new_vbuf
        + new_ibuf
        + b"\0" * 4
    )

    verified = parse_mod(out)
    if verified["mesh_count"] != count - 1 or len(verified["meshes"]) != count - 1:
        invalid("Written model does not read back with one mesh fewer.")
    for old, new in zip(kept, verified["meshes"], strict=True):
        first, last = span(new)
        vertices, strip = before[old["mesh"]]
        shift = old["min_vertex"] - new["min_vertex"]
        if (
            out[new_vbuf_off + first : new_vbuf_off + last] != vertices
            or tuple(index + shift for index in mesh_strip(out, verified, new)) != strip
        ):
            invalid("A remaining mesh does not read back unchanged.")
    return out


def read_gltf(data):
    """Read triangle geometry from a bounded glTF 2.0 (.glb, or .gltf with embedded buffers).

    Returns positions, triangles, and optional normals/uvs merged across all
    triangle primitives. Node transforms, materials, skins and external
    buffer files are not applied; unsupported files are refused.
    """
    import base64
    import json

    if not 20 <= len(data) <= MAX_GLTF:
        invalid("glTF size is out of bounds.")
    buffers = []
    try:
        if data[:4] == b"glTF":
            version, total = struct.unpack_from("<II", data, 4)
            if version != 2 or total != len(data):
                invalid("Only complete glTF 2.0 binary files are supported.")
            length, kind = struct.unpack_from("<II", data, 12)
            if kind != 0x4E4F534A:
                invalid("GLB is missing its JSON chunk.")
            doc = json.loads(data[20 : 20 + length])
            at = 20 + length
            if at + 8 <= len(data):
                bin_length, bin_kind = struct.unpack_from("<II", data, at)
                if bin_kind == 0x004E4942:
                    buffers.append(data[at + 8 : at + 8 + bin_length])
        else:
            doc = json.loads(data.decode("utf-8"))
            for buffer in doc.get("buffers", []):
                uri = buffer.get("uri", "")
                if not uri.startswith("data:") or ";base64," not in uri:
                    invalid("Only embedded base64 glTF buffers are supported.")
                buffers.append(base64.b64decode(uri.split(";base64,", 1)[1]))
    except (ValueError, UnicodeError, struct.error) as exc:
        raise ToolFailure("model_layout", "glTF could not be parsed.") from exc

    def accessor(index):
        spec = doc["accessors"][index]
        view = doc["bufferViews"][spec["bufferView"]]
        code = COMPONENT[spec["componentType"]]
        width = WIDTH[spec["type"]]
        size = struct.calcsize(code) * width
        stride = view.get("byteStride", size)
        start = view.get("byteOffset", 0) + spec.get("byteOffset", 0)
        blob = buffers[view["buffer"]]
        if spec["count"] > 2_000_000 or start + stride * (spec["count"] - 1) + size > len(blob):
            invalid("glTF accessor exceeds its buffer.")
        rows = [struct.unpack_from(f"<{width}{code}", blob, start + stride * i) for i in range(spec["count"])]
        return [r[0] for r in rows] if width == 1 else rows

    positions, normals, uvs, triangles = [], [], [], []
    have_normals = have_uvs = True
    try:
        for mesh in doc.get("meshes", []):
            for primitive in mesh.get("primitives", []):
                if primitive.get("mode", 4) != 4 or "POSITION" not in primitive.get("attributes", {}):
                    continue
                attributes = primitive["attributes"]
                base = len(positions)
                part = accessor(attributes["POSITION"])
                positions += [tuple(float(c) for c in p) for p in part]
                if "NORMAL" in attributes:
                    normals += [tuple(float(c) for c in n) for n in accessor(attributes["NORMAL"])]
                else:
                    have_normals = False
                if "TEXCOORD_0" in attributes:
                    uvs += [tuple(float(c) for c in t[:2]) for t in accessor(attributes["TEXCOORD_0"])]
                else:
                    have_uvs = False
                indices = accessor(primitive["indices"]) if "indices" in primitive else list(range(len(part)))
                for i in range(0, len(indices) - 2, 3):
                    tri = (base + indices[i], base + indices[i + 1], base + indices[i + 2])
                    if len(set(tri)) == 3:
                        triangles.append(tri)
    except (KeyError, IndexError, TypeError, struct.error) as exc:
        raise ToolFailure("model_layout", "glTF structure is not supported.") from exc
    if not triangles:
        raise ToolFailure("model_unsupported", "glTF holds no triangle primitives.")
    return {
        "positions": positions,
        "triangles": triangles,
        "normals": normals if have_normals and len(normals) == len(positions) else None,
        "uvs": uvs if have_uvs and len(uvs) == len(positions) else None,
    }


def static_mod_from_gltf(donor_raw, gltf_bytes, scale=1.0, offset=(0.0, 0.0, 0.0)):
    """Build a static model from glTF geometry, with a uniform scale and offset applied."""
    geometry = read_gltf(gltf_bytes)
    if not (math.isfinite(scale) and scale != 0 and all(math.isfinite(c) for c in offset)):
        invalid("Scale and offset must be finite and scale nonzero.")
    positions = [tuple(p[k] * scale + offset[k] for k in range(3)) for p in geometry["positions"]]
    normals = geometry["normals"] or smooth_normals(positions, geometry["triangles"])
    if geometry["uvs"] is None:
        return static_mod_from_geometry(donor_raw, positions, geometry["triangles"]), geometry
    vertex_format = writable_format(donor_raw)
    records = [
        encode_vertex(p, n, uv, vertex_format=vertex_format)
        for p, n, uv in zip(positions, normals, geometry["uvs"], strict=True)
    ]
    return build_static_mod(donor_raw, records, geometry["triangles"]), geometry


def append_mesh_from_gltf(
    donor_raw, gltf_bytes, scale=1.0, offset=(0.0, 0.0, 0.0), double_sided=False, template_mesh=None
):
    """Append glTF geometry to an existing model as one new mesh (existing meshes untouched)."""
    geometry = read_gltf(gltf_bytes)
    if not (math.isfinite(scale) and scale != 0 and all(math.isfinite(c) for c in offset)):
        invalid("Scale and offset must be finite and scale nonzero.")
    positions = [tuple(p[k] * scale + offset[k] for k in range(3)) for p in geometry["positions"]]
    triangles = list(geometry["triangles"])
    normals = geometry["normals"] or smooth_normals(positions, triangles)
    uvs = geometry["uvs"] or [(0.0, 0.0)] * len(positions)
    vertex_format = writable_format(donor_raw, template_mesh, fallback=False)
    records = [
        encode_vertex(p, n, uv, vertex_format=vertex_format)
        for p, n, uv in zip(positions, normals, uvs, strict=True)
    ]
    if double_sided:
        triangles = triangles + [(t[0], t[2], t[1]) for t in triangles]
    return append_static_mesh(donor_raw, records, triangles, template_mesh), geometry


def static_mod_from_geometry(donor_raw, positions, triangles, uvs=None):
    """Convenience: smooth normals, optional UVs (default planar x/z scaled to 0..1)."""
    if uvs is None:
        xs = [p[0] for p in positions]
        zs = [p[2] for p in positions]
        span_x = (max(xs) - min(xs)) or 1.0
        span_z = (max(zs) - min(zs)) or 1.0
        uvs = [((p[0] - min(xs)) / span_x, (p[2] - min(zs)) / span_z) for p in positions]
    normals = smooth_normals(positions, triangles)
    vertex_format = writable_format(donor_raw)
    records = [
        encode_vertex(p, n, uv, vertex_format=vertex_format)
        for p, n, uv in zip(positions, normals, uvs, strict=True)
    ]
    return build_static_mod(donor_raw, records, triangles)


def refit_static_bounds(raw):
    """Set a static model's box and sphere, and its used groups' spheres, to its own vertices.

    Shipped models keep the model box equal to the vertex box (12,450 of 12,450) and every group
    sphere around its meshes (25,633 of 25,633). Appending and removing meshes leaves both as they
    were; this restores them. Unused groups and everything else stay as they are.
    """
    from .mod_mesh import mesh_positions

    model = parse_mod(raw)
    groups_off, materials_off = struct.unpack_from("<2I", raw, 0x28)
    points, by_group = [], {}
    for mesh in model["meshes"]:
        positions = list(mesh_positions(raw, model, mesh).values())
        points += positions
        by_group.setdefault(mesh["group"], []).extend(positions)
    if not points:
        invalid("The model has no vertices to fit its bounds to.")

    def sphere(pts):
        lo = [min(p[k] for p in pts) for k in range(3)]
        hi = [max(p[k] for p in pts) for k in range(3)]
        center = [(lo[k] + hi[k]) / 2 for k in range(3)]
        return lo, hi, center, max(math.dist(center, p) for p in pts)

    out = bytearray(raw)
    lo, hi, center, radius = sphere(points)
    struct.pack_into("<4f", out, 0x40, *center, radius)
    struct.pack_into("<4f", out, 0x50, *lo, 0.0)
    struct.pack_into("<4f", out, 0x60, *hi, 0.0)
    for index in range((materials_off - groups_off) // 32):
        group = struct.unpack_from("<I", out, groups_off + 32 * index)[0]
        if group in by_group:
            _lo, _hi, gcenter, gradius = sphere(by_group[group])
            struct.pack_into("<4f", out, groups_off + 32 * index + 16, *gcenter, gradius)
    parse_mod(bytes(out))
    return bytes(out)
