import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.way import parse_way, waypoint_summary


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
