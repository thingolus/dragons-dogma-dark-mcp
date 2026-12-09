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


def encode_vertex(position, normal, uv=(0.0, 0.0), tangent=None, extra=0xFF):
    """One 28-byte vertex record. `extra` is the fourth normal byte, whose meaning is unknown."""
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
    return (
        packed_position
        + bytes([_byte(normal[0]), _byte(normal[1]), _byte(normal[2]), extra])
        + bytes([_byte(tangent[0]), _byte(tangent[1]), _byte(tangent[2]), 0xFE])
        + packed_uv * 2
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


def triangles_to_strip(triangles):
    """Degenerate-stitched strip that keeps every triangle at an even position."""
    strip = []
    for index, (a, b, c) in enumerate(triangles):
        strip += [a, b, c]
        if index + 1 < len(triangles):
            nxt = triangles[index + 1][0]
            strip += [c, nxt, nxt]
    return strip


def build_static_mod(donor_raw, vertex_records, triangles, template_mesh=None):
    """Serialize one mesh into a copy of the donor's structure.

    vertex_records are 28-byte records in the reviewed format (see
    encode_vertex). The donor's first mesh in that vertex format (or its
    first mesh when it has none) supplies material, group, LOD and the
    unexplained mesh-entry words, so the material's shader already expects
    this vertex layout where the donor allows it.
    """
    donor = parse_mod(donor_raw)
    groups_off, materials_off, mesh_off, vbuf_off, _ibuf_off, end_off = struct.unpack_from("<6I", donor_raw, 0x28)
    if groups_off != 0x84 or vbuf_off != mesh_off + 192 * donor["mesh_count"] or len(donor_raw) != end_off + 4:
        invalid("Donor model does not use the reviewed static layout.")
    if not donor["meshes"]:
        invalid("Donor model has no usable mesh.")
    if not 3 <= len(vertex_records) <= 65535 or not 1 <= len(triangles) <= 300000:
        invalid("Static models support 3-65535 vertices and 1-300000 triangles.")
    if any(len(record) != STRIDE for record in vertex_records):
        invalid("Vertex records must be 28 bytes in the reviewed format.")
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
    ibuf = struct.pack(f"<{len(strip)}H", *strip)
    ibuf += b"\0" * (-len(ibuf) % 4)
    index_total = len(ibuf) // 2

    source = next((m for m in donor["meshes"] if m["format"] == FORMAT), donor["meshes"][0])
    if template_mesh is not None:
        source = next((m for m in donor["meshes"] if m["mesh"] == template_mesh and m["format"] == FORMAT), None)
        if source is None:
            invalid("The requested template mesh does not exist or is not in the writable vertex format.")
    entry = bytearray(donor_raw[mesh_off + 48 * source["mesh"] : mesh_off + 48 * source["mesh"] + 48])
    struct.pack_into("<H", entry, 2, len(vertex_records))
    entry[10] = STRIDE
    struct.pack_into("<3I", entry, 12, 0, 0, FORMAT)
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
    if len(decoded) != len(vertex_records) or rebuilt != [tuple(t) for t in triangles]:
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
                        keep = 1.0 + (
                            delta(x, y + gradient_step, z) - delta(x, y - gradient_step, z)
                        ) / (2 * gradient_step)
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


def append_static_mesh(donor_raw, vertex_records, triangles, template_mesh=None):
    """Add one mesh to a multi-mesh model, leaving every existing mesh's bytes unchanged.

    The new mesh copies material, group, LOD and unexplained entry words from
    a template mesh (default: the first mesh already in the writable format)
    and gets its own vertex-buffer region and strip appended at the end.
    Shipped models separate strips by two index slots; that spacing is kept.
    """
    donor = parse_mod(donor_raw)
    count = donor["mesh_count"]
    groups_off, materials_off, mesh_off, vbuf_off, ibuf_off, end_off = struct.unpack_from("<6I", donor_raw, 0x28)
    if groups_off != 0x84 or vbuf_off != mesh_off + 192 * count or len(donor_raw) != end_off + 4:
        invalid("Donor model does not use the reviewed static layout.")
    if struct.unpack_from("<I", donor_raw, 0x80)[0] != count:
        invalid("Donor header mesh count word differs from its mesh table.")
    candidates = [m for m in donor["meshes"] if m["format"] == FORMAT]
    if template_mesh is not None:
        candidates = [m for m in donor["meshes"] if m["mesh"] == template_mesh and m["format"] == FORMAT]
    if not candidates:
        invalid("No template mesh in the writable vertex format.")
    template = candidates[0]
    if not 3 <= len(vertex_records) <= 65535 or not 1 <= len(triangles) <= 300000:
        invalid("Static meshes support 3-65535 vertices and 1-300000 triangles.")
    if any(len(record) != STRIDE for record in vertex_records):
        invalid("Vertex records must be 28 bytes in the reviewed format.")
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
    face_position = len(old_ibuf) // 2 + 2
    new_ibuf = old_ibuf + b"\0" * 4 + struct.pack(f"<{len(strip)}H", *strip)
    new_ibuf += b"\0" * (-len(new_ibuf) % 4)
    new_vbuf = old_vbuf + b"".join(vertex_records)

    entry = bytearray(donor_raw[mesh_off + 48 * template["mesh"] : mesh_off + 48 * template["mesh"] + 48])
    struct.pack_into("<H", entry, 2, len(vertex_records))
    entry[10] = STRIDE
    struct.pack_into("<3I", entry, 12, 0, len(old_vbuf), FORMAT)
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
        bytes(header)
        + donor_raw[groups_off:mesh_off]
        + entries
        + envelopes
        + new_vbuf
        + new_ibuf
        + b"\0" * 4
    )

    verified = parse_mod(raw)
    if verified["mesh_count"] != count + 1:
        invalid("Appended model did not read back with one more mesh.")
    for before, after in zip(donor["meshes"], verified["meshes"], strict=False):
        if mesh_strip(donor_raw, donor, before) != mesh_strip(raw, verified, after) or before["format"] != after["format"]:
            invalid("An existing mesh changed while appending.")
    added = verified["meshes"][-1]
    if strip_triangles(mesh_strip(raw, verified, added)) != [tuple(t) for t in triangles]:
        invalid("Appended mesh does not read back to the same triangles.")
    if len(mesh_positions(raw, verified, added)) != len(vertex_records):
        invalid("Appended mesh does not read back to the same vertices.")
    return raw


COMPONENT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
MAX_GLTF = 64 * 1024 * 1024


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
    records = [
        encode_vertex(p, n, uv) for p, n, uv in zip(positions, normals, geometry["uvs"], strict=True)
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
    records = [encode_vertex(p, n, uv) for p, n, uv in zip(positions, normals, uvs, strict=True)]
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
    records = [
        encode_vertex(p, n, uv) for p, n, uv in zip(positions, normals, uvs, strict=True)
    ]
    return build_static_mod(donor_raw, records, triangles)
