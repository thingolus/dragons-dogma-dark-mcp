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
STEPS = SIDE - 1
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
    # Every shipped v7 archive starts its payloads at a 32 KiB multiple (0x8000 here).
    start = max(0x8000, (8 + len(table) + 0x7FFF) & ~0x7FFF)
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


def check_hills(hills):
    for hill in hills:
        values = [hill.get(k) for k in ("x", "z", "height", "radius")]
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values
        ):
            invalid("A hill is {x, z, height, radius} (world coordinates) with finite numbers.")
        if hill["radius"] <= 0 or abs(hill["height"]) > 100000:
            invalid("A hill needs a positive radius and a height within 100,000.")


def block_heights(config, m, n, cells_m=1, cells_n=1, base_height=None, hills=(), edge_blend=3000.0):
    """Heights over a block of cells from (m, n) north and east: 64 steps per cell, one shared grid.

    Base + hills (world coordinates), fitted to the land outside the block's border. Returns
    (grid, stats); rows follow z and columns follow x, as in terrain_model.
    """
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights

    x0, z0 = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    size_x, size_z = CELL * cells_n, CELL * cells_m
    cache = {}

    def old_ground(x, z):
        try:
            return ground_heights(config, 100, x, z, cache)["heights"]
        except ToolFailure:
            return []

    if base_height is None:
        border = []
        for k in range(1, 20 * max(cells_m, cells_n)):
            for x, z in (
                (x0 + size_x * k / (20 * max(cells_m, cells_n)), z0 - 1.0),
                (x0 + size_x * k / (20 * max(cells_m, cells_n)), z0 + size_z + 1.0),
                (x0 - 1.0, z0 + size_z * k / (20 * max(cells_m, cells_n))),
                (x0 + size_x + 1.0, z0 + size_z * k / (20 * max(cells_m, cells_n))),
            ):
                found = old_ground(x, z)
                if found:
                    border.append(max(found))
        if not border:
            invalid("No neighbouring ground to take a height from; give base_height.")
        border.sort()
        base_height = border[len(border) // 2]
    if not (
        isinstance(base_height, (int, float))
        and not isinstance(base_height, bool)
        and math.isfinite(base_height)
        and abs(base_height) <= 1e6
    ):
        invalid("base_height must be a finite number within 1,000,000.")
    check_hills(hills)
    rows, cols = STEPS * cells_m + 1, STEPS * cells_n + 1
    grid = []
    for r in range(rows):
        z = z0 + size_z * r / (rows - 1)
        row = []
        for c in range(cols):
            x = x0 + size_x * c / (cols - 1)
            h = float(base_height)
            for hill in hills:
                d = math.hypot(x - hill["x"], z - hill["z"])
                if d < hill["radius"]:
                    h += hill["height"] * (0.5 + 0.5 * math.cos(math.pi * d / hill["radius"]))
            row.append(h)
        grid.append(row)
    stats = {"base_height": base_height, "edge_blend": None}
    if edge_blend:
        if not 0 < edge_blend <= min(size_x, size_z) / 2:
            invalid("edge_blend is a distance above 0 and at most half the block's shorter side.")
        grid, stats["edge_blend"] = border_blend(grid, x0, z0, size_x, size_z, float(edge_blend), old_ground)
    return grid, stats


def cell_heights(config, m, n, base_height=None, hills=(), edge_blend=3000.0):
    """A 65 by 65 heights grid over cell m, n (a block of one cell)."""
    return block_heights(config, m, n, 1, 1, base_height, hills, edge_blend)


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


def border_blend(grid, x0, z0, size_x, size_z, width, old_ground):
    """Fit the grid's border to the neighbours' ground and fade that correction inward; returns (grid, stats).

    The neighbours' ground is read just past each border (1 unit outside the area). A border where at
    least a quarter of the points have ground is joined: its difference to the new height is filled
    along the border where ground is missing. An open border (no neighbour) takes a straight ramp
    between its corner differences, which come from the joined borders. The four border profiles are
    spread over the area with a Coons patch (exact on all four borders, smooth inside), and the
    correction fades out over `width` from the nearest joined border, so open sides keep the new
    heights away from the corners.
    """
    rows, cols = len(grid), len(grid[0])
    last_r, last_c = rows - 1, cols - 1

    def outside(x, z, now):
        found = old_ground(x, z)
        return min(found, key=lambda h: abs(h - now)) - now if found else None

    def xs(c):
        return x0 + size_x * c / last_c

    def zs(r):
        return z0 + size_z * r / last_r

    sides = {
        "south": [outside(xs(c), z0 - 1.0, grid[0][c]) for c in range(cols)],
        "north": [outside(xs(c), z0 + size_z + 1.0, grid[last_r][c]) for c in range(cols)],
        "west": [outside(x0 - 1.0, zs(r), grid[r][0]) for r in range(rows)],
        "east": [outside(x0 + size_x + 1.0, zs(r), grid[r][last_c]) for r in range(rows)],
    }
    found = {name: sum(v is not None for v in values) for name, values in sides.items()}
    joined = {name for name, count in found.items() if count >= len(sides[name]) // 4}
    if not joined:
        return grid, {"border_points_with_ground": found, "joined": [], "largest_change": 0.0}
    profiles = {name: fill_gaps(sides[name]) for name in joined}
    # Each corner: the joined borders meeting there agree on one correction. Ground found at the
    # corner wins over a value a border only held from further along; with ground on both, the
    # larger correction. A border whose end was held ramps from the corner to its first ground,
    # so no step runs along the other border.
    corners = {}
    for corner, (a, ia), (b, ib) in (
        ("sw", ("south", 0), ("west", 0)),
        ("se", ("south", last_c), ("east", 0)),
        ("nw", ("north", 0), ("west", last_r)),
        ("ne", ("north", last_c), ("east", last_r)),
    ):
        ends = [(name, i) for name, i in ((a, ia), (b, ib)) if name in profiles]
        real = [profiles[name][i] for name, i in ends if sides[name][i] is not None]
        values = real or [profiles[name][i] for name, i in ends]
        corners[corner] = max(values, key=abs) if values else 0.0
        for name, i in ends:
            raw_side, profile = sides[name], profiles[name]
            if raw_side[i] is not None:
                profile[i] = corners[corner]
                continue
            step = 1 if i == 0 else -1
            k = i
            while 0 <= k < len(raw_side) and raw_side[k] is None:
                k += step
            run = abs(k - i)
            for j in range(run):
                t = j / run
                profile[i + step * j] = corners[corner] * (1 - t) + profile[k] * t
    ends = {"south": ("sw", "se"), "north": ("nw", "ne"), "west": ("sw", "nw"), "east": ("se", "ne")}
    for name, (first, second) in ends.items():
        if name not in profiles:
            a, b = corners[first], corners[second]
            count = len(sides[name])
            profiles[name] = [a + (b - a) * i / (count - 1) for i in range(count)]
    south, north, west, east = (profiles[name] for name in ("south", "north", "west", "east"))
    out = [list(row) for row in grid]
    largest = 0.0
    for r in range(rows):
        v = r / last_r
        for c in range(cols):
            u = c / last_c
            coons = (
                (1 - v) * south[c]
                + v * north[c]
                + (1 - u) * west[r]
                + u * east[r]
                - (
                    (1 - u) * (1 - v) * south[0]
                    + u * (1 - v) * south[last_c]
                    + (1 - u) * v * north[0]
                    + u * v * north[last_c]
                )
            )
            distance = {
                "south": v * size_z,
                "north": (1 - v) * size_z,
                "west": u * size_x,
                "east": (1 - u) * size_x,
            }
            edge = min(distance[name] for name in joined)
            t = min(1.0, edge / width)
            change = coons * (1 - t * t * (3 - 2 * t))
            out[r][c] += change
            largest = max(largest, abs(change))
    return out, {
        "border_points_with_ground": found,
        "joined": sorted(joined),
        "largest_change": round(largest, 1),
    }


def new_world_cells(
    assets,
    config,
    cell,
    donor_cell,
    cells_m=1,
    cells_n=1,
    base_height=None,
    hills=(),
    edge_blend=3000.0,
    uv_repeat=1.0,
    template_mesh=None,
):
    """Build private archives for a block of new open-world cells from `cell` north (m) and east (n).

    Every cell of the block must be registered and empty. The block shares one heights grid, so
    neighbouring new cells meet exactly; the block's outer border is fitted to the land outside it.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary, parse_mod
    from .mrl import material_summary
    from .sbc import collision_from_model, parse_sbc
    from .stage_check import validate
    from .terrain import terrain_model

    m0, n0 = parse_cell(cell)
    if not (
        isinstance(cells_m, int) and isinstance(cells_n, int) and 1 <= cells_m <= 4 and 1 <= cells_n <= 4
    ):
        invalid("A block of new cells is 1-4 cells on each side.")
    block = [(m0 + i, n0 + j) for i in range(cells_m) for j in range(cells_n)]
    for m, n in block:
        if m not in REGISTERED_M or n not in REGISTERED_N:
            invalid(f"Cell {m}m{n}n is outside the grid the game registers (m 40-72, n 30-69).")
        if (config.game / cell_target(m, n)).exists():
            invalid(
                f"Cell {m}m{n}n already has a terrain archive; edit it with replace_stage_ground instead."
            )
    dm, dn = parse_cell(donor_cell)
    donor_target = cell_target(dm, dn)
    donor_path = config.game / donor_target
    if not donor_path.is_file():
        invalid(f"Donor cell {donor_cell} has no terrain archive.")
    donor = donor_path.read_bytes()
    rows = arc_table(donor)
    donor_id = f"{dm}m{dn}n"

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
    donor_sbc = {row["name"]: parse_sbc(unpack_entry(donor, row)) for row in (h_row, e_row) if row}
    mrl = unpack_entry(donor, mrl_row) if mrl_row else None
    wanted = set()
    if mrl is not None:
        material = material_summary(mrl, summary["materials"])
        wanted = {b["path"].lower() for m in material["materials"] for b in m["textures"] if b["path"]}
    textures = [r for r in rows if r["type_hash"] == TEX_TYPE and r["name"].lower() in wanted]
    grid, height_stats = block_heights(config, m0, n0, cells_m, cells_n, base_height, hills, edge_blend)

    reports = []
    for m, n in block:
        new_id = f"{m}m{n}n"
        r0, c0 = STEPS * (m - m0), STEPS * (n - n0)
        heights = [row[c0 : c0 + STEPS + 1] for row in grid[r0 : r0 + STEPS + 1]]
        model, terrain_stats = terrain_model(
            donor_model, heights, CELL, CELL, (0.0, 0.0), uv_repeat, template_mesh
        )
        parse_mod(model)

        def generated(row, model=model, m=m):
            parsed = donor_sbc[row["name"]]
            # Shipped cell collision parts carry the cell's own m as their group (418 of 418 h files).
            return collision_from_model(model, group_flags=1, group_id=m, kind=parsed["kind"])

        h_new, h_stats = generated(h_row)

        def rename(name, new_id=new_id, m=m):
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
        target = cell_target(m, n)
        stored = assets.blob(
            raw,
            {
                "game_path": target,
                "format": NEW_ARCHIVE,
                "entries": table,
                "donor": donor_target,
                "cell": new_id,
            },
            "asset_archive",
        )
        reports.append(
            {
                "cell": new_id,
                "target": target,
                "repacked_archive_id": stored["artifact_id"],
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
                "entries": [row["name"] for row in table],
                "terrain": terrain_stats,
                "collision_triangles": h_stats.get("triangles"),
            }
        )
    return {
        "cells": reports,
        "block": {"first": f"{m0}m{n0}n", "cells_m": cells_m, "cells_n": cells_n},
        "donor": donor_id,
        "heights": {**height_stats, "min": min(min(r) for r in grid), "max": max(max(r) for r in grid)},
        "textures_copied": len(textures),
        "donor_parts_missing": [
            name for name, row in (("material", mrl_row), ("second collision", e_row)) if row is None
        ],
        "limitations": "New paths: the game must load terrain archives for cells it registers but had no file for, "
        "which is untested. No placements, waypoints, effects, sounds, far-distance model or map tile; textures come "
        "from the donor's own archive, base colours from the shared area archives.",
        "native_acceptance": "unverified",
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
    """One new cell: new_world_cells for a block of one, with that cell's report at the top level."""
    block = new_world_cells(
        assets, config, cell, donor_cell, 1, 1, base_height, hills, edge_blend, uv_repeat, template_mesh
    )
    return {
        **block["cells"][0],
        **{k: v for k, v in block.items() if k not in ("cells", "archives", "block")},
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


LOT_TYPE = 0x15302EF4
MAX_LAYOUT_ENTRIES = 16


def cell_lot_target(m, n):
    return f"nativePC/rom/stage/stage100/lot/m{m // 10 * 10}/st100_{m}m{n}n_lot.arc"


def shipped_set_numbers(config):
    """The e### and n## numbers used by the open world's shipped layout entries."""
    from .assets import arc_table

    used = {"e": set(), "n": set()}
    root = config.game / "nativePC/rom/stage/stage100/lot"
    for path in root.glob("m*/st100_*_lot.arc") if root.is_dir() else ():
        for row in arc_table(path.read_bytes()):
            match = re.search(r"_([en])(\d+)$", row["name"])
            if match and row["type_hash"] == LOT_TYPE:
                used[match.group(1)].add(int(match.group(2)))
    return used


def new_cell_layout(
    assets, config, cell, donor_cell, ground_archive_id, entries=None, keep_set_numbers=False
):
    """A layout archive for a new cell: copies of a donor cell's layout entries, moved onto the new ground.

    Every record moves by the offset between the two cells, so each group keeps its arrangement
    inside the cell; its height becomes the new ground's height under it plus the height it had above
    the donor's ground. `ground_archive_id` is the new cell's own terrain candidate (add_world_cell).
    Each copied entry gets a set number (the e### or n## at the end of its name) that no shipped
    layout uses, unless keep_set_numbers. Record identities and all other fields stay as they are.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse, patch
    from .sbc import model_triangles
    from .stage_check import validate
    from .stage_layout import group_name, record_table
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .terrain import surface_query

    m, n = parse_cell(cell)
    dm, dn = parse_cell(donor_cell)
    target = cell_lot_target(m, n)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    if (config.game / target).exists():
        invalid(f"Cell {cell} already has a layout archive; edit it with edit_stage_layout instead.")
    ground, ground_raw = assets.read(ground_archive_id, "asset_archive")
    if ground.get("format") != NEW_ARCHIVE or ground.get("cell") != f"{m}m{n}n":
        invalid(f"The ground archive is not a new-cell terrain candidate for {cell}.")
    donor_path = config.game / cell_lot_target(dm, dn)
    if not donor_path.is_file():
        invalid(f"Donor cell {donor_cell} has no layout archive.")
    donor = donor_path.read_bytes()
    layouts = [r for r in arc_table(donor) if r["type_hash"] == LOT_TYPE]
    names = {r["name"].rsplit(chr(92), 1)[-1]: r for r in layouts}
    chosen = list(names) if entries is None else list(entries)
    if not 1 <= len(chosen) <= MAX_LAYOUT_ENTRIES or len(set(chosen)) != len(chosen):
        invalid(f"Choose 1-{MAX_LAYOUT_ENTRIES} distinct layout entries of the donor.")
    missing = [name for name in chosen if name not in names]
    if missing:
        invalid(f"The donor layout archive has no entries {missing}; it has {sorted(names)}.")

    model_row = next(
        (
            r
            for r in arc_table(ground_raw)
            if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{m}m{n}n")
        ),
        None,
    )
    if model_row is None:
        invalid("The ground archive has no terrain model.")
    vertices, triangles, _ = model_triangles(unpack_entry(ground_raw, model_row))
    new_surface = surface_query(vertices, triangles)
    x0, z0 = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    dx, dz = GRID_SCALE * (n - dn), GRID_SCALE * (m - dm)
    cache = {}
    used = shipped_set_numbers(config)
    out_entries, report = [], []
    for name in chosen:
        row = names[name]
        raw = unpack_entry(donor, row)
        _meta, fields = parse(raw)
        values = {f.path: f.value for f in fields}
        _m, _f, table = record_table(raw)
        edits, moved = [], []
        for record in range(len(table)):
            old = [values.get(f"$/{record}/mPosition/{axis}") for axis in range(3)]
            if None in old:
                continue
            x, z = old[0] + dx, old[2] + dz
            try:
                under_old = [
                    h
                    for h in ground_heights(config, 100, old[0], old[2], cache)["heights"]
                    if h <= old[1] + 50
                ]
            except ToolFailure:
                under_old = []
            above = old[1] - max(under_old) if under_old else 0.0
            under_new = new_surface(x - x0, z - z0)
            if not under_new:
                invalid(f"Record {record} of {name} would stand outside the new ground.")
            y = max(under_new) + above
            new = [x, y, z]
            edits += [
                {"path": f"$/{record}/mPosition/{axis}", "expected": old[axis], "value": float(new[axis])}
                for axis in range(3)
                if float(new[axis]) != old[axis]
            ]
            moved.append(
                {"record": record, "kind": group_name(table[record]["type"]), "from": old, "to": new}
            )
        for start in range(0, len(edits), 100):
            raw, _applied = patch(raw, edits[start : start + 100])
        match = re.search(r"_([en])(\d+)$", name)
        letter = match.group(1) if match else "e"
        if keep_set_numbers and match:
            number = int(match.group(2))
        else:
            number = max(used[letter] | {-1}) + 1
            used[letter].add(number)
        new_name = row["name"][: -len(name)] + f"st100_{m}m{n}n_{letter}{number}"
        new_name = new_name.replace(
            f"{chr(92)}m{dm // 10 * 10}{chr(92)}", f"{chr(92)}m{m // 10 * 10}{chr(92)}"
        )
        out_entries.append((new_name, LOT_TYPE, raw, row["quality"]))
        report.append({"from": name, "entry": new_name.rsplit(chr(92), 1)[-1], "records": moved})
    raw = build_archive(out_entries)
    table = arc_table(raw)
    for (name, kind, payload, _q), row in zip(out_entries, table, strict=True):
        if row["name"] != name or row["type_hash"] != kind or unpack_entry(raw, row) != payload:
            raise ToolFailure("asset_invalid", "The new layout archive did not read back as written.")
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {
            "game_path": target,
            "format": NEW_ARCHIVE,
            "entries": table,
            "donor": cell_lot_target(dm, dn),
            "cell": f"{m}m{n}n",
            "kind": "lot",
        },
        "asset_archive",
    )
    return {
        "cell": f"{m}m{n}n",
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "entries": report,
        "limitations": "Set numbers (e###/n##) repeat across neighbouring cells in shipped layouts, so they may "
        "identify encounter sets the game tracks; a fresh number makes a new set whose save and respawn "
        "behaviour is unknown. Copied NPC entries may duplicate story characters. No waypoints are added, "
        "so enemies may not path. Whether the game loads a layout archive for a cell that shipped none is unverified.",
        "native_acceptance": "unverified",
    }


WAY_TYPE = 0x5F36B659
WAY_STEP_X, WAY_STEP_Z = 87500 / 9, 320000 / 33
WAY_TOP = 300000.0


def cell_way_target(m, n):
    return f"nativePC/rom/stage/stage100/split_way/m{m // 10 * 10}/n{n // 10 * 10}/st100_{m}m{n}n_way.arc"


def way_rectangle(m, n):
    """World x/z rectangle of waypoint tile m, n: (x0, z0, x1, z1).

    Waypoint tiles use their own grid (docs/MAP_EDITOR_RESEARCH.md, WAY): all 309 shipped tiles store
    exactly this rectangle (111) or one that contains it (198).
    """
    x0 = WAY_STEP_X * (n - 50) - 50000 / 9
    z0 = WAY_STEP_Z * (m - 50) - 100000 / 33
    return x0, z0, x0 + WAY_STEP_X, z0 + WAY_STEP_Z


def new_cell_waypoints(assets, config, cell, ground_archive_ids=(), spacing=540.0, max_slope=1.0):
    """A waypoint tile for a registered tile name that has none: a node grid on the ground, linked to neighbours.

    Nodes stand every `spacing` units on the highest ground under them: new-cell terrain candidates
    (ground_archive_ids, from add_world_cell) and the installed terrain collision. Each node links to
    its eight neighbours where both exist and the rise over the run is at most max_slope. The tile
    has no links into neighbouring tiles and no minimap texture.
    """
    from .assets import arc_table, unpack_entry
    from .sbc import model_triangles
    from .stage_check import validate
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .terrain import surface_query
    from .way import build_way, edge_cost, parse_way

    m, n = parse_cell(cell)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    target = cell_way_target(m, n)
    if (config.game / target).exists():
        invalid(f"Waypoint tile {cell} already exists; edit it with edit_waypoints instead.")
    if not (isinstance(spacing, (int, float)) and 200.0 <= spacing <= 2000.0):
        invalid("spacing is 200-2,000 units (shipped tiles average about 540).")
    if not (isinstance(max_slope, (int, float)) and 0.1 <= max_slope <= 5.0):
        invalid("max_slope (rise over run) is 0.1-5.")
    if len(ground_archive_ids) > 16:
        invalid("Give at most 16 new-cell ground archives.")
    surfaces = []
    for asset_id in ground_archive_ids:
        data, raw = assets.read(asset_id, "asset_archive")
        if data.get("format") != NEW_ARCHIVE or data.get("kind", "terrain") != "terrain":
            invalid("Ground archives must be new-cell terrain candidates (add_world_cell).")
        gm, gn = parse_cell(data.get("cell"))
        row = next(
            (
                r
                for r in arc_table(raw)
                if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{gm}m{gn}n")
            ),
            None,
        )
        if row is None:
            invalid("A ground archive has no terrain model.")
        vertices, triangles, _ = model_triangles(unpack_entry(raw, row))
        offset = (GRID_SCALE * (gn - GRID_BASE), GRID_SCALE * (gm - GRID_BASE))
        surfaces.append((offset, surface_query(vertices, triangles)))
    cache = {}

    def ground(x, z):
        found = []
        for (ox, oz), query in surfaces:
            if 0.0 <= x - ox <= CELL and 0.0 <= z - oz <= CELL:
                found += query(x - ox, z - oz)
        try:
            found += ground_heights(config, 100, x, z, cache)["heights"]
        except ToolFailure:
            pass
        return max(found) if found else None

    x0, z0, x1, z1 = way_rectangle(m, n)
    cols, rows = max(2, round((x1 - x0) / spacing)), max(2, round((z1 - z0) / spacing))
    grid, nodes = {}, []
    for r in range(rows):
        for c in range(cols):
            x = x0 + (c + 0.5) * (x1 - x0) / cols
            z = z0 + (r + 0.5) * (z1 - z0) / rows
            y = ground(x, z)
            if y is not None:
                grid[(r, c)] = len(nodes)
                nodes.append({"position": (x, y, z), "flags": 0, "edges": [], "refs": []})
    if not nodes:
        invalid(f"There is no ground in waypoint tile {cell}; build the new cells first and give them.")
    if len(nodes) > 4096:
        invalid("Too many nodes for one tile; use a larger spacing.")
    links = 0
    for (r, c), ident in grid.items():
        a = nodes[ident]["position"]
        for dr, dc in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
            other = grid.get((r + dr, c + dc))
            if other is None:
                continue
            b = nodes[other]["position"]
            run = math.hypot(b[0] - a[0], b[2] - a[2])
            if abs(b[1] - a[1]) <= max_slope * run:
                nodes[ident]["edges"].append({"target": other, "cost": edge_cost(a, b)})
                links += 1
    raw_way = build_way(nodes, ((x0, 0.0, z0), (x1, WAY_TOP, z1)))
    parse_way(raw_way)
    name = f"scr{chr(92)}st100{chr(92)}etc{chr(92)}st100h_{m}m{n}n_mrg00"
    raw = build_archive([(name, WAY_TYPE, raw_way, 0)])
    if unpack_entry(raw, arc_table(raw)[0]) != raw_way:
        raise ToolFailure("asset_invalid", "The new waypoint archive did not read back as written.")
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {
            "game_path": target,
            "format": NEW_ARCHIVE,
            "entries": arc_table(raw),
            "cell": f"{m}m{n}n",
            "kind": "way",
        },
        "asset_archive",
    )
    isolated = sum(1 for node in nodes if not node["edges"])
    return {
        "cell": f"{m}m{n}n",
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "tile": {"x": [x0, x1], "z": [z0, z1], "grid": [rows, cols]},
        "nodes": len(nodes),
        "links": links // 2,
        "isolated_nodes": isolated,
        "limitations": "No links into neighbouring tiles (shipped tiles reference each other's nodes), no minimap "
        "texture, node flags 0. Whether the game loads a waypoint tile it shipped none for, and paths on it, is unverified.",
        "native_acceptance": "unverified",
    }


MAX_TRIAL_ARCHIVES = 16


def way_tiles_over(m0, n0, cells_m, cells_n):
    """Waypoint tile names whose rectangles overlap a block of terrain cells (registered names only)."""
    from .stage_scene import GRID_BASE, GRID_SCALE

    x0, z0 = GRID_SCALE * (n0 - GRID_BASE), GRID_SCALE * (m0 - GRID_BASE)
    x1, z1 = x0 + GRID_SCALE * cells_n, z0 + GRID_SCALE * cells_m
    tiles = []
    for m in REGISTERED_M:
        for n in REGISTERED_N:
            a0, b0, a1, b1 = way_rectangle(m, n)
            if a0 < x1 and a1 > x0 and b0 < z1 and b1 > z0:
                tiles.append((m, n))
    return tiles


def new_land(assets, config, spec):
    """New land in one go: a block of new cells, optionally a copied layout, and waypoint tiles over it.

    spec: cell, donor_cell, cells_m, cells_n, base_height, hills, edge_blend; layout_donor (a cell
    whose layout is copied onto the block's first cell) and layout_entries; waypoints (bool). The
    archives together stay within the trial profile's 16: waypoint tiles with the most nodes first,
    the rest listed as left out.
    """
    block = new_world_cells(
        assets,
        config,
        spec["cell"],
        spec["donor_cell"],
        spec.get("cells_m", 1),
        spec.get("cells_n", 1),
        spec.get("base_height"),
        spec.get("hills") or (),
        spec.get("edge_blend", 3000.0),
    )
    archives = list(block["cells"])
    report = {**block, "layout": None, "waypoints": [], "left_out": []}
    if spec.get("layout_donor"):
        first = block["cells"][0]
        report["layout"] = new_cell_layout(
            assets,
            config,
            first["cell"],
            spec["layout_donor"],
            first["repacked_archive_id"],
            spec.get("layout_entries"),
        )
        archives.append(report["layout"])
    if spec.get("waypoints"):
        m0, n0 = parse_cell(spec["cell"])
        ground = [c["repacked_archive_id"] for c in block["cells"]]
        tiles = []
        for m, n in way_tiles_over(m0, n0, spec.get("cells_m", 1), spec.get("cells_n", 1)):
            if (config.game / cell_way_target(m, n)).exists():
                report["left_out"].append({"tile": f"{m}m{n}n", "reason": "a shipped waypoint tile is there"})
                continue
            try:
                tiles.append(new_cell_waypoints(assets, config, f"{m}m{n}n", ground))
            except ToolFailure as exc:
                report["left_out"].append({"tile": f"{m}m{n}n", "reason": str(exc)})
        tiles.sort(key=lambda t: -t["nodes"])
        room = max(0, MAX_TRIAL_ARCHIVES - len(archives))
        report["waypoints"] = tiles[:room]
        report["left_out"] += [
            {"tile": t["cell"], "reason": "over the 16-archive trial limit"} for t in tiles[room:]
        ]
        archives += tiles[:room]
    report["archives"] = archives
    return report
