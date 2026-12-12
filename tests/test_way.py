import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.way import build_way as write_way
from ddda_mcp.way import edge_cost, edit_waypoints, parse_way, waypoint_summary


def build_way(nodes, levels=2, buckets=None):
    """Synthetic WAY v38: nodes = [(position, [(target, cost)], [(index, tag)])]."""
    edges = sum(len(n[1]) for n in nodes)
    refs = sum(len(n[2]) for n in nodes)
    out = bytearray(b"WAY\0")
    out += struct.pack("<8I", 38, 0, len(nodes) + edges + refs, len(nodes), edges, len(nodes), edges, refs)
    for ident, (position, links, node_refs) in enumerate(nodes):
        out += struct.pack("<H3f4H", ident, *position, 1, len(links), 0, 0)
        for target, cost in links:
            out += struct.pack("<HHHBf", target, 1, 0, 0, cost) + b"\0" * 8
        out += bytes([0, len(node_refs)])
        for index, tag in node_refs:
            out += struct.pack("<HH", index, tag)
    cell_count = sum(4**k for k in range(levels))
    assigned = buckets if buckets is not None else {cell_count - 1: list(range(len(nodes)))}
    out += bytes([levels]) + struct.pack("<3f", 100.0, 300000.0, 100.0) + struct.pack("<3f", 0.0, 0.0, 0.0)
    for cell in range(cell_count):
        entries = assigned.get(cell, [])
        out += struct.pack("<I", len(entries))
        for node in entries:
            out += struct.pack("<HI", node, 0)
    return bytes(out)


NODES = [
    ((10.0, 0.0, 10.0), [(1, 0.5)], [(3, 1)]),
    ((60.0, 0.0, 10.0), [(0, 0.5), (2, 0.5)], []),
    ((60.0, 0.0, 60.0), [(1, 0.5)], [(0, 7), (4, 5)]),
]


def test_parse_nodes_edges_refs_and_tree():
    raw = build_way(NODES)
    model = parse_way(raw)
    assert len(model["nodes"]) == 3 and model["edge_count"] == 4 and model["ref_count"] == 3
    assert model["nodes"][1]["edges"] == [{"target": 0, "cost": 0.5}, {"target": 2, "cost": 0.5}]
    assert model["nodes"][2]["refs"] == [(0, 7), (4, 5)]
    assert model["levels"] == 2 and len(model["cells"]) == 5
    assert model["cells"][4] == [0, 1, 2]
    summary = waypoint_summary(raw)
    assert (summary["nodes"], summary["edges"], summary["refs"], summary["bucketed_nodes"]) == (3, 4, 3, 3)


def test_empty_graph_parses():
    raw = build_way([], levels=3, buckets={})
    model = parse_way(raw)
    assert model["nodes"] == [] and len(model["cells"]) == 21


def graph(count=4):
    nodes = [
        {"position": (10.0 + 25.0 * i, 5.0, 20.0 + 20.0 * i), "flags": 0, "edges": [], "refs": []}
        for i in range(count)
    ]
    for i in range(count - 1):
        cost = edge_cost(nodes[i]["position"], nodes[i + 1]["position"])
        nodes[i]["edges"].append({"target": i + 1, "cost": cost})
        nodes[i + 1]["edges"].append({"target": i, "cost": cost})
    nodes[0]["refs"].append((7, 5))
    return write_way(nodes, BOUNDS)


BOUNDS = ((0.0, 0.0, 0.0), (100.0, 300000.0, 100.0))


def test_writer_buckets_each_node_in_its_leaf_and_picks_levels():
    raw = graph()
    model = parse_way(raw)
    assert model["levels"] == 3 and len(model["cells"]) == 21
    assert model["cells"][:5] == [[]] * 5
    # node 0 at (10, 20) -> slot (0, 0) -> leaf 0; node 3 at (85, 80) -> slot (3, 3) -> leaf 15
    assert model["cells"][5] == [0] and model["cells"][5 + 15] == [3]
    assert model["nodes"][0]["refs"] == [(7, 5)]
    many = [{"position": (float(i % 10) * 9 + 1, 0.0, float(i // 10) * 9 + 1)} for i in range(100)]
    assert parse_way(write_way(many, BOUNDS))["levels"] == 4
    assert write_way(parse_way(raw)["nodes"], BOUNDS, 3) == raw


def test_edit_moves_adds_and_links_symmetrically():
    raw = graph()
    before = parse_way(raw)["nodes"]
    changed = edit_waypoints(
        raw,
        [
            {
                "op": "move_node",
                "node": 1,
                "expected": list(before[1]["position"]),
                "position": [90.0, 5.0, 10.0],
            },
            {"op": "add_node", "position": [50.0, 5.0, 90.0], "flags": 32},
            {"op": "add_link", "a": 4, "b": 0},
            {"op": "remove_link", "a": 2, "b": 3},
            {"op": "set_flags", "node": 3, "expected": 0, "flags": 64},
        ],
    )
    model = parse_way(changed)
    nodes = model["nodes"]
    assert len(nodes) == 5 and nodes[4]["flags"] == 32 and nodes[3]["flags"] == 64
    assert nodes[0]["refs"] == [(7, 5)]
    moved_cost = edge_cost(nodes[0]["position"], nodes[1]["position"])
    assert nodes[0]["edges"][0] == {"target": 1, "cost": moved_cost}
    assert {"target": 0, "cost": moved_cost} in nodes[1]["edges"]
    assert [e["target"] for e in nodes[4]["edges"]] == [0] and nodes[3]["edges"] == []
    assert [e["target"] for e in nodes[2]["edges"]] == [1]
    assert model["cells"][5 + 5] == [1]  # (90, 10) -> slot (3, 0) -> x on even bits -> leaf 5
    assert sum(len(c) for c in model["cells"]) == 5


def test_edit_refuses_stale_or_invalid_operations():
    raw = graph()
    stale = {"op": "move_node", "node": 1, "expected": [0.0, 0.0, 0.0], "position": [1.0, 1.0, 1.0]}
    with pytest.raises(ToolFailure) as failure:
        edit_waypoints(raw, [stale])
    assert failure.value.code == "waypoint_changed"
    for operation in (
        {"op": "add_node", "position": [500.0, 0.0, 10.0]},
        {"op": "add_node", "position": [1.0, float("nan"), 1.0]},
        {"op": "add_link", "a": 0, "b": 1},
        {"op": "add_link", "a": 0, "b": 0},
        {"op": "remove_link", "a": 0, "b": 3},
        {"op": "remove_node", "node": 0},
        {"op": "set_flags", "node": 9, "expected": 0, "flags": 1},
    ):
        with pytest.raises(ToolFailure):
            edit_waypoints(raw, [operation])
    with pytest.raises(ToolFailure):
        edit_waypoints(raw, [])


def test_drape_reseats_nodes_on_a_surface_and_recosts_links():
    from ddda_mcp.terrain import heightfield_geometry, surface_query
    from ddda_mcp.way import drape_waypoints

    raw = graph()
    # a slope over local x 0..50 (world x 0..50 with origin 0): y = 100 + 2 * x; nodes 0 and 1 lie over it
    positions, triangles, _ = heightfield_geometry([[100.0, 200.0], [100.0, 200.0]], 50.0, 100.0)
    draped, stats = drape_waypoints(raw, surface_query(positions, triangles))
    nodes = parse_way(draped)["nodes"]
    assert stats == {
        "nodes": 4,
        "moved": 2,
        "no_surface": 2,
        "held_by_max_shift": 0,
        "largest_shift": 165.0,
        "median_shift": 165.0,
    }
    limited, stats = drape_waypoints(raw, surface_query(positions, triangles), max_shift=120.0)
    assert (stats["moved"], stats["held_by_max_shift"]) == (1, 1)
    assert parse_way(limited)["nodes"][1]["position"] == parse_way(raw)["nodes"][1]["position"]
    assert nodes[0]["position"] == (10.0, 120.0, 20.0) and nodes[1]["position"] == (35.0, 170.0, 40.0)
    assert nodes[2]["position"] == parse_way(raw)["nodes"][2]["position"]
    assert nodes[0]["edges"][0]["cost"] == edge_cost(nodes[0]["position"], nodes[1]["position"])
    assert nodes[2]["edges"][0]["cost"] == edge_cost(nodes[2]["position"], nodes[1]["position"])
    assert nodes[0]["refs"] == [(7, 5)]
    # the same surface placed at world x 1000 covers no node
    untouched, stats = drape_waypoints(raw, surface_query(positions, triangles), origin=(1000.0, 0.0))
    assert untouched == raw and stats["moved"] == 0 and stats["no_surface"] == 4
    # two layers: nearest keeps the lower one near y = 5, highest takes the top
    low, tri_low, _ = heightfield_geometry([[6.0, 6.0], [6.0, 6.0]], 100.0, 100.0)
    high, tri_high, _ = heightfield_geometry([[900.0, 900.0], [900.0, 900.0]], 100.0, 100.0)
    both = surface_query(low + high, tri_low + [tuple(i + 4 for i in t) for t in tri_high])
    assert parse_way(drape_waypoints(raw, both)[0])["nodes"][3]["position"][1] == 6.0
    assert parse_way(drape_waypoints(raw, both, pick="highest")[0])["nodes"][3]["position"][1] == 900.0
    with pytest.raises(ToolFailure):
        drape_waypoints(raw, both, pick="lowest")


def test_inconsistent_resources_refused():
    raw = build_way(NODES)
    with pytest.raises(ToolFailure):
        parse_way(raw + b"\0")
    with pytest.raises(ToolFailure):
        parse_way(raw[:-2])
    bad = bytearray(raw)
    struct.pack_into("<I", bad, 12, 999)
    with pytest.raises(ToolFailure) as failure:
        parse_way(bytes(bad))
    assert failure.value.code == "waypoint_layout"
    bad = bytearray(raw)
    struct.pack_into("<I", bad, 4, 37)
    with pytest.raises(ToolFailure) as failure:
        parse_way(bytes(bad))
    assert failure.value.code == "waypoint_unsupported"
    with pytest.raises(ToolFailure):
        parse_way(build_way([((0.0, 0.0, 0.0), [(5, 1.0)], [])]))
