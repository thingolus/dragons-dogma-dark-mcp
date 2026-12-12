"""Grass files of open-world cells: read, write, and plant grass on new ground.

A cell's detail archive (split_sub) holds one grass file, `scr\\st100\\model\\grass\\grass\\st100_<cell>`
(magic PGRS). Layout, worked out from the 330 shipped files (all of them parse and rebuild byte for
byte) and confirmed in game (NC113: a block copied with shifted boxes drew its grass on a rebuilt
cell next to the file's own cell):

    0x00  header, 0x34 bytes: magic, version 0x03050009, 0, 1, -1 and eight floats (four variants
          are shipped; kept as they are)
    0x34  box of all grass: min x, y, z and max x, y, z, in the cell's own coordinates
    0x4C  number of blocks (0 to 9 in shipped files)
    then each block:
          60 bytes: four words (meaning unknown, kept), the block's box, the number of tufts of
          each of the three grass kinds, a flag word and a float (both unknown, kept)
          25 nodes of 48 bytes, a 5 by 5 grid over the block: the node's box (FLT_MAX / -FLT_MAX
          when empty) and, for each kind, the first tuft and the number of tufts
          28 bytes: a word (unknown, kept), the tuft total, the three counts, 1, 3
          the same 25 nodes again
          the tufts, 64 bytes each, all of kind one first, then kind two, then kind three, each
          kind in node order
    footer: the texture names of the three kinds, kept as they are

A tuft is eight vertices of eight bytes. Bytes 0, 1 and 2 are the tuft's x, y and z as fractions of
its node's box (the same in all eight; checked against the collision ground: median error 0.5
units). Byte 3 holds the vertex number in its high bits; the rest (variant, turn, size, bend) is
copied from shipped tufts when grass is planted, not decoded.
"""

from __future__ import annotations

import math
import random
import struct

from .common import ToolFailure

MAGIC = b"PGRS"
VERSION = 0x03050009
HEAD = 0x34
BLOCKS_AT = 0x4C
FIRST_BLOCK = 0x50
BLOCK_HEAD = 60
NODE = 48
NODES = 25
SIDE = 5
TABLE = NODE * NODES
SECOND_HEAD = 28
TUFT = 64
KINDS = 3
EMPTY_BOX = (*(3.4028234663852886e38,) * 3, *(-3.4028234663852886e38,) * 3)
MAX_TUFTS = 60000  # per planted cell; the densest shipped cell holds about 37,000


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def parse_grass(raw):
    """Split a grass file into its header, blocks and footer; refuses anything not laid out as above."""
    if len(raw) < FIRST_BLOCK or raw[:4] != MAGIC or struct.unpack_from("<I", raw, 4)[0] != VERSION:
        invalid("Not a grass file of the known version.")
    count = struct.unpack_from("<I", raw, BLOCKS_AT)[0]
    if count > 64:
        invalid("The grass file names more blocks than any shipped one.")
    at, blocks = FIRST_BLOCK, []
    for _ in range(count):
        if at + BLOCK_HEAD + 2 * TABLE + SECOND_HEAD > len(raw):
            invalid("The grass file ends inside a block.")
        ids = struct.unpack_from("<4I", raw, at)
        box = struct.unpack_from("<6f", raw, at + 16)
        counts = struct.unpack_from("<3I", raw, at + 40)
        flags = struct.unpack_from("<I", raw, at + 52)[0]
        scale = raw[at + 56 : at + 60]
        table = raw[at + BLOCK_HEAD : at + BLOCK_HEAD + TABLE]
        second = struct.unpack_from("<7I", raw, at + BLOCK_HEAD + TABLE)
        total = sum(counts)
        again = raw[at + BLOCK_HEAD + TABLE + SECOND_HEAD : at + BLOCK_HEAD + 2 * TABLE + SECOND_HEAD]
        if table != again or second[1:5] != (total, *counts) or second[5:] != (1, 3):
            invalid("A grass block's two node tables or its counts disagree.")
        nodes, expect = [], (0, counts[0], counts[0] + counts[1])
        for i in range(NODES):
            node_box = struct.unpack_from("<6f", table, NODE * i)
            ranges = struct.unpack_from("<6I", table, NODE * i + 24)
            if ranges[0::2] != expect:
                invalid("A grass node's tuft ranges do not follow the node before it.")
            expect = tuple(ranges[2 * k] + ranges[2 * k + 1] for k in range(KINDS))
            nodes.append({"box": None if node_box[0] > 1e30 else node_box, "counts": ranges[1::2]})
        if expect != (counts[0], counts[0] + counts[1], total):
            invalid("A grass block's nodes do not add up to its tuft counts.")
        tufts_at = at + BLOCK_HEAD + 2 * TABLE + SECOND_HEAD
        if tufts_at + total * TUFT > len(raw):
            invalid("The grass file ends inside a block's tufts.")
        blocks.append(
            {
                "ids": ids,
                "box": box,
                "flags": flags,
                "scale": scale,
                "word": second[0],
                "nodes": nodes,
                "tufts": raw[tufts_at : tufts_at + total * TUFT],
            }
        )
        at = tufts_at + total * TUFT
    return {
        "head": raw[:HEAD],
        "box": struct.unpack_from("<6f", raw, HEAD),
        "blocks": blocks,
        "footer": raw[at:],
    }


def build_grass(grass):
    """The file for a parsed (and possibly extended) grass description."""
    out = [grass["head"], struct.pack("<6f", *grass["box"]), struct.pack("<I", len(grass["blocks"]))]
    for block in grass["blocks"]:
        counts = [sum(node["counts"][k] for node in block["nodes"]) for k in range(KINDS)]
        if sum(counts) * TUFT != len(block["tufts"]) or len(block["nodes"]) != NODES:
            invalid("A grass block's tufts do not match its nodes.")
        starts, table = [0, counts[0], counts[0] + counts[1]], []
        for node in block["nodes"]:
            table.append(struct.pack("<6f", *(node["box"] or EMPTY_BOX)))
            table.append(
                struct.pack("<6I", *(v for k in range(KINDS) for v in (starts[k], node["counts"][k])))
            )
            starts = [starts[k] + node["counts"][k] for k in range(KINDS)]
        table = b"".join(table)
        out += [
            struct.pack("<4I", *block["ids"]),
            struct.pack("<6f", *block["box"]),
            struct.pack("<3I", *counts),
            struct.pack("<I", block["flags"]),
            block["scale"],
            table,
            struct.pack("<7I", block["word"], sum(counts), *counts, 1, 3),
            table,
            block["tufts"],
        ]
    out.append(grass["footer"])
    return b"".join(out)


def grass_summary(grass):
    """Counts and extents of a parsed grass file, and where its tufts stand."""
    kinds = [0, 0, 0]
    for block in grass["blocks"]:
        for node in block["nodes"]:
            for k in range(KINDS):
                kinds[k] += node["counts"][k]
    names = [
        part.decode("ascii", "replace") for part in grass["footer"].split(b"\0") if part.startswith(b"scr")
    ]
    return {
        "blocks": len(grass["blocks"]),
        "tufts": sum(kinds),
        "tufts_by_kind": kinds,
        "box": [round(v, 1) for v in grass["box"]] if grass["blocks"] else None,
        "textures": names,
    }


def tuft_positions(block):
    """(kind, x, y, z) of every tuft of a block, in the file's cell coordinates."""
    found, at = [], 0
    for kind in range(KINDS):
        for node in block["nodes"]:
            for _ in range(node["counts"][kind]):
                lo, hi = node["box"][:3], node["box"][3:]
                found.append(
                    (kind, *(lo[a] + block["tufts"][at + a] / 255.0 * (hi[a] - lo[a]) for a in range(3)))
                )
                at += TUFT
    return found


def _templates(grass, limit=4000):
    """Shipped tufts to copy looks from: (kind, 64 bytes), at most `limit`, evenly through the file."""
    pool = []
    for block in grass["blocks"]:
        at = 0
        for kind in range(KINDS):
            for node in block["nodes"]:
                for _ in range(node["counts"][kind]):
                    pool.append((kind, block["tufts"][at : at + TUFT]))
                    at += TUFT
    step = max(1, len(pool) // limit)
    return pool[::step]


def shipped_density(grass):
    """Tufts per square unit over the nodes that hold grass."""
    area = tufts = 0.0
    for block in grass["blocks"]:
        for node in block["nodes"]:
            if node["box"] is not None and sum(node["counts"]):
                area += max(node["box"][3] - node["box"][0], 50.0) * max(
                    node["box"][5] - node["box"][2], 50.0
                )
                tufts += sum(node["counts"])
    return tufts / area if area else 0.0


def plant_grass(
    grass, rect, height, looks=None, density=None, max_slope=0.6, min_height=None, seed=1, blocks_per_side=3
):
    """Add blocks of grass standing on new ground to a parsed grass file.

    rect is (x0, z0, x1, z1) in the file's cell coordinates (it may lie outside the file's own cell:
    in game a block beside the cell was drawn). height(x, z) gives the ground there or None.
    Tufts are placed at random, `density` per square unit (default: what the file's own grass has
    where it grows), left out where there is no ground, where it rises more than max_slope and
    below min_height. Each tuft copies the looks of a shipped one, from `looks` (another parsed
    grass file) or from the file itself. The rect is cut into blocks_per_side squared blocks of 5
    by 5 nodes. Returns {tufts, blocks}; the file's box grows to hold the new grass.
    """
    source = looks if looks is not None and looks["blocks"] else grass
    pool = _templates(source)
    if not pool or not source["blocks"]:
        invalid("There is no shipped grass to copy tuft looks from; name a cell that has grass.")
    if density is None:
        density = shipped_density(source)
    if not (isinstance(density, (int, float)) and math.isfinite(density) and 0 < density <= 0.01):
        invalid("Grass density is tufts per square unit, above 0 and at most 0.01.")
    if blocks_per_side not in (1, 2, 3, 4):
        invalid("blocks_per_side is 1 to 4.")
    x0, z0, x1, z1 = rect
    area = (x1 - x0) * (z1 - z0)
    if not area > 0:
        invalid("The grass rect is empty.")
    wanted = min(int(area * density), MAX_TUFTS)
    rng = random.Random(seed)
    model = max(source["blocks"], key=lambda b: len(b["tufts"]))
    step = 40.0

    def stands(x, z):
        y = height(x, z)
        if y is None or (min_height is not None and y < min_height):
            return None
        around = [height(x + dx, z + dz) for dx, dz in ((step, 0.0), (-step, 0.0), (0.0, step), (0.0, -step))]
        if any(v is None for v in around):
            return None
        if math.hypot(around[0] - around[1], around[2] - around[3]) / (2 * step) > max_slope:
            return None
        return y

    cells = blocks_per_side * SIDE
    buckets = {}
    for _ in range(wanted):
        x, z = rng.uniform(x0, x1), rng.uniform(z0, z1)
        y = stands(x, z)
        if y is None:
            continue
        kind, looks_bytes = pool[rng.randrange(len(pool))]
        column = min(int((x - x0) / (x1 - x0) * cells), cells - 1)
        row = min(int((z - z0) / (z1 - z0) * cells), cells - 1)
        buckets.setdefault((column, row), [[], [], []])[kind].append((x, y, z, looks_bytes))
    made = planted = 0
    lows, highs = list(grass["box"][:3]), list(grass["box"][3:])
    if not grass["blocks"]:
        lows, highs = [math.inf] * 3, [-math.inf] * 3
    for block_column in range(blocks_per_side):
        for block_row in range(blocks_per_side):
            nodes, per_kind = [], [[], [], []]
            for i in range(SIDE):  # node order as shipped: x outer, z inner
                for j in range(SIDE):
                    held = buckets.get((block_column * SIDE + i, block_row * SIDE + j))
                    if not held:
                        nodes.append({"box": None, "counts": (0, 0, 0)})
                        continue
                    points = [p for kind in held for p in kind]
                    lo = [min(p[a] for p in points) for a in range(3)]
                    hi = [max(max(p[a] for p in points), lo[a] + 1.0) for a in range(3)]
                    box = struct.unpack("<6f", struct.pack("<6f", *lo, *hi))
                    for kind in range(KINDS):
                        for x, y, z, looks_bytes in held[kind]:
                            tuft = bytearray(looks_bytes)
                            where = [
                                min(255, max(0, round((v - box[a]) / (box[3 + a] - box[a]) * 255)))
                                for a, v in enumerate((x, y, z))
                            ]
                            for vertex in range(8):
                                tuft[vertex * 8 : vertex * 8 + 3] = bytes(where)
                            per_kind[kind].append(bytes(tuft))
                    nodes.append({"box": box, "counts": tuple(len(kind) for kind in held)})
            total = sum(len(kind) for kind in per_kind)
            if not total:
                continue
            boxes = [node["box"] for node in nodes if node["box"]]
            block_box = (
                *(min(b[a] for b in boxes) for a in range(3)),
                *(max(b[3 + a] for b in boxes) for a in range(3)),
            )
            grass["blocks"].append(
                {
                    "ids": model["ids"],
                    "box": block_box,
                    "flags": model["flags"],
                    "scale": model["scale"],
                    "word": model["word"],
                    "nodes": nodes,
                    "tufts": b"".join(tuft for kind in per_kind for tuft in kind),
                }
            )
            lows = [min(lows[a], block_box[a]) for a in range(3)]
            highs = [max(highs[a], block_box[3 + a]) for a in range(3)]
            made += 1
            planted += total
    if made:
        grass["box"] = (*lows, *highs)
    return {"tufts": planted, "blocks": made}
