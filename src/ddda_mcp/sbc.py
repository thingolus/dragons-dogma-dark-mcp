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
# Words every shipped file carries (60 of 60 files, 390 of 390 chunks surveyed). In-game, a tree
# chunk written with zeros in their place hung the load of its cell; the same tree with them loaded.
FILE_WORD = bytes.fromhex("1421df77")  # file header +0x04
CHUNK_WORD = bytes.fromhex("247bb177")  # BVHC header +0x04
NODE_FILL = bytes.fromhex("cdcdcdcd")  # node +0x0c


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
                    "index": index,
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
            first, second, _count, _shared, group = struct.unpack_from(
                "<5H", raw, model["faces_off"] + 10 * index
            )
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


def _face_boxes(vertices, triangles):
    """Padded box of every triangle (three-argument min and max: the same values, faster)."""
    out = []
    for i0, i1, i2 in triangles:
        a, b, c = vertices[i0], vertices[i1], vertices[i2]
        out.append(
            _padded(
                [min(a[0], b[0], c[0]), min(a[1], b[1], c[1]), min(a[2], b[2], c[2])],
                [max(a[0], b[0], c[0]), max(a[1], b[1], c[1]), max(a[2], b[2], c[2])],
            )
        )
    return out


def _edge_bytes(vertices, triangles):
    """0 boundary/non-manifold, 4 concave neighbor, 2 other neighbor (measured correlation)."""
    edges = {}
    for t_index, tri in enumerate(triangles):
        i0, i1, i2 = tri
        for a, b in ((i0, i1), (i1, i2), (i2, i0)):
            key = (a, b) if a < b else (b, a)
            users = edges.get(key)
            if users is None:
                edges[key] = [t_index]
            else:
                users.append(t_index)
    out = []
    for t_index, tri in enumerate(triangles):
        i0, i1, i2 = tri
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = vertices[i0], vertices[i1], vertices[i2]
        ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        scale = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        row = bytearray(4)
        for e, (a, b) in enumerate(((i0, i1), (i1, i2), (i2, i0))):
            users = [u for u in edges[(a, b) if a < b else (b, a)] if u != t_index]
            if len(users) != 1:
                continue  # boundary or non-manifold: 0
            ox, oy, oz = next(vertices[i] for i in triangles[users[0]] if i not in (a, b))
            height = (nx * (ox - ax) + ny * (oy - ay) + nz * (oz - az)) / scale
            row[e] = 4 if height > 1.0 else 2
        out.append(bytes(row))
    return out


def _build_bvh(boxes):
    """4-way tree over leaf boxes; returns node records in parent-before-child order."""
    nodes = []

    def union(indices):
        # One pass over the boxes (the same minima and maxima as per-axis min/max, faster).
        (lx, ly, lz), (hx, hy, hz) = boxes[indices[0]]
        for i in indices[1:]:
            (ax, ay, az), (bx, by, bz) = boxes[i]
            if ax < lx:
                lx = ax
            if ay < ly:
                ly = ay
            if az < lz:
                lz = az
            if bx > hx:
                hx = bx
            if by > hy:
                hy = by
            if bz > hz:
                hz = bz
        return [lx, ly, lz], [hx, hy, hz]

    def split(indices, box):
        if len(indices) <= 4:
            return [[i] for i in indices]
        lo, hi = box
        axis = max(range(3), key=lambda k: hi[k] - lo[k])
        ordered = sorted(indices, key=lambda i: boxes[i][0][axis] + boxes[i][1][axis])
        size = -(-len(ordered) // 4)
        return [ordered[i : i + size] for i in range(0, len(ordered), size)]

    def emit(indices, box):
        slot = len(nodes)
        nodes.append(None)
        mask, children, slot_boxes = 0, [0, 0, 0, 0], [([0.0] * 3, [0.0] * 3)] * 4
        pending = []
        for position, group in enumerate(split(indices, box)):
            if len(group) == 1:
                mask |= 0x10 << position
                children[position] = group[0]
                slot_boxes[position] = boxes[group[0]]
            else:
                mask |= 1 << position
                slot_boxes[position] = union(group)
                pending.append((position, group, slot_boxes[position]))
        nodes[slot] = [mask, children, slot_boxes]
        for position, group, group_box in pending:
            children[position] = emit(group, group_box)  # the box this node already holds for the group
        return slot

    everything = list(range(len(boxes)))
    emit(everything, union(everything) if everything else ([0.0] * 3, [0.0] * 3))
    return nodes


def _root_box(boxes):
    """Union of leaf boxes: what shipped files store in a chunk header (32,425 of 32,425 parts)."""
    return (
        [min(b[0][k] for b in boxes) for k in range(3)],
        [max(b[1][k] for b in boxes) for k in range(3)],
    )


def _pack_chunk(nodes, lo, hi):
    header = bytearray(CHUNK_HEADER)
    header[:4] = b"BVHC"
    header[4:8] = CHUNK_WORD
    struct.pack_into("<I", header, 8, 1)
    struct.pack_into("<3f", header, 0x10, *lo)
    struct.pack_into("<3f", header, 0x20, *hi)
    struct.pack_into("<I", header, 0x30, len(nodes))
    body = bytearray()
    for mask, children, slot_boxes in nodes:
        record = bytearray(NODE_SIZE)
        record[12:16] = NODE_FILL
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
    output: every face is one triangle, the constant header words are written, and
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
    face_boxes = _face_boxes(vertices, triangles)
    nodes = _build_bvh(face_boxes)
    top = [[0x10, [0, 0, 0, 0], [(lo, hi)] * 4]]
    header = bytearray(0x54)
    header[:4] = b"SBC\xff"
    header[4:8] = FILE_WORD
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
    raw = (
        bytes(header)
        + bytes(part)
        + _pack_chunk(nodes, *_root_box(face_boxes))
        + _pack_chunk(top, lo, hi)
        + bytes(body)
    )
    verified = parse_sbc(raw)
    leaves = bvh_leaves(raw, verified)
    if sorted(leaves[0]) != list(range(len(triangles))) or leaves[1] != [0]:
        invalid("Synthesized BVH does not cover every face exactly once.")
    return raw


def append_collision_part(raw, vertices, triangles, group_index=0, part_group_id=None, triangle_groups=None):
    """Add one part to an existing collision resource without touching existing parts.

    Existing part records, per-part BVH chunks, triangles, vertices, group
    records and face records are copied byte for byte. Only the header
    totals, the new part (record, BVH chunk, triangles, vertices, faces) and
    the top-level tree over parts are written fresh. `group_index` selects an
    existing surface group for the new faces, or `triangle_groups` one per
    triangle; `part_group_id` defaults to the id of the first part.
    Synthetic until a native trial.
    """
    model = parse_sbc(raw)
    groups = [group_index] * len(triangles) if triangle_groups is None else list(triangle_groups)
    if len(groups) != len(triangles) or not all(
        type(g) is int and 0 <= g < max(model["group_count"], 1) for g in groups
    ):
        invalid("Every new collision triangle needs an existing collision group.")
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
    face_boxes = _face_boxes(vertices, triangles)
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
        struct.pack("<5H", index, 0xFFFF, 0xFFFF, 0xFFFF, group) for index, group in enumerate(groups)
    )
    result = (
        bytes(header)
        + raw[0x54:parts_end]
        + bytes(part)
        + old_chunks
        + _pack_chunk(part_nodes, *_root_box(face_boxes))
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


def _part_positions(raw, model, skip=None):
    """Triangles of every part as vertex positions with their surface group, keyed by part."""
    vertices = collision_vertices(raw, model)
    group_of = {}
    for face in collision_faces(raw, model):
        start = model["parts"][face["part"]]["triangle_start"]
        for number in face["triangles"]:
            group_of[start + number] = face["group"]
    out = {}
    for tri in collision_triangles(raw, model):
        if tri["part"] != skip:
            row = (tuple(vertices[i] for i in tri["indices"]), group_of.get(tri["index"]))
            out.setdefault(tri["part"], []).append(row)
    return out


def remove_collision_part(raw, part_index):
    """Take one part out of a collision resource.

    The part's record, tree, triangles, vertices and faces are dropped and
    the start offsets of later parts move down; every other part's bytes
    stay as they are. The tree over parts and the file bounds are written
    fresh from the remaining parts. Later parts are renumbered. Synthetic
    until a native trial.
    """
    model = parse_sbc(raw)
    count = model["part_count"]
    if count < 2:
        invalid("The last part of a collision resource cannot be removed.")
    if type(part_index) is not int or not 0 <= part_index < count:
        invalid("The collision part to remove does not exist.")
    parts = model["parts"]
    faces = triangles = vertices = 0
    for part in parts:
        if (part["face_start"], part["triangle_start"], part["vertex_start"]) != (faces, triangles, vertices):
            invalid("Collision parts are not stored one after another.")
        faces += part["face_count"]
        triangles += part["triangle_count"]
        vertices += part["vertex_count"]
    if (faces, triangles, vertices) != (model["face_count"], model["triangle_count"], model["vertex_count"]):
        invalid("Collision parts do not account for every face, triangle and vertex.")
    target = parts[part_index]
    records = bytearray(raw[0x54 : 0x54 + PART_SIZE * count])
    for part in parts[part_index + 1 :]:
        at = PART_SIZE * part["part"] + 0x2C
        struct.pack_into("<I", records, at, part["face_start"] - target["face_count"])
        struct.pack_into("<I", records, at + 8, part["triangle_start"] - target["triangle_count"])
        struct.pack_into("<I", records, at + 16, part["vertex_start"] - target["vertex_count"])
    del records[PART_SIZE * part_index : PART_SIZE * (part_index + 1)]
    chunks = model["chunks"]
    kept_chunks, kept_nodes = b"", 0
    for index in range(count):
        if index != part_index:
            kept_chunks += raw[chunks[index]["offset"] : chunks[index + 1]["offset"]]
            kept_nodes += chunks[index]["nodes"]
    bounds = [(list(p["box_min"]), list(p["box_max"])) for p in parts if p["part"] != part_index]
    top_nodes = _build_bvh(bounds)
    lo, hi = _root_box(bounds)

    def without(start, size, first, number):
        return (
            raw[start : start + size * first]
            + raw[start + size * (first + number) : start + size * model_total[size]]
        )

    model_total = {32: model["triangle_count"], 16: model["vertex_count"], 10: model["face_count"]}
    header = bytearray(raw[:0x54])
    struct.pack_into("<H", header, 0x10, count - 1)
    struct.pack_into(
        "<3I",
        header,
        0x14,
        model["face_count"] - target["face_count"],
        model["triangle_count"] - target["triangle_count"],
        model["vertex_count"] - target["vertex_count"],
    )
    struct.pack_into("<3f", header, 0x30, *lo)
    struct.pack_into("<3f", header, 0x40, *hi)
    struct.pack_into("<I", header, 0x50, NODE_SIZE * (kept_nodes + len(top_nodes)))
    result = (
        bytes(header)
        + bytes(records)
        + kept_chunks
        + _pack_chunk(top_nodes, lo, hi)
        + without(model["triangles_off"], 32, target["triangle_start"], target["triangle_count"])
        + without(model["vertices_off"], 16, target["vertex_start"], target["vertex_count"])
        + raw[model["groups_off"] : model["faces_off"]]
        + without(model["faces_off"], 10, target["face_start"], target["face_count"])
    )
    verified = parse_sbc(result)
    before = _part_positions(raw, model, skip=part_index)
    after = _part_positions(result, verified)
    expected = [before.get(p["part"], []) for p in parts if p["part"] != part_index]
    if sorted(bvh_leaves(result, verified)[-1]) != list(range(count - 1)) or expected != [
        after.get(index, []) for index in range(count - 1)
    ]:
        invalid("Collision did not read back consistently after removing the part.")
    return result


def cut_collision(raw, drop):
    """Remove the triangles `drop` selects; parts that lose triangles are rebuilt from the rest.

    `drop(part, flag_word, (a, b, c))` gets the part number, the flag word
    of the triangle's surface group and its three vertex positions. A part
    that loses triangles is written again from its remaining ones (same
    surface groups and part group id, single-triangle faces, a fresh tree
    and edge bytes) and moves to the end of the file; a part that loses all
    of them disappears; untouched parts keep their bytes. Returns
    (bytes, stats). Synthetic until a native trial.
    """
    model = parse_sbc(raw)
    words = [
        struct.unpack_from("<I", raw, model["groups_off"] + 32 * g)[0] for g in range(model["group_count"])
    ]
    plan, removed = [], 0
    for part, rows in sorted(_part_positions(raw, model).items()):
        kept = []
        for positions, group in rows:
            if group is None or group >= len(words):
                invalid("A collision triangle has no usable surface group.")
            if not drop(part, words[group], positions):
                kept.append((positions, group))
        if len(kept) != len(rows):
            removed += len(rows) - len(kept)
            plan.append((part, kept))
    if not plan:
        raise ToolFailure("collision_unsupported", "No collision triangle matched.")
    if len(plan) == model["part_count"] and not any(kept for _part, kept in plan):
        invalid("The cut would leave the collision resource empty.")
    out, rebuilt, emptied = raw, [], []
    for part, kept in sorted(plan, reverse=True):
        if kept:
            index_of, vertices, triangles = {}, [], []
            for positions, _group in kept:
                tri = []
                for p in positions:
                    if p not in index_of:
                        index_of[p] = len(vertices)
                        vertices.append(p)
                    tri.append(index_of[p])
                triangles.append(tuple(tri))
            out = append_collision_part(
                out,
                vertices,
                triangles,
                part_group_id=model["parts"][part]["group"],
                triangle_groups=[group for _positions, group in kept],
            )
            rebuilt.append(part)
        else:
            emptied.append(part)
        out = remove_collision_part(out, part)
    return out, {
        "removed_triangles": removed,
        "triangles": [model["triangle_count"], parse_sbc(out)["triangle_count"]],
        "parts": [model["part_count"], parse_sbc(out)["part_count"]],
        "rebuilt_parts": sorted(rebuilt),
        "removed_parts": sorted(emptied),
    }


def _f32(values):
    return struct.unpack(f"<{len(values)}f", struct.pack(f"<{len(values)}f", *values))


def _slot_box(raw, at, slot):
    lo = [struct.unpack_from("<f", raw, at + 16 + 16 * axis + 4 * slot)[0] for axis in range(3)]
    hi = [struct.unpack_from("<f", raw, at + 64 + 16 * axis + 4 * slot)[0] for axis in range(3)]
    return lo, hi


def _same_box(a, b):
    return _f32(a[0]) == _f32(b[0]) and _f32(a[1]) == _f32(b[1])


def _refit_chunk(out, chunk, leaf_count, leaf_box, leaf_dirty, rewrite_all, stats):
    """Refit one BVHC chunk bottom-up, keeping its shape. Returns (root box, dirty)."""
    count = chunk["nodes"]
    boxes, dirty = [None] * count, [False] * count
    for node in reversed(range(count)):
        at = chunk["offset"] + CHUNK_HEADER + NODE_SIZE * node
        mask = out[at]
        children = struct.unpack_from("<4H", out, at + 4)
        used = []
        for slot in range(4):
            if mask & (0x10 << slot):
                if children[slot] >= leaf_count:
                    invalid("BVH leaf references a face or part that does not exist.")
                box, changed, label = leaf_box(children[slot]), leaf_dirty(children[slot]), "leaf_slots"
            elif mask & (1 << slot):
                if not node < children[slot] < count:
                    invalid("BVH child node reference is out of order.")
                box, changed, label = boxes[children[slot]], dirty[children[slot]], "node_slots"
            else:
                continue
            if box is None:
                invalid("BVH node references an empty child.")
            stats[label] += 1
            stats[label + "_as_stored"] += _same_box(box, _slot_box(out, at, slot))
            if changed or rewrite_all:
                for axis in range(3):
                    struct.pack_into("<f", out, at + 16 + 16 * axis + 4 * slot, box[0][axis])
                    struct.pack_into("<f", out, at + 64 + 16 * axis + 4 * slot, box[1][axis])
            used.append(box)
            dirty[node] = dirty[node] or changed
        if used:
            boxes[node] = (
                [min(b[0][k] for b in used) for k in range(3)],
                [max(b[1][k] for b in used) for k in range(3)],
            )
    return (boxes[0], dirty[0]) if count else (None, False)


def refit_collision(raw, new_positions=None, rewrite_all=False):
    """Move vertices of an existing collision resource and refit what depends on them.

    `new_positions` maps global vertex indices to (x, y, z). Parts, tree
    shapes, triangle indices and attribute bytes, surface groups and faces
    are kept. For every triangle that touches a moved vertex the normal is
    recomputed, and the bounding boxes along its path are refitted: leaf
    slot, ancestor slots, chunk header, part record, the tree over parts and
    the file bounds. Everything else keeps its bytes, so a call that moves
    nothing returns the input unchanged. `rewrite_all` rewrites every box
    from the rules instead and exists to measure those rules against shipped
    files. Returns (bytes, stats). Synthetic until a native trial.
    """
    from collections import Counter

    model = parse_sbc(raw)
    out = bytearray(raw)
    vertices = collision_vertices(raw, model)
    moved = set()
    for index, position in (new_positions or {}).items():
        if type(index) is not int or not 0 <= index < len(vertices):
            invalid("new_positions names a vertex that does not exist.")
        if len(position) != 3 or not all(math.isfinite(c) and abs(c) < 1e7 for c in position):
            invalid("Collision vertices need three finite coordinates.")
        packed = _f32(position)
        if packed != vertices[index]:
            vertices[index] = packed
            moved.add(index)
            struct.pack_into("<3f", out, model["vertices_off"] + 16 * index, *packed)
    stats = Counter()
    part_boxes, part_dirty = [], []
    for part, chunk in zip(model["parts"], model["chunks"], strict=False):
        base = part["vertex_start"]
        triangles, triangle_dirty = [], []
        for t in range(part["triangle_count"]):
            at = model["triangles_off"] + 32 * (part["triangle_start"] + t)
            a, b, c = struct.unpack_from("<3H", out, at + 12)
            if max(a, b, c) >= part["vertex_count"]:
                invalid("Collision triangle references a vertex outside its part.")
            indices = (base + a, base + b, base + c)
            changed = any(i in moved for i in indices)
            triangles.append(indices)
            triangle_dirty.append(changed)
            if changed or rewrite_all:
                pts = [vertices[i] for i in indices]
                normal = _cross(_sub(pts[1], pts[0]), _sub(pts[2], pts[0]))
                length = math.sqrt(_dot(normal, normal))
                if length < 1e-9:
                    if changed:
                        invalid("The move collapses a collision triangle.")
                    stats["degenerate_stored_triangles"] += 1
                    continue
                unit = [c / length for c in normal]
                stored = struct.unpack_from("<3f", out, at)
                stats["normals"] += 1
                stats["normals_within_1e-3"] += max(abs(unit[k] - stored[k]) for k in range(3)) < 1e-3
                if changed:
                    struct.pack_into("<3f", out, at, *unit)
        faces = []
        for f in range(part["face_count"]):
            first, second = struct.unpack_from("<2H", out, model["faces_off"] + 10 * (part["face_start"] + f))
            members = [first] if second == 0xFFFF else [first, second]
            if max(members) >= part["triangle_count"]:
                invalid("Collision face references a triangle outside its part.")
            faces.append(members)

        def leaf_box(face, faces=faces, triangles=triangles):
            return _padded(*_box([vertices[i] for t in faces[face] for i in triangles[t]]))

        def leaf_dirty(face, faces=faces, triangle_dirty=triangle_dirty):
            return any(triangle_dirty[t] for t in faces[face])

        root, dirty = _refit_chunk(out, chunk, len(faces), leaf_box, leaf_dirty, rewrite_all, stats)
        record = 0x54 + PART_SIZE * part["part"]
        stored = (list(part["box_min"]), list(part["box_max"]))
        box = stored
        if part["vertex_count"]:
            fitted = _box(vertices[base : base + part["vertex_count"]])
            stats["part_boxes"] += 1
            stats["part_boxes_equal_vertex_box"] += _same_box(fitted, stored)
            stats["part_boxes_equal_tree_root"] += root is not None and _same_box(root, stored)
            if dirty or rewrite_all:
                box = fitted
                struct.pack_into("<3f", out, record, *box[0])
                struct.pack_into("<3f", out, record + 16, *box[1])
        if chunk["nodes"]:
            header = chunk["offset"]
            stored_header = (
                list(struct.unpack_from("<3f", out, header + 0x10)),
                list(struct.unpack_from("<3f", out, header + 0x20)),
            )
            stats["chunk_headers"] += 1
            stats["chunk_headers_equal_part_box"] += _same_box(box, stored_header)
            stats["chunk_headers_equal_tree_root"] += root is not None and _same_box(root, stored_header)
            if (dirty or rewrite_all) and root is not None:
                # The chunk header holds the tree's own root box (leaf padding
                # included), which is not always the part's vertex box.
                struct.pack_into("<3f", out, header + 0x10, *root[0])
                struct.pack_into("<3f", out, header + 0x20, *root[1])
        part_boxes.append(box)
        part_dirty.append(dirty)
    top = model["chunks"][-1]
    _root, dirty = _refit_chunk(
        out, top, len(part_boxes), lambda p: part_boxes[p], lambda p: part_dirty[p], rewrite_all, stats
    )
    whole = (
        [min(b[0][k] for b in part_boxes) for k in range(3)],
        [max(b[1][k] for b in part_boxes) for k in range(3)],
    )
    stored_whole = (list(model["box_min"]), list(model["box_max"]))
    stored_top = (
        list(struct.unpack_from("<3f", out, top["offset"] + 0x10)),
        list(struct.unpack_from("<3f", out, top["offset"] + 0x20)),
    )
    stats["file_box_equal_parts_union"] += _same_box(whole, stored_whole)
    stats["top_header_equal_parts_union"] += _same_box(whole, stored_top)
    if dirty or rewrite_all:
        struct.pack_into("<3f", out, 0x30, *whole[0])
        struct.pack_into("<3f", out, 0x40, *whole[1])
        struct.pack_into("<3f", out, top["offset"] + 0x10, *whole[0])
        struct.pack_into("<3f", out, top["offset"] + 0x20, *whole[1])
    result = bytes(out)
    verified = parse_sbc(result)
    if bvh_leaves(result, verified) != bvh_leaves(raw, model):
        invalid("Refitted collision did not keep its tree shape.")
    stats["moved_vertices"] = len(moved)
    stats["vertices"] = len(vertices)
    return result, dict(stats)


def deform_collision(raw, delta):
    """Shift collision vertex heights in place by delta(x, y, z); see refit_collision."""
    model = parse_sbc(raw)
    moves = {}
    largest_raise = largest_drop = 0.0
    for index, (x, y, z) in enumerate(collision_vertices(raw, model)):
        shift = float(delta(x, y, z))
        if not math.isfinite(shift) or abs(shift) > 1e6:
            invalid("Height change is not a finite, bounded number.")
        if shift:
            moves[index] = (x, y + shift, z)
            largest_raise, largest_drop = max(largest_raise, shift), max(largest_drop, -shift)
    result, stats = refit_collision(raw, moves)
    return result, {
        "vertices": stats["vertices"],
        "moved": stats["moved_vertices"],
        "largest_raise": largest_raise,
        "largest_drop": largest_drop,
        "parts": model["part_count"],
    }


def collision_from_model(mod_raw, lod=None, group_flags=1, group_id=0, kind=0, meshes=None):
    """Generate a collision resource from a MOD v212 model's reviewed meshes.

    `meshes` restricts the source to those mesh numbers (a stage model also
    holds sky and fog meshes nobody should collide with). Returns
    (sbc_bytes, stats). Synthetic until a native trial.
    """
    vertices, triangles, stats = model_triangles(mod_raw, lod=lod, meshes=meshes)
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


def surface_groups(raw, model):
    """Each surface group's flag word and how many floor, wall and ceiling triangles use it."""
    triangles = {t["index"]: t for t in collision_triangles(raw, model)}
    rows = [
        {
            "group": g,
            "flags": f"{struct.unpack_from('<I', raw, model['groups_off'] + 32 * g)[0]:#x}",
            "triangles": 0,
            "floor": 0,
            "wall": 0,
            "ceiling": 0,
        }
        for g in range(model["group_count"])
    ]
    for face in collision_faces(raw, model):
        if face["group"] >= len(rows):
            continue
        start = model["parts"][face["part"]]["triangle_start"]
        for number in face["triangles"]:
            if start + number not in triangles:
                continue
            up = triangles[start + number]["normal"][1]
            row = rows[face["group"]]
            row["triangles"] += 1
            row["floor" if up > 0.7 else "ceiling" if up < -0.7 else "wall"] += 1
    return rows


def collision_summary(raw):
    model = parse_sbc(raw)
    return {
        "kind": model["kind"],
        "groups": surface_groups(raw, model),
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
        "limitations": "Structural read only: attribute bytes, group flag bits, face records and "
        "BVH node semantics are not interpreted; engine collision behavior is unverified. Floor "
        "means a triangle facing up within about 45 degrees.",
    }
