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
        raise ToolFailure(
            "waypoint_unsupported", f"Only reviewed WAY version 38 is supported, not {version}."
        )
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
            nodes.append(
                {
                    "node": ident,
                    "position": (x, y, z),
                    "kind": kind,
                    "flags": flags,
                    "edges": links,
                    "refs": refs,
                }
            )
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


def leaf_index(position, bounds, levels):
    """Leaf bucket (within the last tree level) holding a position; x on even Morton bits."""
    box_min, box_max = bounds
    side = 2 ** (levels - 1)
    slot = []
    for axis in (0, 2):
        extent = box_max[axis] - box_min[axis]
        if extent <= 0:
            invalid("Waypoint tile bounds are empty.")
        slot.append(max(0, min(side - 1, int((position[axis] - box_min[axis]) / extent * side))))
    leaf = 0
    for bit in range(levels - 1):
        leaf |= ((slot[0] >> bit) & 1) << (2 * bit) | ((slot[1] >> bit) & 1) << (2 * bit + 1)
    return leaf


def edge_cost(a, b):
    return struct.unpack("<f", struct.pack("<f", math.dist(a, b) / 100))[0]


def build_way(nodes, bounds, levels=None):
    """Encode a waypoint tile from parsed-style nodes.

    Each node is {position, flags, edges: [{target, cost}], refs: [(index, tag)]};
    ids are list positions. The tree uses 3 levels below 100 nodes and 4 from
    100, as every shipped file does, and each node goes in the one leaf that
    contains it, in ascending id order.
    """
    count = len(nodes)
    if count > 4096:
        invalid("A waypoint tile holds at most 4096 nodes here.")
    if levels is None:
        levels = 3 if count < 100 else 4
    box_min, box_max = bounds
    if not 1 <= levels <= 8 or not all(math.isfinite(c) for c in (*box_min, *box_max)):
        invalid("Waypoint tree levels or bounds are invalid.")
    body = bytearray()
    edge_total = ref_total = 0
    leaf_start = sum(4**k for k in range(levels - 1))
    cells = [[] for _ in range(sum(4**k for k in range(levels)))]
    for ident, node in enumerate(nodes):
        position = tuple(node["position"])
        flags = node.get("flags", 0)
        edges, refs = node.get("edges", []), node.get("refs", [])
        if len(position) != 3 or not all(math.isfinite(c) for c in position):
            invalid(f"Waypoint node {ident} needs a finite position.")
        if not 0 <= flags <= 0xFFFF or len(edges) > 64 or len(refs) > 255:
            invalid(f"Waypoint node {ident} flags, edges or references are out of bounds.")
        body += struct.pack("<H3f4H", ident, *position, 1, len(edges), flags, 0)
        for edge in edges:
            if not 0 <= edge["target"] < count or edge["target"] == ident or not math.isfinite(edge["cost"]):
                invalid(f"Waypoint node {ident} has an invalid edge.")
            body += struct.pack("<HHHBf8x", edge["target"], 1, 0, 0, edge["cost"])
        body += struct.pack("<BB", 0, len(refs))
        for index, tag in refs:
            if not (0 <= index <= 0xFFFF and 0 <= tag <= 8 and tag != 4):
                invalid(f"Waypoint node {ident} has an invalid reference.")
            body += struct.pack("<HH", index, tag)
        edge_total += len(edges)
        ref_total += len(refs)
        if count:
            cells[leaf_start + leaf_index(position, bounds, levels)].append(ident)
    header = b"WAY\0" + struct.pack(
        "<8I", VERSION, 0, count + edge_total + ref_total, count, edge_total, count, edge_total, ref_total
    )
    tree = bytearray(struct.pack("<B3f3f", levels, *box_max, *box_min))
    for cell in cells:
        tree += struct.pack("<I", len(cell))
        for ident in cell:
            tree += struct.pack("<HI", ident, 0)
    raw = header + bytes(body) + bytes(tree)
    parse_way(raw)
    return raw


def edit_waypoints(raw, operations):
    """Apply move_node / add_node / add_link / remove_link / set_flags to one tile.

    Node ids never change (neighbouring tiles reference them by index), so
    nodes cannot be removed here. Links are kept symmetric and a moved node's
    link costs are recomputed as distance / 100 in both directions.
    """
    model = parse_way(raw)
    nodes = [
        {
            "position": n["position"],
            "flags": n["flags"],
            "edges": [dict(e) for e in n["edges"]],
            "refs": list(n["refs"]),
        }
        for n in model["nodes"]
    ]
    if not isinstance(operations, list) or not 1 <= len(operations) <= 256:
        invalid("Provide 1 to 256 waypoint operations.")

    def node(index):
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(nodes):
            invalid("Waypoint operation names a node that does not exist.")
        return nodes[index]

    def position_of(value):
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            invalid("A waypoint position needs three numbers.")
        if not all(
            isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in value
        ):
            invalid("A waypoint position needs three finite numbers.")
        position = tuple(struct.unpack("<3f", struct.pack("<3f", *(float(c) for c in value))))
        box_min, box_max = model["bounds"]
        if not all(box_min[axis] <= position[axis] <= box_max[axis] for axis in range(3)):
            invalid("Waypoint lies outside the tile bounds.")
        return position

    def recost(index):
        for edge in nodes[index]["edges"]:
            cost = edge_cost(nodes[index]["position"], nodes[edge["target"]]["position"])
            edge["cost"] = cost
            for back in nodes[edge["target"]]["edges"]:
                if back["target"] == index:
                    back["cost"] = cost

    for operation in operations:
        op = operation.get("op") if isinstance(operation, dict) else None
        if op == "move_node":
            target = node(operation.get("node"))
            expected = operation.get("expected")
            if not isinstance(expected, (list, tuple)) or tuple(expected) != tuple(target["position"]):
                raise ToolFailure("waypoint_changed", "Expected position differs from the stored node.")
            target["position"] = position_of(operation.get("position"))
            recost(operation["node"])
        elif op == "add_node":
            flags = operation.get("flags", 0)
            if not isinstance(flags, int) or isinstance(flags, bool) or not 0 <= flags <= 0xFFFF:
                invalid("Waypoint flags must be a 16-bit value.")
            nodes.append(
                {"position": position_of(operation.get("position")), "flags": flags, "edges": [], "refs": []}
            )
        elif op == "set_flags":
            target = node(operation.get("node"))
            flags = operation.get("flags")
            if operation.get("expected") != target["flags"]:
                raise ToolFailure("waypoint_changed", "Expected flags differ from the stored node.")
            if not isinstance(flags, int) or isinstance(flags, bool) or not 0 <= flags <= 0xFFFF:
                invalid("Waypoint flags must be a 16-bit value.")
            target["flags"] = flags
        elif op in ("add_link", "remove_link"):
            a, b = operation.get("a"), operation.get("b")
            first, second = node(a), node(b)
            if a == b:
                invalid("A waypoint cannot link to itself.")
            linked = any(e["target"] == b for e in first["edges"])
            if op == "add_link":
                if linked:
                    invalid("These waypoints are already linked.")
                cost = edge_cost(first["position"], second["position"])
                first["edges"].append({"target": b, "cost": cost})
                second["edges"].append({"target": a, "cost": cost})
            else:
                if not linked:
                    invalid("These waypoints are not linked.")
                first["edges"] = [e for e in first["edges"] if e["target"] != b]
                second["edges"] = [e for e in second["edges"] if e["target"] != a]
        else:
            invalid("Waypoint operation must be move_node, add_node, set_flags, add_link or remove_link.")
    levels = model["levels"] if len(nodes) == len(model["nodes"]) else None
    return build_way(nodes, model["bounds"], levels)


def drape_waypoints(raw, heights_at, origin=(0.0, 0.0), pick="nearest", max_shift=None):
    """Re-seat nodes on a surface: each node over it takes a surface height at its x/z.

    heights_at(x, z) returns the surface heights over a point in the
    surface's own coordinates; origin is that surface's world x/z offset
    (an open-world cell's corner). With several layers over a node, pick
    "nearest" keeps the one closest to the node's current height and
    "highest" takes the top one. Nodes with no surface under them are left
    alone, and so are nodes that would move by more than max_shift (they
    usually stand on something the surface does not contain, such as a
    bridge). Ids, links and references are unchanged; costs of links
    touching a moved node are recomputed.
    """
    if pick not in ("nearest", "highest"):
        invalid("pick must be nearest or highest.")
    if max_shift is not None and not (math.isfinite(max_shift) and max_shift >= 0):
        invalid("max_shift must be a non-negative number.")
    model = parse_way(raw)
    nodes = [
        {
            "position": n["position"],
            "flags": n["flags"],
            "edges": [dict(e) for e in n["edges"]],
            "refs": list(n["refs"]),
        }
        for n in model["nodes"]
    ]
    moved, shifts, uncovered, held = set(), [], 0, 0
    for index, node in enumerate(nodes):
        x, y, z = node["position"]
        found = heights_at(x - origin[0], z - origin[1])
        if not found:
            uncovered += 1
            continue
        target = max(found) if pick == "highest" else min(found, key=lambda h: abs(h - y))
        target = struct.unpack("<f", struct.pack("<f", target))[0]
        if not 0.0 <= target <= 300000.0:
            invalid("A draped waypoint would leave the tile's height bounds.")
        if max_shift is not None and abs(target - y) > max_shift:
            held += 1
            continue
        if target != y:
            node["position"] = (x, target, z)
            moved.add(index)
            shifts.append(abs(target - y))
    for index in moved:
        for edge in nodes[index]["edges"]:
            cost = edge_cost(nodes[index]["position"], nodes[edge["target"]]["position"])
            edge["cost"] = cost
            for back in nodes[edge["target"]]["edges"]:
                if back["target"] == index:
                    back["cost"] = cost
    shifts.sort()
    stats = {
        "nodes": len(nodes),
        "moved": len(moved),
        "no_surface": uncovered,
        "held_by_max_shift": held,
        "largest_shift": shifts[-1] if shifts else 0.0,
        "median_shift": shifts[len(shifts) // 2] if shifts else 0.0,
    }
    return build_way(nodes, model["bounds"], model["levels"]), stats


def waypoint_nodes(raw, offset=0, limit=50):
    model = parse_way(raw)
    return {
        "node_offset": offset,
        "node_list": [
            {
                "node": n["node"],
                "position": list(n["position"]),
                "flags": n["flags"],
                "links": [e["target"] for e in n["edges"]],
                "refs": [list(r) for r in n["refs"]],
            }
            for n in model["nodes"][offset : offset + limit]
        ],
        "next_offset": offset + limit if offset + limit < len(model["nodes"]) else None,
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
        "limitations": "Nodes, edges, neighbour-tile references and the bucket tree are decoded; "
        "flag bits are not interpreted, and engine pathfinding is unverified.",
    }


def shift_waypoints(raw, delta):
    """Apply a height change delta(x, y, z) directly to a WAY tile's nodes (world coordinates).

    Ids, links and references stay; costs of links that touch a moved node
    are recomputed. A change that reaches no node returns the input bytes.
    """
    model = parse_way(raw)
    nodes = [
        {
            "position": n["position"],
            "flags": n["flags"],
            "edges": [dict(e) for e in n["edges"]],
            "refs": list(n["refs"]),
        }
        for n in model["nodes"]
    ]
    moved, largest = set(), 0.0
    for index, node in enumerate(nodes):
        x, y, z = node["position"]
        shift = float(delta(x, y, z))
        if not math.isfinite(shift):
            invalid("Height change is not finite.")
        target = struct.unpack("<f", struct.pack("<f", y + shift))[0]
        if target == y:
            continue
        if not 0.0 <= target <= 300000.0:
            invalid("A moved waypoint would leave the tile's height bounds.")
        node["position"] = (x, target, z)
        moved.add(index)
        largest = max(largest, abs(target - y))
    stats = {"nodes": len(nodes), "moved": len(moved), "largest_shift": largest}
    if not moved:
        return raw, stats
    for index in moved:
        for edge in nodes[index]["edges"]:
            cost = edge_cost(nodes[index]["position"], nodes[edge["target"]]["position"])
            edge["cost"] = cost
            for back in nodes[edge["target"]]["edges"]:
                if back["target"] == index:
                    back["cost"] = cost
    return build_way(nodes, model["bounds"], model["levels"]), stats
