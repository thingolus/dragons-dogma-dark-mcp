"""DDDA interior navmesh (NAV v33) reader — map editor milestone M7, read path.

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis of shipped navigation resources (docs/MAP_EDITOR_RESEARCH.md).

Decoded: header, name, 15-byte vertices, and byte-packed polygon nodes with
sequential ids, vertex indices and 24-byte neighbor links carrying a float
cost. The spatial tree that follows the nodes (named "root") is kept as an
opaque tail. Reading is structural evidence only; it does not show how the
engine plans paths.
"""

import math
import struct

from .common import ToolFailure

VERSION = 33
MAX_NAV = 64 * 1024 * 1024


def invalid(message):
    raise ToolFailure("navigation_layout", message)


def parse_nav(raw):
    if len(raw) < 0x30 or len(raw) > MAX_NAV or raw[:4] != b"NAV\0":
        invalid("Expected a NAV navigation resource.")
    version, _zero, total = struct.unpack_from("<III", raw, 4)
    if version != VERSION:
        raise ToolFailure("navigation_unsupported", f"Only reviewed NAV version 33 is supported, not {version}.")
    name_len = struct.unpack_from("<I", raw, 0x10)[0]
    if name_len > 256 or 0x14 + name_len + 14 > len(raw):
        invalid("Navigation name is out of bounds.")
    name = raw[0x14 : 0x14 + name_len].decode("ascii", "replace")
    pos = 0x14 + name_len + 1
    vertex_count, node_count, _reserved = struct.unpack_from("<III", raw, pos)
    pos += 13
    if vertex_count > 2_000_000 or node_count > 2_000_000 or pos + 15 * vertex_count > len(raw):
        invalid("Navigation counts exceed the resource.")
    vertices_off = pos
    pos += 15 * vertex_count
    nodes, words = [], 0
    try:
        for expected in range(node_count):
            ident, kind = struct.unpack_from("<II", raw, pos)
            attributes = raw[pos + 8 : pos + 20]
            weight = struct.unpack_from("<f", raw, pos + 21)[0]
            corners = struct.unpack_from("<I", raw, pos + 30)[0]
            if ident != expected or not 3 <= corners <= 8 or not math.isfinite(weight):
                invalid(f"Navigation node {expected} is inconsistent.")
            indices = struct.unpack_from(f"<{corners}I", raw, pos + 34)
            if max(indices) >= vertex_count:
                invalid(f"Navigation node {expected} references a missing vertex.")
            pos += 34 + 4 * corners
            link_count = struct.unpack_from("<I", raw, pos)[0]
            if link_count > 64:
                invalid(f"Navigation node {expected} has too many links.")
            pos += 4
            links = []
            for _ in range(link_count):
                target, _a, edge, cost, _b, _c = struct.unpack_from("<IIIfII", raw, pos)
                if target >= node_count or not math.isfinite(cost):
                    invalid(f"Navigation node {expected} has an invalid link.")
                links.append({"target": target, "edge": edge, "cost": cost})
                pos += 24
            words += corners + link_count
            nodes.append(
                {
                    "node": ident,
                    "kind": kind,
                    "attributes": attributes.hex(),
                    "weight": weight,
                    "vertices": indices,
                    "links": links,
                }
            )
    except struct.error as exc:
        raise ToolFailure("navigation_layout", "Navigation node table is truncated.") from exc
    link_total = sum(len(n["links"]) for n in nodes)
    # Measured on all 53 shipped navmeshes: the header total equals 4*nodes + 6*links.
    if total != 4 * node_count + 6 * link_total:
        invalid("Navigation header total differs from its node and link counts.")
    return {
        "version": version,
        "name": name,
        "total_field": total,
        "vertex_count": vertex_count,
        "node_count": node_count,
        "vertices_off": vertices_off,
        "nodes": nodes,
        "index_words": words,
        "tail_off": pos,
        "tail_bytes": len(raw) - pos,
    }


def nav_vertices(raw, model):
    out = []
    for index in range(model["vertex_count"]):
        x, y, z = struct.unpack_from("<3f", raw, model["vertices_off"] + 15 * index)
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            invalid("Nonfinite navigation vertex.")
        out.append((x, y, z))
    return out


def navigation_summary(raw):
    model = parse_nav(raw)
    links = sum(len(n["links"]) for n in model["nodes"])
    return {
        "version": model["version"],
        "name": model["name"],
        "vertices": model["vertex_count"],
        "nodes": model["node_count"],
        "links": links,
        "total_field": model["total_field"],
        "opaque_tail_bytes": model["tail_bytes"],
        "limitations": "Vertices, polygon nodes and neighbor links are decoded; the spatial "
        "tree after the nodes is not, and engine pathfinding behavior is unverified.",
    }
