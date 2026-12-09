"""DDDA open-world waypoint graph (WAY v38) reader — map editor milestone M7.

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis of shipped resources (docs/MAP_EDITOR_RESEARCH.md).

Layout, byte-packed and little-endian:
  'WAY\\0', u32 version 38, u32 0, u32 total (= nodes + edges + refs),
  u32 nodes, u32 edges, u32 nodes, u32 edges, u32 refs, then nodes:
    u16 id, f32 x,y,z, u16 kind, u16 edge count, u16 flags, u16 0,
    edges x 19 bytes {u16 target, u16, u16, u8, f32 cost, 8 zero bytes},
    u8, u8 ref count, refs x {u16 index, u16 tag}
  then a quadtree: u8 levels, f32 max x,y,z, f32 min x,y,z, and one bucket
  per cell in breadth-first order: u32 count + count x {u16 node, u32 0}.
A file is accepted only when the header counts, the walk and the tree all
agree and the walk ends at the last byte. What refs point at (they look
like links into neighbouring cells) and the flag bits are not interpreted.
"""

import math
import struct

from .common import ToolFailure

VERSION = 38
MAX_WAY = 16 * 1024 * 1024


def invalid(message):
    raise ToolFailure("waypoint_layout", message)


def parse_way(raw):
    if len(raw) < 0x24 + 25 or len(raw) > MAX_WAY or raw[:4] != b"WAY\0":
        invalid("Expected a WAY waypoint resource.")
    version, zero, total, nodes_a, edges_a, nodes_b, edges_b, ref_total = struct.unpack_from("<8I", raw, 4)
    if version != VERSION:
        raise ToolFailure("waypoint_unsupported", f"Only reviewed WAY version 38 is supported, not {version}.")
    if nodes_a != nodes_b or edges_a != edges_b or total != nodes_a + edges_a + ref_total or nodes_a > 65535:
        invalid("Waypoint header counts are inconsistent.")
    pos = 0x24
    nodes, edge_count, ref_count = [], 0, 0
    try:
        for expected in range(nodes_a):
            ident = struct.unpack_from("<H", raw, pos)[0]
            x, y, z = struct.unpack_from("<3f", raw, pos + 2)
            kind, edges, flags, pad = struct.unpack_from("<4H", raw, pos + 14)
            if ident != expected or pad != 0 or edges > 64 or not all(map(math.isfinite, (x, y, z))):
                invalid(f"Waypoint node {expected} is inconsistent.")
            pos += 22
            links = []
            for _ in range(edges):
                target, _a, _b, _c, cost = struct.unpack_from("<HHHBf", raw, pos)
                if target >= nodes_a or not math.isfinite(cost):
                    invalid(f"Waypoint node {expected} has an invalid edge.")
                links.append({"target": target, "cost": cost})
                pos += 19
            refs_here = raw[pos + 1]
            pos += 2
            refs = [struct.unpack_from("<HH", raw, pos + 4 * i) for i in range(refs_here)]
            pos += 4 * refs_here
            edge_count += edges
            ref_count += refs_here
            nodes.append({"node": ident, "position": (x, y, z), "kind": kind, "flags": flags, "edges": links, "refs": refs})
        if edge_count != edges_a or ref_count != ref_total:
            invalid("Waypoint edge or reference totals differ from the header.")
        levels = raw[pos]
        if not 1 <= levels <= 8:
            invalid("Waypoint tree level count is out of bounds.")
        box_max = struct.unpack_from("<3f", raw, pos + 1)
        box_min = struct.unpack_from("<3f", raw, pos + 13)
        pos += 25
        cells = []
        for _ in range(sum(4**k for k in range(levels))):
            count = struct.unpack_from("<I", raw, pos)[0]
            if count > nodes_a:
                invalid("Waypoint bucket is out of bounds.")
            entries = []
            for index in range(count):
                node, rest = struct.unpack_from("<HI", raw, pos + 4 + 6 * index)
                if node >= nodes_a or rest != 0:
                    invalid("Waypoint bucket holds an invalid entry.")
                entries.append(node)
            cells.append(entries)
            pos += 4 + 6 * count
    except (struct.error, IndexError) as exc:
        raise ToolFailure("waypoint_layout", "Waypoint resource is truncated.") from exc
    if pos != len(raw):
        invalid("Waypoint sections do not account for the complete resource.")
    return {
        "nodes": nodes,
        "edge_count": edge_count,
        "ref_count": ref_count,
        "levels": levels,
        "bounds": (box_min, box_max),
        "cells": cells,
    }


def waypoint_summary(raw):
    model = parse_way(raw)
    bucketed = sum(len(c) for c in model["cells"])
    return {
        "version": VERSION,
        "nodes": len(model["nodes"]),
        "edges": model["edge_count"],
        "refs": model["ref_count"],
        "tree_levels": model["levels"],
        "tree_cells": len(model["cells"]),
        "bucketed_nodes": bucketed,
        "bounds_min": list(model["bounds"][0]),
        "bounds_max": list(model["bounds"][1]),
        "limitations": "Nodes, edges and the bucket tree are decoded; reference pairs, node kind "
        "and flag bits are not interpreted, and engine pathfinding is unverified.",
    }
