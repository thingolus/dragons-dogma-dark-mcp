"""New open-world cells: land where the game has none yet (map editor M10).

Copyright (c) 2026 Thingolus. MIT.

The executable names 1,320 open-world cells for each kind of cell archive (terrain, layout, detail,
waypoints): the full grid m 40..72 by n 30..69 (read from its strings; docs/MAP_EDITOR_RESEARCH.md,
"New cells"). Only 418 of those cells have a terrain archive on disk; the game skips the others. A
new terrain archive at a registered, empty cell's path is therefore new land that needs no change
to the executable, if the game loads a cell archive that appears where it had none. That is the
assumption this module makes possible to test; nothing here has been seen in the game.

A new cell is built from a donor cell's archive: its material file and the textures that material
binds (inside the donor archive), a 65 by 65 heightfield mesh in the donor's terrain material, and
both collision files generated from that mesh (the walked-on file in the floor group, the second
file with the donor's kind). Heights are a base height plus round hills, faded into the
neighbouring cells' ground near the borders so the new land meets the old. The cell has no
placements, waypoints, effects or sounds. The result is a private archive for a path that does not
exist yet; the journaled profile adds it and removes it again on restore.
"""

import math
import re
import struct
import zlib

from .common import ToolFailure

REGISTERED_M = range(40, 73)
REGISTERED_N = range(30, 70)
NEW_ARCHIVE = "ddda_new_archive_v1"
MOD_TYPE, MRL_TYPE, SBC_TYPE, TEX_TYPE = 0x58A15856, 0x2749C8A8, 0x51FC779F, 0x241F5DEB
SIDE = 65
CELL = 10000.0


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def parse_cell(cell):
    match = re.fullmatch(r"(\d{2})m(\d{2})n", cell or "")
    if match is None:
        invalid("Name a cell as <m>m<n>n, for example 48m48n.")
    return int(match.group(1)), int(match.group(2))


def cell_target(m, n):
    return f"nativePC/rom/stage/stage100/split/m{m // 10 * 10}/n{n // 10 * 10}/st100_{m}m{n}n.arc"


def build_archive(entries):
    """ARC v7 bytes from [(name, type_hash, payload, quality)]; payloads deflated, data 16-byte aligned."""
    if not 1 <= len(entries) <= 8192:
        invalid("An archive holds 1-8192 entries.")
    table = bytearray(80 * len(entries))
    body = bytearray()
    start = (8 + len(table) + 15) & ~15
    for number, (name, kind, payload, quality) in enumerate(entries):
        encoded = name.encode("ascii")
        if len(encoded) >= 64:
            invalid(f"Entry name too long: {name}")
        packed = zlib.compress(payload, 9)
        offset = start + len(body)
        struct.pack_into(
            "<64sIIII", table, 80 * number, encoded, kind, len(packed), len(payload) | (quality << 29), offset
        )
        body += packed
        body += b"\0" * (-len(body) % 16)
    header = b"ARC\0" + struct.pack("<HH", 7, len(entries))
    return bytes(header + table + b"\0" * (start - 8 - len(table)) + body)


def cell_heights(config, m, n, base_height=None, hills=(), edge_blend=3000.0):
    """A 65 by 65 heights grid over cell m, n: base + hills, faded into the neighbours' ground at the edges."""
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights

    x0, z0 = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    cache = {}

    def old_ground(x, z):
        try:
            return ground_heights(config, 100, x, z, cache)["heights"]
        except ToolFailure:
            return []

    if base_height is None:
        border = []
        for k in range(1, 20):
            t = CELL * k / 20
            for x, z in ((x0 + t, z0), (x0 + t, z0 + CELL), (x0, z0 + t), (x0 + CELL, z0 + t)):
                found = old_ground(x, z)
                if found:
                    border.append(max(found))
        if not border:
            invalid("No neighbouring ground to take a height from; give base_height.")
        border.sort()
        base_height = border[len(border) // 2]
    if not (isinstance(base_height, (int, float)) and math.isfinite(base_height) and abs(base_height) <= 1e6):
        invalid("base_height must be a finite number within 1,000,000.")
    for hill in hills:
        values = [hill.get(k) for k in ("x", "z", "height", "radius")]
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values
        ):
            invalid("A hill is {x, z, height, radius} (world coordinates) with finite numbers.")
        if hill["radius"] <= 0 or abs(hill["height"]) > 100000:
            invalid("A hill needs a positive radius and a height within 100,000.")
    grid = []
    for r in range(SIDE):
        z = z0 + CELL * r / (SIDE - 1)
        row = []
        for c in range(SIDE):
            x = x0 + CELL * c / (SIDE - 1)
            h = float(base_height)
            for hill in hills:
                d = math.hypot(x - hill["x"], z - hill["z"])
                if d < hill["radius"]:
                    h += hill["height"] * (0.5 + 0.5 * math.cos(math.pi * d / hill["radius"]))
            row.append(h)
        grid.append(row)
    stats = {"base_height": base_height, "edge_blend": None}
    if edge_blend:
        if not 0 < edge_blend <= CELL / 2:
            invalid("edge_blend is a distance in (0, 5,000].")
        grid, stats["edge_blend"] = border_blend(grid, x0, z0, float(edge_blend), old_ground)
    return grid, stats


def fill_gaps(values):
    """Interpolate missing differences between found ones; before the first and after the last, hold the nearest."""
    found = [i for i, v in enumerate(values) if v is not None]
    out = list(values)
    for i in range(found[0]):
        out[i] = values[found[0]]
    for i in range(found[-1] + 1, len(values)):
        out[i] = values[found[-1]]
    for a, b in zip(found, found[1:], strict=False):
        for i in range(a + 1, b):
            out[i] = values[a] + (values[b] - values[a]) * (i - a) / (b - a)
    return out


def border_blend(grid, x0, z0, width, old_ground):
    """Fit the grid's border to the neighbours' ground and fade that correction inward; returns (grid, stats).

    The neighbours' ground is read just past each border (1 unit outside the cell). A border where at
    least a quarter of the points have ground is joined: its difference to the new height is filled
    along the border where ground is missing. An open border (no neighbour) takes a straight ramp
    between its corner differences, which come from the joined borders. The four border profiles are
    spread over the cell with a Coons patch (exact on all four borders, smooth inside), and the
    correction fades out over `width` from the nearest joined border, so open sides keep the new
    heights away from the corners.
    """
    last = SIDE - 1
    step = CELL / last

    def outside(x, z, now):
        found = old_ground(x, z)
        return min(found, key=lambda h: abs(h - now)) - now if found else None

    sides = {
        "south": [outside(x0 + c * step, z0 - 1.0, grid[0][c]) for c in range(SIDE)],
        "north": [outside(x0 + c * step, z0 + CELL + 1.0, grid[last][c]) for c in range(SIDE)],
        "west": [outside(x0 - 1.0, z0 + r * step, grid[r][0]) for r in range(SIDE)],
        "east": [outside(x0 + CELL + 1.0, z0 + r * step, grid[r][last]) for r in range(SIDE)],
    }
    found = {name: sum(v is not None for v in values) for name, values in sides.items()}
    joined = {name for name, count in found.items() if count >= SIDE // 4}
    if not joined:
        return grid, {"border_points_with_ground": found, "joined": [], "largest_change": 0.0}
    profiles = {name: fill_gaps(sides[name]) for name in joined}
    # Each corner: the joined borders meeting there agree on the larger correction.
    corners = {}
    for corner, (a, ia), (b, ib) in (
        ("sw", ("south", 0), ("west", 0)),
        ("se", ("south", last), ("east", 0)),
        ("nw", ("north", 0), ("west", last)),
        ("ne", ("north", last), ("east", last)),
    ):
        values = [profiles[name][i] for name, i in ((a, ia), (b, ib)) if name in profiles]
        corners[corner] = max(values, key=abs) if values else 0.0
        for name, i in ((a, ia), (b, ib)):
            if name in profiles:
                profiles[name][i] = corners[corner]
    ends = {"south": ("sw", "se"), "north": ("nw", "ne"), "west": ("sw", "nw"), "east": ("se", "ne")}
    for name, (first, second) in ends.items():
        if name not in profiles:
            a, b = corners[first], corners[second]
            profiles[name] = [a + (b - a) * i / last for i in range(SIDE)]
    south, north, west, east = (profiles[name] for name in ("south", "north", "west", "east"))
    out = [list(row) for row in grid]
    largest = 0.0
    for r in range(SIDE):
        v = r / last
        for c in range(SIDE):
            u = c / last
            coons = (
                (1 - v) * south[c]
                + v * north[c]
                + (1 - u) * west[r]
                + u * east[r]
                - (
                    (1 - u) * (1 - v) * south[0]
                    + u * (1 - v) * south[last]
                    + (1 - u) * v * north[0]
                    + u * v * north[last]
                )
            )
            distance = {"south": v, "north": 1 - v, "west": u, "east": 1 - u}
            edge = min(distance[name] for name in joined) * CELL
            t = min(1.0, edge / width)
            change = coons * (1 - t * t * (3 - 2 * t))
            out[r][c] += change
            largest = max(largest, abs(change))
    return out, {
        "border_points_with_ground": found,
        "joined": sorted(joined),
        "largest_change": round(largest, 1),
    }


def new_world_cell(
    assets,
    config,
    cell,
    donor_cell,
    base_height=None,
    hills=(),
    edge_blend=3000.0,
    uv_repeat=1.0,
    template_mesh=None,
):
    """Build a private archive for a new open-world cell; returns a report with its archive id."""
    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary, parse_mod
    from .mrl import material_summary
    from .sbc import collision_from_model, parse_sbc
    from .stage_check import validate
    from .terrain import terrain_model

    m, n = parse_cell(cell)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    target = cell_target(m, n)
    if (config.game / target).exists():
        invalid(f"Cell {cell} already has a terrain archive; edit it with replace_stage_ground instead.")
    dm, dn = parse_cell(donor_cell)
    donor_target = cell_target(dm, dn)
    donor_path = config.game / donor_target
    if not donor_path.is_file():
        invalid(f"Donor cell {donor_cell} has no terrain archive.")
    donor = donor_path.read_bytes()
    rows = arc_table(donor)
    donor_id, new_id = f"{dm}m{dn}n", f"{m}m{n}n"

    def named(kind, prefix, required=True):
        tail = f"{prefix}{donor_id}" + ("_mrg00" if kind == SBC_TYPE else "")
        found = [r for r in rows if r["type_hash"] == kind and r["name"].rsplit(chr(92), 1)[-1] == tail]
        if len(found) > 1 or (required and not found):
            invalid(f"The donor archive has no single {tail} entry of that kind.")
        return found[0] if found else None

    model_row, mrl_row = named(MOD_TYPE, "st100_"), named(MRL_TYPE, "st100_", False)
    h_row, e_row = named(SBC_TYPE, "st100h_"), named(SBC_TYPE, "st100e_", False)
    donor_model = unpack_entry(donor, model_row)
    summary = model_summary(donor_model)
    if template_mesh is None:
        from .mod_write import WRITABLE

        writable = [
            mesh["mesh"]
            for mesh in summary["meshes"]
            if WRITABLE.get(int(mesh["format"], 16)) == mesh["stride"]
        ]
        if not writable:
            invalid(f"The donor model {donor_id} has no mesh in a writable vertex format.")
        template_mesh = writable[0]
    heights, height_stats = cell_heights(config, m, n, base_height, hills, edge_blend)
    model, terrain_stats = terrain_model(
        donor_model, heights, CELL, CELL, (0.0, 0.0), uv_repeat, template_mesh
    )
    parse_mod(model)

    def generated(row):
        donor_sbc = parse_sbc(unpack_entry(donor, row))
        group = donor_sbc["parts"][0]["group"] if donor_sbc["parts"] else 0
        return collision_from_model(model, group_flags=1, group_id=group, kind=donor_sbc["kind"])

    h_new, h_stats = generated(h_row)
    mrl = unpack_entry(donor, mrl_row) if mrl_row else None
    wanted = set()
    if mrl is not None:
        material = material_summary(mrl, summary["materials"])
        wanted = {b["path"].lower() for m in material["materials"] for b in m["textures"] if b["path"]}
    textures = [r for r in rows if r["type_hash"] == TEX_TYPE and r["name"].lower() in wanted]

    def rename(name):
        out = name.replace(donor_id, new_id)
        return (
            out.replace(f"{chr(92)}m{dm // 10 * 10}{chr(92)}", f"{chr(92)}m{m // 10 * 10}{chr(92)}")
            if new_id in out
            else out
        )

    entries = [(r["name"], r["type_hash"], unpack_entry(donor, r), r["quality"]) for r in textures]
    if mrl_row:
        entries.append((rename(mrl_row["name"]), MRL_TYPE, mrl, mrl_row["quality"]))
    entries.append((rename(model_row["name"]), MOD_TYPE, model, model_row["quality"]))
    entries.append((rename(h_row["name"]), SBC_TYPE, h_new, h_row["quality"]))
    if e_row:
        entries.append((rename(e_row["name"]), SBC_TYPE, generated(e_row)[0], e_row["quality"]))
    raw = build_archive(entries)
    table = arc_table(raw)
    for (name, kind, payload, _q), row in zip(entries, table, strict=True):
        if row["name"] != name or row["type_hash"] != kind or unpack_entry(raw, row) != payload:
            raise ToolFailure("asset_invalid", "The new cell archive did not read back as written.")
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {"game_path": target, "format": NEW_ARCHIVE, "entries": table, "donor": donor_target, "cell": new_id},
        "asset_archive",
    )
    return {
        "cell": new_id,
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "entries": [row["name"] for row in table],
        "donor": donor_id,
        "heights": {**height_stats, "min": min(min(r) for r in heights), "max": max(max(r) for r in heights)},
        "terrain": terrain_stats,
        "collision_triangles": h_stats.get("triangles"),
        "textures_copied": len(textures),
        "donor_parts_missing": [
            name for name, row in (("material", mrl_row), ("second collision", e_row)) if row is None
        ],
        "limitations": "A new path: the game must load a terrain archive for a cell it registers but had no file for, "
        "which is untested. No placements, waypoints, effects, sounds, far-distance model or map tile; textures come "
        "from the donor's own archive only.",
        "native_acceptance": "unverified",
    }


def world_cells(config):
    """The registered open-world grid: which cells have a terrain archive, and which empty ones touch land."""
    root = config.game / "nativePC/rom/stage/stage100/split"
    built = set()
    if root.is_dir():
        for path in root.glob("m*/n*/st100_*.arc"):
            match = re.fullmatch(r"st100_(\d{2})m(\d{2})n\.arc", path.name)
            if match:
                built.add((int(match.group(1)), int(match.group(2))))
    registered = {(m, n) for m in REGISTERED_M for n in REGISTERED_N}

    def name(cell):
        return f"{cell[0]}m{cell[1]}n"

    empty = sorted(registered - built)
    touching = []
    for m, n in empty:
        sides = [
            side
            for side, (dm, dn) in (("south", (-1, 0)), ("north", (1, 0)), ("west", (0, -1)), ("east", (0, 1)))
            if (m + dm, n + dn) in built
        ]
        if sides:
            touching.append({"cell": name((m, n)), "land_on": sides})
    rows = []
    for m in reversed(REGISTERED_M):
        rows.append(f"{m} " + "".join("#" if (m, n) in built else "." for n in REGISTERED_N))
    return {
        "registered": {
            "m": [REGISTERED_M[0], REGISTERED_M[-1]],
            "n": [REGISTERED_N[0], REGISTERED_N[-1]],
            "cells": len(registered),
        },
        "built": len(built & registered),
        "unregistered_files": sorted(name(c) for c in built - registered),
        "empty_next_to_land": touching,
        "grid": rows,
        "grid_key": "# terrain archive, . registered and empty; rows are m from 72 down to 40, columns n from 30 to 69",
        "source": "The registered grid comes from the executable's cell archive path strings (docs/MAP_EDITOR_RESEARCH.md, New cells).",
    }
