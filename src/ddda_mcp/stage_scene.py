"""Read-only stage scene builder for the map viewer (milestone M3).

Copyright (c) 2026 Thingolus. MIT.

Builds a placement scene for one stage by parsing its LOT layouts in place.
World-to-grid calibration for st100 was measured locally from 2,827 shipped
placements: cell (m, n) spans world x in [10000*(n-50), +10000) and
z in [10000*(m-50), +10000); every sampled placement fell inside its cell.
Scenes are structural reads; they say nothing about runtime loading.
"""

import os
import re
import struct
import zlib

from .assets import MAX_ENTRY, native_root
from .common import ToolFailure, contained
from .encounters import encounter_fields
from .stage_layout import group_name
from .stages import CELL, classify

GRID_SCALE = 10000.0
GRID_BASE = 50
LOT_TYPE = 0x15302EF4
WAY_TEX = 0x241F5DEB
MAX_SCENE_ARCHIVES = 2000
MAX_PLACEMENTS = 100000
START_TYPE = 0x671F21DA
START_FIELD = re.compile(r"^(.*:mpArray/(@d+)/@d+:(Pos|Ang))(/[0-2])?$".replace("@", chr(92)))
MAX_START_POINTS = 2000


def cell_rect(m, n):
    return {
        "m": m,
        "n": n,
        "x0": GRID_SCALE * (n - GRID_BASE),
        "z0": GRID_SCALE * (m - GRID_BASE),
        "size": GRID_SCALE,
    }


def iter_arc(raw):
    if raw[:6] != b"ARC\0\x07\0":
        raise ToolFailure("archive_unsupported", "Expected ARC v7.")
    count = struct.unpack_from("<H", raw, 6)[0]
    for i in range(count):
        name, kind, packed, flags, offset = struct.unpack_from("<64sIIII", raw, 8 + i * 80)
        yield i, name.split(b"\0", 1)[0].decode("ascii", "replace"), kind, offset, packed, flags & 0x1FFFFFFF


_ROWS_CACHE = {}  # (root, stage) -> (listing, rows): resolving every path is most of the cost


def stage_archive_rows(config, stage):
    root = native_root(config)
    listing, prefix = [], len(str(root)) + 1
    for folder in ("rom/stage", "rom/dl1"):
        found = []
        # Walked by name: building a path object for each of the game's thousands of archives
        # to classify it cost most of this listing. Links and junctions are not followed.
        for directory, _folders, files in os.walk(root / folder):
            for name in files:
                if not name.lower().endswith(".arc"):
                    continue
                relative = f"{directory[prefix:]}/{name}".replace(os.sep, "/")
                row = classify(relative)
                if row is None or row["stage"] != stage or row["domain"] not in {"stage", "dl1"}:
                    continue
                found.append((root / relative, row))
        listing += sorted(found, key=lambda item: item[0])
        if len(listing) > MAX_SCENE_ARCHIVES:
            raise ToolFailure("scene_limit", "Stage scene covers at most 2,000 archives.")
    if not listing:
        raise ToolFailure("stage_not_found", "No archives classify to this stage.")
    key, names = (str(root), stage), tuple(str(path) for path, _row in listing)
    cached = _ROWS_CACHE.get(key)
    if cached is not None and cached[0] == names:
        return list(cached[1])  # the same files as last time: their containment was checked then
    rows = [(contained(root, path), row) for path, row in listing]
    _ROWS_CACHE[key] = (names, rows)
    return list(rows)


def stage_start_points(config, stage, overrides=None):
    """Start positions of a stage: where the player appears on entering, loading or restarting.

    Reads rStartPos entries named stNNN (entry points, in the shared
    game_main.arc), stNNN_autosave and stNNN_HG_restart (in the stage's
    master archive). Returns copied positions and angles with provenance;
    records left at the origin are reported as unused. What selects a
    record at run time is not established. `overrides` maps archive paths
    (as returned in `archive`) to candidate bytes to read instead of the
    installed file.
    """
    from .game_parameters import parse

    overrides = overrides or {}

    tag = f"st{stage:03d}"
    roles = {tag: "entry", f"{tag}_autosave": "autosave", f"{tag}_hg_restart": "restart"}
    root = native_root(config)
    paths = [path for path, row in stage_archive_rows(config, stage) if row["layer"] == "master"]
    shared = root / "rom" / "game_main.arc"
    if shared.is_file():
        paths.append(contained(root, shared))
    points = []
    for path in paths:
        relative = path.relative_to(config.game).as_posix()
        raw = overrides[relative] if relative in overrides else path.read_bytes()
        for entry, name, kind, offset, packed, size in iter_arc(raw):
            role = roles.get(name.rsplit(chr(92), 1)[-1].rsplit("/", 1)[-1].lower())
            if kind != START_TYPE or role is None or size > MAX_ENTRY:
                continue
            if (role == "entry") != (path == paths[-1] and shared.is_file()):
                continue
            try:
                _meta, fields = parse(zlib.decompress(raw[offset : offset + packed]))
            except (ToolFailure, zlib.error):
                continue
            records = {}
            for field in fields:
                match = START_FIELD.match(field.path)
                if match and isinstance(field.value, float):
                    values = records.setdefault(int(match.group(2)), {})
                    values[match.group(3) + (match.group(4) or "")] = field.value
                    values[match.group(3) + " path"] = match.group(1)
            for record, values in sorted(records.items()):
                position = [values.get("Pos/0"), values.get("Pos/1"), values.get("Pos/2")]
                if None in position:
                    continue
                points.append(
                    {
                        "archive": relative,
                        "entry": entry,
                        "entry_name": name,
                        "role": role,
                        "record": record,
                        "position": position,
                        "angle": values.get("Ang"),
                        "used": any(position),
                        "position_field": values["Pos path"],
                        "angle_field": values.get("Ang path"),
                    }
                )
                if len(points) > MAX_START_POINTS:
                    raise ToolFailure("scene_limit", "Stage has more than 2,000 start positions.")
    return points


SCENE_CACHE_FORMAT = "ddda_scene_cache_v1"


def _load_scene_cache(config, stage):
    import json

    path = config.cache / "scene" / f"stage{stage}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return path, {}
    return path, data.get("archives", {}) if data.get("format") == SCENE_CACHE_FORMAT else {}


def _save_scene_cache(path, archives):
    import json
    import os

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"format": SCENE_CACHE_FORMAT, "archives": archives}), encoding="utf-8")
    os.replace(temporary, path)


def _archive_placements(path, relative, row_limit):
    """(placements, failures, layout entries) of one archive's LOT entries."""
    raw = path.read_bytes()
    placements, failures, lots = [], [], 0
    for entry, name, kind, offset, packed, size in iter_arc(raw):
        if kind != LOT_TYPE or size > MAX_ENTRY:
            continue
        payload = zlib.decompress(raw[offset : offset + packed])
        try:
            meta, fields = encounter_fields(payload)
        except ToolFailure as exc:
            failures.append({"archive": relative, "entry": name, "error": str(exc)[:120]})
            continue
        lots += 1
        values = {}
        for f in fields:
            parts = f.path.split("/")
            record = int(parts[1])
            values.setdefault(record, {})[f.path.split("/", 2)[2]] = f.value
        match = CELL.match(name.rsplit("\\", 1)[-1].rsplit("/", 1)[-1])
        for record, fields_by_name in sorted(values.items()):
            kind_value = fields_by_name.get("type")
            placements.append(
                {
                    "archive": relative,
                    "entry": entry,
                    "entry_name": name,
                    "set": match.group(4) if match else None,
                    "record": record,
                    "index": fields_by_name.get("index"),
                    "type": kind_value,
                    "group": group_name(kind_value),
                    "name": fields_by_name.get("mName"),
                    "position": [
                        fields_by_name.get("mPosition/0"),
                        fields_by_name.get("mPosition/1"),
                        fields_by_name.get("mPosition/2"),
                    ],
                    "angle_y": fields_by_name.get("mAngle/1"),
                    "scale": fields_by_name.get("mScale/0"),
                }
            )
            if len(placements) > row_limit:
                raise ToolFailure("scene_limit", "Stage scene exceeds 100,000 placements.")
    return placements, failures, lots


def build_scene(config, stage):
    """A stage's placements, start points, place areas and cells for the viewer.

    Each archive's placements are kept in a private cache (config.cache/scene) under the archive's
    size and modification time, so an unchanged archive is not read again; a changed, added or
    removed archive is read anew.
    """
    placements, cells, sources, failures = [], [], [], []
    cache_path, cached = _load_scene_cache(config, stage)
    fresh = {}
    for path, row in stage_archive_rows(config, stage):
        relative = path.relative_to(config.game).as_posix()
        if row["cell_m"] is not None and row["layer"] == "split":
            cells.append(cell_rect(row["cell_m"], row["cell_n"]))
        info = path.stat()
        stamp = [info.st_size, info.st_mtime_ns]
        entry = cached.get(relative)
        if entry is None or entry.get("stamp") != stamp:
            found, problems, lots = _archive_placements(path, relative, MAX_PLACEMENTS - len(placements))
            entry = {"stamp": stamp, "placements": found, "failures": problems, "lots": lots}
        fresh[relative] = entry
        placements += entry["placements"]
        failures += entry["failures"]
        if len(placements) > MAX_PLACEMENTS:
            raise ToolFailure("scene_limit", "Stage scene exceeds 100,000 placements.")
        if entry["lots"]:
            sources.append({"archive": relative, "layer": row["layer"], "lot_entries": entry["lots"]})
    if fresh != cached:
        try:
            _save_scene_cache(cache_path, fresh)
        except OSError:
            pass  # the cache only saves time
    xs = [p["position"][0] for p in placements if p["position"][0] is not None]
    zs = [p["position"][2] for p in placements if p["position"][2] is not None]
    try:
        from .place_areas import describe

        place_areas = describe(config, stage)["areas"]
    except ToolFailure as exc:
        place_areas = []
        failures.append({"archive": None, "entry": "place areas", "error": str(exc)[:120]})
    try:
        from .entrances import stage_doors

        doors = [d for d in stage_doors(config, stage)["doors"] if d["bounds"]]
    except (ToolFailure, OSError, ValueError, KeyError, StopIteration) as exc:
        doors = []
        failures.append({"archive": None, "entry": "doors", "error": str(exc)[:120]})
    return {
        "stage": stage,
        "placements": placements,
        "start_points": stage_start_points(config, stage),
        "doors": doors,
        "place_areas": place_areas,
        "cells": sorted(cells, key=lambda c: (c["m"], c["n"])),
        "sources": sources,
        "failures": failures[:50],
        "extent": {
            "x": [min(xs), max(xs)] if xs else None,
            "z": [min(zs), max(zs)] if zs else None,
        },
        "grid": {"scale": GRID_SCALE, "base": GRID_BASE, "calibration": "measured_local_2827_samples"},
        "limitations": "Structural read of serialized layouts; runtime loading, set selection and "
        "engine coordinate conventions are not verified. Light/effect/sound placements outside LOT "
        "records are not included.",
    }


def scene_summary(scene):
    groups = {}
    for p in scene["placements"]:
        groups[p["group"]] = groups.get(p["group"], 0) + 1
    return {
        "stage": scene["stage"],
        "placements": len(scene["placements"]),
        "start_points": sum(1 for p in scene["start_points"] if p["used"]),
        "place_areas": len(scene.get("place_areas", [])),
        "groups": groups,
        "cells": len(scene["cells"]),
        "sources": len(scene["sources"]),
        "failures": len(scene["failures"]),
        "extent": scene["extent"],
    }


def stage_geometry(config, stage, max_models=48, max_triangles=150000):
    """Top-down triangle footprints (x,z) of a stage's largest reviewed models.

    st100 uses the area low-LOD models; interiors use master/om models. Output
    is decimated to the triangle budget; heights are dropped. Serialized
    geometry only.
    """
    from .mod_mesh import (
        F32_POSITION_FORMATS,
        QUANTIZED_POSITION_FORMATS,
        mesh_positions,
        mesh_strip,
        parse_mod,
        strip_triangles,
    )

    candidates = []
    for path, row in stage_archive_rows(config, stage):
        if stage == 100:
            if row["layer"] != "area" or "_low" not in path.name:
                continue
        elif row["layer"] != "master":
            # om models are instanced props; drawing them at model-local origin would mislead.
            continue
        raw = path.read_bytes()
        for _entry, name, kind, offset, packed, size in iter_arc(raw):
            if kind != 0x58A15856 or size > MAX_ENTRY:
                continue
            payload = zlib.decompress(raw[offset : offset + packed])
            if payload[:4] != b"MOD\0":
                continue
            vertex_total = struct.unpack_from("<I", payload, 12)[0]
            candidates.append((vertex_total, name, payload))
    candidates.sort(key=lambda c: -c[0])
    models, total = [], 0
    for _vertex_total, name, payload in candidates[:max_models]:
        try:
            model = parse_mod(payload)
        except ToolFailure:
            continue
        coords = []
        for mesh in model["meshes"]:
            if (
                mesh["format"] not in F32_POSITION_FORMATS
                and mesh["format"] not in QUANTIZED_POSITION_FORMATS
            ) or mesh["lod"] not in (1, 0xFF):
                continue
            try:
                positions = mesh_positions(payload, model, mesh)
            except ToolFailure:
                continue
            triangles = strip_triangles(mesh_strip(payload, model, mesh))
            step = max(1, (total + len(triangles)) // max_triangles + 1) if total > max_triangles else 1
            for tri in triangles[::step]:
                for index in tri:
                    p = positions[index]
                    coords.append(round(p[0], 1))
                    coords.append(round(p[2], 1))
            total += len(triangles[::step])
        if coords:
            models.append({"name": name, "xz": coords})
        if total > max_triangles:
            break
    return {
        "stage": stage,
        "models": models,
        "triangles": total,
        "limitations": "Decimated top-down footprints of serialized geometry; heights, materials "
        "and unreviewed vertex formats are dropped.",
    }


def stage_collision(config, stage, max_triangles=200000):
    """Top-down collision triangle footprints (x,z) for a stage, decimated to a budget.

    Interiors read collision entries from the master archive in world
    coordinates. st100 reads the per-cell kind-0 resources, which are
    cell-local, and translates them with the measured grid calibration.
    """
    import re

    from .sbc import collision_triangles, collision_vertices, parse_sbc

    cell_name = re.compile(r"st\d{3}[a-z]_(\d{1,3})m(\d{1,3})n_")
    payloads = []
    for path, row in stage_archive_rows(config, stage):
        if row["layer"] not in {"master", "split"}:
            continue
        raw = path.read_bytes()
        for _entry, name, kind, offset, packed, size in iter_arc(raw):
            if kind != 0x51FC779F or size > MAX_ENTRY:
                continue
            payloads.append((name, zlib.decompress(raw[offset : offset + packed]), row))
    total_estimate = sum(struct.unpack_from("<I", p[1], 0x18)[0] for p in payloads if len(p[1]) > 0x20)
    step = max(1, total_estimate // max_triangles + (1 if total_estimate > max_triangles else 0))
    coords, used, skipped = [], 0, 0
    for name, payload, row in payloads:
        try:
            model = parse_sbc(payload)
            if stage == 100 and model["kind"] != 0:
                continue
            vertices = collision_vertices(payload, model)
            triangles = collision_triangles(payload, model)
        except ToolFailure:
            skipped += 1
            continue
        dx = dz = 0.0
        match = cell_name.search(name)
        if row["layer"] == "split" and match:
            dz = GRID_SCALE * (int(match.group(1)) - GRID_BASE)
            dx = GRID_SCALE * (int(match.group(2)) - GRID_BASE)
        for tri in triangles[::step]:
            for index in tri["indices"]:
                p = vertices[index]
                coords.append(round(p[0] + dx, 1))
                coords.append(round(p[2] + dz, 1))
            used += 1
    return {
        "stage": stage,
        "xz": coords,
        "triangles": used,
        "resources": len(payloads),
        "skipped": skipped,
        "decimation": step,
        "limitations": "Decimated top-down collision footprints from serialized resources; "
        "attributes and engine collision behavior are not interpreted.",
    }


def ground_heights(config, stage, x, z, cache=None, overrides=None, skip_cells=None):
    """Collision surface heights over one world point, lowest first.

    Reads the stage's own collision files: the master archive of a stage
    without cells (world coordinates) or the cell archives around the point
    in the open world (cell-local, translated with the grid calibration).
    `cache` may be a dict kept between calls to avoid re-reading archives
    (use one cache per set of overrides). `overrides` maps archive paths
    relative to the game directory to candidate bytes to read instead of the
    installed file. `skip_cells` is a set of (m, n) open-world cells whose
    collision files are left out, for asking what the cells around them hold.

    New land's collision is kept in shipped cells' files, offset by whole cells (new_cells.
    host_collision), up to a few cells from the land itself. So every open-world cell archive
    among overrides is asked wherever the point lies, and `sources` names the cells whose files
    gave a height: over new land that is the host.
    """
    from .sbc import collision_triangles, collision_vertices, parse_sbc
    from .terrain import CELL_NAME, STAGE_GEOMETRY, surface_query

    cache = {} if cache is None else cache
    rows = cache.get(("rows", stage))
    if rows is None:
        rows = cache[("rows", stage)] = stage_archive_rows(config, stage)
    open_world = any(row["cell_m"] is not None for _path, row in rows)
    found, resources, sources, hosting = set(), 0, set(), set()
    chosen = rows
    if open_world:
        # Only the cells around the point can reach it (2,000 of margin is well inside a cell).
        index = cache.get(("cells", stage))
        if index is None:
            index = cache[("cells", stage)] = {}
            for path, row in rows:
                if row["layer"] == "split" and row["cell_m"] is not None:
                    index.setdefault((row["cell_m"], row["cell_n"]), []).append((path, row))
        m = int(z // GRID_SCALE) + GRID_BASE
        n = int(x // GRID_SCALE) + GRID_BASE
        chosen = [item for dm in (-1, 0, 1) for dn in (-1, 0, 1) for item in index.get((m + dm, n + dn), ())]
        if overrides:
            near = {id(row) for _path, row in chosen}
            for cell_rows in index.values():
                for path, row in cell_rows:
                    if id(row) not in near and path.relative_to(config.game).as_posix() in overrides:
                        chosen.append((path, row))
                        hosting.add(id(row))
    for path, row in chosen:
        if row["layer"] != ("split" if open_world else "master"):
            continue
        if open_world:
            if row["cell_m"] is None or (skip_cells and (row["cell_m"], row["cell_n"]) in skip_cells):
                continue
            x0 = GRID_SCALE * (row["cell_n"] - GRID_BASE)
            z0 = GRID_SCALE * (row["cell_m"] - GRID_BASE)
            inside = x0 - 2000 <= x <= x0 + GRID_SCALE + 2000 and z0 - 2000 <= z <= z0 + GRID_SCALE + 2000
            if (
                not inside
                and id(row) not in hosting
                and not (overrides and path.relative_to(config.game).as_posix() in overrides)
            ):
                continue
        surfaces = cache.get(("surfaces", path))
        if surfaces is None:
            surfaces = []
            relative = path.relative_to(config.game).as_posix()
            raw = overrides[relative] if overrides and relative in overrides else path.read_bytes()
            for _entry, name, kind, offset, packed, size in iter_arc(raw):
                if kind != 0x51FC779F or size > MAX_ENTRY or STAGE_GEOMETRY.match(name) is None:
                    continue
                cell = CELL_NAME.search(name.rsplit("\\", 1)[-1])
                if open_world and cell is None:
                    continue
                dx = GRID_SCALE * (int(cell.group(2)) - GRID_BASE) if cell else 0.0
                dz = GRID_SCALE * (int(cell.group(1)) - GRID_BASE) if cell else 0.0
                try:
                    payload = zlib.decompress(raw[offset : offset + packed])
                    model = parse_sbc(payload)
                    query = surface_query(
                        collision_vertices(payload, model),
                        [t["indices"] for t in collision_triangles(payload, model)],
                    )
                except (ToolFailure, zlib.error):
                    continue
                surfaces.append((dx, dz, query))
            cache[("surfaces", path)] = surfaces
        for dx, dz, query in surfaces:
            resources += 1
            here = [round(h, 1) for h in query(x - dx, z - dz)]
            found.update(here)
            if here and row["cell_m"] is not None:
                sources.add(f"{row['cell_m']}m{row['cell_n']}n")
    return {
        "stage": stage,
        "x": x,
        "z": z,
        "heights": sorted(found),
        "collision_files": resources,
        "sources": sorted(sources),
    }


def stage_navigation(config, stage):
    """Top-down navmesh polygons (x,z triples per node) and link count for an interior stage."""
    from .nav import nav_vertices, parse_nav

    coords, nodes, links, resources = [], 0, 0, 0
    for path, row in stage_archive_rows(config, stage):
        if row["layer"] != "nav":
            continue
        raw = path.read_bytes()
        for _entry, _name, kind, offset, packed, size in iter_arc(raw):
            if kind != 0x4EF19843 or size > MAX_ENTRY:
                continue
            payload = zlib.decompress(raw[offset : offset + packed])
            model = parse_nav(payload)
            vertices = nav_vertices(payload, model)
            resources += 1
            for node in model["nodes"]:
                if len(node["vertices"]) != 3:
                    continue
                for index in node["vertices"]:
                    p = vertices[index]
                    coords.append(round(p[0], 1))
                    coords.append(round(p[2], 1))
                nodes += 1
                links += len(node["links"])
    return {
        "stage": stage,
        "xz": coords,
        "nodes": nodes,
        "links": links,
        "resources": resources,
        "limitations": "Decoded navmesh polygons from serialized resources; the spatial tree and "
        "engine pathfinding behavior are not interpreted. st100 uses waypoint graphs instead.",
    }


def minimap_tile(config, stage, m, n):
    """Decode one split_way minimap TEX to (width, height, rgba)."""
    from .textures import decode

    root = native_root(config)
    candidates = list(root.glob(f"rom/stage/stage{stage}/split_way/**/st{stage}_{m}m{n}n_way.arc"))
    if not candidates:
        raise ToolFailure("tile_not_found", "No minimap tile archive for this cell.")
    raw = contained(root, candidates[0]).read_bytes()
    for _entry, _name, kind, offset, packed, size in iter_arc(raw):
        if kind == WAY_TEX and size <= MAX_ENTRY:
            return decode(zlib.decompress(raw[offset : offset + packed]), 0)
    raise ToolFailure("tile_not_found", "Tile archive holds no supported texture.")
