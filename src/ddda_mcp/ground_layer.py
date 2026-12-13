"""A second layer of ground over open-world cells that ship terrain. MIT, Thingolus.

The game creates enemies and NPCs by cell, not by height: an empty cell takes none, but new
ground at another height over a cell that ships terrain takes all of them (trials EL38, SKY2).
add_ground_layer adds such ground beside what the cells already have: one more mesh in each
cell's terrain model and one more part in its collision files. Nothing is removed or cut.
A rectangle over several cells becomes one piece per cell; the pieces share their border points.
"""

import math

from .common import ToolFailure

MAX_POINTS = 65
MAX_CELLS = 16
MAX_HILLS = 32
RIM_STEEPNESS = 1.8  # the rim rises this many units for each unit inward: a wall of about 61 degrees
VERIFIED = (
    "In game (SKY2-SKY8, 13 December 2026): layers 150 m above walked cells 55m51n and 55m50n. The "
    "party arrived by a door (add_entrance with a height), a copied guard (add_stage_npc) walked up and "
    "talked, sixteen copied goblins (add_stage_enemy_set) attacked and were fought, the minimap showed "
    "the cell's shipped tile, a place name (name_world_place) showed its banner, a hill across the "
    "border of two cells was walked from both sides, and the default rim stopped the player walking "
    "and jumping at it. A layer rising out of the old ground was walked onto from it (SKY8)."
)
LIMITS = (
    "Each piece is one mesh in the material of one of its cell's terrain meshes, so pieces on cells "
    "with different ground show a seam, and the ground picture is stretched on a piece far from "
    "square. The mesh is single-sided with no edge faces: from below the flat of a layer is not drawn. "
    "Edges are open: with rim 0, or a rim lower or gentler than the default, a walk off the edge is a "
    "fall. Not looked at: a layer below the shipped ground. Waypoints stay on the old ground and the "
    "minimap shows the shipped tile."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        invalid(f"{what} is a number from {low:g} to {high:g}.")
    return float(value)


def layer_options(spec):
    """Check a layer: {origin [x, z], size [x, z], height, rim, hills, relief, spacing, texture_span, mesh}.

    origin is the corner with the smallest x and z, in world units; the rectangle may cover up to
    16 cells. height is the layer's level. rim (default 300, or 0 with relief; 0 for none) is the
    height of a wall of about 61 degrees along the outer edge, which stops walkers. hills are {x, z, radius, height}
    bumps (height may be negative). relief is rows of offsets over the whole rectangle (2-65 rows
    of 2-65 values, first row at the smallest z), read between its points. spacing is the distance
    between ground points (default: a 32nd of the longest side of a cell's piece; at most 65 points a side). texture_span is
    the length one repeat of the ground picture covers (default 2000). mesh names the terrain mesh
    whose material each piece takes.
    """
    allowed = {"origin", "size", "height", "rim", "hills", "relief", "spacing", "texture_span", "mesh"}
    if not isinstance(spec, dict) or set(spec) - allowed:
        invalid("A layer is {origin, size, height, rim, hills, relief, spacing, texture_span, mesh}.")
    pairs = {}
    for key in ("origin", "size"):
        value = spec.get(key)
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            invalid(f"{key} is [x, z] in world units.")
        pairs[key] = value
    size = [_number(v, 1.0, 40000.0, "A side of size") for v in pairs["size"]]
    origin = [_number(v, -1e6, 1e6, "origin") for v in pairs["origin"]]
    height = _number(spec.get("height"), -1e6, 1e6, "height")
    relief = spec.get("relief")
    if relief is not None:
        if (
            not isinstance(relief, list)
            or not 2 <= len(relief) <= MAX_POINTS
            or any(not isinstance(row, list) or len(row) != len(relief[0]) for row in relief)
            or not 2 <= len(relief[0]) <= MAX_POINTS
        ):
            invalid(f"relief is 2-{MAX_POINTS} rows of 2-{MAX_POINTS} offsets each, all rows equally long.")
        relief = [[_number(v, -20000.0, 20000.0, "A relief offset") for v in row] for row in relief]
    hills = spec.get("hills") or []
    if not isinstance(hills, list) or len(hills) > MAX_HILLS:
        invalid(f"hills is a list of up to {MAX_HILLS} hills.")
    checked = []
    for hill in hills:
        if not isinstance(hill, dict) or set(hill) != {"x", "z", "radius", "height"}:
            invalid("A hill is {x, z, radius, height}.")
        checked.append(
            {
                "x": _number(hill["x"], -1e6, 1e6, "A hill's x"),
                "z": _number(hill["z"], -1e6, 1e6, "A hill's z"),
                "radius": _number(hill["radius"], 1.0, 40000.0, "A hill's radius"),
                "height": _number(hill["height"], -20000.0, 20000.0, "A hill's height"),
            }
        )
    mesh = spec.get("mesh")
    if mesh is not None and (type(mesh) is not int or not 0 <= mesh <= 4095):
        invalid("mesh is the number of a terrain mesh of the cell (inspect_stage_ground lists them).")
    spacing = spec.get("spacing")
    return {
        "origin": origin,
        "size": size,
        "height": height,
        "rim": _number(spec.get("rim", 0.0 if relief else 300.0), 0.0, 2000.0, "rim"),
        "hills": checked,
        "relief": relief,
        "spacing": None if spacing is None else _number(spacing, 0.01, 5000.0, "spacing"),
        "texture_span": _number(spec.get("texture_span", 2000.0), 0.01, 100000.0, "texture_span"),
        "mesh": mesh,
    }


def layer_height(options, x, z):
    """The layer's height at a world point inside its rectangle."""
    (x0, z0), (sx, sz) = options["origin"], options["size"]
    level = options["height"]
    relief = options["relief"]
    if relief:
        rows, columns = len(relief), len(relief[0])
        u = min(max((x - x0) / sx, 0.0), 1.0) * (columns - 1)
        v = min(max((z - z0) / sz, 0.0), 1.0) * (rows - 1)
        c, r = min(int(u), columns - 2), min(int(v), rows - 2)
        fu, fv = u - c, v - r
        level += (
            relief[r][c] * (1 - fu) * (1 - fv)
            + relief[r][c + 1] * fu * (1 - fv)
            + relief[r + 1][c] * (1 - fu) * fv
            + relief[r + 1][c + 1] * fu * fv
        )
    for hill in options["hills"]:
        distance = math.hypot(x - hill["x"], z - hill["z"])
        if distance < hill["radius"]:
            level += hill["height"] * 0.5 * (1.0 + math.cos(math.pi * distance / hill["radius"]))
    if options["rim"]:
        width = options.get("rim_width") or options["rim"] / RIM_STEEPNESS
        edge = min(x - x0, x0 + sx - x, z - z0, z0 + sz - z)
        if edge < width:
            level += options["rim"] * (1.0 - max(edge, 0.0) / width)
    return level


def _spans(low, size):
    """[(cell number, start, end)] of a side cut at the cell borders."""
    out, start, end = [], low, low + size
    while start < end - 1e-6:
        number = 50 + math.floor(start / 10000.0 + 1e-9)
        stop = min(end, (number - 49) * 10000.0)
        out.append((number, start, stop))
        start = stop
    return out


def _points(length, step):
    return min(MAX_POINTS, max(2, math.ceil(length / step - 1e-9) + 1))


def add_ground_layer(assets, config, spec, base_archives=(), base_limit=16):
    """Add ground at another height over shipped open-world cells; private candidate archives only."""
    from .new_place import ground_options, replace_stage_ground
    from .stage_check import candidate_bases
    from .stage_scene import ground_heights

    config.require_development()
    options = layer_options(spec)
    (x0, z0), (sx, sz) = options["origin"], options["size"]
    columns, rows = _spans(x0, sx), _spans(z0, sz)
    if len(columns) * len(rows) > MAX_CELLS:
        invalid(f"The rectangle covers {len(columns) * len(rows)} cells; a layer takes up to {MAX_CELLS}.")
    pieces, missing = [], []
    for m, za, zb in rows:
        for n, xa, xb in columns:
            cell = f"{m}m{n}n"
            try:
                found = ground_options(config, 100, cell)
            except ToolFailure:
                found = {"models": [], "collision": []}
            model = next((entry for entry in found["models"] if entry["name"] == f"st100_{cell}"), None)
            if model is None:
                missing.append(cell)
                continue
            writable = [entry["mesh"] for entry in model["meshes"] if entry["writable"]]
            if options["mesh"] is None:
                if not writable:
                    raise ToolFailure(
                        "asset_unsupported", f"No mesh of st100_{cell} is in a format this tool writes."
                    )
                template = writable[0]
            elif options["mesh"] not in writable:
                invalid(
                    f"Mesh {options['mesh']} of st100_{cell} cannot be copied; the writable ones are {writable}."
                )
            else:
                template = options["mesh"]
            floor, effects = f"st100h_{cell}_mrg00", f"st100e_{cell}_mrg00"
            names = [c["name"] for c in found["collision"] if c["name"] in (floor, effects)]
            if floor not in names:
                raise ToolFailure(
                    "asset_unsupported", f"Cell {cell} has no floor collision file to add the layer to."
                )
            names.sort(key=lambda name: name != floor)
            pieces.append((cell, xa, xb, za, zb, template, names))
    if missing:
        invalid(
            f"{', '.join(missing)} ship{'s' if len(missing) == 1 else ''} no terrain, so nothing that walks "
            "is created there at any height. list_world_cells names the cells that do."
        )

    # what the cells hold under the rectangle now, other candidates of this build included
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    cache, warnings, cells, archives = {}, [], [], {}
    # one spacing for all pieces, so that neighbours share their border points
    longest = max(max(xb - xa, zb - za) for _c, xa, xb, za, zb, _t, _n in pieces)
    step = options["spacing"] or longest / 32.0
    if options["rim"]:
        if options["spacing"] is None:  # finer points where that makes the rim a steeper wall
            step = max(longest / (MAX_POINTS - 1), min(step, options["rim"] / RIM_STEEPNESS))
        options["rim_width"] = max(step, options["rim"] / RIM_STEEPNESS)
        wall = math.degrees(math.atan2(options["rim"], options["rim_width"]))
    lowest_gap, above = None, False
    for cell, xa, xb, za, zb, template, names in pieces:
        nx, nz = _points(xb - xa, step), _points(zb - za, step)
        grid = [
            [
                layer_height(options, xa + (xb - xa) * c / (nx - 1), za + (zb - za) * r / (nz - 1))
                for c in range(nx)
            ]
            for r in range(nz)
        ]
        below = []
        for i in range(5):
            for j in range(5):
                x, z = xa + (xb - xa) * (0.5 + j) / 5.0, za + (zb - za) * (0.5 + i) / 5.0
                level = layer_height(options, x, z)
                for old in ground_heights(config, 100, x, z, cache, overrides)["heights"]:
                    below.append(old)
                    above = above or old > level
                    if lowest_gap is None or abs(level - old) < lowest_gap:
                        lowest_gap = abs(level - old)
        report = replace_stage_ground(
            assets,
            config,
            100,
            {
                "model": f"st100_{cell}",
                "heights": grid,
                "size_x": xb - xa,
                "size_z": zb - za,
                "origin": [xa, za],
                "uv_repeat": min(
                    500.0, max(0.01, math.sqrt((xb - xa) * (zb - za)) / options["texture_span"])
                ),
                "template_mesh": template,
                "remove_meshes": [],
                "collision": names,
                "cut_regions": [],
                "cell": cell,
            },
            list(base_archives),
            base_limit=base_limit,
        )
        for archive in report["archives"]:
            archives[archive["target"]] = archive
        warnings.extend(f"{cell}: {text}" for text in report["warnings"])
        cells.append(
            {
                "cell": cell,
                "origin": [xa, za],
                "size": [xb - xa, zb - za],
                "grid": [nz, nx],
                "lowest": round(min(min(row) for row in grid), 1),
                "highest": round(max(max(row) for row in grid), 1),
                "material_of_mesh": template,
                "new_mesh": report["model"].get("new_mesh"),
                "collision": [c["entry"] for c in report["collision"]],
                "ground_there_now": (
                    {"lowest": round(min(below), 1), "highest": round(max(below), 1)} if below else None
                ),
            }
        )
    if options["rim"] and wall < 45.0:
        warnings.insert(
            0,
            f"The rim's wall is {wall:.0f} degrees. Walls of 45 and 61 degrees stopped the player; a rim of "
            "14 degrees was walked over. Use a finer spacing or a higher rim.",
        )
    if lowest_gap is not None and lowest_gap < 300.0:
        warnings.insert(
            0,
            f"The layer comes within {lowest_gap:.0f} units of ground the cells already have; "
            "the two would be walked as one or cut through each other.",
        )
    if above:
        warnings.insert(
            0,
            "Ground the cells already have lies above the layer. The placing tools stand enemies, NPCs and "
            "objects on the highest ground at a point unless given a height.",
        )
    return {
        "stage": 100,
        "layer": {
            "origin": [x0, z0],
            "size": [sx, sz],
            "height": options["height"],
            "lowest": min(c["lowest"] for c in cells),
            "highest": max(c["highest"] for c in cells),
            "rim": options["rim"],
            "rim_wall_degrees": round(wall, 1) if options["rim"] else None,
            "hills": len(options["hills"]),
        },
        "cells": cells,
        "archives": list(archives.values()),
        "warnings": warnings,
        "verified": VERIFIED,
        "limitations": LIMITS,
    }
