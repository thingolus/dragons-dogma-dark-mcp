import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.nav import nav_vertices, navigation_summary, parse_nav


def build_nav(vertices, nodes, tail=b"\x01\0\0\0\x04\0\0\0root"):
    """Synthetic NAV v33: nodes = [(vertex indices, [(target, edge, cost)])]."""
    name = b"new Navigation"
    link_total = sum(len(links) for _, links in nodes)
    out = bytearray(b"NAV\0")
    out += struct.pack("<III", 33, 0, 4 * len(nodes) + 6 * link_total)
    out += struct.pack("<I", len(name)) + name + b"\0"
    out += struct.pack("<III", len(vertices), len(nodes), 0) + b"\x01"
    for x, y, z in vertices:
        out += struct.pack("<3f", x, y, z) + b"\0\0\0"
    for ident, (indices, links) in enumerate(nodes):
        out += struct.pack("<II", ident, 1) + b"\0" * 12 + b"\0"
        out += struct.pack("<f", 1.0) + struct.pack("<I", 0) + b"\0"
        out += struct.pack("<I", len(indices)) + struct.pack(f"<{len(indices)}I", *indices)
        out += struct.pack("<I", len(links))
        for target, edge, cost in links:
            out += struct.pack("<IIIfII", target, 0, edge, cost, 0, 0)
    return bytes(out) + tail


VERTICES = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 0.0, 10.0), (10.0, 0.0, 10.0)]
NODES = [((0, 1, 2), [(1, 1, 1.5)]), ((1, 3, 2), [(0, 2, 1.5)])]


def test_parse_nodes_links_and_tail():
    raw = build_nav(VERTICES, NODES)
    model = parse_nav(raw)
    assert (model["vertex_count"], model["node_count"]) == (4, 2)
    assert model["nodes"][0]["vertices"] == (0, 1, 2)
    assert model["nodes"][0]["links"] == [{"target": 1, "edge": 1, "cost": 1.5}]
    assert model["tail_bytes"] == 12
    assert nav_vertices(raw, model)[3] == (10.0, 0.0, 10.0)
    summary = navigation_summary(raw)
    assert (summary["nodes"], summary["links"], summary["opaque_tail_bytes"]) == (2, 2, 12)


def test_header_total_relation_is_enforced():
    raw = bytearray(build_nav(VERTICES, NODES))
    struct.pack_into("<I", raw, 12, 999)
    with pytest.raises(ToolFailure) as failure:
        parse_nav(bytes(raw))
    assert failure.value.code == "navigation_layout"


def test_bad_references_and_versions_refused():
    with pytest.raises(ToolFailure):
        parse_nav(build_nav(VERTICES, [((0, 1, 9), [])]))
    with pytest.raises(ToolFailure):
        parse_nav(build_nav(VERTICES, [((0, 1, 2), [(5, 0, 1.0)])]))
    raw = bytearray(build_nav(VERTICES, NODES))
    struct.pack_into("<I", raw, 4, 32)
    with pytest.raises(ToolFailure) as failure:
        parse_nav(bytes(raw))
    assert failure.value.code == "navigation_unsupported"
    with pytest.raises(ToolFailure):
        parse_nav(build_nav(VERTICES, NODES)[:80])
