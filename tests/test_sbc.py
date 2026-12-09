import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.sbc import collision_summary, collision_triangles, collision_vertices, parse_sbc


def bvh_chunk(nodes):
    header = bytearray(0x40)
    header[:4] = b"BVHC"
    struct.pack_into("<I", header, 0x30, nodes)
    return bytes(header) + b"\0" * (112 * nodes)


def build_sbc(parts, kind=0):
    """Synthetic SBC: parts = [(vertices, triangles, group)], triangles part-relative."""
    vertices_all, triangles_all, part_table = [], [], b""
    for vertices, triangles, group in parts:
        xs, ys, zs = zip(*vertices, strict=True)
        record = bytearray(80)
        struct.pack_into("<3f", record, 0, min(xs), min(ys), min(zs))
        struct.pack_into("<3f", record, 16, max(xs), max(ys), max(zs))
        struct.pack_into(
            "<7I",
            record,
            0x2C,
            len(triangles_all),
            len(triangles),
            len(triangles_all),
            len(triangles),
            len(vertices_all),
            len(vertices),
            group,
        )
        part_table += record
        vertices_all += vertices
        triangles_all += triangles
    chunks = b"".join(bvh_chunk(1) for _ in range(len(parts) + 1))
    header = bytearray(0x54)
    header[:4] = b"SBC\xff"
    struct.pack_into("<HH", header, 0x10, len(parts), 1)
    struct.pack_into("<3I", header, 0x14, len(triangles_all), len(triangles_all), len(vertices_all))
    struct.pack_into("<I", header, 0x20, kind)
    struct.pack_into("<I", header, 0x50, 112 * (len(parts) + 1))
    triangle_bytes = b""
    for a, b, c in triangles_all:
        record = bytearray(32)
        struct.pack_into("<3f", record, 0, 0.0, 1.0, 0.0)
        struct.pack_into("<3H", record, 12, a, b, c)
        record[24:28] = b"\x02\x02\x02\x00"
        triangle_bytes += record
    vertex_bytes = b"".join(struct.pack("<4f", *v, 0.0) for v in vertices_all)
    groups = b"\0" * 32
    faces = b"".join(struct.pack("<5H", 0, i, 0xFFFF, 0xFFFF, 0xFFFF) for i in range(len(triangles_all)))
    return bytes(header) + part_table + chunks + triangle_bytes + vertex_bytes + groups + faces


QUAD = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 0.0, 10.0), (10.0, 0.0, 10.0)]


def test_single_part_round_trip():
    raw = build_sbc([(QUAD, [(0, 1, 2), (1, 3, 2)], 47)])
    model = parse_sbc(raw)
    assert (model["part_count"], model["triangle_count"], model["vertex_count"]) == (1, 2, 4)
    assert collision_vertices(raw, model)[3] == (10.0, 0.0, 10.0)
    triangles = collision_triangles(raw, model)
    assert [t["indices"] for t in triangles] == [(0, 1, 2), (1, 3, 2)]
    assert triangles[0]["attributes"] == "02020200"
    assert collision_summary(raw)["parts"][0]["group"] == 47


def test_multi_part_indices_are_part_relative():
    shifted = [(x + 100.0, y, z) for x, y, z in QUAD]
    raw = build_sbc([(QUAD, [(0, 1, 2)], 1), (shifted, [(0, 1, 2), (1, 3, 2)], 2)], kind=1)
    model = parse_sbc(raw)
    triangles = collision_triangles(raw, model)
    assert [t["indices"] for t in triangles] == [(0, 1, 2), (4, 5, 6), (5, 7, 6)]
    assert model["kind"] == 1
    assert collision_summary(raw)["bvh_chunks"] == [1, 1, 1]


def test_truncated_and_inconsistent_resources_refused():
    raw = build_sbc([(QUAD, [(0, 1, 2)], 1)])
    with pytest.raises(ToolFailure) as failure:
        parse_sbc(raw[:-1])
    assert failure.value.code == "collision_layout"
    bad = bytearray(raw)
    struct.pack_into("<I", bad, 0x50, 999)
    with pytest.raises(ToolFailure):
        parse_sbc(bytes(bad))
    with pytest.raises(ToolFailure):
        parse_sbc(b"XYZ\xff" + raw[4:])


def test_out_of_part_vertex_reference_refused():
    raw = bytearray(build_sbc([(QUAD, [(0, 1, 2)], 1)]))
    model = parse_sbc(bytes(raw))
    struct.pack_into("<H", raw, model["triangles_off"] + 12, 9)
    with pytest.raises(ToolFailure):
        collision_triangles(bytes(raw), model)
