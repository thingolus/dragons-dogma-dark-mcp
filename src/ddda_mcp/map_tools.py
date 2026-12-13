"""Map editor tools for whole areas and their candidates: new land, shape preview, examples, trials.

Copyright (c) 2026 Thingolus. MIT.
"""

from typing import Annotated, Literal

from pydantic import Field

from .gameplay_data import Contract
from .stage_tools import (
    AreaEntrance,
    AreaForest,
    AreaGuard,
    AreaLandform,
    AreaProps,
    AreaScenery,
    AreaTower,
    BaseArchive,
    Coordinate,
    Hill,
    PlacedObject,
)

Cell = Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")]
CandidateName = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,23}$")]


class TeleportEnd(Contract):
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
    turn: Annotated[float, Field(ge=-7, le=7)] = 0.0
    height: Coordinate | None = None


class LandLayout(Contract):
    cell: Cell
    donor: Cell
    entries: (
        Annotated[list[Annotated[str, Field(pattern=r"^[a-z][0-9]{2,3}$")]], Field(max_length=32)] | None
    ) = None
    keep_set_numbers: bool = False


class LandName(Contract):
    text: Annotated[str, Field(min_length=1, max_length=60)]
    radius: Annotated[float, Field(gt=0, le=1000000)] | None = None


def trim(report):
    """A build report short enough to return inline: counts instead of long lists."""
    archives = report["archives"]
    out = {
        "cells": [(c["cell"], c.get("verdict")) for c in report.get("cells", [])],
        "heights": {
            k: report["heights"][k] for k in ("base_height", "min", "max") if k in report.get("heights", {})
        },
        "landform": report.get("landform"),
        "towers": [
            {k: t[k] for k in ("cell", "host", "at", "foot", "top", "ramp_turns") if k in t}
            for t in report.get("towers", [])
        ],
        "scenery": [
            {k: s[k] for k in ("cell", "host", "at", "foot", "top", "model", "material") if k in s}
            for s in report.get("scenery", [])
        ],
        "forest": [(f["cell"], f["trees"]) for f in report.get("forest", [])],
        "grass": [(g["cell"], g["tufts"]) for g in report.get("grass", [])],
        "objects": [(p["cell"], p["records"]) for p in report.get("props", [])],
        "far_view_models": len(report.get("far_view") or []),
        "name": (report.get("name") or {}).get("slot"),
        "minimap": {k: v for k, v in (report.get("minimap") or {}).items() if k != "note"} or None,
        "left_out": report.get("left_out"),
        "warnings": report.get("warnings"),
        "limitations": report.get("limitations"),
        "native_acceptance": report.get("native_acceptance", "unverified"),
        "archive_count": len(archives),
    }
    if len(archives) <= 40:
        out["archives"] = [{"target": a["target"], "archive_id": a["repacked_archive_id"]} for a in archives]
    else:
        out["archives_note"] = (
            "Too many archives to list here; build with save_as to keep them as a candidate."
        )
    return out


def register_tools(mcp, app):
    from . import map_candidates
    from .server import Read, Replace, Result, Write

    def saved(report, save_as, stage, edit):
        if save_as is None:
            return None
        pairs = [{"target": a["target"], "archive_id": a["repacked_archive_id"]} for a in report["archives"]]
        return map_candidates.save(app.config, app.assets, save_as, stage, pairs, edit)

    @mcp.tool(annotations=Write)
    async def build_new_land(
        cell: Cell,
        donor_cell: Cell,
        cells_m: Annotated[int, Field(ge=1, le=4)] = 1,
        cells_n: Annotated[int, Field(ge=1, le=4)] = 1,
        base_height: Coordinate | None = None,
        hills: Annotated[list[Hill], Field(max_length=32)] | None = None,
        landform: AreaLandform | None = None,
        shape_from: Cell | None = None,
        edge_blend: Annotated[float, Field(ge=0, le=10000)] = 3000.0,
        uv_repeat: Annotated[float, Field(gt=0, le=1000)] = 8.0,
        auto_materials: bool = True,
        slope: Annotated[float, Field(gt=0, le=20)] = 0.6,
        donor_ground: bool = False,
        ambience: bool = True,
        grass: bool = False,
        grass_min_height: Annotated[float, Field(ge=-1000000, le=1000000)] | None = None,
        forest: AreaForest | None = None,
        towers: Annotated[list[AreaTower], Field(max_length=2)] | None = None,
        scenery: Annotated[list[AreaScenery], Field(max_length=8)] | None = None,
        entrance: AreaEntrance | None = None,
        guards: Annotated[list[AreaGuard], Field(max_length=3)] | None = None,
        props: Annotated[list[AreaProps], Field(max_length=4)] | None = None,
        layouts: Annotated[list[LandLayout], Field(max_length=4)] | None = None,
        name: LandName | None = None,
        draw_on_map: bool = False,
        far_view: bool = False,
        waypoints: bool = False,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Build new land on a block of empty registered open-world cells (list_world_cells: empty cells beside land), up to 4 by 4, as private candidate archives; nothing is deployed. donor_cell lends the ground materials. The ground is base_height (default: the median of the land around; for an island give about 1,000 under the sea, 29,000 near Gran Soren) plus hills, plus a generated landform (a landmass with bays, a mountain range and foothills from a seed; preview_land_shape shows it first), or the shape of shape_from. A tower's at may be "summit" with a landform. entrance adds a walk-in door in any stage leading to an arrival on the land (arrive on a cell next to shipped land) and optionally a way back. save_as stores the result as a named candidate for check_map_candidate and apply_map_candidate. Seen in game: walkable ground in two materials, grass, forest and towers on cells next to shipped land, doors, far view, the world-map drawing. The minimap shows only where the game ships a minimap tile: 17 empty cells have one (list_world_cells: minimap_cells), and on those the tile is redrawn from the new ground automatically; elsewhere it stays black. Not working in game on new land: enemies standing on it (guards must stand on shipped ground beside it) and the place-name banner; build_scenery_area has those. A sixteen-cell build takes one to two minutes. scenery adds up to eight models of your own to the area's ground model and collision, each {model (a .json, .gltf or .glb file in private/scenery/; list_scenery_files explains the format) or example ("cottage"), at [x, z], turn, scale, lift, height, solid, and picture (a .png there, which becomes a new texture and material) or stone}; add_scenery does the same on ground the game ships and tells what was seen in game."""

        def run():
            from .new_cells import new_land

            app.config.require_development()
            spec = {
                "cell": cell,
                "donor_cell": donor_cell,
                "cells_m": cells_m,
                "cells_n": cells_n,
                "hills": [h.model_dump() for h in hills or []],
                "edge_blend": edge_blend,
                "uv_repeat": uv_repeat,
                "slope": slope,
                "ambience": ambience,
                "waypoints": waypoints,
                "map": draw_on_map,
                "far_view": far_view,
            }
            if auto_materials:
                spec["materials"] = "auto"
            elif donor_ground:
                spec["ground"] = "donor"
            if base_height is not None:
                spec["base_height"] = base_height
            if landform is not None:
                spec["landform"] = landform.model_dump()
            if shape_from is not None:
                spec["shape_from"] = shape_from
            if grass:
                spec["grass"] = True if grass_min_height is None else {"min_height": grass_min_height}
            if forest is not None:
                spec["forest"] = forest.model_dump(exclude_none=True)
            if towers:
                spec["towers"] = [t.model_dump(exclude_none=True) for t in towers]
            if scenery:
                spec["scenery"] = [s.model_dump(exclude_none=True) for s in scenery]
            if entrance is not None:
                spec["entrance"] = entrance.model_dump(exclude_none=True)
            if guards:
                spec["guards"] = [g.model_dump(exclude_none=True) for g in guards]
            if props:
                spec["props"] = [p.model_dump(exclude_none=True) for p in props]
            if layouts:
                spec["layouts"] = [item.model_dump(exclude_none=True) for item in layouts]
            if name is not None:
                spec["name"] = name.model_dump(exclude_none=True)
            full = new_land(app.assets, app.config, spec)
            report = trim(full)
            note = saved(
                full, save_as, 100, f"New land on {cell} ({cells_m} by {cells_n}) through build_new_land"
            )
            if note:
                report["candidate"] = note
            return report

        return await app.invoke("build_new_land", run)

    @mcp.tool(annotations=Read)
    async def preview_land_shape(
        cell: Cell,
        cells_m: Annotated[int, Field(ge=1, le=4)] = 1,
        cells_n: Annotated[int, Field(ge=1, le=4)] = 1,
        base_height: Coordinate = 0.0,
        hills: Annotated[list[Hill], Field(max_length=64)] | None = None,
        landform: AreaLandform | None = None,
        sea: Coordinate | None = None,
        rows: Annotated[int, Field(ge=4, le=16)] = 8,
    ) -> Result:
        """The ground that a land spec's numbers give, before anything is built: lowest and highest point, the share above the sea height (30,013 near Gran Soren), the summit a tower's "summit" would use, and a coarse grid of heights (rows a cell, row 0 at the lowest z, the north). Computed from base_height, hills and the landform alone; the fit to the land around and the levelling under towers are not in it. Reads no game file."""

        def run():
            from .landforms import relief

            shape = relief(
                cell,
                cells_m,
                cells_n,
                base_height,
                [h.model_dump() for h in hills or []],
                None if landform is None else landform.model_dump(),
                sea,
                per_cell=rows,
            )
            grid = shape.pop("grid")
            shape["heights"] = [[round(v) for v in row] for row in grid]
            if sea is not None:
                shape["picture"] = [
                    "".join("~" if v < sea else "^" if v > sea + 4000 else "." for v in row) for row in grid
                ]
            shape["limitations"] = "Numbers only: no edge fit, no tower levelling, no game data."
            return shape

        return await app.invoke("preview_land_shape", run)

    @mcp.tool(annotations=Read)
    async def map_editor_examples() -> Result:
        """Ready specs that were walked in the game: land and continent (for build_new_land) and highmoor and island (for build_scenery_area), each with a line on what it builds. The keys are those of the builders' specs (materials "auto" is auto_materials, map is draw_on_map, base_height "border" is join_border)."""
        from .map_examples import EXAMPLES

        return await app.invoke("map_editor_examples", lambda: {"examples": EXAMPLES})

    @mcp.tool(annotations=Write)
    async def save_map_candidate(
        name: CandidateName,
        archives: Annotated[list[BaseArchive], Field(min_length=1, max_length=96)],
        stage: Annotated[int, Field(ge=0, le=999)] = 100,
        note: Annotated[str, Field(max_length=300)] = "",
    ) -> Result:
        """Save built archives (target path and private archive id, as any map builder reports them) under a name, after the offline check against the installed files. The name is then accepted by check_map_candidate and apply_map_candidate. Names are not reused."""

        def run():
            app.config.require_development()
            rows = [a.model_dump() for a in archives]
            return map_candidates.save(
                app.config, app.assets, name, stage, rows, note or "Saved through save_map_candidate"
            )

        return await app.invoke("save_map_candidate", run)

    @mcp.tool(annotations=Read)
    async def list_map_candidates(
        query: Annotated[str, Field(max_length=24)] = "",
        offset: Annotated[int, Field(ge=0, le=100000)] = 0,
        limit: Annotated[int, Field(ge=1, le=50)] = 25,
        check: bool = False,
    ) -> Result:
        """The saved map candidates, newest first, with their archive count and note, and which one is applied. query filters by name; check also runs the offline check on each listed one (slow)."""

        def run():
            app.config.require_development()
            return map_candidates.listing(app.config, app.assets, check, query, offset, limit)

        return await app.invoke("list_map_candidates", run)

    @mcp.tool(annotations=Read)
    async def check_map_candidate(name: CandidateName) -> Result:
        """Offline check of a saved candidate against the installed files: every archive must belong to its target, be a repack of the installed archive and add no error. Changes nothing. A pass is not native acceptance."""

        def run():
            app.config.require_development()
            return map_candidates.check(app.config, app.assets, name)

        return await app.invoke("check_map_candidate", run)

    @mcp.tool(annotations=Replace)
    async def apply_map_candidate(name: CandidateName, force: bool = False) -> Result:
        """Put a saved candidate into the game directory to try it: offline check, save backup, then a journaled profile with a recovery marker. The game must be closed, and no other profile may be applied. Refused when the check fails unless force is set. Afterwards play, close the game and call restore_map_candidate; do not delete the recovery marker."""

        def run():
            app.config.require_development()
            return map_candidates.apply(app.config, app.assets, app.mods, app.saves, name=name, force=force)

        return await app.invoke("apply_map_candidate", run)

    @mcp.tool(annotations=Read)
    async def list_scenery_files() -> Result:
        """The model and picture files in private/scenery/ that add_scenery, build_scenery_area and build_new_land can place, with the folder's path and the file formats. A model is a .json file {vertices: [{position [x, y, z], normal, uv [u, v]}], triangles: [[a, b, c]]} (normal and uv optional) or a .gltf/.glb with embedded buffers (node transforms are not applied), at most 60,000 triangles; units are the game's (about a centimetre), y up, x east, z south, triangle corners anticlockwise seen from outside, v 0 at the picture's top. A picture is an opaque .png whose sides are powers of two up to 2048. The built-in example "cottage" needs no file."""

        def run():
            from .scenery import listing

            return listing(app.config)

        return await app.invoke("list_scenery_files", run)

    @mcp.tool(annotations=Write)
    async def add_scenery(
        scenery: Annotated[list[AreaScenery], Field(min_length=1, max_length=8)],
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Add scenery of your own to the open world: each piece is a model (a file of private/scenery/, see list_scenery_files, or an example: "cottage", a timber-framed cottage with a doorway; "archway", a stone gateway walked through; "bridge", a plank bridge 20 m long whose deck top is the foot, for use with height; "stairs", stone steps to a landing 3 m up; "wall", 10 m of stone wall 3 m high with a walk on top, which the stairs reach; "fence"; "watchtower", a hollow stone tower 8 m high; "ruin"; "dock", a pier 16 m long whose deck top is the foot) standing at [x, z], turned by turn radians (anticlockwise seen from above), sized by scale, on the highest ground there (or at height; lift raises it). The triangles are added to the terrain model of the cell the piece stands in and, unless solid is false, to its collision files, so the piece is drawn and blocks or carries the party like ground. picture names a .png whose image becomes a new texture and a new material in that cell's archive (the cottage brings its own); stone {cell, texture} borrows a shipped cell's material instead; with neither the piece is drawn in the cell's rock. Works on every cell the game ships with terrain; new land takes scenery through build_new_land and areas through build_scenery_area. Returns private archives with offline check verdicts; nothing is deployed. base_archives continues from earlier candidates; save_as stores the result as a named candidate for check_map_candidate and apply_map_candidate. The result's verified says what was seen in game."""

        def run():
            from .scenery import add_scenery as build

            app.config.require_development()
            report = build(
                app.assets,
                app.config,
                [s.model_dump(exclude_none=True) for s in scenery],
                [(b.target, b.archive_id) for b in base_archives or []],
            )
            out = {
                **{k: report[k] for k in ("stage", "scenery", "warnings", "verified", "limitations")},
                "archives": [
                    {
                        "target": a["target"],
                        "archive_id": a["repacked_archive_id"],
                        "verdict": a.get("verdict"),
                    }
                    for a in report["archives"]
                ],
            }
            out["candidate"] = saved(report, save_as, 100, "new scenery")
            return out

        return await app.invoke("add_scenery", run)

    @mcp.tool(annotations=Write)
    async def add_scenery_kit(
        kit: Literal["fort", "camp", "village"],
        at: Annotated[list[Annotated[float, Field(ge=-1e6, le=1e6)]], Field(min_length=2, max_length=2)],
        turn: Annotated[float, Field(ge=-7, le=7)] = 0.0,
        height: Annotated[float, Field(ge=-1e6, le=1e6)] | None = None,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Add a group of built-in scenery models in one call, standing at [x, z] and turned as one by turn radians: "fort" is a walled yard 24 m square (ten wall pieces with a walk on top, a gateway in the south wall, stairs up to the north wall's walk, a watchtower and a cottage); "camp" is a fenced yard 10 m square, open to the south, around a ruin; "village" is three cottages facing a green with a fence behind and a gateway at the way in. Every piece stands at one height (height, or the highest ground at the kit's own place), so walls meet and the stairs reach the walk; the ground should be level there, and a warning says by how much it is not. Works wherever add_scenery does, new land included (give its shipped archives as base_archives). Returns private archives; nothing is deployed. save_as stores the result as a named candidate for check_map_candidate and apply_map_candidate."""

        def run():
            from .scenery import add_kit

            app.config.require_development()
            report = add_kit(
                app.assets,
                app.config,
                kit,
                at,
                turn,
                height,
                [(b.target, b.archive_id) for b in base_archives or []],
            )
            out = {
                **{
                    k: report[k]
                    for k in ("stage", "kit", "foot", "scenery", "warnings", "verified", "limitations")
                },
                "archives": [
                    {
                        "target": a["target"],
                        "archive_id": a["repacked_archive_id"],
                        "verdict": a.get("verdict"),
                    }
                    for a in report["archives"]
                ],
            }
            out["candidate"] = saved(report, save_as, 100, f"scenery kit {kit}")
            return out

        return await app.invoke("add_scenery_kit", run)

    @mcp.tool(annotations=Write)
    async def add_ground_layer(
        origin: Annotated[list[Coordinate], Field(min_length=2, max_length=2)],
        size: Annotated[list[Annotated[float, Field(ge=1, le=40000)]], Field(min_length=2, max_length=2)],
        height: Coordinate,
        rim: Annotated[float, Field(ge=0, le=2000)] | None = None,
        hills: Annotated[list[Hill], Field(max_length=32)] | None = None,
        relief: Annotated[
            list[
                Annotated[
                    list[Annotated[float, Field(ge=-20000, le=20000)]], Field(min_length=2, max_length=65)
                ]
            ],
            Field(min_length=2, max_length=65),
        ]
        | None = None,
        spacing: Annotated[float, Field(ge=0.01, le=5000)] | None = None,
        texture_span: Annotated[float, Field(ge=0.01, le=100000)] | None = None,
        mesh: Annotated[int, Field(ge=0, le=4095)] | None = None,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Add a second layer of ground over open-world cells that ship terrain, as private candidate archives: a rectangle (origin [x, z] is its corner with the smallest x and z, size [x, z], both in world units; it may cover up to 16 cells and is cut into one piece per cell, the pieces sharing their border points) at height, added beside the ground the cells already have. Nothing is removed or cut: one mesh joins each cell's terrain model and one part its collision files. This is the way to more room than the map has: the game creates enemies and NPCs by cell, not by height, so a layer far above the old ground takes everything an empty cell refuses, and every cell under the rectangle must ship terrain (list_world_cells). Seen in game (SKY2-SKY8): on layers 150 m above walked cells 55m51n and 55m50n the party arrived by a door, a copied guard walked up and talked, sixteen copied goblins attacked and were fought, the minimap showed the cell's tile, a place name from name_world_place showed its banner, and pawns, goblins and the player crossed between the pieces of two cells, over a hill on the border. The height is free: a layer that starts under the old ground and rises out of it was walked onto from the old ground with no door (SKY8), so a layer can also be a plateau, a bridge or a second storey inside the map. rim (default 300, or 0 with relief; 0 for none) is the height of a wall of about 61 degrees along the outer edge: it stopped the player walking and jumping at it, where a gentle rim (120 over 500 units) and no rim both ended in a fall to the death; the result gives the wall's angle (rim_wall_degrees), which drops when spacing is coarser than rim / 1.8. hills are {x, z, radius, height} bumps in world units (negative height for a hollow); relief gives rows of offsets over the whole rectangle (first row at the smallest z), read between its points; spacing is the distance between ground points (default a 32nd of the longest piece side; at most 65 points a side); texture_span is the length one repeat of the ground picture covers (default 2000); mesh names the terrain mesh whose material each piece takes (default: the cell's first writable one; inspect_stage_ground lists them). Get onto it with add_entrance or add_teleport given a height; add_stage_enemy_set, add_stage_npc, add_placed_objects and add_scenery stand things on the highest ground at a point, so with this result in base_archives they land on a layer above the old ground. Reports per cell the ground there now and warns when the layer comes within 300 units of it or lies below it. Limits: each piece is single-sided ground in a material of its own cell, so cells with different ground show a seam; there are no edge faces and from below the flat of a layer is not drawn; a layer below the old ground has not been looked at; waypoints and the minimap tile stay those of the old ground."""

        def run():
            from .ground_layer import add_ground_layer as build

            app.config.require_development()
            spec = {
                "origin": origin,
                "size": size,
                "height": height,
                "rim": rim,
                "hills": [h.model_dump() for h in hills] if hills else None,
                "relief": relief,
                "spacing": spacing,
                "texture_span": texture_span,
                "mesh": mesh,
            }
            report = build(
                app.assets,
                app.config,
                {k: v for k, v in spec.items() if v is not None},
                [(b.target, b.archive_id) for b in base_archives or []],
            )
            out = {
                **{k: v for k, v in report.items() if k != "archives"},
                "archives": [
                    {
                        "target": a["target"],
                        "archive_id": a["repacked_archive_id"],
                        "verdict": a.get("verdict"),
                    }
                    for a in report["archives"]
                ],
            }
            out["candidate"] = saved(report, save_as, 100, "a second layer of ground")
            return out

        return await app.invoke("add_ground_layer", run)

    @mcp.tool(annotations=Read)
    async def list_placeable_objects() -> Result:
        """The objects add_placed_objects can place: every object the open world's placeable layouts ship (chests, pickups, crates, barrels, gather spots and so on, by their om names), most used first, with how many the game ships and which item-set tables and item numbers shipped copies carry. kinds names the three with plain names: chest, large_chest and pickup (an item lying on the ground). Read from the installed game."""

        def run():
            from .placeables import listing

            return listing(app.config)

        return await app.invoke("list_placeable_objects", run)

    @mcp.tool(annotations=Write)
    async def add_placed_objects(
        objects: Annotated[list[PlacedObject], Field(min_length=1, max_length=16)],
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Place chests, pickups and other shipped objects in the open world (stage 100). Each object is {kind or object, at [x, z], turn, height, lift, table or item}: kind is "chest", "large_chest" or "pickup"; object names any shipped object instead (list_placeable_objects). table is an item-set table that a shipped object of that kind uses (random contents); item is one item number. Without either the object keeps the contents of the shipped copy it was made from. The object is a copy of a shipped record, added to a layout of the nearest cell that holds layouts (its own, or one beside it for new land and scenery areas): a placeable layout that loads without conditions, or else the cell's static layout. It stands on the highest ground at its place unless height is given; its model files are added where the archive lacks them. Seen in game: a chest on the west bridge opened and gave an item from its table; a chest, a large chest, a crate and a pickup stood on new land, and the pickup was taken. Returns private archives; nothing is deployed. save_as stores the result as a named candidate for check_map_candidate and apply_map_candidate."""

        def run():
            from .placeables import add_placeables

            app.config.require_development()
            report = add_placeables(
                app.assets,
                app.config,
                [o.model_dump(exclude_none=True) for o in objects],
                [(b.target, b.archive_id) for b in base_archives or []],
            )
            out = {
                **{k: report[k] for k in ("stage", "objects", "warnings", "verified", "limitations")},
                "archives": [
                    {
                        "target": a["target"],
                        "archive_id": a["repacked_archive_id"],
                        "verdict": a.get("verdict"),
                    }
                    for a in report["archives"]
                ],
            }
            out["candidate"] = saved(report, save_as, 100, "placed objects")
            return out

        return await app.invoke("add_placed_objects", run)

    @mcp.tool(annotations=Write)
    async def add_teleport(
        a: TeleportEnd,
        b: TeleportEnd,
        two_way: bool = True,
        marker: Literal["archway"] | None = "archway",
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Join two places of the open world by a teleport: a walk-in door area at a that loads the world again with the party 4.5 m in front of b, and (two_way, the default) one at b that leads back in front of a. Each end is {at [x, z], turn (radians, anticlockwise seen from above; the end faces south at 0 and the party arrives on the side it faces), height (the floor there; default the highest ground)}. marker "archway" stands a stone gateway of the editor's own at each end with the door area between its pillars; null leaves a bare, unseen area. Both ends must be on cells the game ships with terrain, at least 1,500 apart, with ground in front of each. The doors and the new entry points are the records add_entrance writes (stage 100's door file and game_main.arc); the gateways are add_scenery pieces. Returns private archives; nothing is deployed. base_archives continues from earlier candidates; save_as stores the result as a named candidate. The result's verified says what was seen in game."""

        def run():
            from .teleports import add_teleport as build

            app.config.require_development()
            report = build(
                app.assets,
                app.config,
                a.model_dump(exclude_none=True),
                b.model_dump(exclude_none=True),
                two_way,
                marker,
                [(x.target, x.archive_id) for x in base_archives or []],
            )
            out = {
                **{k: report[k] for k in ("stage", "ends", "two_way", "warnings", "verified", "limitations")},
                "archives": [
                    {"target": x["target"], "archive_id": x["repacked_archive_id"]}
                    for x in report["archives"]
                ],
            }
            out["candidate"] = saved(report, save_as, 100, "teleport")
            return out

        return await app.invoke("add_teleport", run)

    @mcp.tool(annotations=Replace)
    async def restore_map_candidate() -> Result:
        """Take the applied candidate out of the game directory again (profile restore) and, when the save file changed while it was applied, restore the save backup made before. The game must be closed."""

        def run():
            app.config.require_development()
            return map_candidates.restore(app.config, app.mods, app.saves)

        return await app.invoke("restore_map_candidate", run)

    @mcp.tool(annotations=Read)
    async def map_candidate_status() -> Result:
        """Which candidate is applied, the profile and save-backup state, and whether the save still matches the one from before the apply."""

        def run():
            app.config.require_development()
            return map_candidates.status(app.config, app.mods, app.saves)

        return await app.invoke("map_candidate_status", run)
