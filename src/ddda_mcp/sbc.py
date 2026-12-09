"""DDDA stage collision (SBC) reader — map editor milestone M6, read path.

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis of shipped collision resources (docs/MAP_EDITOR_RESEARCH.md).

Layout, validated by exact extent arithmetic on every parsed file:
  0x00 'SBC\\xff', 0x10 u16 parts, u16 groups, 0x14 u32 faces, tris, vertices,
  0x20 u32 kind flag, 0x30/0x40 bounds, 0x50 u32 total BVH node bytes,
  0x54 parts x 80 bytes (bounds, face/triangle/vertex start+count, group id),
  then parts+1 'BVHC' chunks (0x40 header + 112-byte 4-way nodes),
  triangles x 32 bytes, vertices x 16 bytes, groups x 32 bytes, faces x 10.
Several header words are serialized pointer residue and carry no meaning.
Reading says nothing about how the engine resolves collisions at runtime.
"""

import math
import struct

from .common import ToolFailure

MAX_SBC = 64 * 1024 * 1024
PART_SIZE = 80
NODE_SIZE = 112
CHUNK_HEADER = 0x40


def invalid(message):
    raise ToolFailure("collision_layout", message)


def parse_sbc(raw):
    if len(raw) < 0x54 or len(raw) > MAX_SBC or raw[:4] != b"SBC\xff":
        invalid("Expected an SBC collision resource.")
    part_count, group_count = struct.unpack_from("<HH", raw, 0x10)
    face_count, tri_count, vertex_count = struct.unpack_from("<3I", raw, 0x14)
    kind = struct.unpack_from("<I", raw, 0x20)[0]
    node_bytes = struct.unpack_from("<I", raw, 0x50)[0]
    if not (1 <= part_count <= 4096 and tri_count <= 2_000_000 and vertex_count <= 2_000_000):
        invalid("Collision counts are out of bounds.")
    pos = 0x54
    if pos + PART_SIZE * part_count > len(raw):
        invalid("Collision part table is truncated.")
    parts = []
    for index in range(part_count):
        at = pos + index * PART_SIZE
        box_min = struct.unpack_from("<3f", raw, at)
        box_max = struct.unpack_from("<3f", raw, at + 16)
        face_start, faces, tri_start, tris, vertex_start, vertices, group = struct.unpack_from(
            "<7I", raw, at + 0x2C
        )
        if (
            tri_start + tris > tri_count
            or vertex_start + vertices > vertex_count
            or face_start + faces > face_count
        ):
            invalid(f"Collision part {index} ranges exceed the file totals.")
        parts.append(
            {
                "part": index,
                "box_min": box_min,
                "box_max": box_max,
                "face_start": face_start,
                "face_count": faces,
                "triangle_start": tri_start,
                "triangle_count": tris,
                "vertex_start": vertex_start,
                "vertex_count": vertices,
                "group": group,
            }
        )
    pos += PART_SIZE * part_count
    if face_count > 4_000_000 or group_count > 4096:
        invalid("Collision counts are out of bounds.")
    chunks, total_nodes = [], 0
    for _ in range(part_count + 1):
        if raw[pos : pos + 4] != b"BVHC" or pos + CHUNK_HEADER > len(raw):
            invalid("Expected a BVHC chunk.")
        nodes = struct.unpack_from("<I", raw, pos + 0x30)[0]
        if nodes > 1_000_000 or pos + CHUNK_HEADER + NODE_SIZE * nodes > len(raw):
            invalid("BVHC chunk exceeds the resource.")
        chunks.append({"offset": pos, "nodes": nodes})
        total_nodes += nodes
        pos += CHUNK_HEADER + NODE_SIZE * nodes
    if total_nodes * NODE_SIZE != node_bytes:
        invalid("BVH node total differs from the header.")
    triangles_off = pos
    vertices_off = triangles_off + 32 * tri_count
    groups_off = vertices_off + 16 * vertex_count
    faces_off = groups_off + 32 * group_count
    if faces_off + 10 * face_count != len(raw):
        invalid("Collision sections do not account for the complete resource.")
    return {
        "kind": kind,
        "part_count": part_count,
        "group_count": group_count,
        "face_count": face_count,
        "triangle_count": tri_count,
        "vertex_count": vertex_count,
        "box_min": struct.unpack_from("<3f", raw, 0x30),
        "box_max": struct.unpack_from("<3f", raw, 0x40),
        "parts": parts,
        "chunks": chunks,
        "triangles_off": triangles_off,
        "vertices_off": vertices_off,
        "groups_off": groups_off,
        "faces_off": faces_off,
    }


def collision_vertices(raw, model):
    out = []
    for index in range(model["vertex_count"]):
        x, y, z = struct.unpack_from("<3f", raw, model["vertices_off"] + 16 * index)
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            invalid("Nonfinite collision vertex.")
        out.append((x, y, z))
    return out


def collision_triangles(raw, model):
    """Triangles as global vertex-index triples plus normal and attribute bytes."""
    out = []
    for part in model["parts"]:
        for index in range(part["triangle_start"], part["triangle_start"] + part["triangle_count"]):
            at = model["triangles_off"] + 32 * index
            normal = struct.unpack_from("<3f", raw, at)
            a, b, c = struct.unpack_from("<3H", raw, at + 12)
            attributes = raw[at + 24 : at + 28]
            base = part["vertex_start"]
            if max(a, b, c) >= part["vertex_count"]:
                invalid(f"Collision triangle {index} references a vertex outside its part.")
            out.append(
                {
                    "part": part["part"],
                    "indices": (base + a, base + b, base + c),
                    "normal": normal,
                    "attributes": attributes.hex(),
                }
            )
    return out


def collision_faces(raw, model):
    """Face records: one or two part-relative triangle indices plus a group index."""
    out = []
    for part in model["parts"]:
        for index in range(part["face_start"], part["face_start"] + part["face_count"]):
            first, second, _count, _shared, group = struct.unpack_from("<5H", raw, model["faces_off"] + 10 * index)
            triangles = [first] if second == 0xFFFF else [first, second]
            if max(triangles) >= part["triangle_count"]:
                invalid(f"Collision face {index} references a triangle outside its part.")
            out.append({"part": part["part"], "triangles": triangles, "group": group})
    return out


def bvh_leaves(raw, model):
    """Leaf references per chunk: part-relative face indices, or part indices for the top tree.

    Each node's type byte holds two slot masks: the low nibble marks slots
    that reference child nodes, the high nibble marks slots that reference
    leaves. Verified on every shipped collision resource: masks never
    overlap, child nodes follow their parent, and each part's leaves cover
    its faces exactly once.
    """
    out = []
    for chunk in model["chunks"]:
        leaves = []
        for node in range(chunk["nodes"]):
            at = chunk["offset"] + CHUNK_HEADER + NODE_SIZE * node
            mask = raw[at]
            children = struct.unpack_from("<4H", raw, at + 4)
            if mask & 0x0F & (mask >> 4):
                invalid("BVH node slot is both a node and a leaf.")
            for slot in range(4):
                if mask & (1 << slot) and not node < children[slot] < chunk["nodes"]:
                    invalid("BVH child node reference is out of order.")
                if mask & (0x10 << slot):
                    leaves.append(children[slot])
        out.append(leaves)
    return out


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _box(points):
    lo = [min(p[k] for p in points) for k in range(3)]
    hi = [max(p[k] for p in points) for k in range(3)]
    return lo, hi


def _padded(lo, hi):
    # Shipped leaf boxes widen a zero-extent axis by one unit on both sides.
    lo, hi = list(lo), list(hi)
    for k in range(3):
        if hi[k] - lo[k] < 1e-6:
            lo[k] -= 1.0
            hi[k] += 1.0
    return lo, hi


def _edge_bytes(vertices, triangles):
    """0 boundary/non-manifold, 4 concave neighbor, 2 other neighbor (measured correlation)."""
    edges = {}
    for t_index, tri in enumerate(triangles):
        for e in range(3):
            a, b = tri[e], tri[(e + 1) % 3]
            edges.setdefault((min(a, b), max(a, b)), []).append(t_index)
    out = []
    for t_index, tri in enumerate(triangles):
        pts = [vertices[i] for i in tri]
        normal = _cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0]))
        scale = math.sqrt(_dot(normal, normal)) or 1.0
        row = []
        for e in range(3):
            a, b = tri[e], tri[(e + 1) % 3]
            users = [u for u in edges[(min(a, b), max(a, b))] if u != t_index]
            if len(users) != 1:
                row.append(0)
                continue
            opposite = next(vertices[i] for i in triangles[users[0]] if i not in (a, b))
            height = _dot(normal, _sub(opposite, pts[0])) / scale
            row.append(4 if height > 1.0 else 2)
        out.append(bytes(row) + b"\0")
    return out


def _build_bvh(boxes):
    """4-way tree over leaf boxes; returns node records in parent-before-child order."""
    nodes = []

    def union(indices):
        lo = [min(boxes[i][0][k] for i in indices) for k in range(3)]
        hi = [max(boxes[i][1][k] for i in indices) for k in range(3)]
        return lo, hi

    def split(indices):
        if len(indices) <= 4:
            return [[i] for i in indices]
        lo, hi = union(indices)
        axis = max(range(3), key=lambda k: hi[k] - lo[k])
        ordered = sorted(indices, key=lambda i: boxes[i][0][axis] + boxes[i][1][axis])
        size = -(-len(ordered) // 4)
        return [ordered[i : i + size] for i in range(0, len(ordered), size)]

    def emit(indices):
        slot = len(nodes)
        nodes.append(None)
        mask, children, slot_boxes = 0, [0, 0, 0, 0], [([0.0] * 3, [0.0] * 3)] * 4
        pending = []
        for position, group in enumerate(split(indices)):
            if len(group) == 1:
                mask |= 0x10 << position
                children[position] = group[0]
                slot_boxes[position] = boxes[group[0]]
            else:
                mask |= 1 << position
                slot_boxes[position] = union(group)
                pending.append((position, group))
        nodes[slot] = [mask, children, slot_boxes]
        for position, group in pending:
            children[position] = emit(group)
        return slot

    emit(list(range(len(boxes))))
    return nodes


def _pack_chunk(nodes, lo, hi):
    header = bytearray(CHUNK_HEADER)
    header[:4] = b"BVHC"
    struct.pack_into("<I", header, 8, 1)
    struct.pack_into("<3f", header, 0x10, *lo)
    struct.pack_into("<3f", header, 0x20, *hi)
    struct.pack_into("<I", header, 0x30, len(nodes))
    body = bytearray()
    for mask, children, slot_boxes in nodes:
        record = bytearray(NODE_SIZE)
        record[:4] = bytes([mask]) * 4
        struct.pack_into("<4H", record, 4, *children)
        for axis in range(3):
            struct.pack_into("<4f", record, 16 + 16 * axis, *(slot_boxes[s][0][axis] for s in range(4)))
            struct.pack_into("<4f", record, 64 + 16 * axis, *(slot_boxes[s][1][axis] for s in range(4)))
        body += record
    return bytes(header) + bytes(body)


def build_sbc(vertices, triangles, group_flags=1, group_id=0, kind=0, triangle_groups=None):
    """Serialize a single-part collision resource from triangles.

    group_flags is one u32 or a list of them (one 32-byte group record each);
    triangle_groups optionally assigns a group index per triangle. Synthetic
    output: every face is one triangle, pointer-residue words are zero, and
    edge bytes follow the measured boundary/concave/other rule (96.8%
    agreement with shipped files rebuilt from their own triangles). The
    result reparses with this reader; whether the engine accepts it is
    unverified until a native trial.
    """
    flags = list(group_flags) if isinstance(group_flags, (list, tuple)) else [group_flags]
    if not 1 <= len(flags) <= 256 or not all(type(f) is int and 0 <= f <= 0xFFFFFFFF for f in flags):
        invalid("Collision groups need 1-256 unsigned 32-bit flag words.")
    assigned = list(triangle_groups) if triangle_groups is not None else [0] * len(triangles)
    if len(assigned) != len(triangles) or not all(type(g) is int and 0 <= g < len(flags) for g in assigned):
        invalid("triangle_groups must name an existing group for every triangle.")
    if not 1 <= len(triangles) <= 65535 or not 3 <= len(vertices) <= 65535:
        invalid("Collision synthesis supports 1-65535 triangles and 3-65535 vertices.")
    for tri in triangles:
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(vertices) for i in tri):
            invalid("Collision triangles need three distinct in-range vertex indices.")
    for v in vertices:
        if len(v) != 3 or not all(math.isfinite(c) for c in v):
            invalid("Collision vertices need three finite coordinates.")
    lo, hi = _box(vertices)
    face_boxes = [_padded(*_box([vertices[i] for i in tri])) for tri in triangles]
    nodes = _build_bvh(face_boxes)
    top = [[0x10, [0, 0, 0, 0], [(lo, hi)] * 4]]
    header = bytearray(0x54)
    header[:4] = b"SBC\xff"
    struct.pack_into("<HH", header, 0x10, 1, len(flags))
    struct.pack_into("<3I", header, 0x14, len(triangles), len(triangles), len(vertices))
    struct.pack_into("<I", header, 0x20, kind)
    struct.pack_into("<3f", header, 0x30, *lo)
    struct.pack_into("<3f", header, 0x40, *hi)
    struct.pack_into("<I", header, 0x50, NODE_SIZE * (len(nodes) + 1))
    part = bytearray(PART_SIZE)
    struct.pack_into("<3f", part, 0, *lo)
    struct.pack_into("<3f", part, 16, *hi)
    struct.pack_into("<7I", part, 0x2C, 0, len(triangles), 0, len(triangles), 0, len(vertices), group_id)
    body = bytearray()
    for tri, edge_bytes in zip(triangles, _edge_bytes(vertices, triangles), strict=True):
        pts = [vertices[i] for i in tri]
        normal = _cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0]))
        length = math.sqrt(_dot(normal, normal))
        if length < 1e-9:
            invalid("Degenerate collision triangle.")
        record = bytearray(32)
        struct.pack_into("<3f", record, 0, *(c / length for c in normal))
        struct.pack_into("<3H", record, 12, *tri)
        record[24:28] = edge_bytes
        body += record
    for v in vertices:
        body += struct.pack("<4f", *v, 0.0)
    for value in flags:
        group = bytearray(32)
        struct.pack_into("<I", group, 0, value)
        body += group
    for index, group_index in enumerate(assigned):
        body += struct.pack("<5H", index, 0xFFFF, 0xFFFF, 0xFFFF, group_index)
    raw = bytes(header) + bytes(part) + _pack_chunk(nodes, lo, hi) + _pack_chunk(top, lo, hi) + bytes(body)
    verified = parse_sbc(raw)
    leaves = bvh_leaves(raw, verified)
    if sorted(leaves[0]) != list(range(len(triangles))) or leaves[1] != [0]:
        invalid("Synthesized BVH does not cover every face exactly once.")
    return raw


def append_collision_part(raw, vertices, triangles, group_index=0, part_group_id=None):
    """Add one part to an existing collision resource without touching existing parts.

    Existing part records, per-part BVH chunks, triangles, vertices, group
    records and face records are copied byte for byte. Only the header
    totals, the new part (record, BVH chunk, triangles, vertices, faces) and
    the top-level tree over parts are written fresh. `group_index` selects an
    existing surface group for the new faces; `part_group_id` defaults to
    the id of the first part. Synthetic until a native trial.
    """
    model = parse_sbc(raw)
    if not 0 <= group_index < max(model["group_count"], 1):
        invalid("group_index must name an existing collision group.")
    if not 1 <= len(triangles) <= 65535 or not 3 <= len(vertices) <= 65535:
        invalid("A collision part supports 1-65535 triangles and 3-65535 vertices.")
    for tri in triangles:
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(vertices) for i in tri):
            invalid("Collision triangles need three distinct in-range vertex indices.")
    for v in vertices:
        if len(v) != 3 or not all(math.isfinite(c) for c in v):
            invalid("Collision vertices need three finite coordinates.")
    if model["part_count"] >= 4096:
        invalid("Collision resource already holds the maximum number of parts.")
    lo, hi = _box(vertices)
    face_boxes = [_padded(*_box([vertices[i] for i in tri])) for tri in triangles]
    part_nodes = _build_bvh(face_boxes)
    part_bounds = [(list(p["box_min"]), list(p["box_max"])) for p in model["parts"]] + [(lo, hi)]
    top_nodes = _build_bvh(part_bounds)
    all_lo = [min(model["box_min"][k], lo[k]) for k in range(3)]
    all_hi = [max(model["box_max"][k], hi[k]) for k in range(3)]

    parts_end = 0x54 + PART_SIZE * model["part_count"]
    top = model["chunks"][-1]
    old_chunks = raw[parts_end : top["offset"]]
    old_node_count = sum(c["nodes"] for c in model["chunks"][:-1])
    header = bytearray(raw[:0x54])
    struct.pack_into("<H", header, 0x10, model["part_count"] + 1)
    struct.pack_into(
        "<3I",
        header,
        0x14,
        model["face_count"] + len(triangles),
        model["triangle_count"] + len(triangles),
        model["vertex_count"] + len(vertices),
    )
    struct.pack_into("<3f", header, 0x30, *all_lo)
    struct.pack_into("<3f", header, 0x40, *all_hi)
    struct.pack_into("<I", header, 0x50, NODE_SIZE * (old_node_count + len(part_nodes) + len(top_nodes)))
    part = bytearray(PART_SIZE)
    struct.pack_into("<3f", part, 0, *lo)
    struct.pack_into("<3f", part, 16, *hi)
    struct.pack_into(
        "<7I",
        part,
        0x2C,
        model["face_count"],
        len(triangles),
        model["triangle_count"],
        len(triangles),
        model["vertex_count"],
        len(vertices),
        model["parts"][0]["group"] if part_group_id is None else part_group_id,
    )
    new_triangles = bytearray()
    for tri, edge_bytes in zip(triangles, _edge_bytes(vertices, triangles), strict=True):
        pts = [vertices[i] for i in tri]
        normal = _cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0]))
        length = math.sqrt(_dot(normal, normal))
        if length < 1e-9:
            invalid("Degenerate collision triangle.")
        record = bytearray(32)
        struct.pack_into("<3f", record, 0, *(c / length for c in normal))
        struct.pack_into("<3H", record, 12, *tri)
        record[24:28] = edge_bytes
        new_triangles += record
    new_vertices = b"".join(struct.pack("<4f", *v, 0.0) for v in vertices)
    new_faces = b"".join(
        struct.pack("<5H", index, 0xFFFF, 0xFFFF, 0xFFFF, group_index) for index in range(len(triangles))
    )
    result = (
        bytes(header)
        + raw[0x54:parts_end]
        + bytes(part)
        + old_chunks
        + _pack_chunk(part_nodes, lo, hi)
        + _pack_chunk(top_nodes, all_lo, all_hi)
        + raw[model["triangles_off"] : model["vertices_off"]]
        + bytes(new_triangles)
        + raw[model["vertices_off"] : model["groups_off"]]
        + new_vertices
        + raw[model["groups_off"] : model["faces_off"]]
        + raw[model["faces_off"] :]
        + new_faces
    )
    verified = parse_sbc(result)
    leaves = bvh_leaves(result, verified)
    if (
        sorted(leaves[-1]) != list(range(verified["part_count"]))
        or sorted(leaves[-2]) != list(range(len(triangles)))
        or collision_triangles(result, verified)[: model["triangle_count"]] != collision_triangles(raw, model)
        or collision_vertices(result, verified)[: model["vertex_count"]] != collision_vertices(raw, model)
    ):
        invalid("Appended collision part did not read back consistently.")
    return result


def collision_from_model(mod_raw, lod=None, group_flags=1, group_id=0, kind=0):
    """Generate a collision resource from a MOD v212 model's reviewed meshes.

    Returns (sbc_bytes, stats). Synthetic until a native trial.
    """
    vertices, triangles, stats = model_triangles(mod_raw, lod=lod)
    raw = build_sbc(vertices, triangles, group_flags=group_flags, group_id=group_id, kind=kind)
    return raw, stats


def reference_surface(raw):
    """The surface settings most triangles of an existing collision file use.

    Returns the flag word of the group that covers the most triangles, the
    most common part group id and the file kind, for generating a
    replacement that behaves like the original's dominant surface. What the
    flag bits mean is unknown; they are copied, not interpreted.
    """
    from collections import Counter

    model = parse_sbc(raw)
    usage = Counter()
    for face in collision_faces(raw, model):
        usage[face["group"]] += len(face["triangles"])
    if not usage or max(usage) >= model["group_count"]:
        invalid("Collision file has no usable surface group.")
    group = usage.most_common(1)[0][0]
    parts = Counter()
    for part in model["parts"]:
        parts[part["group"]] += part["triangle_count"]
    return {
        "group_flags": struct.unpack_from("<I", raw, model["groups_off"] + 32 * group)[0],
        "group_id": parts.most_common(1)[0][0],
        "kind": model["kind"],
        "group_index": group,
        "share_of_triangles": usage[group] / sum(usage.values()),
    }


def model_triangles(mod_raw, lod=None, meshes=None):
    """Welded vertices and triangles of a MOD v212 model's reviewed meshes.

    Vertices are welded by position (render meshes split them at UV seams)
    so shared edges are found; degenerate and duplicate triangles are
    dropped. `meshes` optionally restricts the result to mesh indices.
    """
    from .mod_mesh import (
        F32_POSITION_FORMATS,
        QUANTIZED_POSITION_FORMATS,
        mesh_positions,
        mesh_strip,
        parse_mod,
        strip_triangles,
    )

    model = parse_mod(mod_raw)
    index_of, vertices, triangles, seen = {}, [], [], set()
    skipped_meshes = dropped = 0
    for mesh in model["meshes"]:
        if mesh["format"] not in F32_POSITION_FORMATS and mesh["format"] not in QUANTIZED_POSITION_FORMATS:
            skipped_meshes += 1
            continue
        if lod is not None and mesh["lod"] not in (lod, 0xFF):
            continue
        if meshes is not None and mesh["mesh"] not in meshes:
            continue
        positions = mesh_positions(mod_raw, model, mesh)
        for tri in strip_triangles(mesh_strip(mod_raw, model, mesh)):
            welded = []
            for index in tri:
                p = positions[index]
                key = (round(p[0], 2), round(p[1], 2), round(p[2], 2))
                if key not in index_of:
                    index_of[key] = len(vertices)
                    vertices.append(p)
                welded.append(index_of[key])
            identity = tuple(sorted(welded))
            if len(set(welded)) != 3 or identity in seen:
                dropped += 1
                continue
            pts = [vertices[i] for i in welded]
            normal = _cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0]))
            if _dot(normal, normal) < 1e-12:
                dropped += 1
                continue
            seen.add(identity)
            triangles.append(tuple(welded))
    if not triangles:
        raise ToolFailure("collision_unsupported", "No reviewed mesh produced collision triangles.")
    return (
        vertices,
        triangles,
        {
            "triangles": len(triangles),
            "vertices": len(vertices),
            "dropped_triangles": dropped,
            "skipped_meshes": skipped_meshes,
        },
    )


def collision_summary(raw):
    model = parse_sbc(raw)
    return {
        "kind": model["kind"],
        "parts": [
            {
                "part": p["part"],
                "triangles": p["triangle_count"],
                "vertices": p["vertex_count"],
                "faces": p["face_count"],
                "group": p["group"],
                "box_min": list(p["box_min"]),
                "box_max": list(p["box_max"]),
            }
            for p in model["parts"]
        ],
        "triangle_count": model["triangle_count"],
        "vertex_count": model["vertex_count"],
        "face_count": model["face_count"],
        "group_count": model["group_count"],
        "bvh_chunks": [c["nodes"] for c in model["chunks"]],
        "box_min": list(model["box_min"]),
        "box_max": list(model["box_max"]),
        "limitations": "Structural read only: attribute bytes, group records, face records and "
        "BVH node semantics are not interpreted; engine collision behavior is unverified.",
    }
