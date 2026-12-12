"""Replace the ground of an existing stage in one reviewed step.

Copyright (c) 2026 Thingolus. MIT.

This is the route of docs/MAP_EDITOR.md, "A new place inside an existing
stage", as one operation on a stage's master archive: add a heightfield
mesh to the stage model in the material and vertex format of a chosen
mesh, remove the old ground meshes, cut old floor out of the chosen
collision files, add the new ground to them as a part in their floor
group, optionally regenerate the navmesh from the walkable floor, and
report the ground under every start position. Every step is one of the
reviewed writers (terrain_model, remove_static_mesh, cut_collision,
append_collision_part, navigation_from_collision); the result is private
repacked archives with offline check verdicts. Nothing is deployed, and
none of it has been observed in the running game.
"""

import math
import struct

from .common import ToolFailure

MOD_TYPE, SBC_TYPE, NAV_TYPE, LOT_TYPE, WAY_TYPE = 0x58A15856, 0x51FC779F, 0x4EF19843, 0x15302EF4, 0x5F36B659
STANDING = 100.0  # a placement within this height of removed ground counts as standing on it
LIMITS = (
    "The new ground is one mesh in the material and vertex format of template_mesh. Collision "
    "parts it adds use single-triangle faces and a generated tree; parts the cut touches are "
    "rebuilt the same way. With reseat_placements, layout placements in the master archive that "
    "stood on removed ground (a removed mesh or a cut collision triangle) follow the new ground; "
    "placements on anything kept, placements in other archives, enemy group areas, place areas, "
    "effects and sound zones are not moved. A regenerated navmesh has no off-mesh links or node attributes. Engine acceptance is "
    "unverified."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _tail(name):
    return name.replace("/", "\\").rsplit("\\", 1)[-1].lower()


def _base_of(assets, config, target, bases):
    if target in bases:
        return {"artifact_id": bases[target][0]}, bases[target][1]
    return assets.open(target), (config.game / target).read_bytes()


def _in_region(point, region):
    """A region is a vertical cylinder {x, z, radius} or a box {x_min, x_max, z_min, z_max}; min_y / max_y optional."""
    if "radius" in region:
        flat = math.hypot(point[0] - region["x"], point[2] - region["z"]) < region["radius"]
    else:
        flat = (
            region["x_min"] <= point[0] <= region["x_max"] and region["z_min"] <= point[2] <= region["z_max"]
        )
    return (
        flat
        and (region.get("min_y") is None or point[1] >= region["min_y"])
        and (region.get("max_y") is None or point[1] <= region["max_y"])
    )


def _check_regions(regions):
    if not isinstance(regions, list) or len(regions) > 16:
        invalid("Give at most 16 cut regions.")
    for region in regions:
        if not isinstance(region, dict):
            invalid("A cut region is an object.")
        keys = {"radius", "x", "z"} if "radius" in region else {"x_min", "x_max", "z_min", "z_max"}
        values = [region.get(k) for k in keys] + [
            region.get(k) for k in ("min_y", "max_y") if region.get(k) is not None
        ]
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values
        ):
            invalid("A cut region is {x, z, radius} or {x_min, x_max, z_min, z_max} with finite numbers.")
        if ("radius" in region and region["radius"] <= 0) or (
            "radius" not in region
            and (region["x_min"] >= region["x_max"] or region["z_min"] >= region["z_max"])
        ):
            invalid("A cut region needs a positive radius or a box with min below max.")


def _cutter(regions, touching, flags):
    def inside(point):
        return any(_in_region(point, region) for region in regions)

    def drop(_part, word, positions):
        if flags is not None and word not in flags:
            return False
        hits = [inside(p) for p in positions]
        return any(hits) if touching else all(hits)

    return drop


def replace_stage_ground(assets, config, stage, spec, base_archives=(), base_limit=16):
    """Build the candidate archives for new ground in `stage`; see the module docstring.

    spec: model (entry name or its last part), heights (rows of floats),
    size_x, size_z, origin [x, z], uv_repeat, template_mesh, remove_meshes
    (indices in the model as it is now; may include template_mesh, since the
    new mesh has taken its material and format by then), collision (entry names or last
    parts), cut_regions ([{x, z, radius} or {x_min, x_max, z_min, z_max}, each
    with optional min_y / max_y]), cut_touching, cut_walls (bool: cut triangles of every surface
    group in the regions, not only the walked-on floor; for ground whose old walls and cliffs go),
    floor_flag, navigation (bool; built from the first collision entry),
    edge_blend (distance: heights near the area's edge fade into the top of the
    removed meshes, or where those leave a hole into the floor of the first
    collision file, so the new ground meets what surrounds it),
    wall_inset, reseat_placements (bool), snap_start_points (bool: start positions
    over the new ground move onto it; entry points change game_main.arc),
    cell (open world only: "<m>m<n>n"; the cell archive is edited instead of a
    master archive, origin and cut regions stay in world coordinates and are
    moved into the cell's local space, and navigation is refused because the
    open world uses waypoints), drape_waypoints (open world: waypoint nodes
    over the new ground take its height; a node that would move more than
    waypoint_max_shift, default 500, is held, as on a bridge).
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import parse_mod
    from .mod_write import remove_static_mesh
    from .nav import navigation_from_collision, navigation_summary
    from .sbc import (
        _part_positions,
        append_collision_part,
        collision_summary,
        cut_collision,
        model_triangles,
        parse_sbc,
    )
    from .stage_check import candidate_bases, validate
    from .stage_scene import ground_heights, stage_archive_rows, stage_start_points
    from .terrain import _shift_layout, surface_query, terrain_model

    floor_flag = spec.get("floor_flag", 1)
    _check_regions(spec.get("cut_regions") or [])
    collision_names = [_tail(n) for n in spec.get("collision", [])]
    if not 1 <= len(collision_names) <= 4 or len(set(collision_names)) != len(collision_names):
        invalid("Name 1-4 distinct collision entries of the master archive.")
    remove = list(spec.get("remove_meshes") or [])
    if len(set(remove)) != len(remove) or not all(isinstance(m, int) and m >= 0 for m in remove):
        invalid("remove_meshes holds distinct mesh indices.")
    if spec.get("redraw_map"):
        from .map_tiles import KNOWN_CALIBRATIONS

        if spec.get("cell") or stage not in KNOWN_CALIBRATIONS:
            invalid(
                f"Stage {stage} has no measured map calibration (the open world has no map-screen tiles here); "
                "redraw_map_tiles takes one by hand."
            )
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    stage_rows = stage_archive_rows(config, stage)
    if any(row["cell_m"] is not None for _path, row in stage_rows):
        from .preview import parse_cell
        from .stage_scene import GRID_BASE, GRID_SCALE

        if spec.get("navigation"):
            invalid("The open world has waypoints, not navmeshes; re-seat them with drape_waypoints.")
        m, n = parse_cell(spec.get("cell"))
        masters = [
            path.relative_to(config.game).as_posix()
            for path, row in stage_rows
            if row["layer"] == "split" and (row["cell_m"], row["cell_n"]) == (m, n)
        ]
        dx, dz = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    else:
        m = n = None
        if spec.get("cell"):
            invalid("cell applies to the open world (stage 100) only.")
        if spec.get("drape_waypoints"):
            invalid("Waypoint tiles belong to the open world; interiors use a navmesh (navigation).")
        masters = [
            path.relative_to(config.game).as_posix() for path, row in stage_rows if row["layer"] == "master"
        ]
        dx = dz = 0.0

    def local_region(region):
        if "radius" in region:
            return {**region, "x": region["x"] - dx, "z": region["z"] - dz}
        return {
            **region,
            "x_min": region["x_min"] - dx,
            "x_max": region["x_max"] - dx,
            "z_min": region["z_min"] - dz,
            "z_max": region["z_max"] - dz,
        }

    cut_regions = [local_region(r) for r in spec.get("cut_regions") or []]
    wanted = _tail(spec["model"])
    target = row_of_model = None
    for candidate in masters:
        raw = bases[candidate][1] if candidate in bases else (config.game / candidate).read_bytes()
        found = [r for r in arc_table(raw) if r["type_hash"] == MOD_TYPE and _tail(r["name"]) == wanted]
        if found:
            if target is not None or len(found) > 1:
                invalid(f"More than one model of stage {stage} is called {wanted}.")
            target, row_of_model = candidate, found[0]
    if target is None:
        invalid(f"No model called {wanted} in the master archives of stage {stage}.")
    opened, base = _base_of(assets, config, target, bases)
    rows = arc_table(base)
    collisions = {}
    for name in collision_names:
        found = [r for r in rows if r["type_hash"] == SBC_TYPE and _tail(r["name"]) == name]
        if len(found) != 1:
            invalid(f"The master archive has no single collision entry called {name}.")
        collisions[name] = found[0]

    # Model: add the new ground while the template mesh still exists, then remove old meshes.
    donor = unpack_entry(base, row_of_model)
    removed_ground = []  # triangles (three positions) of everything taken away: meshes and cut collision
    before_meshes = parse_mod(donor)["mesh_count"]
    if any(m >= before_meshes for m in remove):
        invalid("remove_meshes must name existing meshes.")
    heights, blend_stats = spec["heights"], None
    width = spec.get("edge_blend") or 0.0
    if width:
        if not isinstance(width, (int, float)) or isinstance(width, bool) or not 0 < width <= 1e6:
            invalid("edge_blend is a distance in (0, 1,000,000].")
        if not remove:
            invalid("edge_blend fades into the surface of removed meshes; name them in remove_meshes.")
        old_vertices, old_triangles, _ = model_triangles(donor, meshes=set(remove))
        mesh_surface = surface_query(old_vertices, old_triangles) if old_triangles else (lambda x, z: [])
        # Meshes in formats the reader does not decode leave holes; the first collision file's
        # floor (in the floor group, upward facing) covers them.
        first = unpack_entry(base, collisions[collision_names[0]])
        floor_model = parse_sbc(first)
        floor_words = [
            struct.unpack_from("<I", first, floor_model["groups_off"] + 32 * g)[0]
            for g in range(floor_model["group_count"])
        ]
        floor = [
            positions
            for rows_ in _part_positions(first, floor_model).values()
            for positions, group in rows_
            if group is not None and group < len(floor_words) and floor_words[group] == floor_flag
        ]
        index_of, floor_vertices, floor_triangles = {}, [], []
        for positions in floor:
            corners = []
            for p in positions:
                if p not in index_of:
                    index_of[p] = len(floor_vertices)
                    floor_vertices.append(p)
                corners.append(index_of[p])
            floor_triangles.append(tuple(corners))
        floor_surface = (
            surface_query(floor_vertices, floor_triangles) if floor_triangles else (lambda x, z: [])
        )
        ground_cache, before = {}, {t: raw for t, (_id, raw) in bases.items()}

        def stage_ground(x, z):
            """Last resort: any collision surface of the stage there (neighbouring cells included)."""
            try:
                return ground_heights(config, stage, x + dx, z + dz, ground_cache, before)["heights"]
            except ToolFailure:
                return []

        heights, blend_stats = blend_edges(
            heights,
            spec["size_x"],
            spec["size_z"],
            (spec["origin"][0] - dx, spec["origin"][1] - dz),
            float(width),
            lambda x, z: mesh_surface(x, z) or floor_surface(x, z) or stage_ground(x, z),
        )
    # Two materials by slope (grass and rock): "auto" reads them from the model's material file.
    layers = None
    if spec.get("materials") == "auto":
        from .new_cells import grass_and_rock

        mrl_row = next(
            (
                r
                for r in arc_table(base)
                if r["type_hash"] == 0x2749C8A8 and r["name"] == row_of_model["name"]
            ),
            None,
        )
        layers = grass_and_rock(donor, unpack_entry(base, mrl_row) if mrl_row else None)
    elif isinstance(spec.get("materials"), dict):
        layers = (spec["materials"].get("gentle"), spec["materials"].get("steep"))
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in layers):
            invalid('materials is "auto" or {gentle: mesh, steep: mesh}.')
    elif spec.get("materials") is not None:
        invalid('materials is "auto" or {gentle: mesh, steep: mesh}.')
    borrowed = None
    if spec.get("ground_from"):
        # Grass and rock of another cell: its materials, and the textures they bind, come into this
        # cell's model, material file and archive (a sea cell has sand and nothing else).
        from .new_cells import borrow_ground, ground_donor

        mrl_row = next(
            (
                r
                for r in arc_table(base)
                if r["type_hash"] == 0x2749C8A8 and r["name"] == row_of_model["name"]
            ),
            None,
        )
        if stage != 100 or mrl_row is None or (spec["size_x"], spec["size_z"]) != (10000, 10000):
            invalid("ground_from applies to a whole open-world cell whose model has a material file.")
        old_mrl = unpack_entry(base, mrl_row)
        model, new_mrl, new_textures, parts = borrow_ground(
            donor,
            old_mrl,
            [r["name"] for r in arc_table(base) if r["type_hash"] == 0x241F5DEB],
            ground_donor(config, spec["ground_from"]),
            heights,
            spec.get("template_mesh"),
            spec.get("uv_repeat", 1.0),
            spec.get("slope", 0.6),
        )
        appended = len(parts)
        terrain_stats = {"appended": appended, "parts": parts, "ground_from": spec["ground_from"]}
        borrowed = (mrl_row["index"], new_mrl, new_textures)
    elif layers:
        from .terrain import terrain_model_layers

        model, terrain_stats = terrain_model_layers(
            donor,
            heights,
            spec["size_x"],
            spec["size_z"],
            (spec["origin"][0] - dx, spec["origin"][1] - dz),
            spec.get("uv_repeat", 1.0),
            layers[0],
            layers[1],
            spec.get("slope", 0.6),
            keep_original=True,
        )
        appended = terrain_stats["appended"]
    else:
        model, terrain_stats = terrain_model(
            donor,
            heights,
            spec["size_x"],
            spec["size_z"],
            (spec["origin"][0] - dx, spec["origin"][1] - dz),
            spec.get("uv_repeat", 1.0),
            spec.get("template_mesh"),
            keep_meshes=True,
        )
        appended = 1
    for mesh in sorted(remove, reverse=True):
        model = remove_static_mesh(model, mesh)
    after_meshes = parse_mod(model)["mesh_count"]
    new_meshes = list(range(after_meshes - appended, after_meshes))
    new_mesh = new_meshes[-1]
    if remove and spec.get("reseat_placements"):
        old_vertices, old_triangles, _ = model_triangles(donor, meshes=set(remove))
        removed_ground += [tuple(old_vertices[i] for i in tri) for tri in old_triangles]
    vertices, triangles, weld_stats = model_triangles(model, meshes=new_meshes)
    world = [(x + dx, y, z + dz) for x, y, z in vertices]  # placements and start positions are in world space

    # Collision: add the new ground to the floor group, then cut the old floor out of the other parts
    # (in that order, so a file that is nothing but floor never has to become empty in between).
    replaced = {row_of_model["index"]: (model, "ddda_mod_0212_terrain_v1")}
    if borrowed:
        replaced[borrowed[0]] = (borrowed[1], "ddda_hosted_materials_v1")
    collision_report, physics = [], None
    for name in collision_names:
        raw = unpack_entry(base, collisions[name])
        model_info = parse_sbc(raw)
        ground_part_id = model_info["parts"][0]["group"]
        new_part_index = model_info["part_count"]
        words = [
            struct.unpack_from("<I", raw, model_info["groups_off"] + 32 * g)[0]
            for g in range(model_info["group_count"])
        ]
        if floor_flag not in words and spec.get("cut_walls"):
            # A sea cell's file has a water sheet and no floor group. With every old triangle of the
            # cell going anyway, the file is written fresh: the new ground alone, as floor.
            from .sbc import build_sbc

            raw = build_sbc(vertices, triangles, group_flags=floor_flag, group_id=ground_part_id)
            replaced[collisions[name]["index"]] = (raw, "ddda_collision_new_ground_v1")
            physics = raw if physics is None else physics
            collision_report.append(
                {
                    "entry": name,
                    "cut": {
                        "removed_triangles": sum(
                            p["triangles"]
                            for p in collision_summary(unpack_entry(base, collisions[name]))["parts"]
                        )
                    },
                    "new_part": collision_summary(raw)["parts"][-1],
                    "rewritten": "the file had no floor group; it now holds the new ground only",
                }
            )
            continue
        if floor_flag not in words:
            invalid(f"Collision {name} has no surface group with flag word {floor_flag:#x}.")
        raw = append_collision_part(
            raw, vertices, triangles, group_index=words.index(floor_flag), part_group_id=ground_part_id
        )
        new_part = collision_summary(raw)["parts"][-1]
        cut_stats = None
        if cut_regions:
            choose = _cutter(
                cut_regions, spec.get("cut_touching", False), None if spec.get("cut_walls") else {floor_flag}
            )

            def drop(part, word, positions, choose=choose, keep=new_part_index):
                if part != keep and choose(part, word, positions):
                    removed_ground.append(tuple(positions))
                    return True
                return False

            try:
                raw, cut_stats = cut_collision(raw, drop)
            except ToolFailure as exc:
                if exc.code != "collision_unsupported":
                    raise
                cut_stats = {"removed_triangles": 0}
        replaced[collisions[name]["index"]] = (raw, "ddda_collision_new_ground_v1")
        physics = raw if physics is None else physics
        if cut_stats and cut_stats.get("removed_triangles"):
            # Rebuilt parts move to the end, so find the new part again in the file as written.
            after = [
                p
                for p in collision_summary(raw)["parts"]
                if p["triangles"] == new_part["triangles"]
                and p["group"] == new_part["group"]
                and p["box_min"] == new_part["box_min"]
            ]
            new_part = after[-1] if after else new_part
        collision_report.append({"entry": name, "cut": cut_stats, "new_part": new_part})

    placements, layout_archives = None, []

    def in_footprint(cell_m, cell_n, margin=1):
        """Whether an open-world cell (or waypoint tile) is within `margin` of the new ground's cells."""
        from .stage_scene import GRID_BASE, GRID_SCALE

        x0w, z0w = spec["origin"]
        n_lo, n_hi = (
            int((x0w // GRID_SCALE) + GRID_BASE),
            int(((x0w + spec["size_x"]) // GRID_SCALE) + GRID_BASE),
        )
        m_lo, m_hi = (
            int((z0w // GRID_SCALE) + GRID_BASE),
            int(((z0w + spec["size_z"]) // GRID_SCALE) + GRID_BASE),
        )
        return m_lo - margin <= cell_m <= m_hi + margin and n_lo - margin <= cell_n <= n_hi + margin

    if spec.get("reseat_placements"):
        surface = surface_query(world, triangles)
        index_of, old_vertices, old_triangles = {}, [], []
        for tri in removed_ground:
            corners = []
            for p in ((x + dx, y, z + dz) for x, y, z in tri):
                if p not in index_of:
                    index_of[p] = len(old_vertices)
                    old_vertices.append(p)
                corners.append(index_of[p])
            old_triangles.append(tuple(corners))
        old_surface = surface_query(old_vertices, old_triangles) if old_triangles else (lambda x, z: [])

        def follow(x, y, z):
            """Height change for a placement that stood on removed ground; 0 for anything else."""
            new = surface(x, z)
            old = old_surface(x, z)
            if not new or not old:
                return 0.0
            under = min(old, key=lambda h: abs(h - y))
            if abs(y - under) > STANDING:
                return 0.0
            return max(new) - under

        placements = {
            "entries": [],
            "moved": 0,
            "largest_shift": 0.0,
            "not_readable": [],
            "archives": [target],
        }

        def reseat(archive_rows, archive_base, changes):
            for row in archive_rows:
                if row["type_hash"] != LOT_TYPE:
                    continue
                try:
                    shifted, stats = _shift_layout(unpack_entry(archive_base, row), follow)
                except ToolFailure as exc:
                    placements["not_readable"].append({"entry": row["name"], "reason": str(exc)[:120]})
                    continue
                if stats["moved"]:
                    changes[row["index"]] = (shifted, "ddda_layout_reseated_v1")
                    placements["entries"].append({"entry": row["name"], **stats})
                    placements["moved"] += stats["moved"]
                    placements["largest_shift"] = max(placements["largest_shift"], stats["largest_shift"])

        reseat(rows, base, replaced)
        # In the open world each cell's placements sit in their own layout archive (lot/..._lot.arc).
        for path, lot_row in stage_rows:
            if m is None or lot_row["layer"] != "lot" or lot_row["cell_m"] is None:
                continue
            if not in_footprint(lot_row["cell_m"], lot_row["cell_n"]):
                continue
            lot_target = path.relative_to(config.game).as_posix()
            lot_opened, lot_base = _base_of(assets, config, lot_target, bases)
            changes = {}
            reseat(arc_table(lot_base), lot_base, changes)
            placements["archives"].append(lot_target)
            if changes:
                layout_archives.append((lot_target, lot_opened, lot_base, changes))

    built = {}

    def repack(archive_target, opened_archive, archive_raw, changes):
        replacements = []
        for index, (payload, label) in sorted(changes.items()):
            extracted = assets.extract(opened_archive["artifact_id"], index)
            blob = assets.blob(payload, {"format": label, "source_entry": extracted["artifact_id"]})
            replacements.append(
                {
                    "index": index,
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": extracted["content_sha256"],
                }
            )
        repacked = assets.repack(opened_archive["artifact_id"], replacements)
        meta, packed = assets.read(repacked["artifact_id"], "asset_archive")
        if archive_target == target and borrowed and borrowed[2]:
            # the brought materials' textures go in front, as shipped archives order them
            from .new_cells import build_archive, packed_of

            kept = [
                (r["name"], r["type_hash"], unpack_entry(packed, r), r["quality"], packed_of(packed, r))
                for r in arc_table(packed)
            ]
            packed = build_archive(list(borrowed[2]) + kept)
            repacked = assets.blob(
                packed,
                {
                    "game_path": archive_target,
                    "entries": arc_table(packed),
                    "base_id": repacked["artifact_id"],
                    "base_sha256": meta["sha256"],
                    "changes": [],
                },
                "asset_archive",
            )
        # Cell archives hold cell-local geometry; the check must compare placements in that space.
        check = validate(
            packed, (config.game / archive_target).read_bytes(), cell_local="/split/" in archive_target
        )
        built[archive_target] = packed
        return {
            "target": archive_target,
            "repacked_archive_id": repacked["artifact_id"],
            "continued_from": bases[archive_target][0] if archive_target in bases else None,
            "entries_changed": len(changes),
            "verdict": check["verdict"],
            "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        }

    archives = [repack(target, opened, base, replaced)]
    for lot_target, lot_opened, lot_base, changes in layout_archives:
        archives.append(repack(lot_target, lot_opened, lot_base, changes))
    navigation = None
    if spec.get("navigation"):
        nav_target = target[: -len(".arc")] + "_nav.arc"
        if not (config.game / nav_target).is_file():
            invalid(f"Stage {stage} has no navigation archive next to {target}.")
        nav_opened, nav_base = _base_of(assets, config, nav_target, bases)
        nav_rows = [r for r in arc_table(nav_base) if r["type_hash"] == NAV_TYPE]
        if len(nav_rows) != 1:
            invalid("The navigation archive does not hold exactly one navmesh.")
        nav_raw, nav_stats = navigation_from_collision(
            physics, group_flags=[floor_flag], wall_inset=spec.get("wall_inset", 0.0)
        )
        navigation = {
            "entry": nav_rows[0]["name"],
            "stats": nav_stats,
            "shipped": {
                k: navigation_summary(unpack_entry(nav_base, nav_rows[0]))[k]
                for k in ("vertices", "nodes", "links")
            },
            "generated": {k: navigation_summary(nav_raw)[k] for k in ("vertices", "nodes", "links")},
        }
        archives.append(
            repack(
                nav_target,
                nav_opened,
                nav_base,
                {nav_rows[0]["index"]: (nav_raw, "ddda_generated_navigation_v1")},
            )
        )

    # Interiors with a measured map calibration: draw the new ground on the map-screen tiles.
    map_tiles = None
    if spec.get("redraw_map"):
        from .map_tiles import redraw_map_tiles

        drawn = redraw_map_tiles(
            config, assets, stage, archives[0]["repacked_archive_id"], wanted, new_meshes, bases=bases
        )
        map_tiles = drawn["tiles"]
        for tile in map_tiles:
            archives.append(
                {
                    "target": tile["target"],
                    "repacked_archive_id": tile["repacked_archive_id"],
                    "continued_from": tile["continued_from"],
                    "entries_changed": 1,
                    "verdict": tile["verdict"],
                    "new_findings": tile["new_findings"],
                }
            )

    # Open world: AI waypoints over the new ground take its height.
    waypoints = None
    if spec.get("drape_waypoints"):
        from .way import drape_waypoints as drape

        max_shift = spec.get("waypoint_max_shift", 500.0)
        on_new_ground = surface_query(world, triangles)
        waypoints = []
        for path, row in stage_rows:
            # Waypoint tiles use another grid than terrain cells; nodes off the new ground are untouched.
            if row["layer"] != "split_way" or row["cell_m"] is None:
                continue
            if not in_footprint(row["cell_m"], row["cell_n"], margin=2):
                continue
            way_target = path.relative_to(config.game).as_posix()
            way_opened, way_base = _base_of(assets, config, way_target, bases)
            changes = {}
            for way_row in arc_table(way_base):
                if way_row["type_hash"] != WAY_TYPE:
                    continue
                draped, stats = drape(
                    unpack_entry(way_base, way_row), on_new_ground, (0.0, 0.0), "nearest", max_shift
                )
                if stats["moved"]:
                    changes[way_row["index"]] = (draped, "ddda_way_draped_v1")
                    waypoints.append({"archive": way_target, "entry": way_row["name"], **stats})
            if changes:
                archives.append(repack(way_target, way_opened, way_base, changes))

    # Start positions over the new ground move onto it (entry points live in game_main.arc).
    overrides = {t: raw for t, (_id, raw) in bases.items()} | built
    snapped = None
    if spec.get("snap_start_points"):
        from .start_points import edit_start_points

        new_surface = surface_query(world, triangles)
        edits = []
        for point in stage_start_points(config, stage, overrides):
            if not point["used"]:
                continue
            x, y, z = point["position"]
            heights = new_surface(x, z)
            if heights and abs(max(heights) - y) > 1.0:
                edits.append(
                    {
                        "role": point["role"],
                        "record": point["record"],
                        "expected_position": list(point["position"]),
                        "position": [x, max(heights), z],
                        "snap_to_ground": True,
                    }
                )
        if edits:
            ours = {a["target"]: a["repacked_archive_id"] for a in archives}
            pairs = list(ours.items()) + [(t, i) for t, (i, _raw) in bases.items() if t not in ours]
            snapped = edit_start_points(assets, config, stage, edits, pairs, base_limit)
            by_target = {a["target"]: a for a in archives}
            for moved in snapped["archives"]:
                by_target[moved["target"]] = {
                    "target": moved["target"],
                    "repacked_archive_id": moved["repacked_archive_id"],
                    "continued_from": moved["continued_from"],
                    "entries_changed": len(moved["changed"])
                    + by_target.get(moved["target"], {}).get("entries_changed", 0),
                    "verdict": moved["verdict"],
                    "new_findings": moved["new_findings"],
                }
                _, overrides[moved["target"]] = assets.read(moved["repacked_archive_id"], "asset_archive")
            archives = list(by_target.values())
            snapped = {"points": snapped["points"], "warnings": snapped["warnings"]}

    # Ground under the stage's start positions, read from the new archives. In the open world only
    # the positions over the new ground are reported: the stage has hundreds elsewhere.
    x0, z0 = spec["origin"]
    starts, warnings, cache = [], [], {}
    for point in stage_start_points(config, stage, overrides):
        if not point["used"]:
            continue
        x, y, z = point["position"]
        if m is not None and not (x0 <= x <= x0 + spec["size_x"] and z0 <= z <= z0 + spec["size_z"]):
            continue
        try:
            heights = ground_heights(config, stage, x, z, cache, overrides)["heights"]
        except ToolFailure:
            heights = []
        gap = min((abs(h - y) for h in heights), default=None)
        starts.append(
            {
                "role": point["role"],
                "record": point["record"],
                "position": point["position"],
                "ground": heights[:8],
            }
        )
        if gap is None or gap > 50:
            warnings.append(
                f"The {point['role']} position {point['record']} has no ground within 50 units "
                "(move it with edit_start_points or shape the heightmap there)."
            )
    return {
        "stage": stage,
        "model": {
            "entry": row_of_model["name"],
            "meshes": [before_meshes, after_meshes],
            "new_mesh": new_mesh,
            "new_meshes": new_meshes,
            "removed_meshes": sorted(remove),
            "terrain": terrain_stats,
            "edge_blend": blend_stats,
            "collision_triangles": weld_stats.get("triangles", len(triangles)),
        },
        "collision": collision_report,
        "placements": placements,
        "start_points_moved": snapped,
        "waypoints": waypoints,
        "map_tiles": map_tiles,
        "navigation": navigation,
        "archives": archives,
        "start_positions": starts,
        "warnings": warnings,
        "next_step": "Check with scripts/stage_profile.py check, giving every archive as a "
        "--target <target> --asset <repacked_archive_id> pair; apply them together.",
        "limitations": LIMITS,
        "native_acceptance": "unverified",
    }


def blend_edges(heights, size_x, size_z, origin, width, old_surface):
    """Fade heights near the area's edge into the old surface; returns (heights, stats).

    A grid point at distance d from the nearest edge of the rectangle takes
    old + (new - old) * s, where s rises smoothly from 0 at the edge to 1 at
    `width`. Points with no old surface under them keep their height (a border point takes the
    old surface just inside the border when there is none on it). The
    old surface gives the heights under a point (local coordinates); where
    there are several, the one nearest the new height is used.
    """
    from .terrain import check_heights

    heights = [list(row) for row in check_heights(heights)]
    rows, cols = len(heights), len(heights[0])
    blended = missing = 0
    largest = 0.0
    for row in range(rows):
        for col in range(cols):
            fx, fz = col / (cols - 1), row / (rows - 1)
            edge = min(fx * size_x, (1 - fx) * size_x, fz * size_z, (1 - fz) * size_z)
            if edge >= width:
                continue
            under = old_surface(origin[0] + fx * size_x, origin[1] + fz * size_z)
            if not under and edge == 0:
                # A point on the rectangle's border belongs to the cell beyond it. Where that cell
                # has no ground (an empty cell beside an island), the old surface just inside the
                # border stands in, or the border row would stay up as a rim (NC89).
                inset = 1.0
                under = old_surface(
                    origin[0] + min(max(fx * size_x, inset), size_x - inset),
                    origin[1] + min(max(fz * size_z, inset), size_z - inset),
                )
            if not under:
                missing += 1
                continue
            t = edge / width
            s = t * t * (3 - 2 * t)
            base = min(under, key=lambda h, now=heights[row][col]: abs(h - now))  # nearest old layer
            new = base + (heights[row][col] - base) * s
            largest = max(largest, abs(new - heights[row][col]))
            heights[row][col] = new
            blended += 1
    return heights, {"blended_points": blended, "no_old_surface": missing, "largest_change": largest}


def ground_options(config, stage, cell=None):
    """What replace_stage_ground can work with in a stage (or one open-world cell): models, meshes, collision."""
    from .assets import arc_table, unpack_entry
    from .map_tiles import KNOWN_CALIBRATIONS
    from .mod_mesh import model_summary
    from .mod_write import WRITABLE
    from .sbc import collision_summary
    from .stage_scene import stage_archive_rows, stage_start_points

    models, collisions = [], []
    navigation = False
    rows = stage_archive_rows(config, stage)
    open_world = any(row["cell_m"] is not None for _path, row in rows)
    if open_world:
        from .preview import parse_cell

        wanted = parse_cell(cell)
    elif cell:
        invalid("cell applies to the open world (stage 100) only.")
    for path, row in rows:
        if open_world:
            if row["layer"] != "split" or (row["cell_m"], row["cell_n"]) != wanted:
                continue
        elif row["layer"] != "master":
            continue
        relative = path.relative_to(config.game).as_posix()
        raw = path.read_bytes()
        for entry in arc_table(raw):
            if entry["type_hash"] == MOD_TYPE:
                if open_world and _tail(entry["name"]) != f"st100_{wanted[0]}m{wanted[1]}n":
                    continue  # water and other models in a cell archive use another space
                try:
                    summary = model_summary(unpack_entry(raw, entry))
                except ToolFailure:
                    continue
                models.append(
                    {
                        "archive": relative,
                        "name": _tail(entry["name"]),
                        "meshes": [
                            {
                                "mesh": m["mesh"],
                                "vertices": m["vertices"],
                                "format": m["format"],
                                "writable": WRITABLE.get(int(m["format"], 16)) == m["stride"],
                                "material": m["material"],
                            }
                            for m in summary["meshes"]
                        ],
                        "box_min": summary["box_min"],
                        "box_max": summary["box_max"],
                    }
                )
            elif entry["type_hash"] == SBC_TYPE:
                try:
                    summary = collision_summary(unpack_entry(raw, entry))
                except ToolFailure:
                    continue
                collisions.append(
                    {
                        "archive": relative,
                        "name": _tail(entry["name"]),
                        "triangles": sum(g["triangles"] for g in summary["groups"]),
                        "groups": summary["groups"],
                    }
                )
        nav_path = path.with_name(path.stem + "_nav.arc")
        if nav_path.is_file():
            navigation = sum(1 for r in arc_table(nav_path.read_bytes()) if r["type_hash"] == NAV_TYPE) == 1
    if open_world and not models:
        raise ToolFailure("stage_not_found", f"No archive for cell {cell}.")
    return {
        "stage": stage,
        "cell": cell if open_world else None,
        "map_calibrated": not open_world and stage in KNOWN_CALIBRATIONS,
        "models": models,
        "collision": collisions,
        "navigation_archive": navigation and not open_world,
        "start_positions": [
            {"role": p["role"], "record": p["record"], "position": p["position"]}
            for p in stage_start_points(config, stage)
            if p["used"]
        ],
    }


CANDIDATE_FORMAT = "ddda_candidate_v1"


def candidate_record_path(folder, name):
    """Path for a new candidate_<name>.json; refuses bad, built-in and already used names."""
    from .terrain import RECORD_NAME, RESERVED_RECORDS

    if not isinstance(name, str) or RECORD_NAME.fullmatch(name) is None or name.upper() in RESERVED_RECORDS:
        invalid("Candidate names are 1-24 letters, digits or underscores and not a built-in candidate key.")
    target = folder / f"candidate_{name}.json"
    if target.exists() or (folder / f"sculpt_{name}.json").exists():
        invalid(f"A candidate named {name} already exists.")
    return target


def save_candidate_record(folder, name, report, edit):
    """Store a result as candidate_<name>.json so the trial scripts can take --candidate <name>."""
    import json

    target = candidate_record_path(folder, name)
    # loose files (area textures for new land) carry no archive verdict; the offline check covers them
    if any(
        (
            a.get("verdict") != "clean"
            # notes of severity info (placements beyond a host cell's collision) do not block saving
            or any(
                not isinstance(f, dict) or f.get("severity") != "info" for f in a.get("new_findings") or []
            )
        )
        and not (a.get("loose") and "verdict" not in a)
        for a in report["archives"]
    ):
        invalid("Only results whose archives all validate clean are saved as candidates.")
    folder.mkdir(parents=True, exist_ok=True)
    record = {
        "format": CANDIDATE_FORMAT,
        "stage": report["stage"],
        "edit": edit,
        "archives": [{"target": a["target"], "asset": a["repacked_archive_id"]} for a in report["archives"]],
        "native_acceptance": "unverified",
    }
    target.write_text(json.dumps(record, indent=1), encoding="utf-8")
    return target


CELL_SIDE = 65


def _bilinear(heights, fx, fz):
    rows, cols = len(heights), len(heights[0])
    x, z = fx * (cols - 1), fz * (rows - 1)
    c0, r0 = min(int(x), cols - 2), min(int(z), rows - 2)
    tx, tz = x - c0, z - r0
    top = heights[r0][c0] * (1 - tx) + heights[r0][c0 + 1] * tx
    bottom = heights[r0 + 1][c0] * (1 - tx) + heights[r0 + 1][c0 + 1] * tx
    return top * (1 - tz) + bottom * tz


def replace_world_region(assets, config, spec):
    """Replace the terrain of a block of open-world cells from one heights grid.

    spec: m_range [first, last], n_range [first, last] (cells, inclusive; at most 4 by 4), heights
    (rows of absolute heights spanning the whole block, row 0 at the lowest z), edge_blend (distance
    over which the block's outer border fades into the surrounding ground), uv_repeat (per cell),
    drape_waypoints, reseat_placements, snap_start_points, cut_walls (for cells that are scenery: every
    old collision triangle inside or reaching into a cell is cut, walls and cliffs too, and the cell's
    second collision file gets the new ground as well). Every cell's terrain model meshes are
    replaced by a 65 by 65 heightfield sampled from the grid (shared borders are sampled at the same
    points, so neighbouring new cells meet exactly), its walked-on floor collision is cut and the
    new terrain added, keeping walls; archives several cells touch (waypoint tiles, layout
    archives, game_main.arc) are chained from cell to cell.
    """
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .terrain import check_heights

    try:
        (m0, m1), (n0, n1) = (int(v) for v in spec["m_range"]), (int(v) for v in spec["n_range"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolFailure("invalid_parameters", "Give m_range and n_range as [first, last].") from exc
    if not (0 <= m0 <= m1 <= 99 and 0 <= n0 <= n1 <= 99 and m1 - m0 < 4 and n1 - n0 < 4):
        invalid("A region is at most 4 by 4 cells, each range [first, last] within 0..99.")
    heights = check_heights(spec.get("heights"))
    x0, z0 = GRID_SCALE * (n0 - GRID_BASE), GRID_SCALE * (m0 - GRID_BASE)
    size_x, size_z = GRID_SCALE * (n1 - n0 + 1), GRID_SCALE * (m1 - m0 + 1)
    blend = spec.get("edge_blend") or 0.0
    blend_stats = None
    if blend:
        if not isinstance(blend, (int, float)) or isinstance(blend, bool) or not 0 < blend <= GRID_SCALE:
            invalid("edge_blend is a distance in (0, 10,000].")
        cache = {}
        # With cut_walls the block's own collision goes, so what the border must meet is the
        # collision of the cells around it, which reaches a little way in.
        block = (
            {(m, n) for m in range(m0, m1 + 1) for n in range(n0, n1 + 1)} if spec.get("cut_walls") else None
        )

        def old_ground(x, z):
            try:
                if block:
                    around = ground_heights(config, 100, x, z, cache, None, block)["heights"]
                    if around:
                        return around
                return ground_heights(config, 100, x, z, cache)["heights"]
            except ToolFailure:
                return []

        # Blend at the resolution the cells are built at (65 points a cell side), so the border
        # follows the old ground between the points of a coarser grid too.
        fine_c, fine_r = (CELL_SIDE - 1) * (n1 - n0 + 1) + 1, (CELL_SIDE - 1) * (m1 - m0 + 1) + 1
        if (len(heights[0]) < fine_c or len(heights) < fine_r) and max(fine_c, fine_r) <= 255:
            heights = [
                [_bilinear(heights, c / (fine_c - 1), r / (fine_r - 1)) for c in range(fine_c)]
                for r in range(fine_r)
            ]
        heights, blend_stats = blend_edges(heights, size_x, size_z, (x0, z0), float(blend), old_ground)
    chain, cells = {}, []
    for m in range(m0, m1 + 1):
        for n in range(n0, n1 + 1):
            cell = f"{m}m{n}n"
            path = config.game / "nativePC" / "rom" / "stage" / "stage100" / "split"
            candidates = list(path.rglob(f"st100_{cell}.arc"))
            if len(candidates) != 1:
                cells.append({"cell": cell, "skipped": "no cell archive"})
                continue
            options = ground_options(config, 100, cell)
            model = next((mm for mm in options["models"] if mm["name"] == f"st100_{cell}"), None)
            if model is None or not any(mesh["writable"] for mesh in model["meshes"]):
                cells.append({"cell": cell, "skipped": "no terrain model in a writable format"})
                continue
            fx0, fz0 = (n - n0) / (n1 - n0 + 1), (m - m0) / (m1 - m0 + 1)
            fx1, fz1 = (n - n0 + 1) / (n1 - n0 + 1), (m - m0 + 1) / (m1 - m0 + 1)
            grid = [
                [
                    _bilinear(
                        heights,
                        fx0 + (fx1 - fx0) * c / (CELL_SIDE - 1),
                        fz0 + (fz1 - fz0) * r / (CELL_SIDE - 1),
                    )
                    for c in range(CELL_SIDE)
                ]
                for r in range(CELL_SIDE)
            ]
            cx, cz = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
            report = replace_stage_ground(
                assets,
                config,
                100,
                {
                    "model": f"st100_{cell}",
                    "heights": grid,
                    "size_x": GRID_SCALE,
                    "size_z": GRID_SCALE,
                    "origin": [cx, cz],
                    "uv_repeat": spec.get("uv_repeat", 1.0),
                    "materials": spec.get("materials"),
                    "ground_from": spec.get("ground_from"),
                    "slope": spec.get("slope", 0.6),
                    "template_mesh": next(mesh["mesh"] for mesh in model["meshes"] if mesh["writable"]),
                    "remove_meshes": [mesh["mesh"] for mesh in model["meshes"]],
                    "collision": [f"st100h_{cell}_mrg00"]
                    + (
                        [f"st100e_{cell}_mrg00"]
                        if spec.get("cut_walls")
                        and any(cc["name"] == f"st100e_{cell}_mrg00" for cc in options["collision"])
                        else []
                    ),
                    # Exactly the cell: floor triangles of the collision file that lie outside it stay.
                    "cut_regions": [
                        {"x_min": cx, "x_max": cx + GRID_SCALE, "z_min": cz, "z_max": cz + GRID_SCALE}
                    ],
                    "cut_walls": bool(spec.get("cut_walls")),
                    "cut_touching": bool(spec.get("cut_walls")),
                    "drape_waypoints": bool(spec.get("drape_waypoints")),
                    "reseat_placements": bool(spec.get("reseat_placements")),
                    "snap_start_points": bool(spec.get("snap_start_points")),
                    "cell": cell,
                },
                [(target, archive["repacked_archive_id"]) for target, archive in chain.items()],
                base_limit=256,
            )
            for archive in report["archives"]:
                # Rebuilt cell archives go into the chain too, so later cells read their new collision.
                chain[archive["target"]] = archive  # with its own check result
            cells.append(
                {
                    "cell": cell,
                    "archive": report["archives"][0],
                    "meshes": report["model"]["meshes"],
                    "cut": report["collision"][0]["cut"],
                    "waypoints_moved": sum(w["moved"] for w in report["waypoints"] or []),
                    "placements_moved": (report["placements"] or {}).get("moved", 0),
                    "warnings": report["warnings"],
                }
            )
    built = [c for c in cells if "archive" in c]
    if not built:
        raise ToolFailure("invalid_parameters", "No cell of the region could be rebuilt.")
    done = {c["cell"] for c in built}
    warnings = []
    for c in cells:
        if "skipped" not in c:
            continue
        m, n = (int(v) for v in c["cell"][:-1].split("m"))
        if any(f"{m + dm}m{n + dn}n" in done for dm, dn in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            warnings.append(
                f"Cell {c['cell']} was skipped ({c['skipped']}); its rebuilt neighbours meet its old ground without blending."
            )
    archives = [archive for _target, archive in sorted(chain.items())]
    return {
        "region": {"m": [m0, m1], "n": [n0, n1], "origin": [x0, z0], "size": [size_x, size_z]},
        "edge_blend": blend_stats,
        "cells": cells,
        "warnings": warnings,
        "archives": archives,
        "next_step": "Check every archive together with scripts/stage_profile.py check (one --target/--asset pair "
        "each) or save them as one candidate; apply them together.",
        "limitations": "Each cell's terrain becomes one heightfield mesh in the material of its first writable mesh "
        "(water, cliff and overhang meshes of the cell model go with it); walls and barriers of the walked-on "
        "collision stay, the second collision file and far-distance models are not changed. Engine acceptance "
        "is unverified.",
        "native_acceptance": "unverified",
    }


def region_heights(config, m_range, n_range, hills=(), side=33):
    """A heights grid over a block of cells: the current ground (top collision surface) plus round hills.

    hills: [{x, z, height, radius}] in world coordinates; each adds height * (1 + cos(pi d / r)) / 2.
    Points with no ground under them take the nearest row's value.
    """
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights

    (m0, m1), (n0, n1) = m_range, n_range
    if not (2 <= side <= 129) or len(hills) > 464:
        invalid("Use 2-129 grid points per side and at most 464 hills.")
    for hill in hills:
        values = [hill.get(k) for k in ("x", "z", "height", "radius")]
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values
        ):
            invalid("A hill is {x, z, height, radius} with finite numbers.")
        if hill["radius"] <= 0 or abs(hill["height"]) > 100000:
            invalid("A hill needs a positive radius and a height within 100,000.")
    x0, z0 = GRID_SCALE * (n0 - GRID_BASE), GRID_SCALE * (m0 - GRID_BASE)
    size_x, size_z = GRID_SCALE * (n1 - n0 + 1), GRID_SCALE * (m1 - m0 + 1)
    cache, rows, missing = {}, [], 0
    for r in range(side):
        z = z0 + size_z * r / (side - 1)
        line = []
        for c in range(side):
            x = x0 + size_x * c / (side - 1)
            try:
                found = ground_heights(config, 100, x, z, cache)["heights"]
            except ToolFailure:
                found = []
            if found:
                base = max(found)
            else:
                missing += 1
                base = line[-1] if line else (rows[-1][c] if rows else None)
            line.append(base)
        rows.append(line)
    flat = [v for line in rows for v in line if v is not None]
    if not flat:
        raise ToolFailure("invalid_parameters", "No ground found anywhere in that block.")
    fill = sum(flat) / len(flat)
    grid = [[fill if v is None else v for v in line] for line in rows]
    for r in range(side):
        z = z0 + size_z * r / (side - 1)
        for c in range(side):
            x = x0 + size_x * c / (side - 1)
            for hill in hills:
                d = math.hypot(x - hill["x"], z - hill["z"])
                if d < hill["radius"]:
                    grid[r][c] += hill["height"] * (0.5 + 0.5 * math.cos(math.pi * d / hill["radius"]))
    return grid, {"points": side * side, "no_ground": missing}
