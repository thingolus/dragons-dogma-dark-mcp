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

MOD_TYPE, SBC_TYPE, NAV_TYPE, LOT_TYPE = 0x58A15856, 0x51FC779F, 0x4EF19843, 0x15302EF4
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


def _cutter(regions, touching, flags):
    def inside(point):
        for region in regions:
            if (
                math.hypot(point[0] - region["x"], point[2] - region["z"]) < region["radius"]
                and (region.get("min_y") is None or point[1] >= region["min_y"])
                and (region.get("max_y") is None or point[1] <= region["max_y"])
            ):
                return True
        return False

    def drop(_part, word, positions):
        if word not in flags:
            return False
        hits = [inside(p) for p in positions]
        return any(hits) if touching else all(hits)

    return drop


def replace_stage_ground(assets, config, stage, spec, base_archives=()):
    """Build the candidate archives for new ground in `stage`; see the module docstring.

    spec: model (entry name or its last part), heights (rows of floats),
    size_x, size_z, origin [x, z], uv_repeat, template_mesh, remove_meshes
    (indices in the model as it is now; may include template_mesh, since the
    new mesh has taken its material and format by then), collision (entry names or last
    parts), cut_regions ([{x, z, radius, min_y?, max_y?}]), cut_touching,
    floor_flag, navigation (bool; built from the first collision entry),
    wall_inset, reseat_placements (bool).
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import parse_mod
    from .mod_write import remove_static_mesh
    from .nav import navigation_from_collision, navigation_summary
    from .sbc import append_collision_part, collision_summary, cut_collision, model_triangles, parse_sbc
    from .stage_check import candidate_bases, validate
    from .stage_scene import ground_heights, stage_archive_rows, stage_start_points
    from .terrain import _shift_layout, surface_query, terrain_model

    floor_flag = spec.get("floor_flag", 1)
    collision_names = [_tail(n) for n in spec.get("collision", [])]
    if not 1 <= len(collision_names) <= 4 or len(set(collision_names)) != len(collision_names):
        invalid("Name 1-4 distinct collision entries of the master archive.")
    remove = list(spec.get("remove_meshes") or [])
    if len(set(remove)) != len(remove) or not all(isinstance(m, int) and m >= 0 for m in remove):
        invalid("remove_meshes holds distinct mesh indices.")
    bases = candidate_bases(config, assets, list(base_archives))
    masters = [
        path.relative_to(config.game).as_posix()
        for path, row in stage_archive_rows(config, stage)
        if row["layer"] == "master"
    ]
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
    model, terrain_stats = terrain_model(
        donor,
        spec["heights"],
        spec["size_x"],
        spec["size_z"],
        tuple(spec["origin"]),
        spec.get("uv_repeat", 1.0),
        spec.get("template_mesh"),
        keep_meshes=True,
    )
    for mesh in sorted(remove, reverse=True):
        model = remove_static_mesh(model, mesh)
    after_meshes = parse_mod(model)["mesh_count"]
    new_mesh = after_meshes - 1
    if remove and spec.get("reseat_placements"):
        old_vertices, old_triangles, _ = model_triangles(donor, meshes=set(remove))
        removed_ground += [tuple(old_vertices[i] for i in tri) for tri in old_triangles]
    vertices, triangles, weld_stats = model_triangles(model, meshes=[new_mesh])

    # Collision: cut the old floor, then add the new ground to the floor group.
    replaced = {row_of_model["index"]: (model, "ddda_mod_0212_terrain_v1")}
    collision_report, physics = [], None
    for name in collision_names:
        raw = unpack_entry(base, collisions[name])
        ground_part_id = parse_sbc(raw)["parts"][0]["group"]
        cut_stats = None
        if spec.get("cut_regions"):
            choose = _cutter(spec["cut_regions"], spec.get("cut_touching", False), {floor_flag})

            def drop(part, word, positions, choose=choose):
                if choose(part, word, positions):
                    removed_ground.append(tuple(positions))
                    return True
                return False

            try:
                raw, cut_stats = cut_collision(raw, drop)
            except ToolFailure as exc:
                if exc.code != "collision_unsupported":
                    raise
                cut_stats = {"removed_triangles": 0}
        model_info = parse_sbc(raw)
        words = [struct.unpack_from("<I", raw, model_info["groups_off"] + 32 * g)[0] for g in range(model_info["group_count"])]
        if floor_flag not in words:
            invalid(f"Collision {name} has no surface group with flag word {floor_flag:#x}.")
        # The part group id of the file's first part as shipped, whatever the cut did to part order.
        raw = append_collision_part(
            raw, vertices, triangles, group_index=words.index(floor_flag), part_group_id=ground_part_id
        )
        replaced[collisions[name]["index"]] = (raw, "ddda_collision_new_ground_v1")
        physics = raw if physics is None else physics
        collision_report.append(
            {"entry": name, "cut": cut_stats, "new_part": collision_summary(raw)["parts"][-1]}
        )

    placements = None
    if spec.get("reseat_placements"):
        surface = surface_query(vertices, triangles)
        index_of, old_vertices, old_triangles = {}, [], []
        for tri in removed_ground:
            corners = []
            for p in tri:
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

        placements = {"entries": [], "moved": 0, "largest_shift": 0.0, "not_readable": []}
        for row in rows:
            if row["type_hash"] != LOT_TYPE:
                continue
            try:
                shifted, stats = _shift_layout(unpack_entry(base, row), follow)
            except ToolFailure as exc:
                placements["not_readable"].append({"entry": row["name"], "reason": str(exc)[:120]})
                continue
            if stats["moved"]:
                replaced[row["index"]] = (shifted, "ddda_layout_reseated_v1")
                placements["entries"].append({"entry": row["name"], **stats})
                placements["moved"] += stats["moved"]
                placements["largest_shift"] = max(placements["largest_shift"], stats["largest_shift"])

    built = {}

    def repack(archive_target, opened_archive, archive_raw, changes):
        replacements = []
        for index, (payload, label) in sorted(changes.items()):
            extracted = assets.extract(opened_archive["artifact_id"], index)
            blob = assets.blob(payload, {"format": label, "source_entry": extracted["artifact_id"]})
            replacements.append(
                {"index": index, "artifact_id": blob["artifact_id"], "expected_sha256": extracted["content_sha256"]}
            )
        repacked = assets.repack(opened_archive["artifact_id"], replacements)
        _, packed = assets.read(repacked["artifact_id"], "asset_archive")
        check = validate(packed, (config.game / archive_target).read_bytes())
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
            "shipped": {k: navigation_summary(unpack_entry(nav_base, nav_rows[0]))[k] for k in ("vertices", "nodes", "links")},
            "generated": {k: navigation_summary(nav_raw)[k] for k in ("vertices", "nodes", "links")},
        }
        archives.append(repack(nav_target, nav_opened, nav_base, {nav_rows[0]["index"]: (nav_raw, "ddda_generated_navigation_v1")}))

    # Ground under the stage's start positions, read from the new archives.
    overrides = {t: raw for t, (_id, raw) in bases.items()} | built
    starts, warnings, cache = [], [], {}
    for point in stage_start_points(config, stage, overrides):
        if not point["used"]:
            continue
        x, y, z = point["position"]
        try:
            heights = ground_heights(config, stage, x, z, cache, overrides)["heights"]
        except ToolFailure:
            heights = []
        gap = min((abs(h - y) for h in heights), default=None)
        starts.append({"role": point["role"], "record": point["record"], "position": point["position"], "ground": heights[:8]})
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
            "removed_meshes": sorted(remove),
            "terrain": terrain_stats,
            "collision_triangles": weld_stats.get("triangles", len(triangles)),
        },
        "collision": collision_report,
        "placements": placements,
        "navigation": navigation,
        "archives": archives,
        "start_positions": starts,
        "warnings": warnings,
        "next_step": "Check with scripts/stage_profile.py check, giving every archive as a "
        "--target <target> --asset <repacked_archive_id> pair; apply them together.",
        "limitations": LIMITS,
        "native_acceptance": "unverified",
    }
