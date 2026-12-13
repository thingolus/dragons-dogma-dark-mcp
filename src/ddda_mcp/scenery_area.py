"""A new area on scenery cells: shipped open-world cells nothing walks on, rebuilt as playable ground.

78 shipped cells have a terrain archive but no waypoint tile and no layout archive
(new_cells.world_cells lists them). Their ground can be rebuilt like any shipped cell's
(new_place.replace_world_region), and because the game shipped with them, enemies placed there
are set, which is not so on cells the game shipped empty.

Verified in game (11 December 2026, NC64, NC65): 52m61n rebuilt flat with a hill, a door beside
Gran Soren's west gate leading to a new entry point on it, a copied goblin set on it that
fought the party there, and a way back. A donor cell's trees and objects appear on it when hosted
in a neighbour's detail archive (NC71), not from a detail archive of the cell's own (NC70). Two things had to go for the ground to be clean: the
cell's old collision (a few huge triangles reaching across its borders, in two files) and the
region terrain model of `area/area_index<NN>`, which stays drawn over a loaded cell.
"""

import math

from .common import ToolFailure

VERIFIED = (
    "In game (11 December 2026, NC64, NC65): scenery cell 52m61n rebuilt flat with a hill; a door beside Gran "
    "Soren's west gate led to a new entry point on it, a copied goblin set on it fought the party there, and "
    "the way back returned the party to shipped ground."
)
MAX_CELLS = 8


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


AREA_FOLDER = "nativePC/rom/stage/stage100/area"
STAGE_ARCHIVE = "nativePC/rom/stage/stage100/stage100.arc"


def lower_area_models(assets, config, rect, ground, margin=150.0, reach=2600.0, step=312.5):
    """Put the open world's region models under rebuilt ground.

    `area/area_index<NN>_high|low.arc` each hold one terrain model of a whole region in world
    coordinates, which stays drawn where a cell is loaded. Over a rebuilt cell it still has the old
    shape: in game (11 December 2026, NC63-NC67) a blurred slope of the old mountain stood through
    the new flat ground. Every vertex of a region triangle that reaches over rect (x0, z0, x1, z1)
    moves down to the lowest new ground within `reach` of it, less `margin`; vertices are only ever
    lowered. ground(x, z) gives the rebuilt ground's height or None. Returns one repacked archive
    per region model that had to move.
    """
    import hashlib

    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary
    from .mod_write import deform_heights
    from .new_cells import MOD_TYPE
    from .sbc import model_triangles
    from .stage_check import validate

    x0, z0, x1, z1 = rect
    cols, rows = int(round((x1 - x0) / step)) + 1, int(round((z1 - z0) / step)) + 1
    samples = [
        [ground(min(x0 + c * step, x1), min(z0 + r * step, z1)) for c in range(cols)] for r in range(rows)
    ]
    span = int(reach // step)

    def lowest(x, z):
        r = round((min(max(z, z0), z1) - z0) / step)
        c = round((min(max(x, x0), x1) - x0) / step)
        values = [
            samples[i][j]
            for i in range(max(0, r - span), min(rows, r + span + 1))
            for j in range(max(0, c - span), min(cols, c + span + 1))
            if samples[i][j] is not None
        ]
        return min(values) if values else None

    folder = config.game / AREA_FOLDER
    made = []
    for path in sorted(folder.glob("area_index*.arc")) if folder.is_dir() else ():
        target = f"{AREA_FOLDER}/{path.name}"
        installed = path.read_bytes()
        replacements, moved, drop = [], 0, 0.0
        opened = None
        for row in arc_table(installed):
            if row["type_hash"] != MOD_TYPE:
                continue
            original = unpack_entry(installed, row)
            box = model_summary(original)
            if (
                box["box_min"][0] > x1
                or box["box_max"][0] < x0
                or box["box_min"][2] > z1
                or box["box_max"][2] < z0
            ):
                continue
            try:
                positions, triangles, _stats = model_triangles(original)
            except ToolFailure:
                continue
            targets = {}
            for triangle in triangles:
                corners = [positions[i] for i in triangle]
                if (
                    min(p[0] for p in corners) > x1
                    or max(p[0] for p in corners) < x0
                    or min(p[2] for p in corners) > z1
                    or max(p[2] for p in corners) < z0
                ):
                    continue
                for x, _y, z in corners:
                    low = lowest(x, z)
                    if low is not None:
                        targets[(round(x, 1), round(z, 1))] = low - margin

            def delta(x, y, z, targets=targets):
                goal = targets.get((round(x, 1), round(z, 1)))
                return 0.0 if goal is None else min(0.0, goal - y)

            model, stats = deform_heights(original, delta)
            if not stats.get("moved"):
                continue
            opened = opened or assets.open(target)
            blob = assets.blob(model, {"format": "ddda_far_terrain_v1"})
            replacements.append(
                {
                    "index": row["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": hashlib.sha256(original).hexdigest(),
                }
            )
            moved += stats["moved"]
            drop = max(drop, stats.get("largest_drop") or 0.0)
        if not replacements:
            continue
        packed = assets.repack(opened["artifact_id"], replacements)
        _meta, raw = assets.read(packed["artifact_id"], "asset_archive")
        check = validate(raw, installed)
        made.append(
            {
                "target": target,
                "repacked_archive_id": packed["artifact_id"],
                "shipped": True,
                "region_vertices_moved": moved,
                "largest_drop": drop,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    return made


def far_view_models(
    assets, config, cells, ground, base_archives=(), margin=150.0, points=17, uv_repeat=4.0, towers=()
):
    """Add a coarse copy of rebuilt cells' ground to the region models and the world far model.

    The region models (see lower_area_models) are what the game draws of land whose cells are not
    loaded. For each region model whose box holds a rebuilt cell, one mesh per cell is appended:
    `points` by `points` heights of the new ground, `margin` lower so the cell's own ground covers
    it once loaded, in the material of the region mesh that binds a grass texture, or else of its
    largest writable mesh. cells is [(m, n)]; ground(x, z) gives the new height or None.
    base_archives [(target, archive id)] continues from region archives already changed.
    towers (tower_options results) each add a plain column inside the tower's shaft to the same
    models, in the material of the mesh that binds a rock texture when there is one.
    Returns one archive per region model changed.
    """
    import hashlib

    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary
    from .mod_write import (
        WRITABLE,
        append_static_mesh,
        encode_vertex,
        refit_static_bounds,
        template_extra,
        writable_format,
    )
    from .mrl import material_summary
    from .new_cells import FAR_TERRAIN_MODEL, MOD_TYPE, MRL_TYPE
    from .stage_check import validate
    from .structures import tower_far_geometry
    from .terrain import append_ground

    bases = dict(base_archives)
    grids = {}
    for m, n in cells:
        cx, cz = 10000.0 * (n - 50), 10000.0 * (m - 50)
        step = 10000.0 / (points - 1)
        rows = [[ground(cx + c * step, cz + r * step) for c in range(points)] for r in range(points)]
        if all(v is not None for row in rows for v in row):
            grids[(m, n)] = ((cx, cz), [[v - margin for v in row] for row in rows])
    folder = config.game / AREA_FOLDER
    made = []
    # In game (NC106, NC109) meshes added to a region's high model and to the world far model in
    # stage100.arc were both drawn from four cells away; one added to the low model was not seen.
    world = config.game / STAGE_ARCHIVE
    paths = (
        [(f"{AREA_FOLDER}/{p.name}", p) for p in sorted(folder.glob("area_index*.arc"))]
        if folder.is_dir()
        else []
    )
    if world.is_file():
        paths.append((STAGE_ARCHIVE, world))
    for target, path in paths if grids else ():
        installed = path.read_bytes()
        opened = {"artifact_id": bases[target]} if target in bases else None
        current = assets.read(bases[target], "asset_archive")[1] if target in bases else installed
        rows = arc_table(current)
        replacements, added = [], []
        for row in rows:
            if row["type_hash"] != MOD_TYPE:
                continue
            if target == STAGE_ARCHIVE and not row["name"].endswith(FAR_TERRAIN_MODEL):
                continue
            original = unpack_entry(current, row)
            summary = model_summary(original)
            inside = [
                key
                for key, ((cx, cz), _grid) in grids.items()
                if summary["box_min"][0] <= cx
                and cx + 10000.0 <= summary["box_max"][0]
                and summary["box_min"][2] <= cz
                and cz + 10000.0 <= summary["box_max"][2]
            ]
            writable = [
                mesh for mesh in summary["meshes"] if WRITABLE.get(int(mesh["format"], 16)) == mesh["stride"]
            ]
            if not inside or not writable:
                continue
            template = stone = max(writable, key=lambda mesh: mesh.get("vertices", 0))
            mrl_row = next((r for r in rows if r["type_hash"] == MRL_TYPE and r["name"] == row["name"]), None)
            if mrl_row is not None:
                bound = {
                    entry["name"]: " ".join((b["path"] or "").lower() for b in entry["textures"])
                    for entry in material_summary(unpack_entry(current, mrl_row), summary["materials"])[
                        "materials"
                    ]
                }
                grassy = [mesh for mesh in writable if "grass" in bound.get(mesh.get("material"), "")]
                if grassy:
                    template = max(grassy, key=lambda mesh: mesh.get("vertices", 0))
                rocky = [mesh for mesh in writable if "rock" in bound.get(mesh.get("material"), "")]
                stone = max(rocky, key=lambda mesh: mesh.get("vertices", 0)) if rocky else template
            model = original
            for key in sorted(inside):
                origin, grid = grids[key]
                model, _parts = append_ground(model, grid, origin, uv_repeat, {"template": template["mesh"]})
                added.append(f"{key[0]}m{key[1]}n")
            for tower in towers:
                tx, tz = tower["at"]
                foot = ground(tx, tz)
                if (
                    50 + math.floor(tz / 10000.0),
                    50 + math.floor(tx / 10000.0),
                ) not in inside or foot is None:
                    continue
                shape = tower_far_geometry(tower)
                vertex_format = writable_format(model, stone["mesh"], fallback=False)
                extra = template_extra(model, stone["mesh"], fallback=False)
                records = [
                    encode_vertex(
                        (x + tx, y + foot, z + tz), normal, uv, extra=extra, vertex_format=vertex_format
                    )
                    for (x, y, z), normal, uv in zip(
                        shape["positions"], shape["normals"], shape["uvs"], strict=True
                    )
                ]
                model = append_static_mesh(model, records, shape["triangles"], stone["mesh"])
            model = refit_static_bounds(model)
            blob = assets.blob(model, {"format": "ddda_far_terrain_v1"})
            replacements.append(
                {
                    "index": row["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": hashlib.sha256(original).hexdigest(),
                }
            )
        if not replacements:
            continue
        opened = opened or assets.open(target)
        packed = assets.repack(opened["artifact_id"], replacements)
        _meta, raw = assets.read(packed["artifact_id"], "asset_archive")
        check = validate(raw, installed)
        made.append(
            {
                "target": target,
                "repacked_archive_id": packed["artifact_id"],
                "shipped": True,
                "far_view_cells": sorted(set(added)),
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    return made


def grass_step(
    assets, config, cells, ground, archives, density=None, max_slope=0.6, min_height=None, like=None, seed=1
):
    """Plant grass on rebuilt cells, in the grass file of a shipped cell beside each.

    The game reads no detail archive it does not ship for a cell, so the tufts of a rebuilt cell go
    into the grass file of the nearest cell (the cell itself or one of the eight around it) whose
    detail archive holds one; in game (NC113) grass placed there beside the file's own cell was
    drawn, while grass in a file two cells away was not (NC115). cells is [(m, n)]; ground(x, z) gives the new height or None; archives is the build so
    far. `like` names a shipped cell whose tufts' looks are copied when the host has no grass of
    its own (the kinds' textures stay the host's). Returns (rows, archives): one row per cell with
    its host, tufts and blocks, or host None where there is none.
    """
    import hashlib

    from .assets import arc_table, unpack_entry
    from .grass import build_grass, parse_grass, plant_grass
    from .new_cells import GRASS_TYPE, cell_sub_target
    from .stage_check import validate

    def grass_file(target):
        current = next((a for a in archives if a["target"] == target), None)
        path = config.game / target
        if current is None and not path.is_file():
            return None
        raw = (
            assets.read(current["repacked_archive_id"], "asset_archive")[1] if current else path.read_bytes()
        )
        row = next((r for r in arc_table(raw) if r["type_hash"] == GRASS_TYPE), None)
        return None if row is None else (current, raw, row, unpack_entry(raw, row))

    looks = None
    if like is not None:
        from .new_cells import parse_cell

        held = grass_file(cell_sub_target(*parse_cell(like)))
        looks = parse_grass(held[3]) if held else None
    rows = []
    for m, n in cells:
        around = sorted(
            ((a, b) for a in (-1, 0, 1) for b in (-1, 0, 1)), key=lambda d: (abs(d[0]) + abs(d[1]), d)
        )
        host = next(
            (
                (m + dm, n + dn, held)
                for dm, dn in around
                if (held := grass_file(cell_sub_target(m + dm, n + dn))) is not None
            ),
            None,
        )
        name = f"{m}m{n}n"
        if host is None:
            rows.append({"cell": name, "host": None, "tufts": 0, "blocks": 0})
            continue
        hm, hn, (current, raw, row, original) = host
        target = cell_sub_target(hm, hn)
        grass = parse_grass(original)
        # the file's coordinates are the host cell's own
        dx, dz = 10000.0 * (n - hn), 10000.0 * (m - hm)
        wx, wz = 10000.0 * (hn - 50), 10000.0 * (hm - 50)
        planted = plant_grass(
            grass,
            (dx, dz, dx + 10000.0, dz + 10000.0),
            lambda x, z, wx=wx, wz=wz: ground(wx + x, wz + z),
            looks=None if grass["blocks"] else looks,
            density=density,
            max_slope=max_slope,
            min_height=min_height,
            seed=seed + 1000 * m + n,
        )
        rows.append({"cell": name, "host": f"{hm}m{hn}n", **planted})
        if not planted["tufts"]:
            continue
        blob = assets.blob(build_grass(grass), {"format": "ddda_grass_v1"})
        opened = current["repacked_archive_id"] if current else assets.open(target)["artifact_id"]
        packed = assets.repack(
            opened,
            [
                {
                    "index": row["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": hashlib.sha256(original).hexdigest(),
                }
            ],
        )
        check = validate(
            assets.read(packed["artifact_id"], "asset_archive")[1], (config.game / target).read_bytes()
        )
        made = {
            **(current or {"target": target, "shipped": True}),
            "repacked_archive_id": packed["artifact_id"],
            "verdict": check["verdict"],
            "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        }
        archives = [a for a in archives if a["target"] != target] + [made]
    return rows, archives


WALK_GRADIENT = 0.55  # rise over run the party still climbs; in game 0.35 was walked and 0.84 was not


def walked_borders(m_range, n_range, walked, height, points=19):
    """Where a block of cells can be walked into from the walked cells around it.

    For every side of the block that has a walked cell beyond it, `points` places along each cell's
    edge are tried: the ground 650 and 150 inside and outside the border must exist and rise or
    fall by less than WALK_GRADIENT between neighbours, across the border and along it. height(x,
    z) gives the top collision surface (the candidate's inside the block) or None. Returns one row
    per side with the share of places that pass, the longest passable stretch in world
    coordinates along the border, and the ground heights just outside.
    """
    from .stage_scene import GRID_BASE, GRID_SCALE

    (m0, m1), (n0, n1) = m_range, n_range
    sides = {
        "south": [(m0 - 1, n) for n in range(n0, n1 + 1)],
        "north": [(m1 + 1, n) for n in range(n0, n1 + 1)],
        "west": [(m, n0 - 1) for m in range(m0, m1 + 1)],
        "east": [(m, n1 + 1) for m in range(m0, m1 + 1)],
    }
    out = []
    for side, beyond in sides.items():
        cells = [c for c in beyond if c in walked]
        if not cells:
            continue
        across_z = side in ("south", "north")  # the border runs along x
        sign = 1 if side in ("north", "east") else -1
        fixed = GRID_SCALE * ((m1 + 1 if side == "north" else m0) - GRID_BASE) if across_z else None
        if not across_z:
            fixed = GRID_SCALE * ((n1 + 1 if side == "east" else n0) - GRID_BASE)
        places = []
        for m, n in cells:
            start = GRID_SCALE * ((n if across_z else m) - GRID_BASE)
            for i in range(1, points + 1):
                along = start + GRID_SCALE * i / (points + 1)

                def at(off, shift=0.0, along=along, fixed=fixed, sign=sign, across_z=across_z):
                    a, b = along + shift, fixed + sign * off
                    return height(a, b) if across_z else height(b, a)

                line = [at(-650), at(-150), at(150), at(650)]
                side_step = [at(150, -300), at(150, 300), at(-150, -300), at(-150, 300)]
                ok = None not in line and None not in side_step
                if ok:
                    ok = (
                        abs(line[0] - line[1]) / 500 < WALK_GRADIENT
                        and abs(line[1] - line[2]) / 300 < WALK_GRADIENT
                        and abs(line[2] - line[3]) / 500 < WALK_GRADIENT
                        and abs(side_step[0] - side_step[1]) / 600 < WALK_GRADIENT
                        and abs(side_step[2] - side_step[3]) / 600 < WALK_GRADIENT
                    )
                places.append((along, ok, line[2]))
        best, run = [], []
        for place in places:
            run = [*run, place] if place[1] else []
            if len(run) > len(best):
                best = run
        outside = [h for _a, _ok, h in places if h is not None]
        row = {
            "side": side,
            "walked_cells": [f"{m}m{n}n" for m, n in cells],
            "passable_share": round(sum(1 for p in places if p[1]) / len(places), 2),
            "height_outside": [round(min(outside), 1), round(max(outside), 1)] if outside else None,
            "border": {"z" if across_z else "x": fixed},
        }
        if best:
            row["longest_passable"] = {
                "x" if across_z else "z": [round(best[0][0], 1), round(best[-1][0], 1)],
                "height_outside": [round(min(p[2] for p in best), 1), round(max(p[2] for p in best), 1)],
            }
        out.append(row)
    return out


def border_height(m_range, n_range, walked, height, points=19):
    """The height to build a block at so that it meets walked ground: (height, side, places) or None.

    Along every side with a walked cell beyond it the ground 150 and 650 outside is read at
    `points` places per cell; places where it is level enough to walk (WALK_GRADIENT, outwards
    and along the border) count. The side with the most such places gives the median of their
    heights. height(x, z) is the installed top collision surface or None.
    """
    from statistics import median

    from .stage_scene import GRID_BASE, GRID_SCALE

    (m0, m1), (n0, n1) = m_range, n_range
    sides = {
        "south": ([(m0 - 1, n) for n in range(n0, n1 + 1)], True, -1, m0),
        "north": ([(m1 + 1, n) for n in range(n0, n1 + 1)], True, 1, m1 + 1),
        "west": ([(m, n0 - 1) for m in range(m0, m1 + 1)], False, -1, n0),
        "east": ([(m, n1 + 1) for m in range(m0, m1 + 1)], False, 1, n1 + 1),
    }
    best = None
    for side, (beyond, across_z, sign, line) in sides.items():
        fixed = GRID_SCALE * (line - GRID_BASE)
        level = []
        for m, n in beyond:
            if (m, n) not in walked:
                continue
            start = GRID_SCALE * ((n if across_z else m) - GRID_BASE)
            for i in range(1, points + 1):
                along = start + GRID_SCALE * i / (points + 1)

                def at(off, shift=0.0, along=along, fixed=fixed, sign=sign, across_z=across_z):
                    a, b = along + shift, fixed + sign * off
                    return height(a, b) if across_z else height(b, a)

                found = [at(150), at(650), at(150, -300), at(150, 300)]
                if (
                    None not in found
                    and abs(found[0] - found[1]) / 500 < WALK_GRADIENT
                    and abs(found[2] - found[3]) / 600 < WALK_GRADIENT
                ):
                    level.append(found[0])
        if level and (best is None or len(level) > best[2]):
            best = (float(median(level)), side, len(level))
    return best


def _area_npcs(assets, config, npcs, archives, cell_targets):
    """The npcs step: copies of scripted NPCs standing on the rebuilt ground (stage_npcs.add_stage_npc)."""
    from .new_cells import FAR_TERRAIN_ARCHIVE
    from .stage_npcs import add_stage_npc

    if not isinstance(npcs, list) or not 1 <= len(npcs) <= 4 or not all(isinstance(n, dict) for n in npcs):
        invalid("npcs is a list of one to four {cell, set, at [x, z], record, npc}.")
    reports = []
    for npc in npcs:
        unknown = set(npc) - {"cell", "set", "at", "record", "npc"}
        if unknown or not {"cell", "set", "at"} <= set(npc):
            invalid("An NPC is {cell, set, at [x, z], record, npc}.")
        made = add_stage_npc(
            assets,
            config,
            npc["cell"],
            npc["set"],
            npc["at"],
            npc.get("record", 0),
            npc.get("npc"),
            base_archives=[
                (a["target"], a["repacked_archive_id"])
                for a in archives
                if a["target"] == FAR_TERRAIN_ARCHIVE or a["target"] in cell_targets
            ],
        )
        named = {a["target"] for a in made["archives"]}
        archives = [a for a in archives if a["target"] not in named] + [
            {**a, "shipped": True} for a in made["archives"]
        ]
        reports.append({k: v for k, v in made.items() if k not in ("archives", "apply_with")})
    return reports, archives


def scenery_area(assets, config, spec):
    """Rebuild scenery cells as a new area, with a way in and enemies, in one go.

    spec: cell (the block's lowest cell, such as "52m61n"), cells_m, cells_n (at most eight cells);
    base_height (flat ground at that height; "border" takes the height of the level walked ground
    beside the area, so the two can be walked between; left out, the area keeps its current shape), hills
    [{x, z, height, radius}] in world units (negative heights dig), edge_blend (default 2500),
    uv_repeat (default 8), materials ("auto" for the cell's grass and rock by `slope`);
    ground_from (a shipped cell such as "50m46n": the ground is drawn in that cell's grass and
    rock instead of the area's own material, with the textures they need); grass (default off;
    true or {density, max_slope, min_height, like, seed}) plants grass tufts on the new ground, in
    the grass file of a shipped cell beside each rebuilt cell, leaving out steep and low ground
    (seen in game, NC114; a cell with no such neighbour stays bare); far_view (default
    off) adds a coarse copy of the new ground to the region models and the world far model, so
    that it is seen from more than about three cells away (in game, NC109; nearer, the cell itself shows);
    entrance {door {stage, center, size, height, turn}, arrive [x, z], angle, back {at, to_stage,
    to_entry, size}} and guards [{set, at, radius, any_hour, cell}] as in new_land, except that here
    enemies stand on the rebuilt ground itself; npcs [{cell, set, at, record, npc}] copies up to four
    scripted NPCs onto the area (stage_npcs.add_stage_npc); minimap (default on) redraws the minimap
    tile of each cell that ships one (the report's minimap lists cells drawn and not shown);
    allow_walked (default off) accepts cells that have
    waypoints or layouts, whose paths and placements are then moved onto the new ground; keep_walls
    (default off) keeps the old cliffs and walls in the collision, which are otherwise cut with the
    old floor so that nothing unseen stands on the new ground; map (default off) draws the cells on
    the world map (contour, default 500); waypoints (default off) adds a waypoint tile, with a
    minimap texture unless minimap is false, for every tile name over the block that ships none
    (spacing, max_slope, walkable as in add_world_waypoints; the tiles are not joined to others);
    name (a text, or {text, texts, at [x, z], radius}) adds a place name and a place area for it;
    props [{cell, donor, entries}] copies a donor cell's objects (placeables, target points, lights)
    onto a cell of the area and hosts them in a shipped neighbour's detail archive; towers [{at
    [x, z], height, radius, ramp_width, gradient, sides, start_angle, parapet, stone}] (at most two) builds
    round towers with a ramp winding up to a flat top, on ground levelled for them, drawn in the
    cell's rock (or, with stone {cell, texture}, in the material of that shipped cell's terrain
    model that binds a texture with that word in its name) and stood on; forest {like, trees, kinds, max_slope, min_height, spacing, scale, seed}
    scatters the trees of the shipped cell `like` (default: ground_from) over every cell of the
    area, `trees` to a cell (default 120), turned and sized at random, clear of towers, the
    arrival point and the door back, and hosts them as props are hosted; scenery [{model or
    example, at [x, z], turn, scale, lift, height, solid, picture or stone}] (at most eight) adds
    models of your own (scenery.scenery_options) to the ground model and collision.
    Returns the private archives of the whole build with their offline checks; nothing is deployed.
    """
    from .new_cells import (
        MAX_TRIAL_ARCHIVES,
        MOD_TYPE,
        _land_guards,
        cell_target,
        entrance_step,
        parse_cell,
        world_cells,
    )
    from .new_place import region_heights, replace_world_region
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights

    if not isinstance(spec, dict) or not isinstance(spec.get("cell"), str):
        invalid("Give cell, the block's lowest cell, such as 52m61n.")
    unknown = set(spec) - {
        "cell", "cells_m", "cells_n", "base_height", "hills", "edge_blend", "uv_repeat", "materials", "slope",
        "entrance", "guards", "npcs", "allow_walked", "keep_walls", "map", "contour", "waypoints", "minimap", "spacing",
        "max_slope", "walkable", "props", "name", "ground_from", "far_view", "grass", "towers", "forest", "landform",
        "scenery",
    }  # fmt: skip
    if unknown:
        invalid(f"Unknown keys: {sorted(unknown)}.")
    from .scenery import scenery_items

    scenery = scenery_items(spec.get("scenery"))
    m0, n0 = parse_cell(spec["cell"])
    cells_m, cells_n = spec.get("cells_m", 1), spec.get("cells_n", 1)
    if (
        not all(type(v) is int and 1 <= v <= MAX_CELLS for v in (cells_m, cells_n))
        or cells_m * cells_n > MAX_CELLS
    ):
        invalid(f"An area is at most {MAX_CELLS} cells (cells_m by cells_n).")
    block = [f"{m}m{n}n" for m in range(m0, m0 + cells_m) for n in range(n0, n0 + cells_n)]
    listing = world_cells(config)
    missing = [c for c in block if c not in listing["built_cells"]]
    if missing:
        invalid(
            f"{', '.join(missing)} has no terrain archive: use new_land for cells the game shipped empty."
        )
    from .assets import arc_table

    bare = [
        c
        for c in block
        if not any(
            r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{c}")
            for r in arc_table((config.game / cell_target(*parse_cell(c))).read_bytes())
        )
    ]
    if bare:
        invalid(
            f"{', '.join(bare)} has no terrain model of its own (collision only), so there is no ground to "
            "rebuild; of the scenery cells only 48m61n is like that."
        )
    walked = [
        c for c in block if c not in listing["scenery_cells"] and c not in listing["scenery_minimap_cells"]
    ]
    if walked and not spec.get("allow_walked"):
        invalid(
            f"{', '.join(walked)} is not a scenery cell: it has waypoints or layouts, so the game uses it. "
            "(Cells in list_world_cells' scenery_minimap_cells are taken as scenery.) "
            "Pass allow_walked to rebuild it anyway."
        )
    hills = spec.get("hills") or []
    if not isinstance(hills, list):
        invalid("hills is a list of {x, z, height, radius}.")
    landform = None
    if spec.get("landform") is not None:
        from .landforms import continent

        form = spec["landform"]
        if not isinstance(form, dict) or form.get("kind", "continent") != "continent":
            invalid('landform is {kind: "continent", seed, shore, peak, peaks, roughness}.')
        made, summit = continent(
            (10000.0 * (n0 - 50), 10000.0 * (m0 - 50)),
            (10000.0 * cells_n, 10000.0 * cells_m),
            {k: v for k, v in form.items() if k != "kind"},
        )
        hills = made + list(hills)  # the spec's own hills are added on top of the generated ones
        landform = {"kind": "continent", "hills": len(made), "summit": list(summit)}
    m_range, n_range = [m0, m0 + cells_m - 1], [n0, n0 + cells_n - 1]
    side = 32 * max(cells_m, cells_n) + 1
    shaped, _stats = region_heights(config, m_range, n_range, hills, side)  # also checks the hills
    base = spec.get("base_height")
    joined = None
    if base == "border":
        height_cache = {}

        def installed(x, z):
            found = ground_heights(config, 100, x, z, height_cache)["heights"]
            return max(found) if found else None

        around = {
            parse_cell(c)
            for c in listing["built_cells"]
            if c not in listing["scenery_cells"] and c not in block
        }
        joined = border_height(m_range, n_range, around, installed)
        if joined is None:
            invalid(
                "base_height 'border' needs a walked cell beside the area with level ground at the border "
                "(list_world_cells: scenery_next_to_walked); give a height instead."
            )
        base = joined[0]
    towers = spec.get("towers") or []
    if towers:
        from .structures import MAX_TOWERS, level_ground, tower_footprint, tower_options

        if not isinstance(towers, list) or len(towers) > MAX_TOWERS:
            invalid(f"towers is a list of at most {MAX_TOWERS} towers.")
        if any(isinstance(t, dict) and t.get("at") == "summit" for t in towers):
            if landform is None:
                invalid('A tower at "summit" needs a landform; give at as [x, z].')
            towers = [
                {**t, "at": landform["summit"]} if isinstance(t, dict) and t.get("at") == "summit" else t
                for t in towers
            ]
        towers = [tower_options(t) for t in towers]
        bx, bz = 10000.0 * (n0 - 50), 10000.0 * (m0 - 50)
        for tower in towers:
            reach = tower_footprint(tower) + 200.0
            if not (
                bx + reach <= tower["at"][0] <= bx + 10000.0 * cells_n - reach
                and bz + reach <= tower["at"][1] <= bz + 10000.0 * cells_m - reach
            ):
                invalid("A tower stands inside the area, its foot at least 200 from the area's edge.")
    if base is not None:
        if (
            isinstance(base, bool)
            or not isinstance(base, (int, float))
            or not math.isfinite(base)
            or abs(base) > 1e6
        ):
            invalid("base_height is a height in world units.")
        plain, _ = region_heights(config, m_range, n_range, [], side)
        heights = [
            [base + (a - b) for a, b in zip(row, flat, strict=True)]
            for row, flat in zip(shaped, plain, strict=True)
        ]
    else:
        heights = [list(row) for row in shaped]
    if towers or scenery:
        from .scenery import level_spots
        from .structures import level_ground

        level_ground(
            heights,
            (10000.0 * (n0 - 50), 10000.0 * (m0 - 50)),
            (10000.0 * cells_n, 10000.0 * cells_m),
            towers + level_spots(config, scenery),
        )
    region = replace_world_region(
        assets,
        config,
        {
            "m_range": m_range,
            "n_range": n_range,
            "heights": heights,
            "edge_blend": spec.get("edge_blend", 2500.0),
            "uv_repeat": spec.get("uv_repeat", 8.0),
            "materials": spec.get("materials"),
            "ground_from": spec.get("ground_from"),
            "slope": spec.get("slope", 0.6),
            "cut_walls": not spec.get("keep_walls", False),
            "drape_waypoints": True,
            "reseat_placements": True,
            "snap_start_points": True,
        },
    )
    archives = [{**a, "shipped": True} for a in region["archives"]]
    cell_targets = tuple(cell_target(*parse_cell(c)) for c in block)
    x0, z0 = GRID_SCALE * (n0 - GRID_BASE), GRID_SCALE * (m0 - GRID_BASE)
    x1, z1 = x0 + GRID_SCALE * cells_n, z0 + GRID_SCALE * cells_m
    overrides = {
        a["target"]: assets.read(a["repacked_archive_id"], "asset_archive")[1]
        for a in archives
        if a["target"] in cell_targets
    }
    cache = {}

    def ground(x, z, what):
        found = (
            ground_heights(config, 100, x, z, cache, overrides)["heights"]
            if x0 <= x <= x1 and z0 <= z <= z1
            else []
        )
        if not found:
            invalid(f"{what} is not on the rebuilt ground.")
        return max(found)

    def ground_or_none(x, z):
        found = ground_heights(config, 100, x, z, cache, overrides)["heights"]
        return max(found) if found else None

    region_models = lower_area_models(assets, config, (x0, z0, x1, z1), ground_or_none)
    archives += region_models
    far_view = []
    if spec.get("far_view"):
        far_view = far_view_models(
            assets,
            config,
            [parse_cell(c) for c in block],
            ground_or_none,
            [(a["target"], a["repacked_archive_id"]) for a in archives],
            towers=towers,
        )
        archives = [a for a in archives if a["target"] not in {f["target"] for f in far_view}] + far_view
    report = {
        "cells": block,
        "region_models_lowered": [
            {k: a[k] for k in ("target", "region_vertices_moved", "largest_drop")} for a in region_models
        ],
        "far_view": [{k: a[k] for k in ("target", "far_view_cells")} for a in far_view],
        "region": region["region"],
        "edge_blend": region["edge_blend"],
        "warnings": list(region["warnings"]),
    }
    walked_cells = {
        parse_cell(c) for c in listing["built_cells"] if c not in listing["scenery_cells"] and c not in block
    }
    if joined:
        report["base_height"] = {
            "height": round(joined[0], 1),
            "from_side": joined[1],
            "level_places": joined[2],
        }
    report["borders"] = walked_borders(
        [m0, m0 + cells_m - 1], [n0, n0 + cells_n - 1], walked_cells, ground_or_none
    )
    if walked:
        report["warnings"].append(
            f"{', '.join(walked)} is used by the game (waypoints or layouts); its paths and placements were moved onto the new ground."
        )
    if spec.get("props"):
        from .new_cells import host_objects, new_cell_props

        props = spec["props"]
        if (
            not isinstance(props, list)
            or len(props) > MAX_CELLS
            or not all(isinstance(p, dict) for p in props)
        ):
            invalid("props is a list of {cell, donor, entries}, one for a cell of the area.")
        report["props"], report["object_hosts"] = [], []
        for item in props:
            if item.get("cell") not in block or any(done["cell"] == item["cell"] for done in report["props"]):
                invalid("Each props entry names a different cell of the area.")
            own = next(a for a in archives if a["target"] == cell_target(*parse_cell(item["cell"])))
            built = new_cell_props(
                assets,
                config,
                item["cell"],
                item.get("donor"),
                own["repacked_archive_id"],
                ("p", "t", "s"),
                only=item.get("entries"),
                rebuilt=True,
            )
            # In game (NC70) a detail archive added for a scenery cell showed nothing, as for new
            # cells: the objects go into a shipped neighbour's detail archive instead.
            hosted = host_objects(
                assets,
                config,
                built["repacked_archive_id"],
                [(a["target"], a["repacked_archive_id"]) for a in archives],
            )
            if hosted is None:
                invalid(f"No shipped cell next to {item['cell']} has a detail archive to host its objects.")
            changed = [hosted, *hosted.pop("more"), *([hosted["stage"]] if hosted["stage"] else [])]
            del hosted["stage"]
            for row in changed:
                archives = [a for a in archives if a["target"] != row["target"]] + [row]
            report["props"].append(
                {k: built[k] for k in ("cell", "layouts", "records", "resources", "left_out")}
            )
            report["object_hosts"].append(
                {k: hosted[k] for k in ("cell", "target", "hosts", "resources_added")}
            )
    if spec.get("forest"):
        from .forest import forest_step
        from .structures import tower_footprint

        options = dict(spec["forest"]) if isinstance(spec["forest"], dict) else {}
        options.setdefault("like", spec.get("ground_from"))
        clear = [(t["at"][0], t["at"][1], tower_footprint(t) + 1000.0) for t in towers]  # canopies are wide
        if scenery:
            from .scenery import footprint

            clear += [(s["at"][0], s["at"][1], footprint(config, s) + 600.0) for s in scenery]
        entrance = spec.get("entrance") if isinstance(spec.get("entrance"), dict) else {}
        for point in (entrance.get("arrive"), (entrance.get("back") or {}).get("at")):
            if isinstance(point, (list, tuple)) and len(point) == 2:
                clear.append((point[0], point[1], 600.0))
        report["forest"], archives = forest_step(
            assets, config, sorted(parse_cell(c) for c in block), ground_or_none, archives, options, clear
        )
        for row in report["forest"]:
            if row.get("host") is None:
                report["warnings"].append(
                    f"No forest on {row['cell']}: "
                    + (row.get("reason") or "no shipped cell beside it has a detail archive holding objects.")
                )
    if spec.get("grass"):
        options = spec["grass"] if isinstance(spec["grass"], dict) else {}
        if set(options) - {"density", "max_slope", "min_height", "like", "seed"}:
            invalid("grass is true or {density, max_slope, min_height, like, seed}.")
        report["grass"], archives = grass_step(
            assets,
            config,
            sorted(parse_cell(c) for c in block),
            ground_or_none,
            archives,
            density=options.get("density"),
            max_slope=options.get("max_slope", spec.get("slope", 0.6)),
            min_height=options.get("min_height"),
            like=options.get("like") or spec.get("ground_from"),
            seed=options.get("seed", 1),
        )
        for row in report["grass"]:
            if row.get("host") is None:
                report["warnings"].append(
                    f"No grass on {row['cell']}: no shipped cell beside it has a detail archive with a grass file."
                )
    if spec.get("name"):
        from .place_areas import name_place

        naming = spec["name"] if isinstance(spec["name"], dict) else {"text": spec["name"]}
        at = naming.get("at") or [(x0 + x1) / 2, (z0 + z1) / 2]
        if not (isinstance(at, (list, tuple)) and len(at) == 2 and x0 <= at[0] <= x1 and z0 <= at[1] <= z1):
            invalid("A name's place (at [x, z]) is on the area.")
        report["name"] = name_place(
            assets,
            config,
            100,
            naming.get("text"),
            [at[0], ground(at[0], at[1], "The name's place"), at[1]],
            naming.get("radius") or 0.55 * GRID_SCALE * max(cells_m, cells_n),
            texts=naming.get("texts"),
            base_archives=[(a["target"], a["repacked_archive_id"]) for a in archives],
        )
        for row in report["name"]["archives"]:
            archives = [a for a in archives if a["target"] != row["target"]] + [row]
    if spec.get("entrance"):
        report["entrance"], archives = entrance_step(
            assets,
            config,
            spec["entrance"],
            [(x0 + x1) / 2, (z0 + z1) / 2],
            ground,
            set(),
            archives,
            also=cell_targets,
            verified=VERIFIED,
        )
    if spec.get("waypoints"):
        from .new_cells import cell_way_target, new_cell_waypoints, way_tiles_over

        report["waypoints"], report["left_out"] = [], []
        for m, n in way_tiles_over(m0, n0, cells_m, cells_n):
            if (config.game / cell_way_target(m, n)).exists():
                report["left_out"].append(
                    {"tile": f"{m}m{n}n", "reason": "the game ships this waypoint tile"}
                )
                continue
            try:
                tile = new_cell_waypoints(
                    assets,
                    config,
                    f"{m}m{n}n",
                    (),
                    spec.get("spacing", 540.0),
                    spec.get("max_slope", 1.0),
                    spec.get("minimap", True) is not False,
                    spec.get("walkable", 0.45),
                    overrides=overrides,
                )
            except ToolFailure as exc:
                report["left_out"].append({"tile": f"{m}m{n}n", "reason": str(exc)})
                continue
            report["waypoints"].append(tile)
        archives += report["waypoints"]
    report["minimap"] = {"drawn": [], "not_shown": []}
    if spec.get("minimap", True) is not False:
        # The game shows a minimap only on tiles it shipped: redraw those of the block's cells from the new ground.
        from .new_cells import new_cell_minimap, shipped_minimap_entry

        for cell in block:
            if shipped_minimap_entry(config, *parse_cell(cell)) is None:
                report["minimap"]["not_shown"].append(cell)
                continue
            tile = new_cell_minimap(assets, config, cell, (), spec.get("walkable", 0.45), overrides=overrides)
            archives.append(tile)
            report["minimap"]["drawn"].append(cell)
    if spec.get("map"):
        from .map_tiles import redraw_map_tiles
        from .new_cells import CELL, _model_meshes
        from .stage_check import candidate_bases

        drawn = {}
        for cell in block:
            cm, cn = parse_cell(cell)
            own = next(a for a in archives if a["target"] == cell_target(cm, cn))
            bases = candidate_bases(
                config, assets, [(t, a["repacked_archive_id"]) for t, a in drawn.items()], 64
            )
            result = redraw_map_tiles(
                config,
                assets,
                100,
                own["repacked_archive_id"],
                f"st100_{cell}",
                _model_meshes(assets, own["repacked_archive_id"], cell),
                contour=spec.get("contour", 500.0),
                bases=bases,
                offset=(CELL * (cn - 50), CELL * (cm - 50)),
            )
            for tile in result["tiles"]:
                drawn[tile["target"]] = tile
        report["map_tiles"] = list(drawn.values())
        archives += report["map_tiles"]
    if towers:
        from .structures import towers_step

        # last of the steps that read the ground, so that none of them takes a tower for ground
        report["towers"], archives = towers_step(assets, config, towers, ground_or_none, archives)
    if scenery:
        from .scenery import scenery_step

        # models of the user's own, each on the ground (or the tower top) at its place
        report["scenery"], archives = scenery_step(assets, config, scenery, ground_or_none, archives)
    if spec.get("guards"):
        # after the towers: enemies stand on the highest surface at their place, so a set placed at
        # the middle of a tower stands on its top
        report["guards"], archives = _land_guards(assets, config, spec["guards"], archives, also=cell_targets)
    if spec.get("npcs"):
        report["npcs"], archives = _area_npcs(assets, config, spec["npcs"], archives, cell_targets)
    bound = {
        path for row in report.get("towers", []) + report.get("scenery", []) for path in row.pop("bound")
    }
    if spec.get("ground_from") or bound:
        # The borrowed materials' base colours stream from area packs; away from the donor's region
        # the game asks for them as loose files (see area_texture_files).
        from .new_cells import area_texture_files, ground_donor

        if spec.get("ground_from"):
            bound |= set(ground_donor(config, spec["ground_from"])["bound"])
            report["ground_from"] = spec["ground_from"]
        report["loose_textures"] = area_texture_files(assets, config, bound)
    if len(archives) > MAX_TRIAL_ARCHIVES:
        invalid(
            f"This area needs {len(archives)} archives; one trial candidate holds at most {MAX_TRIAL_ARCHIVES}."
        )
    report["archives"] = archives + report.get("loose_textures", [])
    if landform:
        report["landform"] = landform
    report["verified"] = VERIFIED
    report["limitations"] = (
        "The region models are only lowered under the new ground, never raised, so ground built higher than the "
        "old is not seen from far away; where the new ground meets a much higher or lower neighbour the border "
        "is a steep ramp. Saving and loading on the area works (NC68). With map, the world map shows the "
        "area where the party has walked (NC69). The minimap shows only on cells the game ships a minimap tile "
        "for (list_world_cells: scenery_minimap_cells); there the tile is redrawn from the new ground (EL22), and "
        "the report's minimap lists the cells drawn and those not shown. Waypoint tiles added for a scenery cell "
        "showed no effect in game."
    )
    report["next_step"] = (
        "Save the archives as one candidate and check them together (scripts/stage_profile.py check)."
    )
    return report
