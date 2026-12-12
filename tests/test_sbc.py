import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.sbc import (
    build_sbc,
    bvh_leaves,
    collision_faces,
    collision_from_model,
    collision_summary,
    collision_triangles,
    collision_vertices,
    parse_sbc,
)


def bvh_chunk(nodes):
    header = bytearray(0x40)
    header[:4] = b"BVHC"
    struct.pack_into("<I", header, 0x30, nodes)
    return bytes(header) + b"\0" * (112 * nodes)


def fixture_sbc(parts, kind=0):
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
    # one face per triangle: part-relative triangle number, no second triangle, surface group 0
    faces = b"".join(
        struct.pack("<5H", local, 0xFFFF, 0, 0, 0)
        for _v, triangles, _g in parts
        for local in range(len(triangles))
    )
    return bytes(header) + part_table + chunks + triangle_bytes + vertex_bytes + groups + faces


QUAD = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 0.0, 10.0), (10.0, 0.0, 10.0)]


def test_single_part_round_trip():
    raw = fixture_sbc([(QUAD, [(0, 1, 2), (1, 3, 2)], 47)])
    model = parse_sbc(raw)
    assert (model["part_count"], model["triangle_count"], model["vertex_count"]) == (1, 2, 4)
    assert collision_vertices(raw, model)[3] == (10.0, 0.0, 10.0)
    triangles = collision_triangles(raw, model)
    assert [t["indices"] for t in triangles] == [(0, 1, 2), (1, 3, 2)]
    assert triangles[0]["attributes"] == "02020200"
    assert collision_summary(raw)["parts"][0]["group"] == 47


def test_multi_part_indices_are_part_relative():
    shifted = [(x + 100.0, y, z) for x, y, z in QUAD]
    raw = fixture_sbc([(QUAD, [(0, 1, 2)], 1), (shifted, [(0, 1, 2), (1, 3, 2)], 2)], kind=1)
    model = parse_sbc(raw)
    triangles = collision_triangles(raw, model)
    assert [t["indices"] for t in triangles] == [(0, 1, 2), (4, 5, 6), (5, 7, 6)]
    assert model["kind"] == 1
    assert collision_summary(raw)["bvh_chunks"] == [1, 1, 1]


def test_truncated_and_inconsistent_resources_refused():
    raw = fixture_sbc([(QUAD, [(0, 1, 2)], 1)])
    with pytest.raises(ToolFailure) as failure:
        parse_sbc(raw[:-1])
    assert failure.value.code == "collision_layout"
    bad = bytearray(raw)
    struct.pack_into("<I", bad, 0x50, 999)
    with pytest.raises(ToolFailure):
        parse_sbc(bytes(bad))
    with pytest.raises(ToolFailure):
        parse_sbc(b"XYZ\xff" + raw[4:])


def grid(n):
    """n x n quad grid with a raised centre row so some shared edges are concave."""
    vertices = [(float(x), 5.0 if y == n // 2 else 0.0, float(y)) for y in range(n + 1) for x in range(n + 1)]
    triangles = []
    for y in range(n):
        for x in range(n):
            a = y * (n + 1) + x
            b, c, d = a + 1, a + n + 1, a + n + 2
            triangles += [(a, c, b), (b, c, d)]
    return vertices, triangles


def test_build_sbc_reparses_and_covers_every_face_once():
    vertices, triangles = grid(6)
    raw = build_sbc(vertices, triangles, group_flags=[1, 0x2050], triangle_groups=[i % 2 for i in range(72)])
    model = parse_sbc(raw)
    assert (model["triangle_count"], model["face_count"], model["group_count"]) == (72, 72, 2)
    assert collision_vertices(raw, model) == vertices
    assert [t["indices"] for t in collision_triangles(raw, model)] == triangles
    leaves = bvh_leaves(raw, model)
    assert sorted(leaves[0]) == list(range(72)) and leaves[1] == [0]
    faces = collision_faces(raw, model)
    assert [f["triangles"] for f in faces] == [[i] for i in range(72)]
    assert {f["group"] for f in faces} == {0, 1}


def test_reference_surface_reports_the_dominant_group():
    from ddda_mcp.sbc import reference_surface

    vertices, triangles = grid(6)
    groups = [1 if i < 50 else 0 for i in range(72)]
    raw = build_sbc(vertices, triangles, group_flags=[7, 0x2050], group_id=49, kind=3, triangle_groups=groups)
    surface = reference_surface(raw)
    assert (surface["group_flags"], surface["group_id"], surface["kind"], surface["group_index"]) == (
        0x2050,
        49,
        3,
        1,
    )
    assert surface["share_of_triangles"] == 50 / 72


def test_build_sbc_edge_bytes_mark_boundary_and_concave():
    vertices, triangles = grid(4)
    raw = build_sbc(vertices, triangles)
    model = parse_sbc(raw)
    values = set()
    for tri in collision_triangles(raw, model):
        attributes = bytes.fromhex(tri["attributes"])
        assert attributes[3] == 0
        values.update(attributes[:3])
    assert values == {0, 2, 4}


def test_build_sbc_refuses_bad_input():
    vertices, triangles = grid(1)
    with pytest.raises(ToolFailure):
        build_sbc(vertices, [(0, 0, 1)])
    with pytest.raises(ToolFailure):
        build_sbc(vertices, [(0, 1, 9)])
    with pytest.raises(ToolFailure):
        build_sbc(vertices, triangles, triangle_groups=[3, 3])
    with pytest.raises(ToolFailure):
        build_sbc([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)], [(0, 1, 2)])


def test_collision_from_model_welds_split_vertices():
    from test_mod_mesh import build_mod

    # Two triangles that share an edge but use duplicated (unwelded) vertices.
    positions = [
        (0.0, 0.0, 0.0),
        (10.0, 0.0, 0.0),
        (0.0, 0.0, 10.0),
        (10.0, 0.0, 0.0),
        (10.0, 0.0, 10.0),
        (0.0, 0.0, 10.0),
    ]
    mod = build_mod([(0x5E7F202C, 28, positions, [0, 1, 2, 2, 3, 3, 4, 5])])
    raw, stats = collision_from_model(mod)
    assert stats["vertices"] == 4 and stats["triangles"] == 2
    model = parse_sbc(raw)
    shared = [bytes.fromhex(t["attributes"]) for t in collision_triangles(raw, model)]
    assert any(2 in attributes[:3] for attributes in shared)


def test_append_part_preserves_existing_bytes_and_covers_new_part():
    from ddda_mcp.sbc import append_collision_part

    vertices, triangles = grid(3)
    base = build_sbc(vertices, triangles, group_flags=[1, 2])
    ramp = [(100.0, 0.0, 0.0), (110.0, 5.0, 0.0), (100.0, 0.0, 10.0), (110.0, 5.0, 10.0)]
    raw = append_collision_part(base, ramp, [(0, 2, 1), (1, 2, 3)], group_index=1)
    again = append_collision_part(raw, ramp, [(0, 2, 1)], group_index=0, part_group_id=77)
    before, after = parse_sbc(base), parse_sbc(again)
    assert (after["part_count"], after["triangle_count"]) == (3, before["triangle_count"] + 3)
    assert collision_vertices(again, after)[: before["vertex_count"]] == vertices
    old_tris = collision_triangles(base, before)
    assert collision_triangles(again, after)[: len(old_tris)] == old_tris
    # Existing per-part tree, triangles and faces are copied byte for byte.
    first = before["chunks"][0]
    size = 0x40 + 112 * first["nodes"]
    assert again[after["chunks"][0]["offset"] :][:size] == base[first["offset"] :][:size]
    leaves = bvh_leaves(again, after)
    assert sorted(leaves[-1]) == [0, 1, 2]
    assert sorted(leaves[1]) == [0, 1] and leaves[2] == [0]
    faces = collision_faces(again, after)
    assert [f["group"] for f in faces if f["part"] == 1] == [1, 1]
    assert after["parts"][2]["group"] == 77
    assert tuple(after["box_max"])[0] == 110.0
    with pytest.raises(ToolFailure):
        append_collision_part(base, ramp, [(0, 2, 1)], group_index=5)


def test_out_of_part_vertex_reference_refused():
    raw = bytearray(fixture_sbc([(QUAD, [(0, 1, 2)], 1)]))
    model = parse_sbc(bytes(raw))
    struct.pack_into("<H", raw, model["triangles_off"] + 12, 9)
    with pytest.raises(ToolFailure):
        collision_triangles(bytes(raw), model)
