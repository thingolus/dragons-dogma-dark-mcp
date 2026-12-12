import math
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
    vertices = [
        (1.2, 0.0, 0.2),
        (1.8, 0.0, 0.2),
        (1.2, 0.0, 0.8),
        (0.2, 0.0, 1.2),
        (0.8, 0.0, 1.2),
        (0.2, 0.0, 1.8),
    ]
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


def walled_floor():
    """A 40 by 40 floor of unit-10 quads with a wall standing along its x = 0 side."""
    vertices = [(10.0 * x, 0.0, 10.0 * z) for z in range(5) for x in range(5)]
    triangles = []
    for z in range(4):
        for x in range(4):
            a = z * 5 + x
            triangles += [(a, a + 5, a + 1), (a + 1, a + 5, a + 6)]
    base = len(vertices)
    vertices += [(-1.0, -5.0, -10.0), (-1.0, 300.0, -10.0), (-1.0, -5.0, 50.0), (-1.0, 300.0, 50.0)]
    triangles += [(base, base + 1, base + 2), (base + 2, base + 1, base + 3)]
    return build_sbc(vertices, triangles)


def test_wall_inset_moves_only_border_vertices_near_walls():
    collision = walled_floor()
    plain, _ = navigation_from_collision(collision)
    inset, stats = navigation_from_collision(collision, wall_inset=4.0)
    before = nav_vertices(plain, parse_nav(plain))
    after = nav_vertices(inset, parse_nav(inset))
    assert stats["wall_inset"]["moved_vertices"] == 5 and stats["wall_inset"]["undone_moves"] == 0
    changed = [(b, a) for b, a in zip(before, after, strict=True) if b != a]
    assert len(changed) == 5
    for b, a in changed:
        assert b[0] == 0.0 and a[0] == pytest.approx(3.0) and a[1:] == b[1:]
    assert navigation_from_collision(collision, wall_inset=0.0)[0] == plain


def test_wall_inset_is_limited_and_never_folds_a_triangle():
    collision = walled_floor()
    deep, stats = navigation_from_collision(collision, wall_inset=200.0)
    after = nav_vertices(deep, parse_nav(deep))
    before = nav_vertices(*(lambda raw: (raw, parse_nav(raw)))(navigation_from_collision(collision)[0]))
    assert stats["wall_inset"]["border_vertices"] == 16
    assert stats["wall_inset"]["moved_vertices"] + stats["wall_inset"]["undone_moves"] == 16
    shifts = [math.dist(b, a) for b, a in zip(before, after, strict=True)]
    assert (
        max(shifts) <= 5.0 + 1e-4 and sum(1 for s in shifts if s > 0) == stats["wall_inset"]["moved_vertices"]
    )
    for node in parse_nav(deep)["nodes"]:
        a, b, c = (after[i] for i in node["vertices"])
        assert (b[0] - a[0]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[0] - a[0]) != 0
    with pytest.raises(ToolFailure):
        navigation_from_collision(collision, wall_inset=-1.0)


def test_navigation_can_be_limited_to_surface_groups():
    vertices, triangles = grid(4)
    upper = [(x, y + 60.0, z) for x, y, z in vertices]
    shifted = [tuple(i + len(vertices) for i in tri) for tri in triangles]
    groups = [0] * len(triangles) + [1] * len(triangles)
    collision = build_sbc(
        vertices + upper, triangles + shifted, group_flags=[1, 0x20], triangle_groups=groups
    )
    both, stats_both = navigation_from_collision(collision)
    floor, stats_floor = navigation_from_collision(collision, group_flags=[1])
    assert stats_both["nodes"] == 2 * stats_floor["nodes"] > 0
    heights = {round(v[1]) for v in nav_vertices(floor, parse_nav(floor))}
    assert max(heights) < 60
    with pytest.raises(ToolFailure):
        navigation_from_collision(collision, group_flags=[0x4000])
