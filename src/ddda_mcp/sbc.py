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
        if tri_start + tris > tri_count or vertex_start + vertices > vertex_count:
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
