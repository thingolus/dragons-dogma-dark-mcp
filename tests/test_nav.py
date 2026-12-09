import struct

import pytest
from test_sbc import grid

from ddda_mcp.common import ToolFailure
from ddda_mcp.nav import (
    build_nav,
    leaf_buckets,
    nav_vertices,
    navigation_from_collision,
    navigation_summary,
    parse_nav,
    parse_tree,
)
from ddda_mcp.sbc import build_sbc

VERTICES = [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0), (0.0, 0.0, 100.0), (100.0, 0.0, 100.0)]
TRIANGLES = [(0, 1, 2), (1, 3, 2)]


def test_build_nav_round_trip_links_and_total():
    raw = build_nav(VERTICES, TRIANGLES)
    model = parse_nav(raw)
    assert (model["vertex_count"], model["node_count"]) == (4, 2)
    assert nav_vertices(raw, model) == VERTICES
    assert model["nodes"][0]["vertices"] == (0, 1, 2)
    first, second = model["nodes"][0]["links"], model["nodes"][1]["links"]
    assert [(link["target"], link["edge"]) for link in first] == [(1, 1)]
    assert [(link["target"], link["edge"]) for link in second] == [(0, 2)]
    assert first[0]["cost"] == pytest.approx(0.4714, abs=1e-3)
    assert model["total_field"] == 4 * 2 + 6 * 2


def test_tree_is_complete_quadtree_with_leaf_buckets():
    raw = build_nav(VERTICES, TRIANGLES)
    model = parse_nav(raw)
    tree = parse_tree(raw, model)
    assert tree["levels"] == 7 and len(tree["cells"]) == 5461
    inner = sum(4**k for k in range(6))
    assert not any(tree["cells"][:inner])
    leaves = tree["cells"][inner:]
    assert all(set(bucket) <= {0, 1} for bucket in leaves)
    # Buckets use bounding-box overlap, so both triangles of the square reach every cell.
    assert leaves[0] == (0, 1) and leaves[-1] == (0, 1)
    assert tree["totals"] == {"links": 2, "nodes": 2, "corners": 6}
    summary = navigation_summary(raw)
    assert summary["tree"]["cells"] == 5461 and summary["tree"]["occupied_cells"] > 0


def test_leaf_buckets_use_morton_order():
    lo, hi = (0.0, 0.0, 0.0), (64.0, 0.0, 64.0)
    vertices = [(1.2, 0.0, 0.2), (1.8, 0.0, 0.2), (1.2, 0.0, 0.8), (0.2, 0.0, 1.2), (0.8, 0.0, 1.2), (0.2, 0.0, 1.8)]
    buckets = leaf_buckets(vertices, [(0, 1, 2), (3, 4, 5)], lo, hi)
    assert buckets[1] == [0]  # cell x=1, z=0 -> Morton 1
    assert buckets[2] == [1]  # cell x=0, z=1 -> Morton 2


def test_header_total_relation_is_enforced():
    raw = bytearray(build_nav(VERTICES, TRIANGLES))
    struct.pack_into("<I", raw, 12, 999)
    with pytest.raises(ToolFailure) as failure:
        parse_nav(bytes(raw))
    assert failure.value.code == "navigation_layout"


def test_bad_input_and_versions_refused():
    with pytest.raises(ToolFailure):
        build_nav(VERTICES, [(0, 1, 9)])
    with pytest.raises(ToolFailure):
        build_nav(VERTICES, [(0, 0, 1)])
    raw = bytearray(build_nav(VERTICES, TRIANGLES))
    struct.pack_into("<I", raw, 4, 32)
    with pytest.raises(ToolFailure) as failure:
        parse_nav(bytes(raw))
    assert failure.value.code == "navigation_unsupported"
    with pytest.raises(ToolFailure):
        parse_nav(build_nav(VERTICES, TRIANGLES)[:80])
    truncated = build_nav(VERTICES, TRIANGLES)[:-4]
    with pytest.raises(ToolFailure):
        parse_tree(truncated, parse_nav(truncated))


def test_navigation_from_collision_keeps_walkable_triangles():
    vertices, triangles = grid(4)
    wall = [(0.0, 0.0, 0.0), (0.0, 50.0, 0.0), (4.0, 0.0, 0.0)]
    base = len(vertices)
    collision = build_sbc(vertices + wall, triangles + [(base, base + 1, base + 2)])
    raw, stats = navigation_from_collision(collision)
    model = parse_nav(raw)
    assert stats["skipped_triangles"] >= 1
    assert model["node_count"] == stats["nodes"]
    assert all(len(node["links"]) >= 1 for node in model["nodes"])


def test_navigation_can_be_limited_to_surface_groups():
    vertices, triangles = grid(4)
    upper = [(x, y + 60.0, z) for x, y, z in vertices]
    shifted = [tuple(i + len(vertices) for i in tri) for tri in triangles]
    groups = [0] * len(triangles) + [1] * len(triangles)
    collision = build_sbc(vertices + upper, triangles + shifted, group_flags=[1, 0x20], triangle_groups=groups)
    both, stats_both = navigation_from_collision(collision)
    floor, stats_floor = navigation_from_collision(collision, group_flags=[1])
    assert stats_both["nodes"] == 2 * stats_floor["nodes"] > 0
    heights = {round(v[1]) for v in nav_vertices(floor, parse_nav(floor))}
    assert max(heights) < 60
    with pytest.raises(ToolFailure):
        navigation_from_collision(collision, group_flags=[0x4000])
