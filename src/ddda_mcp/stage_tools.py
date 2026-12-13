"""Typed stage graph and layout tools (map editor milestones M1-M2).

Copyright (c) 2026 Thingolus. MIT.
"""

from typing import Annotated, Literal

from pydantic import Field, StrictInt

from .gameplay_data import Contract
from .stages import format_registry


class UnitOperation(Contract):
    op: Literal["set", "add", "remove"]
    group_index: Annotated[StrictInt, Field(ge=0, le=511)]
    unit: Annotated[StrictInt | None, Field(ge=0, le=63)] = None
    expected_name: Annotated[str | None, Field(max_length=8)] = None
    name: Annotated[str | None, Field(pattern=r"^[a-z]{2}[0-9]{4,5}$")] = None
    is_belong: Annotated[StrictInt, Field(ge=0, le=1)] = 1


Coordinate = Annotated[float, Field(ge=-10000000, le=10000000)]


class WaypointOperation(Contract):
    op: Literal["move_node", "add_node", "set_flags", "add_link", "remove_link"]
    node: Annotated[StrictInt | None, Field(ge=0, le=65535)] = None
    a: Annotated[StrictInt | None, Field(ge=0, le=65535)] = None
    b: Annotated[StrictInt | None, Field(ge=0, le=65535)] = None
    expected: Annotated[list[Coordinate] | StrictInt | None, Field()] = None
    position: Annotated[list[Coordinate] | None, Field(min_length=3, max_length=3)] = None
    flags: Annotated[StrictInt | None, Field(ge=0, le=65535)] = None


class TerrainBrush(Contract):
    x: Coordinate
    z: Coordinate
    radius: Annotated[float, Field(gt=0, le=1000000)]
    height: Annotated[float, Field(ge=-100000, le=100000)] | None = None
    level: Coordinate | None = None
    strength: Annotated[float, Field(gt=0, le=1)] | None = None
    inner_radius: Annotated[float, Field(ge=0, le=1000000)] = 0.0
    min_y: Coordinate | None = None
    max_y: Coordinate | None = None


class Hill(Contract):
    x: Coordinate
    z: Coordinate
    height: Annotated[float, Field(ge=-100000, le=100000)]
    radius: Annotated[float, Field(gt=0, le=1000000)]


class BaseArchive(Contract):
    target: Annotated[str, Field(min_length=1, max_length=240)]
    archive_id: Annotated[str, Field(min_length=1, max_length=64)]


class StartPointEdit(Contract):
    role: Literal["entry", "autosave", "restart"]
    record: Annotated[StrictInt, Field(ge=0, le=999)]
    expected_position: Annotated[list[Coordinate], Field(min_length=3, max_length=3)]
    position: Annotated[list[Coordinate], Field(min_length=3, max_length=3)]
    angle: Annotated[float, Field(ge=-3.1415927, le=3.1415927)] | None = None
    snap_to_ground: bool = False


class DoorArea(Contract):
    center: Annotated[list[Coordinate], Field(min_length=3, max_length=3)]
    size: Annotated[list[Annotated[float, Field(ge=50, le=20000)]], Field(min_length=2, max_length=2)] = [
        400.0,
        400.0,
    ]
    height: Annotated[float, Field(ge=50, le=20000)] = 400.0
    turn: Annotated[float, Field(ge=-3.1415927, le=3.1415927)] = 0.0


class DoorArrival(Contract):
    record: Annotated[StrictInt, Field(ge=0, le=254)] | None = None
    position: Annotated[list[Coordinate], Field(min_length=3, max_length=3)] | None = None
    angle: Annotated[float, Field(ge=-3.1415927, le=3.1415927)] = 0.0
    snap_to_ground: bool = False


class AreaDoor(DoorArea):
    stage: Annotated[int, Field(ge=0, le=999)]


class AreaBack(Contract):
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
    to_stage: Annotated[int, Field(ge=0, le=999)]
    to_entry: Annotated[StrictInt, Field(ge=0, le=254)]
    size: (
        Annotated[list[Annotated[float, Field(ge=50, le=20000)]], Field(min_length=2, max_length=2)] | None
    ) = None


class AreaEntrance(Contract):
    door: AreaDoor
    arrive: Annotated[list[Coordinate], Field(min_length=2, max_length=2)] | None = None
    angle: Annotated[float, Field(ge=-3.1415927, le=3.1415927)] = 0.0
    back: AreaBack | None = None


class AreaGuard(Contract):
    set: Annotated[int, Field(ge=0, le=511)]
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
    radius: Annotated[float, Field(ge=50, le=5000)] = 600.0
    any_hour: bool = False
    cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")] | None = None


class AreaNpc(Contract):
    cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")]
    set: Annotated[int, Field(ge=0, le=511)]
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
    record: Annotated[int, Field(ge=0, le=255)] = 0
    npc: Annotated[int, Field(ge=1, le=9999)] | None = None


class AreaProps(Contract):
    cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")]
    donor: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")]
    entries: (
        Annotated[list[Annotated[str, Field(pattern=r"^[pts][0-9]{1,3}$")]], Field(max_length=64)] | None
    ) = None


class TowerStone(Contract):
    cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")]
    texture: Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{2,40}$")]


class AreaTower(Contract):
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)] | Literal["summit"]
    height: Annotated[float, Field(ge=500, le=60000)] = 30000.0
    radius: Annotated[float, Field(ge=200, le=3000)] = 900.0
    ramp_width: Annotated[float, Field(ge=150, le=1500)] = 450.0
    gradient: Annotated[float, Field(ge=0.05, le=0.5)] = 0.28
    start_angle: Annotated[float, Field(ge=-7, le=7)] = 0.0
    stone: TowerStone | None = None


class PlacedObject(Contract):
    kind: Literal["chest", "large_chest", "pickup"] | None = None
    object: Annotated[str, Field(pattern=r"^om[0-9]{4,5}$")] | None = None
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
    turn: Annotated[float, Field(ge=-7, le=7)] = 0.0
    lift: Annotated[float, Field(ge=-5000, le=60000)] = 0.0
    height: Coordinate | None = None
    table: Annotated[int, Field(ge=0, le=32767)] | None = None
    item: Annotated[int, Field(ge=0, le=32767)] | None = None


class AreaScenery(Contract):
    model: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_. -]{0,90}[.](json|gltf|glb)$")] | None = (
        None
    )
    example: (
        Literal["cottage", "archway", "bridge", "stairs", "wall", "fence", "watchtower", "ruin", "dock"]
        | None
    ) = None
    at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
    turn: Annotated[float, Field(ge=-7, le=7)] = 0.0
    scale: Annotated[float, Field(ge=0.01, le=100)] = 1.0
    lift: Annotated[float, Field(ge=-5000, le=60000)] = 0.0
    height: Coordinate | None = None
    solid: bool = True
    picture: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_. -]{0,90}[.]png$")] | None = None
    stone: TowerStone | None = None


class AreaLandform(Contract):
    kind: Literal["continent"] = "continent"
    seed: Annotated[int, Field(ge=0, le=1000000)] = 1
    shore: Annotated[float, Field(ge=500, le=10000)] = 2200.0
    peak: Annotated[float, Field(ge=500, le=30000)] = 10000.0
    peaks: Annotated[int, Field(ge=0, le=24)] = 9
    roughness: Annotated[float, Field(ge=0, le=1)] = 0.5


class AreaForest(Contract):
    like: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")] | None = None
    trees: Annotated[int, Field(ge=1, le=400)] = 120
    kinds: (
        Annotated[list[Annotated[str, Field(pattern=r"^om[0-9]{4,5}$")]], Field(min_length=1, max_length=16)]
        | None
    ) = None
    max_slope: Annotated[float, Field(ge=0.05, le=5)] = 0.5
    min_height: Coordinate | None = None
    spacing: Annotated[float, Field(ge=100, le=5000)] = 450.0
    seed: Annotated[int, Field(ge=0, le=1000000)] = 1


class CollisionRegion(Contract):
    x: Coordinate
    z: Coordinate
    radius: Annotated[float, Field(gt=0, le=1000000)]
    min_y: Coordinate | None = None
    max_y: Coordinate | None = None


class PlaceAreaOperation(Contract):
    op: Literal["set", "add", "remove"]
    record: Annotated[StrictInt, Field(ge=0, le=511)]
    expected_position: Annotated[list[Coordinate], Field(min_length=3, max_length=3)]
    position: Annotated[list[Coordinate], Field(min_length=3, max_length=3)] | None = None
    radius: Annotated[float, Field(ge=1, le=1000000)] | None = None
    name: Annotated[StrictInt, Field(ge=0, le=276)] | None = None
    angle: Annotated[float, Field(ge=-180, le=180)] | None = None
    arc: Annotated[float, Field(ge=0, le=360)] | None = None


class LayoutOperation(Contract):
    op: Literal["clone_record", "remove_record"]
    record: Annotated[StrictInt, Field(ge=0, le=9999)]
    new_index: Annotated[StrictInt | None, Field(ge=0, le=2147483647)] = None


def register_tools(mcp, app):
    from .server import Read, Result, Write

    @mcp.tool(annotations=Write)
    async def build_stage_graph() -> Result:
        """Index stage/dl1/map/quest ARC headers into a private stage graph; returns a cancellable job."""

        async def submit():
            app.config.require_development()
            return app.jobs.submit("build_stage_graph", app.stage_graphs.build)

        return await app.invoke("build_stage_graph", submit)

    @mcp.tool(annotations=Read)
    async def stage_graph(graph_id: str) -> Result:
        """Summarize a stage graph: domains, per-stage archive/nav/om/cell counts; structure only."""
        return await app.invoke("stage_graph", app.stage_graphs.summary, graph_id)

    @mcp.tool(annotations=Read)
    async def inspect_stage(
        graph_id: str,
        stage: Annotated[int, Field(ge=0, le=999)],
        type_limit: Annotated[int, Field(ge=1, le=100)] = 30,
    ) -> Result:
        """Describe one stage's archive layers, grid extents and entry-type histogram with registry names."""
        return await app.invoke("inspect_stage", app.stage_graphs.inspect, graph_id, stage, type_limit)

    @mcp.tool(annotations=Read)
    async def list_stage_cells(
        graph_id: str,
        stage: Annotated[int, Field(ge=0, le=999)],
        layer: Literal[
            "split", "lot", "split_sub", "split_way", "splitfmfore", "area", "fm", "map_tile"
        ] = "split",
        offset: Annotated[int, Field(ge=0, le=100000)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> Result:
        """List one stage's grid-cell archives for a layer, ordered by cell coordinates."""
        return await app.invoke(
            "list_stage_cells", app.stage_graphs.cells, graph_id, stage, layer, offset, limit
        )

    @mcp.tool(annotations=Read)
    async def list_stage_archives(
        graph_id: str,
        stage: Annotated[int, Field(ge=0, le=999)],
        layer: Annotated[str | None, Field(max_length=16)] = None,
        offset: Annotated[int, Field(ge=0, le=100000)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> Result:
        """List a stage's classified archives (optionally one layer) with paths and header hashes."""
        return await app.invoke(
            "list_stage_archives", app.stage_graphs.archives, graph_id, stage, layer, offset, limit
        )

    @mcp.tool(annotations=Read)
    async def stage_format_registry(query: Annotated[str, Field(max_length=40)] = "") -> Result:
        """List stage-relevant resource formats with type hashes, provenance and write-path status."""
        return await app.invoke("stage_format_registry", format_registry, query)

    @mcp.tool(annotations=Read)
    async def inspect_stage_layout(
        entry_id: str,
        offset: Annotated[int, Field(ge=0, le=10000)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> Result:
        """Summarize a LOT layout's placements: record, identity, type group, name, position."""
        return await app.invoke("inspect_stage_layout", app.stage_layouts.inspect, entry_id, offset, limit)

    @mcp.tool(annotations=Read)
    async def inspect_model(entry_id: str) -> Result:
        """Summarize a MOD v212 model: meshes, LODs, vertex formats with review status, materials, bounds."""

        def run():
            from .mod_mesh import model_summary

            _, raw = app.assets.read(entry_id, "asset_blob")
            return model_summary(raw)

        return await app.invoke("inspect_model", run)

    @mcp.tool(annotations=Read)
    async def inspect_collision(entry_id: str) -> Result:
        """Summarize an SBC stage collision resource: parts, triangle/vertex counts, groups, BVH chunk sizes, bounds."""

        def run():
            from .sbc import collision_summary

            _, raw = app.assets.read(entry_id, "asset_blob")
            return collision_summary(raw)

        return await app.invoke("inspect_collision", run)

    @mcp.tool(annotations=Write)
    async def import_model_gltf(
        donor_entry_id: str,
        source_name: str,
        relative_path: str,
        expected_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        scale: Annotated[float, Field(gt=0, le=100000)] = 1.0,
        offset_x: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        offset_y: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        offset_z: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
    ) -> Result:
        """Build a private static MOD v212 model from a hash-checked glTF/GLB in configured mod_sources, keeping the donor model's materials and groups. Synthetic until a native trial."""

        def run():
            from .assets import relative_name
            from .common import ToolFailure, contained, digest
            from .mod_mesh import model_summary
            from .mod_write import MAX_GLTF, static_mod_from_gltf

            app.config.require_development()
            source = app.config.settings.mod_sources.get(source_name)
            if source is None:
                raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
            root = (app.config.root / source).resolve()
            path = contained(root, root / relative_name(relative_path))
            if (
                path.suffix.lower() not in {".gltf", ".glb"}
                or path.stat().st_size > MAX_GLTF
                or digest(path) != expected_sha256
            ):
                raise ToolFailure("model_changed", "glTF file type, size or expected hash differs.")
            data, donor = app.assets.read(donor_entry_id, "asset_blob")
            built, geometry = static_mod_from_gltf(
                donor, path.read_bytes(), scale=scale, offset=(offset_x, offset_y, offset_z)
            )
            stored = app.assets.blob(
                built,
                {
                    "format": "ddda_mod_0212_static_v1",
                    "base_id": donor_entry_id,
                    "base_sha256": data["sha256"],
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                    "gltf_sha256": expected_sha256,
                },
            )
            return {
                **stored,
                "vertices": len(geometry["positions"]),
                "triangles": len(geometry["triangles"]),
                "used_source_normals": geometry["normals"] is not None,
                "used_source_uvs": geometry["uvs"] is not None,
                "summary": model_summary(built),
                "native_acceptance": "unverified",
                "limitations": "One static mesh in the vertex format and material of a donor mesh "
                "(the first in format 0x5e7f202c, else 0xd8297028, else 0xa7d7d036; a donor with "
                "none of these gets 0x5e7f202c with its first material, which may not render); node "
                "transforms, skins and materials in the glTF are ignored; one normal byte has "
                "unknown meaning. Engine rendering is unverified.",
            }

        return await app.invoke("import_model_gltf", run)

    @mcp.tool(annotations=Write)
    async def generate_terrain_model(
        donor_entry_id: str,
        source_name: str,
        relative_path: str,
        expected_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        base_height: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        height_range: Annotated[float, Field(ge=0, le=10000000)] = 1000.0,
        size_x: Annotated[float, Field(gt=0, le=1000000)] = 10000.0,
        size_z: Annotated[float, Field(gt=0, le=1000000)] = 10000.0,
        origin_x: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        origin_z: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        uv_repeat: Annotated[float, Field(gt=0, le=1000)] = 1.0,
        flip_rows: bool = False,
        template_mesh: Annotated[int | None, Field(ge=0, le=4095)] = None,
        keep_donor_meshes: bool = False,
    ) -> Result:
        """Build a private terrain model from a hash-checked heightmap (binary PGM or JSON heights grid) in configured mod_sources, in the donor MOD v212 model's structure and material: a single-mesh model, or with keep_donor_meshes the donor plus the terrain as one more mesh (for stage models that also hold sky and scenery; clear old ground with remove_model_meshes first). Defaults cover one open-world cell (10,000 x 10,000, cell-local). Follow with generate_collision. Synthetic until a native trial."""

        def run():
            from .assets import relative_name
            from .common import ToolFailure, contained, digest
            from .terrain import MAX_HEIGHTMAP, read_heightmap, terrain_model

            app.config.require_development()
            source = app.config.settings.mod_sources.get(source_name)
            if source is None:
                raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
            root = (app.config.root / source).resolve()
            path = contained(root, root / relative_name(relative_path))
            if (
                path.suffix.lower() not in {".pgm", ".json"}
                or path.stat().st_size > MAX_HEIGHTMAP
                or digest(path) != expected_sha256
            ):
                raise ToolFailure("model_changed", "Heightmap file type, size or expected hash differs.")
            heights = read_heightmap(path.read_bytes(), base_height, height_range, flip_rows)
            data, donor = app.assets.read(donor_entry_id, "asset_blob")
            built, stats = terrain_model(
                donor,
                heights,
                size_x,
                size_z,
                (origin_x, origin_z),
                uv_repeat,
                template_mesh,
                keep_donor_meshes,
            )
            stored = app.assets.blob(
                built,
                {
                    "format": "ddda_mod_0212_terrain_v1",
                    "base_id": donor_entry_id,
                    "base_sha256": data["sha256"],
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                    "heightmap_sha256": expected_sha256,
                },
            )
            return {
                **stored,
                **stats,
                "native_acceptance": "unverified",
                "limitations": "One mesh in the vertex format and material of one donor mesh "
                "(template_mesh, or the first in a writable format); every "
                "other mesh of the donor is dropped unless keep_donor_meshes is set. "
                "Neighbouring cells are not consulted, so shared "
                "edges only match if the heightmap makes them match. Engine rendering is unverified.",
            }

        return await app.invoke("generate_terrain_model", run)

    @mcp.tool(annotations=Write)
    async def replace_stage_ground(
        stage: Annotated[int, Field(ge=0, le=999)],
        model_name: Annotated[str, Field(min_length=1, max_length=64)],
        template_mesh: Annotated[int, Field(ge=0, le=4095)],
        collision_names: Annotated[
            list[Annotated[str, Field(min_length=1, max_length=64)]], Field(min_length=1, max_length=4)
        ],
        source_name: str,
        relative_path: str,
        expected_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        size_x: Annotated[float, Field(gt=0, le=1000000)],
        size_z: Annotated[float, Field(gt=0, le=1000000)],
        origin_x: Annotated[float, Field(ge=-10000000, le=10000000)],
        origin_z: Annotated[float, Field(ge=-10000000, le=10000000)],
        base_height: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        height_range: Annotated[float, Field(ge=0, le=10000000)] = 1000.0,
        flip_rows: bool = False,
        uv_repeat: Annotated[float, Field(gt=0, le=1000)] = 1.0,
        remove_meshes: Annotated[list[Annotated[int, Field(ge=0, le=4095)]], Field(max_length=64)]
        | None = None,
        cut_regions: Annotated[list[CollisionRegion], Field(max_length=16)] | None = None,
        cut_touching: bool = False,
        floor_flag: Annotated[int, Field(ge=0, le=4294967295)] = 1,
        regenerate_navigation: bool = False,
        wall_inset: Annotated[float, Field(ge=0, le=1000)] = 0.0,
        reseat_placements: bool = False,
        snap_start_points: bool = False,
        redraw_map: bool = False,
        edge_blend: Annotated[float, Field(ge=0, le=1000000)] = 0.0,
        drape_waypoints: bool = False,
        waypoint_max_shift: Annotated[float, Field(ge=0, le=300000)] = 500.0,
        cell: Annotated[str | None, Field(pattern=r"^\d{1,3}m\d{1,3}n$")] = None,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Replace the ground of an existing stage in one step (for the open world, of one cell: give cell, e.g. 49m47n, model_name st100_49m47n and collision st100h_49m47n_mrg00; positions stay in world coordinates; no navmesh there, but drape_waypoints re-seats the AI waypoints over the new ground): add a heightfield (hash-checked PGM or JSON in mod_sources) to the stage model (model_name, e.g. st615_md00) in the material and vertex format of template_mesh, remove remove_meshes (numbered as the model is now; template_mesh may be among them), cut floor triangles (surface flag floor_flag) inside cut_regions out of each named collision entry, add the new ground to them as a part in their floor group, optionally regenerate the navmesh from the walkable floor of the first named collision entry and move layout placements of the master archive that stood on the old ground onto the new one (reseat_placements), fade the heightfield into the removed meshes' surface near the area's edge so it meets the surroundings (edge_blend, a distance), move start positions over the new ground onto it (snap_start_points; entry points live in the shared game_main.arc, which then becomes part of the result), and report the ground under every start position. Returns private repacked archives with offline check verdicts; nothing is deployed. Engine acceptance is unverified."""

        def run():
            from .assets import relative_name
            from .common import ToolFailure, contained, digest
            from .new_place import replace_stage_ground as build
            from .terrain import MAX_HEIGHTMAP, read_heightmap

            app.config.require_development()
            source = app.config.settings.mod_sources.get(source_name)
            if source is None:
                raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
            root = (app.config.root / source).resolve()
            path = contained(root, root / relative_name(relative_path))
            if (
                path.suffix.lower() not in {".pgm", ".json"}
                or path.stat().st_size > MAX_HEIGHTMAP
                or digest(path) != expected_sha256
            ):
                raise ToolFailure("model_changed", "Heightmap file type, size or expected hash differs.")
            heights = read_heightmap(path.read_bytes(), base_height, height_range, flip_rows)
            report = build(
                app.assets,
                app.config,
                stage,
                {
                    "model": model_name,
                    "heights": heights,
                    "size_x": size_x,
                    "size_z": size_z,
                    "origin": [origin_x, origin_z],
                    "uv_repeat": uv_repeat,
                    "template_mesh": template_mesh,
                    "remove_meshes": remove_meshes or [],
                    "collision": collision_names,
                    "cut_regions": [r.model_dump() for r in cut_regions or []],
                    "cut_touching": cut_touching,
                    "floor_flag": floor_flag,
                    "navigation": regenerate_navigation,
                    "wall_inset": wall_inset,
                    "reseat_placements": reseat_placements,
                    "snap_start_points": snap_start_points,
                    "edge_blend": edge_blend,
                    "redraw_map": redraw_map,
                    "drape_waypoints": drape_waypoints,
                    "waypoint_max_shift": waypoint_max_shift,
                    "cell": cell,
                },
                [(b.target, b.archive_id) for b in base_archives or []],
            )
            return {**report, "heightmap_sha256": expected_sha256}

        return await app.invoke("replace_stage_ground", run)

    @mcp.tool(annotations=Write)
    async def replace_world_region(
        m_first: Annotated[int, Field(ge=0, le=99)],
        m_last: Annotated[int, Field(ge=0, le=99)],
        n_first: Annotated[int, Field(ge=0, le=99)],
        n_last: Annotated[int, Field(ge=0, le=99)],
        source_name: str,
        relative_path: str,
        expected_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        base_height: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        height_range: Annotated[float, Field(ge=0, le=10000000)] = 1000.0,
        flip_rows: bool = False,
        edge_blend: Annotated[float, Field(ge=0, le=10000)] = 1500.0,
        uv_repeat: Annotated[float, Field(gt=0, le=1000)] = 1.0,
        drape_waypoints: bool = True,
        reseat_placements: bool = True,
        snap_start_points: bool = True,
        two_materials: bool = False,
        slope: Annotated[float, Field(gt=0, le=20)] = 0.6,
    ) -> Result:
        """Replace the terrain of a block of open-world cells (at most 4 by 4; cell m spans z from 10000 (m - 50), cell n x from 10000 (n - 50)) from one hash-checked heightmap (PGM or JSON) covering the whole block: each cell's terrain meshes become a 65 by 65 heightfield sampled from it, so neighbouring new cells meet exactly; the block's outer border fades into the surrounding ground over edge_blend; each cell's floor collision is cut and replaced while walls stay; waypoints, placements and start positions follow. With two_materials each cell's new ground is grass below `slope` and rock above, in the cell's own grass and rock materials. Returns private archives with their checks. Engine acceptance is unverified."""

        def run():
            from .assets import relative_name
            from .common import ToolFailure, contained, digest
            from .new_place import replace_world_region as build
            from .terrain import MAX_HEIGHTMAP, read_heightmap

            app.config.require_development()
            source = app.config.settings.mod_sources.get(source_name)
            if source is None:
                raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
            root = (app.config.root / source).resolve()
            path = contained(root, root / relative_name(relative_path))
            if (
                path.suffix.lower() not in {".pgm", ".json"}
                or path.stat().st_size > MAX_HEIGHTMAP
                or digest(path) != expected_sha256
            ):
                raise ToolFailure("model_changed", "Heightmap file type, size or expected hash differs.")
            heights = read_heightmap(path.read_bytes(), base_height, height_range, flip_rows)
            report = build(
                app.assets,
                app.config,
                {
                    "m_range": [m_first, m_last],
                    "n_range": [n_first, n_last],
                    "heights": heights,
                    "edge_blend": edge_blend,
                    "uv_repeat": uv_repeat,
                    "drape_waypoints": drape_waypoints,
                    "reseat_placements": reseat_placements,
                    "snap_start_points": snap_start_points,
                    "materials": "auto" if two_materials else None,
                    "slope": slope,
                },
            )
            return {**report, "heightmap_sha256": expected_sha256}

        return await app.invoke("replace_world_region", run)

    @mcp.tool(annotations=Read)
    async def list_world_cells() -> Result:
        """List the open-world cell grid the game registers (m 40-72 by n 30-69, 1,320 cells, read from the executable's archive path strings) against the terrain archives installed: how many have land, a text picture of the grid, and every empty registered cell that borders land with the sides it touches. Empty registered cells are where add_world_cell can build new land."""

        def run():
            from .new_cells import world_cells

            return world_cells(app.config)

        return await app.invoke("list_world_cells", run)

    @mcp.tool(annotations=Write)
    async def add_world_cell(
        cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        donor_cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        cells_m: Annotated[int, Field(ge=1, le=4)] = 1,
        cells_n: Annotated[int, Field(ge=1, le=4)] = 1,
        base_height: Annotated[float, Field(ge=-1000000, le=1000000)] | None = None,
        hills: Annotated[list[Hill], Field(max_length=32)] | None = None,
        edge_blend: Annotated[float, Field(ge=0, le=5000)] = 3000.0,
        uv_repeat: Annotated[float, Field(gt=0, le=1000)] = 8.0,
        ambience: bool = False,
        two_materials: bool = False,
        slope: Annotated[float, Field(gt=0, le=20)] = 0.6,
        shape_from: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")] | None = None,
        ground: Literal["host", "donor"] = "host",
    ) -> Result:
        """Build new land in registered open-world cells that have no terrain archive (see list_world_cells): one cell, or a block of up to 4 by 4 from cell northwards (cells_m) and eastwards (cells_n) sharing one heights grid so the new cells meet exactly. Each gets a 65 by 65 heightfield in the donor cell's terrain material, the donor's material file and the textures it binds that sit in the donor archive (base colours are shared through the area archives), and both collision files generated from the new ground. Heights are base_height (default: the median of the neighbours' ground along the borders) plus round hills in world coordinates; borders with land outside are fitted to it and the fit fades in over edge_blend. Returns a private archive per cell, for paths that do not exist yet; the journaled trial profile adds them and deletes them on restore. With shape_from (a cell with land), the new ground copies the shape of that cell's block of the same size instead of starting flat (shifted to the base height; hills and the border fit still apply), so objects copied from it with add_world_cell_props fit. With two_materials, ground steeper than `slope` (rise over run) gets the donor's rock material and the rest its grass material, picked by the textures they bind. With ambience, the donor's regional ambient sounds and effects (sound banks, sound zones, effect lists; none named after the donor) come along. Verified in game (11 December 2026): the game reads nothing from a new cell's own archive, so each new cell's collision and its ground mesh are appended to the nearest shipped cell's collision files and terrain model (collision_hosts in the result, one more archive per host); with that the ground is drawn and the player stands and walks on it. The drawn ground takes the host's main ground material (ground "host"), or the donor's (ground "donor", and always with two_materials): those materials are then copied into the host's model and material file with the textures the donor archive holds for them; grass with a rock hill brought from 50m46n rendered correctly. Arriving inside new land also needs the area textures as loose files (new_land adds them)."""

        def run():
            from .new_cells import new_world_cells

            app.config.require_development()
            return new_world_cells(
                app.assets,
                app.config,
                cell,
                donor_cell,
                cells_m,
                cells_n,
                base_height,
                [h.model_dump() for h in hills or []],
                edge_blend,
                uv_repeat,
                ambience=ambience,
                materials="auto" if two_materials else None,
                slope=slope,
                shape_from=shape_from,
                ground=ground,
            )

        return await app.invoke("add_world_cell", run)

    @mcp.tool(annotations=Write)
    async def add_world_cell_layout(
        cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        donor_cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        ground_archive_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        entries: Annotated[
            list[Annotated[str, Field(pattern=r"^st100_\d{2}m\d{2}n_[en]\d{1,4}$")]],
            Field(min_length=1, max_length=16),
        ]
        | None = None,
        keep_set_numbers: bool = False,
    ) -> Result:
        """Give a new open-world cell (built with add_world_cell) a layout archive: copies of a donor cell's layout entries (enemy groups e###, NPCs n##; default all of them), every record moved by the offset between the two cells and set on the new ground (ground_archive_id, the new cell's terrain candidate) at the height it had above the donor's ground. Each entry gets a set number no shipped layout uses unless keep_set_numbers. Returns a private archive for the cell's layout path, which must not exist yet. Shipped set numbers repeat across neighbouring cells and may name encounter sets the game tracks; whether the game loads the layout, and how new sets save and respawn, is unverified. No waypoints are added."""

        def run():
            from .new_cells import new_cell_layout

            app.config.require_development()
            return new_cell_layout(
                app.assets, app.config, cell, donor_cell, ground_archive_id, entries, keep_set_numbers
            )

        return await app.invoke("add_world_cell_layout", run)

    @mcp.tool(annotations=Write)
    async def add_world_cell_props(
        cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        donor_cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        ground_archive_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        letters: Annotated[list[Literal["p", "t", "s", "e", "n"]], Field(min_length=1, max_length=5)]
        | None = None,
    ) -> Result:
        """Give a new open-world cell (add_world_cell) the objects of a donor cell: builds the cell's detail archive (split_sub, a registered path that must still be empty) from the donor's, with every object resource it carries (models, materials, collision, sounds, effects) and the object layouts whose letter is chosen (p placeables, t AI target points, s lights; e enemies and n NPCs get fresh set numbers but are better copied with add_world_cell_layout). Each record moves by the offset between the cells and stands on the new ground (ground_archive_id) at its old height above the donor's ground. The donor's grass file is left out (format not decoded). Objects keep the donor's arrangement, so on different ground they may stand on slopes. Whether the game loads it is unverified."""

        def run():
            from .new_cells import PROP_LETTERS, new_cell_props

            app.config.require_development()
            return new_cell_props(
                app.assets, app.config, cell, donor_cell, ground_archive_id, tuple(letters or PROP_LETTERS)
            )

        return await app.invoke("add_world_cell_props", run)

    @mcp.tool(annotations=Write)
    async def name_world_place(
        text: Annotated[str, Field(min_length=1, max_length=60)],
        x: Coordinate,
        y: Coordinate,
        z: Coordinate,
        radius: Annotated[float, Field(gt=0, le=1000000)],
        stage: Annotated[int, Field(ge=0, le=999)] = 100,
        slot: Annotated[int, Field(ge=0, le=999)] | None = None,
        template: Annotated[int, Field(ge=0, le=999)] | None = None,
        texts: dict[str, Annotated[str, Field(min_length=1, max_length=60)]] | None = None,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Give a place a new name: the text goes into a place-name slot the shipped list leaves blank (default the first; 22 are blank) in every language of map_placelist (texts sets other languages), in both archives that hold the table and in the packed message file, and a place area at (x, y, z) with `radius` is added to the stage, copied from a region record (default the first whose second word follows name + 681), pointing at that slot. base_archives continues from earlier candidates of the same archives (a second name then takes the next blank slot). The text also goes into the place-name tables of the loose packed message file (rom/message/message.pck), which is where the game's banner reads it. Returns the repacked text archives, the message pack and the stage master archive, each checked. Verified in game (11 December 2026): the banner with the new name shows when the party walks into the area (not on arriving inside it). Which of two overlapping areas the game shows is not known."""

        def run():
            from .place_areas import name_place

            app.config.require_development()
            bases = [(b.target, b.archive_id) for b in base_archives or []]
            return name_place(
                app.assets, app.config, stage, text, [x, y, z], radius, template, slot, texts, bases
            )

        return await app.invoke("name_world_place", run)

    @mcp.tool(annotations=Write)
    async def rename_world_place(
        slot: Annotated[int, Field(ge=0, le=999)],
        text: Annotated[str, Field(min_length=1, max_length=60)],
        texts: dict[str, Annotated[str, Field(min_length=1, max_length=60)]] | None = None,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Change the text of a place name the game ships (slot is its index in map_placelist; inspect_place_areas and inspect_asset text show them, e.g. 27 "Gran Soren"). The text goes into every language's table (texts sets single languages by code: eng, jpn, fre, ger, ita, spa, zht) in both archives that hold the list and in the loose packed message file rom/message/message.pck, which is where the game's banner reads place names: in game, a name changed in the archives alone still showed the old text. Blank slots are refused (name_world_place fills one and adds its area). base_archives continues from earlier candidates of the same files. Returns the candidates, each checked, and the text before. Verified in game (11 December 2026): slot 27 renamed showed the new text on the banner; the map and the save list have not been looked at."""

        def run():
            from .place_areas import rename_place

            app.config.require_development()
            bases = [(b.target, b.archive_id) for b in base_archives or []]
            return rename_place(app.assets, app.config, slot, text, texts, bases)

        return await app.invoke("rename_world_place", run)

    @mcp.tool(annotations=Write)
    async def add_world_waypoints(
        cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")],
        ground_archive_ids: Annotated[
            list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]], Field(max_length=16)
        ]
        | None = None,
        spacing: Annotated[float, Field(ge=200, le=2000)] = 540.0,
        max_slope: Annotated[float, Field(ge=0.1, le=5)] = 1.0,
        minimap: bool = True,
        walkable: Annotated[float, Field(ge=0.05, le=5)] = 0.45,
    ) -> Result:
        """Build the AI waypoint tile of a registered tile name that has none (waypoint tiles use their own grid: tile m, n spans x from 9722.2 (n - 50) - 5555.6 and z from 9697.0 (m - 50) - 3030.3, one step each). Nodes stand every `spacing` units on the highest ground under them, from new-cell terrain candidates (ground_archive_ids, from add_world_cell) and the installed terrain, and link to their eight neighbours where the rise over the run is at most max_slope. Returns a private archive for the tile's path, which must not exist yet. With minimap, the archive also carries the minimap texture of the terrain cell of the same name (mm100_<100 (m - 40) + n - 29>), drawn white where the ground's slope is at most `walkable` and black elsewhere, as shipped tiles mark gentle and steep ground. Join tiles to their neighbours with link_world_waypoints; whether the game loads and paths on them is unverified."""

        def run():
            from .new_cells import new_cell_waypoints

            app.config.require_development()
            return new_cell_waypoints(
                app.assets, app.config, cell, ground_archive_ids or [], spacing, max_slope, minimap, walkable
            )

        return await app.invoke("add_world_waypoints", run)

    @mcp.tool(annotations=Write)
    async def link_world_waypoints(
        tile_archive_ids: Annotated[
            list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]], Field(min_length=1, max_length=16)
        ],
        ground_archive_ids: Annotated[
            list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]], Field(max_length=16)
        ]
        | None = None,
        reach: Annotated[float, Field(ge=100, le=3000)] | None = None,
        max_slope: Annotated[float, Field(ge=0.1, le=5)] = 1.0,
        spacing: Annotated[float, Field(ge=200, le=2000)] = 540.0,
        include_shipped: bool = True,
        bridge_old_ground: bool = False,
        bridge_distance: Annotated[float, Field(ge=0, le=30000)] = 6000.0,
    ) -> Result:
        """Join new waypoint tiles (add_world_waypoints) to each other and to the shipped tiles around them, the way shipped tiles join: mirrored references {node, direction tag} between nodes of neighbouring tiles, each node within `reach` (default the larger of 900 and 1.7 spacing) of the other tile linked to its nearest walkable node there. With ground_archive_ids (the new cells), shipped neighbour tiles first gain nodes on the new ground inside their rectangles; bridge_old_ground also fills the old ground between, up to bridge_distance from the new cells, where the shipped network often stops thousands of units short of the old edge (this changes where AI may walk in a shipped area). Returns rebuilt new tiles and repacked shipped tiles, each checked; whether the game's pathfinding uses the links is unverified."""

        def run():
            from .new_cells import link_waypoint_tiles

            app.config.require_development()
            return link_waypoint_tiles(
                app.assets,
                app.config,
                tile_archive_ids,
                reach,
                max_slope,
                include_shipped,
                ground_archive_ids or [],
                spacing,
                bridge_old_ground,
                bridge_distance,
            )

        return await app.invoke("link_world_waypoints", run)

    @mcp.tool(annotations=Write)
    async def redraw_map_tiles(
        stage: Annotated[int, Field(ge=0, le=999)],
        candidate_archive_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")],
        model_name: Annotated[str, Field(min_length=1, max_length=64)],
        mesh: Annotated[int, Field(ge=0, le=4095)]
        | Annotated[list[Annotated[int, Field(ge=0, le=4095)]], Field(min_length=1, max_length=8)],
        units_per_pixel: Annotated[float, Field(ge=0.1, le=1000)] | None = None,
        x_at_column_0: Annotated[float, Field(ge=-10000000, le=10000000)] | None = None,
        z_at_row_0: Annotated[float, Field(ge=-10000000, le=10000000)] | None = None,
        contour: Annotated[float, Field(ge=1, le=100000)] = 50.0,
        cell: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")] | None = None,
    ) -> Result:
        """Draw a candidate's new ground (one mesh, or several, of a model in a candidate master archive, e.g. the new_meshes replace_stage_ground reports: grass and rock are two) onto the stage's map-screen tiles as relief shading and contour lines, re-encoding each touched tile; returns private repacked tile archives. The calibration (units per map pixel, world x of tile column 0, world z of row 0) is measured per stage, not read from the game; leave it out for a stage with a measured one (Cassardis, 200: 12.2, -15756, -18803; Gran Soren, 220: 11.6, -17568, -23841; the open world, 100: 117.1875, -320000, -140000, fitted against the minimaps). For an open-world cell's model, which is cell-local, give its cell; contours every 500 suit the world map's scale. Not seen in the game."""

        def run():
            from .common import ToolFailure
            from .map_tiles import redraw_map_tiles as draw

            app.config.require_development()
            given = [units_per_pixel, x_at_column_0, z_at_row_0]
            if any(v is not None for v in given) and any(v is None for v in given):
                raise ToolFailure(
                    "invalid_parameters",
                    "Give units_per_pixel, x_at_column_0 and z_at_row_0 together, or none.",
                )
            calibration = None if units_per_pixel is None else tuple(given)
            offset = (0.0, 0.0)
            if cell is not None:  # an open-world cell's model is cell-local
                from .new_cells import parse_cell

                cm, cn = parse_cell(cell)
                offset = (10000.0 * (cn - 50), 10000.0 * (cm - 50))
            return draw(
                app.config,
                app.assets,
                stage,
                candidate_archive_id,
                model_name,
                mesh,
                calibration,
                contour,
                offset=offset,
            )

        return await app.invoke("redraw_map_tiles", run)

    @mcp.tool(annotations=Write)
    async def sculpt_terrain(
        stage: Annotated[int, Field(ge=0, le=999)],
        brushes: Annotated[list[TerrainBrush], Field(min_length=1, max_length=32)],
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Reshape part of a stage in place with round brushes in world coordinates: x, z, radius and either height (raise or lower by that much) or level (flatten toward that absolute height, keeping 2% of the relief unless strength is given); optional inner_radius plateau and min_y/max_y limits. Existing vertices of the stage's models and collision files move; waypoint nodes and LOT placements follow the ground under them; every mesh, material, collision part and surface group is kept. Finds the affected archives itself and returns private repacked archives with their game paths and an offline check verdict each; nothing is deployed. To combine with an earlier candidate of the same archive, pass it in base_archives (target and archive id) and the sculpt continues from it. Synthetic until a native trial."""

        def run():
            from .terrain import sculpt_report

            app.config.require_development()
            return sculpt_report(
                app.assets,
                app.config,
                stage,
                [b.model_dump(exclude_none=True) for b in brushes],
                [(b.target, b.archive_id) for b in base_archives or []],
            )

        return await app.invoke("sculpt_terrain", run)

    @mcp.tool(annotations=Write)
    async def edit_start_points(
        stage: Annotated[int, Field(ge=0, le=999)],
        edits: Annotated[list[StartPointEdit], Field(min_length=1, max_length=32)],
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Move a stage's start positions: entry points (role entry, stored in the shared game_main.arc) and autosave and restart points (stored in the stage's master archive). Each edit names a record by role and record number as export_stage_scene lists them, gives the position expected there and the new [x, y, z], optionally a facing angle in radians, and may snap the height to the nearest collision surface. Only those fields change. Returns private repacked archives with their game paths and an offline check verdict each; nothing is deployed. To combine with an earlier candidate of the same archive (for example a sculpt), pass it in base_archives and the edit continues from it, reading start positions and collision from it. Which record the game uses for a given door, load or rest is not established. Synthetic until a native trial."""

        def run():
            from .start_points import edit_start_points as apply_edits

            app.config.require_development()
            return apply_edits(
                app.assets,
                app.config,
                stage,
                [e.model_dump() for e in edits],
                [(b.target, b.archive_id) for b in base_archives or []],
            )

        return await app.invoke("edit_start_points", run)

    @mcp.tool(annotations=Read)
    async def inspect_doors(stage: Annotated[int, Field(ge=0, le=999)]) -> Result:
        """List a stage's doors (records of stNNN_door in its master archive): the stage and entry point number each leads to, its touch type, area name, number of corners and bounds. Entry point numbers are the entry records export_stage_scene lists for the destination stage."""

        def run():
            from .entrances import stage_doors

            return stage_doors(app.config, stage)

        return await app.invoke("inspect_doors", run)

    @mcp.tool(annotations=Write)
    async def add_entrance(
        door_stage: Annotated[int, Field(ge=0, le=999)],
        area: DoorArea,
        to_stage: Annotated[int, Field(ge=0, le=999)],
        arrival: DoorArrival,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Add an entrance: a walk-in door area in door_stage (a box of size [along x, along z] and height standing on center, turned by turn radians) that takes the party to an entry point of to_stage. arrival is either record (an existing entry point) or position [x, y, z] with angle, which adds a new entry point with the next record number (snap_to_ground puts it on the nearest collision surface). One door record is appended to the stage's door file and, for a new arrival, one entry record to the destination's entry file in the shared game_main.arc; both are copies of an existing record with these fields set, and nothing else changes. No door model or prompt is added: the party is taken as soon as the player stands in the area, so keep it clear of any entry point that leads to it. Returns private repacked archives with an offline check verdict; base_archives continues from earlier candidates of the same archives. Verified in game on the open world (11 December 2026): an added door beside Gran Soren's west gate led to an added entry point, on shipped ground and on new land, and an added door on new land led back."""

        def run():
            from .common import ToolFailure
            from .entrances import add_entrance as build

            app.config.require_development()
            choice = arrival.model_dump(exclude_none=True)
            if ("record" in choice) == ("position" in choice):
                raise ToolFailure("invalid_parameters", "arrival is either record or position.")
            if "record" in choice:
                choice = {"record": choice["record"]}
            return build(
                app.assets,
                app.config,
                door_stage,
                area.model_dump(),
                to_stage,
                choice,
                [(b.target, b.archive_id) for b in base_archives or []],
            )

        return await app.invoke("add_entrance", run)

    @mcp.tool(annotations=Read)
    async def inspect_stage_enemy_sets() -> Result:
        """List the open world's stage-wide enemy sets (layouts st100_00m00n_e<group> in the master archive, placed anywhere in the world and loaded by the group of the same number): records, first position, the group's enemy kinds and its set conditions (story progress window, flags, hours), and the free group numbers a copy can take (three in the shipped game)."""

        def run():
            from .stage_enemies import stage_enemy_sets

            return stage_enemy_sets(app.config, app.assets)

        return await app.invoke("inspect_stage_enemy_sets", run)

    @mcp.tool(annotations=Write)
    async def add_stage_enemy_set(
        source: Annotated[int, Field(ge=0, le=511)],
        at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)],
        radius: Annotated[float, Field(ge=50, le=5000)] = 600.0,
        any_hour: bool = False,
        cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")] | None = None,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Copy a stage-wide enemy set of the open world to another place on shipped ground: at [x, z]. With cell (such as 50m61n) the source is that cell's enemy set of that number instead (add_world_cell_layout's listing and inspect_stage_layout show them); the copy is a stage-wide layout either way. The copy's records keep their arrangement, drawn in to fit within radius, and stand on the installed ground; the source group is cloned into the lowest free group number with its areas moved along (any_hour lets it be out at all hours; its other conditions come along and are reported). Every place must be over a cell the game shipped with: over new land the game does not set the enemy, so guard new land from just across its border. Returns a private repacked master archive with an offline check verdict; base_archives continues from an earlier candidate. Verified in game (11 December 2026): set 25 copied to number 292 put its goblins on shipped ground beside Gran Soren and at the border of new land, and set 147 of cell 50m61n was fought at that border too."""

        def run():
            from .stage_enemies import add_stage_enemy_set as build

            app.config.require_development()
            return build(
                app.assets,
                app.config,
                source,
                list(at),
                radius,
                any_hour,
                [(b.target, b.archive_id) for b in base_archives or []],
                cell=cell,
            )

        return await app.invoke("add_stage_enemy_set", run)

    @mcp.tool(annotations=Read)
    async def inspect_stage_npcs(
        near: Annotated[list[Coordinate], Field(min_length=2, max_length=2)] | None = None,
        radius: Annotated[float, Field(gt=0, le=1000000)] = 3000.0,
        offset: Annotated[int, Field(ge=0, le=100000)] = 0,
        limit: Annotated[int, Field(ge=1, le=200)] = 60,
    ) -> Result:
        """List the open world's NPC records that a script places (about half of the shipped NPC records; the others follow a day schedule and cannot be copied): cell (00m00n for a stage-wide set), set, record, NPC id, script name, the record's place, and how many places the script names near the record (they move with a copy) and far from it (they stay, so a copy may walk off towards them). near [x, z] with radius keeps the records standing within it. These are the sources add_stage_npc copies."""

        def run():
            from .stage_npcs import stage_npcs

            return stage_npcs(
                app.config, app.assets, None if near is None else list(near), radius, offset, limit
            )

        return await app.invoke("inspect_stage_npcs", run)

    @mcp.tool(annotations=Write)
    async def add_stage_npc(
        cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")],
        set: Annotated[int, Field(ge=0, le=511)],
        at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)],
        record: Annotated[int, Field(ge=0, le=255)] = 0,
        npc: Annotated[int, Field(ge=1, le=9999)] | None = None,
        any_hour: bool = True,
        always: bool = True,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Copy one scripted NPC of the open world to another place on shipped ground: at [x, z]. cell, set and record name the source (inspect_stage_npcs lists them; cell 00m00n is a stage-wide set). The copy is a stage-wide layout of that one record under a clone of the source group in the lowest free group number, standing on the ground at the place; its script is copied under a new name of the same length with every place it names within 5,000 units of the record moved along, so the NPC's post is at the new place (places further off stay and are reported). npc replaces the NPC id, which is who it is; any_hour (default on) lets the copy be out at all hours, and always (default on) clears the copy's load flag, scenario window and script condition so that it does not wait for story progress. The place must be over a cell the game shipped with; a rebuilt scenery cell counts when its archive is among base_archives (build_scenery_area's npcs does that). Returns a private repacked master archive with an offline check verdict. Verified in game (13 December 2026): gate guard 323 (cell 55m52n, set 66) copied onto a rebuilt scenery cell walked up to the party and spoke, and the same record as NPC 324 stood at its post. Not appearing: a record with no script, the record as NPC 900, and any NPC over a cell the game did not ship with. Other scripted NPCs are copied the same way but were not tried."""

        def run():
            from .stage_npcs import add_stage_npc as build

            app.config.require_development()
            return build(
                app.assets,
                app.config,
                cell,
                set,
                list(at),
                record,
                npc,
                any_hour,
                always,
                [(b.target, b.archive_id) for b in base_archives or []],
            )

        return await app.invoke("add_stage_npc", run)

    @mcp.tool(annotations=Write)
    async def build_scenery_area(
        cell: Annotated[str, Field(pattern=r"^[0-9]{2}m[0-9]{2}n$")],
        cells_m: Annotated[int, Field(ge=1, le=4)] = 1,
        cells_n: Annotated[int, Field(ge=1, le=4)] = 1,
        base_height: Coordinate | None = None,
        hills: Annotated[list[Hill], Field(max_length=32)] | None = None,
        edge_blend: Annotated[float, Field(ge=0, le=10000)] = 2500.0,
        uv_repeat: Annotated[float, Field(gt=0, le=1000)] = 8.0,
        auto_materials: bool = False,
        slope: Annotated[float, Field(gt=0, le=20)] = 0.6,
        entrance: AreaEntrance | None = None,
        guards: Annotated[list[AreaGuard], Field(max_length=3)] | None = None,
        npcs: Annotated[list[AreaNpc], Field(max_length=4)] | None = None,
        allow_walked: bool = False,
        keep_walls: bool = False,
        draw_on_map: bool = False,
        waypoints: bool = False,
        props: Annotated[list[AreaProps], Field(max_length=4)] | None = None,
        name: Annotated[str, Field(min_length=1, max_length=60)] | None = None,
        name_at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)] | None = None,
        name_radius: Annotated[float, Field(gt=0, le=1000000)] | None = None,
        join_border: bool = False,
        ground_from: Annotated[str, Field(pattern=r"^\d{2}m\d{2}n$")] | None = None,
        far_view: bool = False,
        grass: bool = False,
        grass_min_height: Annotated[float, Field(ge=-1000000, le=1000000)] | None = None,
        towers: Annotated[list[AreaTower], Field(max_length=2)] | None = None,
        forest: AreaForest | None = None,
        scenery: Annotated[list[AreaScenery], Field(max_length=8)] | None = None,
        landform: AreaLandform | None = None,
        save_as: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,23}$")] | None = None,
    ) -> Result:
        """Rebuild scenery cells of the open world (list_world_cells: scenery_cells and scenery_minimap_cells, shipped cells with terrain that nothing walks on) as a new playable area in one go: a block of at most eight cells from cell northwards (cells_m) and eastwards (cells_n) gets new ground (flat at base_height, or its current shape, plus hills in world coordinates; auto_materials picks the cell's grass and rock by slope), both collision files rebuilt with every old wall and cliff cut (keep_walls keeps them), and the region terrain models that stay drawn over a loaded cell lowered under the new ground. entrance adds a door on shipped ground (door: stage, center, size, height, turn) leading to a new entry point at arrive [x, z] on the area, with an optional way back (back: at [x, z], to_stage, to_entry); guards copies up to three enemy sets onto the area (set, at, radius, any_hour, cell as in add_stage_enemy_set). Unlike new land on empty cells, enemies placed on a rebuilt scenery cell are set by the game. npcs copies up to four scripted NPCs onto the area (cell, set, at, record, npc as in add_stage_npc; seen in game, EL25). On the 43 scenery_minimap_cells the game ships a minimap tile, which is redrawn from the new ground, so an area there has a minimap as well (EL22); on the other scenery cells it stays black. Returns private archives with offline check verdicts; nothing is deployed. Verified in game (11 December 2026): cell 52m61n rebuilt flat with a hill, entered through a door beside Gran Soren's west gate, goblins fought on it, the way back returned the party, and a save made on a two-cell area loaded back onto it. props copies a donor cell's objects (trees, rocks, buildings, lights; entries such as ["p10", "s00"] picks layouts) onto a cell of the area, set on the new ground and written into a shipped neighbour's detail archive, because the game reads no detail archive added for the cell itself; verified in game with the objects of 50m46n. The result's borders lists each side that has a walked cell beyond it with the share of the border that can be walked across, the longest such stretch and the ground heights outside: join_border (with no base_height) builds at the height of the level walked ground beside the area, and built at about that height the area joins the world on foot (verified in game on 45m51n, walked into and out of with no door), so entrance is optional. An open-sea scenery cell built a few hundred above the water (30,000) makes an island with a beach at its edge (verified in game on 60m53n). ground_from names a shipped cell with grass and rock (such as 50m46n) whose two materials the new ground is drawn in instead of the area's own, with their textures copied into the cell archive and the area-pack base colours added as loose texture files; in game the island on 60m53n showed that cell's grass. grass plants grass tufts on the new ground (at the density of the neighbouring shipped grass, not on slopes steeper than slope, not below grass_min_height, which keeps an island's beach bare); they go into the grass file of a shipped cell beside each rebuilt cell, and a cell with no such neighbour stays bare (in game the island's first cell was covered in grass, its outer cell was not). towers builds up to two round towers (at [x, z], height up to 60,000, radius, ramp_width, gradient, start_angle) with a ramp winding up to a flat top, on ground levelled for them, drawn in the cell's rock material, or with stone {cell, texture} in the material of that shipped cell's terrain model that binds a texture with that word in its name (50m61n with stone10 gave stone blocks in game), and stood on; in game the party walked a 300 m tower's ramp to the top, and with far_view its column showed from 4.25 cells away. forest scatters the trees of a shipped cell (like; default ground_from) over every cell of the area, trees to a cell, at random places, turns and sizes, clear of towers and the arrival point, hosted like props (seen in game on the island; a cell with no object-holding shipped neighbour gets none). far_view adds a coarse copy of the new ground to the region models and the world far model, so the area's shape (not its objects) is seen from more than about three cells away, where it would otherwise be missing; in game an island's hill showed from 4.25 cells away with it and not without. name gives the area a place name as name_world_place does (a place area at name_at, default the block's centre, with name_radius); in game its banner showed when the party walked into the circle. draw_on_map draws the cells on the world map, which showed in game where the party had walked; waypoints adds a waypoint tile for each tile name over the block that ships none; in game they showed no effect, and a minimap tile the game did not ship is not shown. scenery adds up to eight models of your own to the area's ground model and collision, each {model (a .json, .gltf or .glb file in private/scenery/; list_scenery_files explains the format) or example ("cottage"), at [x, z], turn, scale, lift, height, solid, and picture (a .png there, which becomes a new texture and material) or stone}; add_scenery does the same on ground the game ships and tells what was seen in game."""

        def run():
            from .scenery_area import scenery_area

            app.config.require_development()
            spec = {
                "cell": cell,
                "cells_m": cells_m,
                "cells_n": cells_n,
                "hills": [h.model_dump() for h in hills or []],
                "edge_blend": edge_blend,
                "uv_repeat": uv_repeat,
                "slope": slope,
                "allow_walked": allow_walked,
                "keep_walls": keep_walls,
                "map": draw_on_map,
                "waypoints": waypoints,
            }
            if props:
                spec["props"] = [p.model_dump(exclude_none=True) for p in props]
            if npcs:
                spec["npcs"] = [n.model_dump(exclude_none=True) for n in npcs]
            if ground_from:
                spec["ground_from"] = ground_from
            if far_view:
                spec["far_view"] = True
            if grass:
                spec["grass"] = True if grass_min_height is None else {"min_height": grass_min_height}
            if towers:
                spec["towers"] = [t.model_dump(exclude_none=True) for t in towers]
            if scenery:
                spec["scenery"] = [s.model_dump(exclude_none=True) for s in scenery]
            if forest is not None:
                spec["forest"] = forest.model_dump(exclude_none=True)
            if landform is not None:
                spec["landform"] = landform.model_dump()
            if name:
                spec["name"] = {"text": name, "at": name_at, "radius": name_radius}
            if base_height is not None:
                spec["base_height"] = base_height
            elif join_border:
                spec["base_height"] = "border"
            if auto_materials:
                spec["materials"] = "auto"
            if entrance is not None:
                spec["entrance"] = entrance.model_dump(exclude_none=True)
            if guards:
                spec["guards"] = [g.model_dump(exclude_none=True) for g in guards]
            report = scenery_area(app.assets, app.config, spec)
            if save_as is not None:
                from . import map_candidates

                rows = [
                    {"target": a["target"], "archive_id": a["repacked_archive_id"]}
                    for a in report["archives"]
                ]
                report["candidate"] = map_candidates.save(
                    app.config,
                    app.assets,
                    save_as,
                    100,
                    rows,
                    f"Scenery area on {cell} through build_scenery_area",
                )
            return report

        return await app.invoke("build_scenery_area", run)

    @mcp.tool(annotations=Read)
    async def inspect_place_areas(stage: Annotated[int, Field(ge=0, le=999)]) -> Result:
        """List a stage's place areas (rStagePlaceName records in its master archive): position, radius, the place name each points at (index into map_placelist, with the English text), two unknown words and two angles. Twenty-three stages have such a file; the Rift has none. What the game does with a record has not been observed."""

        def run():
            from .place_areas import describe

            return describe(app.config, stage)

        return await app.invoke("inspect_place_areas", run)

    @mcp.tool(annotations=Write)
    async def edit_place_areas(
        stage: Annotated[int, Field(ge=0, le=999)],
        operations: Annotated[list[PlaceAreaOperation], Field(min_length=1, max_length=64)],
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
    ) -> Result:
        """Edit a stage's place areas in order: set (position, radius, name, angle, arc of a record), add (copy a record to a new position, optionally with another name) or remove. Every operation names a record and the position it expects there; record numbers refer to the file as it stands at that operation. Unknown words are kept; a name change keeps the observed message-word pattern (name + 681) where the record follows it. Returns a private repacked master archive with an offline check verdict; base_archives continues from earlier candidates. Engine use is unverified."""

        def run():
            from .place_areas import edit_place_areas as apply_edits

            app.config.require_development()
            return apply_edits(
                app.assets,
                app.config,
                stage,
                [o.model_dump() for o in operations],
                [(b.target, b.archive_id) for b in base_archives or []],
            )

        return await app.invoke("edit_place_areas", run)

    @mcp.tool(annotations=Write)
    async def export_terrain_heightmap(
        model_entry_id: str,
        rows: Annotated[int, Field(ge=2, le=255)] = 65,
        columns: Annotated[int, Field(ge=2, le=255)] = 65,
        size_x: Annotated[float, Field(gt=0, le=1000000)] = 10000.0,
        size_z: Annotated[float, Field(gt=0, le=1000000)] = 10000.0,
        origin_x: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        origin_z: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
    ) -> Result:
        """Sample the top surface of a MOD v212 model's reviewed meshes into a private 16-bit PGM heightmap, with the base_height and height_range that generate_terrain_model needs to rebuild it. Overhangs collapse to the top surface."""

        def run():
            from .sbc import model_triangles
            from .terrain import heightmap_pgm, sample_heights

            app.config.require_development()
            data, raw = app.assets.read(model_entry_id, "asset_blob")
            vertices, triangles, stats = model_triangles(raw)
            heights, covered = sample_heights(
                vertices, triangles, rows, columns, size_x, size_z, (origin_x, origin_z)
            )
            pgm, base, span = heightmap_pgm(heights)
            stored = app.assets.blob(
                pgm,
                {
                    "format": "pgm_p5_16_heightmap_v1",
                    "source_entry": model_entry_id,
                    "base_height": base,
                    "height_range": span,
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            )
            return {
                **stored,
                "rows": rows,
                "columns": columns,
                "base_height": base,
                "height_range": span,
                "covered_fraction": covered,
                "source_triangles": stats["triangles"],
                "limitations": "Heights are the highest surface over each grid point; points with no "
                "geometry above them take a neighbouring height. Row 0 is the lowest z.",
            }

        return await app.invoke("export_terrain_heightmap", run)

    @mcp.tool(annotations=Write)
    async def append_model_mesh_gltf(
        model_entry_id: str,
        source_name: str,
        relative_path: str,
        expected_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        scale: Annotated[float, Field(gt=0, le=100000)] = 1.0,
        offset_x: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        offset_y: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        offset_z: Annotated[float, Field(ge=-10000000, le=10000000)] = 0.0,
        double_sided: bool = False,
        template_mesh: Annotated[int | None, Field(ge=0, le=4095)] = None,
    ) -> Result:
        """Add a hash-checked glTF/GLB from configured mod_sources to an existing MOD v212 model as one new mesh; every existing mesh stays unchanged. Synthetic until a native trial."""

        def run():
            from .assets import relative_name
            from .common import ToolFailure, contained, digest
            from .mod_mesh import model_summary
            from .mod_write import MAX_GLTF, append_mesh_from_gltf

            app.config.require_development()
            source = app.config.settings.mod_sources.get(source_name)
            if source is None:
                raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
            root = (app.config.root / source).resolve()
            path = contained(root, root / relative_name(relative_path))
            if (
                path.suffix.lower() not in {".gltf", ".glb"}
                or path.stat().st_size > MAX_GLTF
                or digest(path) != expected_sha256
            ):
                raise ToolFailure("model_changed", "glTF file type, size or expected hash differs.")
            data, donor = app.assets.read(model_entry_id, "asset_blob")
            built, geometry = append_mesh_from_gltf(
                donor,
                path.read_bytes(),
                scale=scale,
                offset=(offset_x, offset_y, offset_z),
                double_sided=double_sided,
                template_mesh=template_mesh,
            )
            stored = app.assets.blob(
                built,
                {
                    "format": "ddda_mod_0212_mesh_append_v1",
                    "base_id": model_entry_id,
                    "base_sha256": data["sha256"],
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                    "gltf_sha256": expected_sha256,
                },
            )
            summary = model_summary(built)
            return {
                **stored,
                "vertices": len(geometry["positions"]),
                "triangles": len(geometry["triangles"]),
                "new_mesh": summary["meshes"][-1],
                "meshes": len(summary["meshes"]),
                "native_acceptance": "unverified",
                "limitations": "The new mesh copies vertex format, material, group and LOD from "
                "template_mesh, or from the first mesh in a writable format (0x5e7f202c, 0xd8297028 "
                "or 0xa7d7d036). Engine rendering is unverified.",
            }

        return await app.invoke("append_model_mesh_gltf", run)

    @mcp.tool(annotations=Write)
    async def remove_model_meshes(
        model_entry_id: str,
        meshes: Annotated[list[Annotated[int, Field(ge=0, le=4095)]], Field(min_length=1, max_length=64)],
    ) -> Result:
        """Remove meshes (numbers from inspect_model) from a MOD v212 static model, with their vertices and strips; every remaining mesh keeps its geometry and material. Use it to clear old ground before adding new geometry. Synthetic until a native trial."""

        def run():
            from .common import ToolFailure
            from .mod_mesh import model_summary
            from .mod_write import remove_static_mesh

            app.config.require_development()
            if len(set(meshes)) != len(meshes):
                raise ToolFailure("model_layout", "List each mesh once.")
            data, built = app.assets.read(model_entry_id, "asset_blob")
            before = {m["mesh"]: m for m in model_summary(built)["meshes"]}
            for number in sorted(meshes, reverse=True):
                built = remove_static_mesh(built, number)
            stored = app.assets.blob(
                built,
                {
                    "format": "ddda_mod_0212_mesh_remove_v1",
                    "base_id": model_entry_id,
                    "base_sha256": data["sha256"],
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                    "removed_meshes": sorted(meshes),
                },
            )
            summary = model_summary(built)
            return {
                **stored,
                "removed": [before[number] for number in sorted(meshes)],
                "meshes": len(summary["meshes"]),
                "renumbered": "Remaining meshes are numbered again from 0 in their old order; "
                "call inspect_model before using template_mesh or removing more.",
                "native_acceptance": "unverified",
                "limitations": "Group and material tables and the model bounds stay as they were, "
                "also where nothing uses an entry any more. Collision, navigation and placements are "
                "separate files and are not changed. Models with more than 65,536 vertices in one "
                "vertex block are refused. Engine rendering is unverified.",
            }

        return await app.invoke("remove_model_meshes", run)

    @mcp.tool(annotations=Write)
    async def generate_collision(
        model_entry_id: str,
        lod: Annotated[int | None, Field(ge=0, le=255)] = None,
        group_flags: Annotated[int, Field(ge=0, le=4294967295)] = 1,
        group_id: Annotated[int, Field(ge=0, le=4294967295)] = 0,
        kind: Annotated[int, Field(ge=0, le=3)] = 0,
        reference_collision_entry_id: str | None = None,
        meshes: Annotated[list[Annotated[int, Field(ge=0, le=4095)]], Field(min_length=1, max_length=256)]
        | None = None,
    ) -> Result:
        """Generate a private single-part SBC collision resource from a MOD v212 model's reviewed meshes (welded, with a 4-way BVH). With a reference collision entry (normally the one being replaced), its dominant surface group's flag word, part group id and kind are copied instead of the numeric arguments. Synthetic until a native trial."""

        def run():
            from .sbc import collision_from_model, collision_summary, reference_surface

            app.config.require_development()
            _, raw = app.assets.read(model_entry_id, "asset_blob")
            surface = {"group_flags": group_flags, "group_id": group_id, "kind": kind}
            metadata = {"format": "ddda_generated_collision_v1", "source_entry": model_entry_id}
            copied = None
            if reference_collision_entry_id:
                data, reference = app.assets.read(reference_collision_entry_id, "asset_blob")
                copied = reference_surface(reference)
                surface = {key: copied[key] for key in surface}
                metadata.update(
                    {
                        "base_id": reference_collision_entry_id,
                        "base_sha256": data["sha256"],
                        "entry": data.get("entry"),
                        "game_path": data.get("game_path"),
                    }
                )
            generated, stats = collision_from_model(raw, lod=lod, meshes=meshes, **surface)
            stored = app.assets.blob(generated, metadata)
            return {
                **stored,
                "stats": stats,
                "surface": copied or surface,
                "summary": collision_summary(generated),
                "native_acceptance": "unverified",
                "limitations": "Single part, one group, single-triangle faces; edge bytes follow a "
                "measured rule (about 97% agreement with shipped files). Surface group flags and "
                "engine acceptance are unverified.",
            }

        return await app.invoke("generate_collision", run)

    @mcp.tool(annotations=Write)
    async def append_collision_part(
        collision_entry_id: str,
        model_entry_id: str,
        mesh: Annotated[int, Field(ge=0, le=4095)],
        group_index: Annotated[int, Field(ge=0, le=255)] = 0,
        part_group_id: Annotated[int | None, Field(ge=0, le=4294967295)] = None,
    ) -> Result:
        """Add one mesh of a MOD v212 model as a new part of an existing SBC collision resource; existing parts stay byte-identical. Synthetic until a native trial."""

        def run():
            from .sbc import append_collision_part as append_part
            from .sbc import collision_summary, model_triangles

            app.config.require_development()
            data, collision = app.assets.read(collision_entry_id, "asset_blob")
            _, model = app.assets.read(model_entry_id, "asset_blob")
            # model_triangles welds vertices and keeps one facing of double-sided triangles.
            vertices, triangles, stats = model_triangles(model, meshes={mesh})
            built = append_part(
                collision, vertices, triangles, group_index=group_index, part_group_id=part_group_id
            )
            stored = app.assets.blob(
                built,
                {
                    "format": "ddda_collision_part_append_v1",
                    "base_id": collision_entry_id,
                    "base_sha256": data["sha256"],
                    "model_entry": model_entry_id,
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            )
            summary = collision_summary(built)
            return {
                **stored,
                "stats": stats,
                "new_part": summary["parts"][-1],
                "parts": len(summary["parts"]),
                "native_acceptance": "unverified",
                "limitations": "The new part's faces are single triangles with generated edge bytes; "
                "the top-level tree over parts is rebuilt. Engine acceptance is unverified.",
            }

        return await app.invoke("append_collision_part", run)

    @mcp.tool(annotations=Write)
    async def remove_collision_triangles(
        collision_entry_id: str,
        regions: Annotated[list[CollisionRegion], Field(min_length=1, max_length=16)],
        parts: Annotated[list[Annotated[int, Field(ge=0, le=4095)]], Field(min_length=1, max_length=256)]
        | None = None,
        group_flags: Annotated[
            list[Annotated[int, Field(ge=0, le=4294967295)]], Field(min_length=1, max_length=32)
        ]
        | None = None,
        touching: bool = False,
    ) -> Result:
        """Take triangles out of an SBC collision resource: those with every vertex (or with touching, any vertex) inside one of the vertical cylinders, optionally only in given parts or in surface groups with given flag words (inspect_collision lists both). Parts that lose triangles are rebuilt from the rest and move to the end; untouched parts keep their bytes. Use it to clear old ground or walls before append_collision_part. Synthetic until a native trial."""

        def run():
            import math

            from .sbc import collision_summary, cut_collision

            app.config.require_development()
            data, collision = app.assets.read(collision_entry_id, "asset_blob")
            wanted_parts = None if parts is None else set(parts)
            wanted_flags = None if group_flags is None else set(group_flags)

            def inside(point):
                for region in regions:
                    if (
                        math.hypot(point[0] - region.x, point[2] - region.z) < region.radius
                        and (region.min_y is None or point[1] >= region.min_y)
                        and (region.max_y is None or point[1] <= region.max_y)
                    ):
                        return True
                return False

            def drop(part, word, positions):
                if wanted_parts is not None and part not in wanted_parts:
                    return False
                if wanted_flags is not None and word not in wanted_flags:
                    return False
                hits = [inside(p) for p in positions]
                return any(hits) if touching else all(hits)

            built, stats = cut_collision(collision, drop)
            stored = app.assets.blob(
                built,
                {
                    "format": "ddda_collision_cut_v1",
                    "base_id": collision_entry_id,
                    "base_sha256": data["sha256"],
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            )
            summary = collision_summary(built)
            return {
                **stored,
                "stats": stats,
                "groups": summary["groups"],
                "parts": len(summary["parts"]),
                "native_acceptance": "unverified",
                "limitations": "Rebuilt parts use single-triangle faces with generated edge bytes and "
                "a generated tree, and parts are renumbered (rebuilt ones go last), so inspect again "
                "before naming parts. Surface group records are kept. Engine acceptance is unverified.",
            }

        return await app.invoke("remove_collision_triangles", run)

    @mcp.tool(annotations=Write)
    async def generate_navigation(
        collision_entry_id: str,
        min_up: Annotated[float, Field(gt=0, le=1)] = 0.7,
        group_flags: Annotated[
            list[Annotated[int, Field(ge=0, le=4294967295)]], Field(min_length=1, max_length=32)
        ]
        | None = None,
        wall_inset: Annotated[float, Field(ge=0, le=1000)] = 0.0,
    ) -> Result:
        """Generate a private NAV v33 navmesh from the upward-facing triangles of an SBC collision resource (edge links, quadtree). group_flags keeps only surface groups with those flag words (inspect_collision lists them; 1 is the usual walkable floor). Synthetic until a native trial."""

        def run():
            from .nav import navigation_from_collision, navigation_summary

            app.config.require_development()
            _, raw = app.assets.read(collision_entry_id, "asset_blob")
            generated, stats = navigation_from_collision(
                raw, min_up=min_up, group_flags=group_flags, wall_inset=wall_inset
            )
            stored = app.assets.blob(
                generated, {"format": "ddda_generated_navigation_v1", "source_entry": collision_entry_id}
            )
            return {
                **stored,
                "stats": stats,
                "summary": navigation_summary(generated),
                "native_acceptance": "unverified",
                "limitations": "Triangle nodes with shared-edge links only; no off-mesh links, node "
                "attributes or simplification. wall_inset moves border vertices only, so a narrow "
                "gap is not closed. Engine pathfinding is unverified.",
            }

        return await app.invoke("generate_navigation", run)

    @mcp.tool(annotations=Read)
    async def inspect_navigation(entry_id: str) -> Result:
        """Summarize a NAV v33 interior navmesh: vertices, polygon nodes, neighbor links and the quadtree."""

        def run():
            from .nav import navigation_summary

            _, raw = app.assets.read(entry_id, "asset_blob")
            return navigation_summary(raw)

        return await app.invoke("inspect_navigation", run)

    @mcp.tool(annotations=Read)
    async def inspect_waypoints(
        entry_id: str,
        offset: Annotated[int, Field(ge=0, le=65535)] = 0,
        limit: Annotated[int, Field(ge=0, le=200)] = 0,
    ) -> Result:
        """Summarize a WAY v38 open-world waypoint graph: nodes, edges, neighbour-cell references and the bucket tree. A nonzero limit also lists nodes (position, flags, links)."""

        def run():
            from .way import waypoint_nodes, waypoint_summary

            data, raw = app.assets.read(entry_id, "asset_blob")
            result = {"sha256": data["sha256"], **waypoint_summary(raw)}
            if limit:
                result.update(waypoint_nodes(raw, offset, limit))
            return result

        return await app.invoke("inspect_waypoints", run)

    @mcp.tool(annotations=Write)
    async def edit_waypoints(
        entry_id: str,
        operations: Annotated[list[WaypointOperation], Field(min_length=1, max_length=256)],
    ) -> Result:
        """Move or add waypoints, set flags and add or remove symmetric links in one WAY v38 tile; ids stay stable, costs and buckets are rebuilt, and the result must reparse. Synthetic until a native trial."""

        def run():
            from .way import edit_waypoints as apply
            from .way import waypoint_summary

            app.config.require_development()
            data, raw = app.assets.read(entry_id, "asset_blob")
            applied = [op.model_dump(exclude_none=True) for op in operations]
            changed = apply(raw, applied)
            stored = app.assets.blob(
                changed,
                {
                    "format": "ddda_way_edit_v1",
                    "base_id": entry_id,
                    "base_sha256": data["sha256"],
                    "operations": applied,
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            )
            summary = waypoint_summary(changed)
            return {
                **stored,
                "nodes": summary["nodes"],
                "edges": summary["edges"],
                "refs": summary["refs"],
                "native_acceptance": "unverified",
                "limitations": "Nodes cannot be removed (neighbouring tiles reference them by index) "
                "and references into other tiles are not edited. Flag bit meanings are unknown. "
                "Engine pathfinding on an edited tile is unverified.",
            }

        return await app.invoke("edit_waypoints", run)

    @mcp.tool(annotations=Write)
    async def drape_waypoints(
        waypoint_entry_id: str,
        collision_entry_id: str,
        origin_x: Annotated[float | None, Field(ge=-10000000, le=10000000)] = None,
        origin_z: Annotated[float | None, Field(ge=-10000000, le=10000000)] = None,
        pick: Literal["nearest", "highest"] = "nearest",
        max_shift: Annotated[float | None, Field(ge=0, le=300000)] = None,
    ) -> Result:
        """Re-seat the nodes of a WAY v38 tile on an SBC collision surface after a terrain edit: every node over the surface takes its height, link costs are recomputed, ids/links/references stay. Nodes that would move more than max_shift are left alone (they usually stand on something the surface lacks). The collision's world origin comes from an open-world cell name (st100h_<m>m<n>n) unless origin_x/origin_z are given. Synthetic until a native trial."""

        def run():
            import re

            from .common import ToolFailure
            from .sbc import collision_triangles, collision_vertices, parse_sbc
            from .stage_scene import GRID_BASE, GRID_SCALE
            from .terrain import surface_query
            from .way import drape_waypoints as drape

            app.config.require_development()
            data, raw = app.assets.read(waypoint_entry_id, "asset_blob")
            collision_data, collision = app.assets.read(collision_entry_id, "asset_blob")
            if (origin_x is None) != (origin_z is None):
                raise ToolFailure("invalid_parameters", "Give both origin_x and origin_z or neither.")
            if origin_x is None:
                name = str((collision_data.get("entry") or {}).get("name", ""))
                match = re.search(r"st\d{3}[a-z]?_(\d{1,3})m(\d{1,3})n", name)
                if match is None:
                    raise ToolFailure(
                        "invalid_parameters", "The collision entry names no cell; give origin_x and origin_z."
                    )
                origin = (
                    GRID_SCALE * (int(match.group(2)) - GRID_BASE),
                    GRID_SCALE * (int(match.group(1)) - GRID_BASE),
                )
            else:
                origin = (origin_x, origin_z)
            model = parse_sbc(collision)
            query = surface_query(
                collision_vertices(collision, model),
                [t["indices"] for t in collision_triangles(collision, model)],
            )
            changed, stats = drape(raw, query, origin, pick, max_shift)
            stored = app.assets.blob(
                changed,
                {
                    "format": "ddda_way_drape_v1",
                    "base_id": waypoint_entry_id,
                    "base_sha256": data["sha256"],
                    "collision_entry": collision_entry_id,
                    "origin": list(origin),
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            )
            return {
                **stored,
                **stats,
                "origin": list(origin),
                "native_acceptance": "unverified",
                "limitations": "Only heights change. A waypoint tile overlaps several terrain cells, so "
                "drape it once per edited cell. Nodes are not added, removed or re-linked, so steep new "
                "slopes keep their old links.",
            }

        return await app.invoke("drape_waypoints", run)

    @mcp.tool(annotations=Write)
    async def export_model(
        entry_id: str,
        lod: Annotated[int | None, Field(ge=0, le=255)] = None,
    ) -> Result:
        """Convert a MOD v212 model's reviewed meshes into a private glTF 2.0 artifact (positions and triangles only)."""

        def run():
            from .mod_mesh import model_to_gltf

            app.config.require_development()
            data, raw = app.assets.read(entry_id, "asset_blob")
            gltf, primitives = model_to_gltf(raw, name=data.get("entry") or "model", lod_only=lod)
            stored = app.assets.blob(gltf, {"format": "gltf2_positions_v1", "source_entry": entry_id})
            return {
                **stored,
                "primitives": primitives,
                "limitations": "Positions and triangle indices only; no normals, UVs, materials, "
                "skinning or unreviewed vertex formats. Serialized geometry, not rendering evidence.",
            }

        return await app.invoke("export_model", run)

    @mcp.tool(annotations=Read)
    async def inspect_materials(entry_id: str, model_entry_id: str | None = None) -> Result:
        """List an MRL v32 material file's textures and which textures each material binds. With the matching MOD v212 model entry, materials are named and each mesh's material is listed, so a template_mesh with the wanted texture can be chosen for append_model_mesh_gltf or generate_terrain_model. Read only."""

        def run():
            from .mod_mesh import model_summary
            from .mrl import material_summary

            data, raw = app.assets.read(entry_id, "asset_blob")
            meshes = names = None
            if model_entry_id:
                _, model_raw = app.assets.read(model_entry_id, "asset_blob")
                summary = model_summary(model_raw)
                names = summary["materials"]
                meshes = [
                    {key: m[key] for key in ("mesh", "material", "format", "lod", "vertices")}
                    for m in summary["meshes"][:200]
                ]
            result = {"sha256": data["sha256"], **material_summary(raw, names)}
            if meshes is not None:
                result["meshes"] = meshes
            return result

        return await app.invoke("inspect_materials", run)

    @mcp.tool(annotations=Read)
    async def validate_stage_archive(archive_id: str, base_archive_id: str | None = None) -> Result:
        """Check a private stage archive offline: every MOD, SBC, NAV, LOT, GPL, WAY and stage XFS entry must parse and keep its internal references, and bounds are compared. With a base archive (given, or the one a repack recorded) it lists changed entries and marks findings the original already has. Structural evidence only."""

        def run():
            from .stage_check import validate
            from .stages import classify

            data, raw = app.assets.read(archive_id, "asset_archive")
            base_id = base_archive_id or data.get("base_id")
            base_raw = None
            if base_id:
                base_data, base_raw = app.assets.read(base_id, "asset_archive")
                if base_data.get("game_path") != data.get("game_path"):
                    from .common import ToolFailure

                    raise ToolFailure("asset_invalid", "Base archive belongs to a different game path.")
            relative = str(data.get("game_path", "")).removeprefix("nativePC/")
            row = classify(relative)
            cell_local = bool(row and row.get("cell_m") is not None)
            return {
                "archive_id": archive_id,
                "base_archive_id": base_id,
                "game_path": data.get("game_path"),
                **validate(raw, base_raw, cell_local),
            }

        return await app.invoke("validate_stage_archive", run)

    @mcp.tool(annotations=Read)
    async def inspect_layout_groups(
        entry_id: str,
        offset: Annotated[int, Field(ge=0, le=512)] = 0,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> Result:
        """Summarize a GPL layout-group file: group ids, priority, unit (enemy) kinds, layout ids and spawn/respawn conditions. Field-level detail is in inspect_game_parameters."""

        def run():
            from .gpl import group_overview

            data, raw = app.assets.read(entry_id, "asset_blob")
            return {"sha256": data["sha256"], **group_overview(raw, offset, limit)}

        return await app.invoke("inspect_layout_groups", run)

    @mcp.tool(annotations=Write)
    async def edit_layout_group_units(
        entry_id: str,
        operations: Annotated[list[UnitOperation], Field(min_length=1, max_length=50)],
    ) -> Result:
        """Set, add or remove the unit (enemy) kinds a GPL group lists; the file is re-spliced and must reparse exactly. Numeric conditions stay with edit_game_parameters."""

        def run():
            from .gpl import edit_units, group_overview

            app.config.require_development()
            data, raw = app.assets.read(entry_id, "asset_blob")
            changed, applied = edit_units(raw, [op.model_dump(exclude_none=True) for op in operations])
            stored = app.assets.blob(
                changed,
                {
                    "format": "ddda_gpl_units_v1",
                    "base_id": entry_id,
                    "base_sha256": data["sha256"],
                    "operations": applied,
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            )
            return {
                **stored,
                "operations": applied,
                "groups": group_overview(changed, 0, 1)["total"],
                "native_acceptance": "unverified",
                "limitations": "Structural edit of the unit-kind list only. Whether a stage can "
                "actually spawn a listed kind (model residency, layouts) needs a native trial.",
            }

        return await app.invoke("edit_layout_group_units", run)

    @mcp.tool(annotations=Write)
    async def export_stage_scene(stage: Annotated[int, Field(ge=0, le=999)]) -> Result:
        """Build a stage's placement scene (LOT records with provenance, grid cells, extents) into a private JSON artifact; scripts/stage_viewer.py renders the same scene."""

        def run():
            import json

            from .stage_scene import build_scene, scene_summary

            app.config.require_development()
            scene = build_scene(app.config, stage)
            stored = app.assets.blob(
                json.dumps(scene, ensure_ascii=False).encode(),
                {"format": "ddda_stage_scene_v1", "stage": stage},
            )
            return {**stored, "summary": scene_summary(scene), "limitations": scene["limitations"]}

        return await app.invoke("export_stage_scene", run)

    @mcp.tool(annotations=Write)
    async def edit_stage_layout(
        entry_id: str,
        operations: Annotated[list[LayoutOperation], Field(min_length=1, max_length=20)],
    ) -> Result:
        """Clone or remove reviewed LOT records without renumbering identities; field edits stay with edit_game_parameters."""
        return await app.invoke(
            "edit_stage_layout",
            app.stage_layouts.edit,
            entry_id,
            [op.model_dump(exclude_none=True) for op in operations],
        )
