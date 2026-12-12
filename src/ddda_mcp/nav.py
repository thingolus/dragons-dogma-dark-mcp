"""DDDA interior navmesh (NAV v33) reader and writer — map editor milestone M7.

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis of shipped navigation resources (docs/MAP_EDITOR_RESEARCH.md).

Decoded: header, name, 15-byte vertices, byte-packed polygon nodes with
sequential ids, vertex indices and 24-byte neighbor links (shared-edge index
and centroid-distance cost), and the quadtree of node buckets that follows.
Node attribute bytes and off-mesh links are read but not interpreted. All of
this is structural evidence; it does not show how the engine plans paths.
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
        raise ToolFailure(
            "navigation_unsupported", f"Only reviewed NAV version 33 is supported, not {version}."
        )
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


TREE_LEVELS = 7


def parse_tree(raw, model):
    """Decode the spatial tree after the node table.

    It is a complete quadtree stored breadth-first, one bucket per cell
    (u32 count + count x {u32 node, u32 0}). Only the finest level holds
    nodes; leaves are ordered by Morton code with x in the even bits and z
    in the odd bits over the tree bounds. Verified on shipped navmeshes:
    exact consumption and every bucket entry overlapping its cell.
    """
    tail = raw[model["tail_off"] :]
    try:
        trees, name_len = struct.unpack_from("<II", tail, 0)
        if trees != 1 or name_len > 64:
            invalid("Unexpected navigation tree header.")
        at = 8 + name_len
        name = tail[8:at].decode("ascii", "replace")
        box_a = struct.unpack_from("<3f", tail, at + 10)
        box_b = struct.unpack_from("<3f", tail, at + 22)
        links, nodes, corners = struct.unpack_from("<3I", tail, at + 46)
        levels = tail[at + 58]
        cell_count = struct.unpack_from("<I", tail, at + 59)[0]
        lo = struct.unpack_from("<3f", tail, at + 63)
        hi = struct.unpack_from("<3f", tail, at + 79)
        pos = at + 95
        if not 1 <= levels <= 9 or cell_count != sum(4**k for k in range(levels)):
            invalid("Navigation tree is not a complete quadtree.")
        cells = []
        for _ in range(cell_count):
            count = struct.unpack_from("<I", tail, pos)[0]
            if count > 65536:
                invalid("Navigation bucket is out of bounds.")
            entries = struct.unpack_from(f"<{2 * count}I", tail, pos + 4)
            if any(entries[1::2]) or any(n >= model["node_count"] for n in entries[0::2]):
                invalid("Navigation bucket holds an invalid entry.")
            cells.append(entries[0::2])
            pos += 4 + 8 * count
    except struct.error as exc:
        raise ToolFailure("navigation_layout", "Navigation tree is truncated.") from exc
    if pos != len(tail):
        invalid("Navigation tree does not account for the complete resource.")
    return {
        "name": name,
        "levels": levels,
        "cells": cells,
        "bounds": (lo, hi),
        "box": (box_a, box_b),
        "totals": {"links": links, "nodes": nodes, "corners": corners},
    }


def _morton(ix, iz, bits):
    code = 0
    for b in range(bits):
        code |= ((ix >> b) & 1) << (2 * b)
        code |= ((iz >> b) & 1) << (2 * b + 1)
    return code


def leaf_buckets(vertices, triangles, lo, hi, levels=TREE_LEVELS):
    """Bucket triangles into the finest quadtree level by x/z bounding-box overlap."""
    side = 2 ** (levels - 1)
    size_x = (hi[0] - lo[0]) / side
    size_z = (hi[2] - lo[2]) / side
    buckets = [[] for _ in range(side * side)]
    for index, tri in enumerate(triangles):
        xs = [vertices[i][0] for i in tri]
        zs = [vertices[i][2] for i in tri]
        ix0 = min(side - 1, max(0, int((min(xs) - lo[0]) / size_x)))
        ix1 = min(side - 1, max(0, int((max(xs) - lo[0]) / size_x)))
        iz0 = min(side - 1, max(0, int((min(zs) - lo[2]) / size_z)))
        iz1 = min(side - 1, max(0, int((max(zs) - lo[2]) / size_z)))
        for ix in range(ix0, ix1 + 1):
            for iz in range(iz0, iz1 + 1):
                buckets[_morton(ix, iz, levels - 1)].append(index)
    return buckets


def build_nav(vertices, triangles, name="new Navigation", margin=1.0):
    """Serialize a triangle navmesh: nodes, edge links, header total and the quadtree.

    Links connect triangles sharing an edge; `edge` is the local index of
    that edge and `cost` is the centroid distance divided by 100, both exact
    on shipped data. Off-mesh links, node attribute bytes and the shipped
    bounds-padding rule are not reproduced. Synthetic until a native trial.
    """
    if not 3 <= len(vertices) <= 1_000_000 or not 1 <= len(triangles) <= 1_000_000:
        invalid("Navigation synthesis needs 3+ vertices and 1+ triangles.")
    for v in vertices:
        if len(v) != 3 or not all(math.isfinite(c) for c in v):
            invalid("Navigation vertices need three finite coordinates.")
    edges = {}
    for index, tri in enumerate(triangles):
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(vertices) for i in tri):
            invalid("Navigation triangles need three distinct in-range vertex indices.")
        for e in range(3):
            a, b = tri[e], tri[(e + 1) % 3]
            edges.setdefault((min(a, b), max(a, b)), []).append((index, e))
    centroids = [tuple(sum(vertices[i][k] for i in tri) / 3 for k in range(3)) for tri in triangles]
    links = [[] for _ in triangles]
    for users in edges.values():
        if len(users) != 2:
            continue
        (a, edge_a), (b, edge_b) = users
        cost = math.dist(centroids[a], centroids[b]) / 100.0
        links[a].append((b, edge_a, cost))
        links[b].append((a, edge_b, cost))
    link_total = sum(len(row) for row in links)
    name_bytes = name.encode("ascii")
    out = bytearray(b"NAV\0")
    out += struct.pack("<III", VERSION, 0, 4 * len(triangles) + 6 * link_total)
    out += struct.pack("<I", len(name_bytes)) + name_bytes + b"\0"
    out += struct.pack("<III", len(vertices), len(triangles), 0) + b"\x01"
    for v in vertices:
        out += struct.pack("<3f", *v) + b"\0\0\0"
    for index, tri in enumerate(triangles):
        out += struct.pack("<II", index, 1) + b"\0" * 13
        out += struct.pack("<f", 1.0) + b"\0" * 5
        out += struct.pack("<4I", 3, *tri)
        ordered = sorted(links[index], key=lambda row: row[1])
        out += struct.pack("<I", len(ordered))
        for target, edge, cost in ordered:
            out += struct.pack("<IIIfII", target, 0, edge, cost, 0, 0)
    lo = [min(v[k] for v in vertices) - margin for k in range(3)]
    hi = [max(v[k] for v in vertices) + margin for k in range(3)]
    buckets = leaf_buckets(vertices, triangles, lo, hi)
    inner = sum(4**k for k in range(TREE_LEVELS - 1))
    out += struct.pack("<II", 1, 4) + b"root" + b"\0"
    out += struct.pack("<II", 0, 1) + b"\0"
    out += struct.pack("<3f", *lo) + struct.pack("<3f", *hi)
    out += struct.pack("<HHH", 0, len(triangles) & 0xFFFF, 0xFFFF) + b"\0" * 6
    out += struct.pack("<3I", link_total, len(triangles), 3 * len(triangles))
    out += bytes([TREE_LEVELS]) + struct.pack("<I", inner + len(buckets))
    out += struct.pack("<4f", *lo, 0.0) + struct.pack("<4f", *hi, 0.0)
    out += b"\0" * (4 * inner)
    for bucket in buckets:
        out += struct.pack("<I", len(bucket))
        for node in bucket:
            out += struct.pack("<II", node, 0)
    raw = bytes(out)
    verified = parse_nav(raw)
    tree = parse_tree(raw, verified)
    if verified["node_count"] != len(triangles) or tree["totals"]["links"] != link_total:
        invalid("Synthesized navigation does not read back consistently.")
    return raw


WALL_UP = 0.3  # |normal y| below this counts as a wall
WALL_BAND = (-30.0, 200.0)  # a wall counts if it reaches this far below / above the border
INSET_CELL = 250.0


def _xz_nearest(px, pz, a, b):
    """(distance, x, z) of the point of segment a-b nearest to (px, pz), in plan view."""
    dx, dz = b[0] - a[0], b[2] - a[2]
    length = dx * dx + dz * dz
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (pz - a[2]) * dz) / length))
    x, z = a[0] + t * dx, a[2] + t * dz
    return math.hypot(px - x, pz - z), x, z


def _xz_area(p, q, r):
    return (q[0] - p[0]) * (r[2] - p[2]) - (q[2] - p[2]) * (r[0] - p[0])


def inset_from_walls(vertices, triangles, walls, distance):
    """Pull border vertices of a triangle mesh up to `distance` away from nearby walls.

    A border vertex lies on an edge used by one triangle. Its gap is the
    horizontal distance to the nearest wall triangle (given as three
    positions) that reaches from 30 below to 200 above it; when the gap is
    smaller than `distance` the vertex moves straight away from the nearest
    wall point (or, when it touches the wall or that would lead outward,
    along the mean inward normal of its border edges) by the difference, at
    most half its shortest border edge. Moves that would fold a triangle over (in plan view) are undone.
    Returns (vertices, stats). Shipped navmeshes keep a median of 29 units
    from walls, a quarter within 15; they are authored, not inset by rule.
    """
    from collections import defaultdict

    if not 0.0 < distance <= 1000.0:
        invalid("wall_inset must be in (0, 1000].")
    grid = defaultdict(list)
    for number, pts in enumerate(walls):
        xs, zs = [p[0] for p in pts], [p[2] for p in pts]
        if max(xs) - min(xs) > 1e6 or max(zs) - min(zs) > 1e6:
            continue
        for gx in range(int(min(xs) // INSET_CELL), int(max(xs) // INSET_CELL) + 1):
            for gz in range(int(min(zs) // INSET_CELL), int(max(zs) // INSET_CELL) + 1):
                grid[(gx, gz)].append(number)
    uses, touching = defaultdict(list), defaultdict(list)
    for number, tri in enumerate(triangles):
        for k in range(3):
            a, b = tri[k], tri[(k + 1) % 3]
            uses[(min(a, b), max(a, b))].append((number, tri[(k + 2) % 3]))
            touching[tri[k]].append(number)
    inward, shortest = defaultdict(lambda: [0.0, 0.0]), {}
    for (a, b), users in uses.items():
        if len(users) != 1:
            continue
        third = vertices[users[0][1]]
        ex, ez = vertices[b][0] - vertices[a][0], vertices[b][2] - vertices[a][2]
        length = math.hypot(ex, ez)
        if length < 1e-6:
            continue
        nx, nz = -ez / length, ex / length
        if nx * (third[0] - vertices[a][0]) + nz * (third[2] - vertices[a][2]) < 0:
            nx, nz = -nx, -nz
        for v in (a, b):
            inward[v][0] += nx
            inward[v][1] += nz
            shortest[v] = min(shortest.get(v, length), length)
    reach = int(distance // INSET_CELL) + 1
    moved = dict()
    for v, (nx, nz) in inward.items():
        size = math.hypot(nx, nz)
        if size < 1e-6:
            continue
        px, py, pz = vertices[v]
        gap, near = None, None
        gx, gz = int(px // INSET_CELL), int(pz // INSET_CELL)
        for ox in range(-reach, reach + 1):
            for oz in range(-reach, reach + 1):
                for number in grid.get((gx + ox, gz + oz), ()):
                    pts = walls[number]
                    ys = [p[1] for p in pts]
                    if max(ys) < py + WALL_BAND[0] or min(ys) > py + WALL_BAND[1]:
                        continue
                    for k in range(3):
                        d, x, z = _xz_nearest(px, pz, pts[k], pts[(k + 1) % 3])
                        if gap is None or d < gap:
                            gap, near = d, (x, z)
        if gap is None or gap >= distance:
            continue
        ux, uz = nx / size, nz / size
        if gap > 1e-6:
            ax, az = (px - near[0]) / gap, (pz - near[1]) / gap
            if ax * ux + az * uz > 0:
                ux, uz = ax, az
        step = min(distance - gap, shortest[v] / 2)
        moved[v] = (px + ux * step, py, pz + uz * step)
    out = list(vertices)
    for v, p in moved.items():
        out[v] = p
    undone = 0
    while moved:  # each pass undoes at least one move, so this ends
        bad = set()
        for v in list(moved):
            for number in touching[v]:
                a, b, c = triangles[number]
                before = _xz_area(vertices[a], vertices[b], vertices[c])
                after = _xz_area(out[a], out[b], out[c])
                if before != 0 and (after * before <= 0 or abs(after) < abs(before) * 0.05):
                    bad.add(v)
        if not bad:
            break
        for v in bad:
            out[v] = vertices[v]
            del moved[v]
            undone += 1
    return out, {
        "border_vertices": len(inward),
        "moved_vertices": len(moved),
        "undone_moves": undone,
        "wall_triangles": len(walls),
    }


def navigation_from_collision(sbc_raw, min_up=0.7, group_flags=None, wall_inset=0.0):
    """Generate a navmesh from the upward-facing triangles of a collision resource.

    Vertices are welded by position so shared edges become links. This is a
    geometric starting point: shipped navmeshes are authored separately
    (simplified, inset from walls, with off-mesh links), none of which is
    reproduced. `group_flags` keeps only triangles whose surface group has
    one of those flag words (a file can hold several floors for different
    purposes on top of each other). `wall_inset` pulls border vertices that
    far from the file's walls (see inset_from_walls). Returns (nav_bytes, stats).
    """
    import struct

    from .sbc import collision_faces, collision_triangles, collision_vertices, parse_sbc

    if not 0.0 < min_up <= 1.0:
        invalid("min_up must be in (0, 1].")
    model = parse_sbc(sbc_raw)
    source = collision_vertices(sbc_raw, model)
    wanted = None
    if group_flags is not None:
        words = [
            struct.unpack_from("<I", sbc_raw, model["groups_off"] + 32 * g)[0]
            for g in range(model["group_count"])
        ]
        allowed = {g for g, word in enumerate(words) if word in set(group_flags)}
        wanted = set()
        for face in collision_faces(sbc_raw, model):
            if face["group"] in allowed:
                start = model["parts"][face["part"]]["triangle_start"]
                wanted.update(start + t for t in face["triangles"])
    index_of, vertices, triangles, seen = {}, [], [], set()
    skipped = 0
    for tri in collision_triangles(sbc_raw, model):
        if tri["normal"][1] < min_up or (wanted is not None and tri["index"] not in wanted):
            skipped += 1
            continue
        welded = []
        for index in tri["indices"]:
            p = source[index]
            key = (round(p[0], 2), round(p[1], 2), round(p[2], 2))
            if key not in index_of:
                index_of[key] = len(vertices)
                vertices.append(p)
            welded.append(index_of[key])
        identity = tuple(sorted(welded))
        if len(set(welded)) != 3 or identity in seen:
            skipped += 1
            continue
        seen.add(identity)
        triangles.append(tuple(welded))
    if not triangles:
        raise ToolFailure("navigation_unsupported", "No upward-facing collision triangles to walk on.")
    stats = {"nodes": len(triangles), "vertices": len(vertices), "skipped_triangles": skipped}
    if wall_inset:
        walls = [
            [source[i] for i in tri["indices"]]
            for tri in collision_triangles(sbc_raw, model)
            if abs(tri["normal"][1]) < WALL_UP
        ]
        vertices, stats["wall_inset"] = inset_from_walls(vertices, triangles, walls, wall_inset)
    raw = build_nav(vertices, triangles)
    return raw, stats


def navigation_summary(raw):
    model = parse_nav(raw)
    links = sum(len(n["links"]) for n in model["nodes"])
    tree = parse_tree(raw, model)
    occupied = sum(1 for cell in tree["cells"] if cell)
    return {
        "tree": {
            "name": tree["name"],
            "levels": tree["levels"],
            "cells": len(tree["cells"]),
            "occupied_cells": occupied,
            "bounds_min": list(tree["bounds"][0]),
            "bounds_max": list(tree["bounds"][1]),
        },
        "version": model["version"],
        "name": model["name"],
        "vertices": model["vertex_count"],
        "nodes": model["node_count"],
        "links": links,
        "total_field": model["total_field"],
        "opaque_tail_bytes": model["tail_bytes"],
        "limitations": "Vertices, polygon nodes, neighbor links and the quadtree are decoded; node "
        "attribute bytes and off-mesh link semantics are not, and engine pathfinding is unverified.",
    }
