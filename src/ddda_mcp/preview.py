"""Triangle soups for the viewer's 3D preview (map editor M9).

Copyright (c) 2026 Thingolus. MIT.

Reads a stage's master archives, or a private candidate built for one of
them, and returns world-space triangles of its models or of one of its
collision files as packed little-endian float32 (x, y, z per corner, three
corners per triangle). Interior stages read their master archives; the
open world (stage 100) reads one cell and its eight neighbours, whose
cell-local geometry is moved into world space with the measured grid
calibration (cell m, n starts at x = 10000 (n - 50), z = 10000 (m - 50)).
Meshes larger than `max_extent` (sky domes,
cloud layers) are skipped so the ground stays visible. Read-only; nothing
here changes an archive.
"""

import re
import struct
import zlib

from .common import ToolFailure

MOD_TYPE, SBC_TYPE = 0x58A15856, 0x51FC779F
MAX_TRIANGLES = 200_000
LAYERS = ("model", "h", "e")


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def parse_cell(cell):
    match = re.fullmatch(r"(\d{1,3})m(\d{1,3})n", cell or "")
    if match is None:
        invalid("Name an open-world cell as <m>m<n>n, for example 49m47n.")
    return int(match.group(1)), int(match.group(2))


def _archives(config, assets, stage, candidate, cell=None):
    """[(target, entries, raw, (dx, dz))] of the archives the preview reads."""
    from .stage_scene import GRID_BASE, GRID_SCALE, iter_arc, stage_archive_rows

    rows = stage_archive_rows(config, stage)
    open_world = any(row["cell_m"] is not None for _path, row in rows)
    chosen = {}
    if open_world:
        m, n = parse_cell(cell)
        for path, row in rows:
            if row["layer"] == "split" and abs(row["cell_m"] - m) <= 1 and abs(row["cell_n"] - n) <= 1:
                offset = (GRID_SCALE * (row["cell_n"] - GRID_BASE), GRID_SCALE * (row["cell_m"] - GRID_BASE))
                chosen[path.relative_to(config.game).as_posix()] = (path, offset)
    else:
        if cell:
            invalid("Cells apply to the open world (stage 100) only.")
        for path, row in rows:
            if row["layer"] == "master":
                chosen[path.relative_to(config.game).as_posix()] = (path, (0.0, 0.0))
    # One candidate archive id, or several (a block of new cells, edits to neighbouring cells).
    candidates = [candidate] if isinstance(candidate, str) else list(candidate or ())
    if len(candidates) > 32:
        invalid("Give at most 32 candidate archives.")
    replacements = {}
    for asset_id in candidates:
        data, raw = assets.read(asset_id, "asset_archive")
        if open_world and data.get("format") == "ddda_new_archive_v1" and data.get("game_path") not in chosen:
            # A new cell (new_cells.py): shown in place of the empty cell it fills.
            cm, cn = parse_cell(data.get("cell"))
            if abs(cm - m) <= 1 and abs(cn - n) <= 1:
                offset = (GRID_SCALE * (cn - GRID_BASE), GRID_SCALE * (cm - GRID_BASE))
                chosen[data["game_path"]] = (None, offset)
        if data.get("game_path") not in chosen:
            if len(candidates) == 1:
                invalid("The candidate was not built for an archive this preview reads.")
            continue  # one of several: a cell outside this view
        if data["game_path"] in replacements:
            invalid("Two candidates replace the same archive.")
        replacements[data["game_path"]] = raw
    if candidates and not replacements:
        invalid("None of the candidates was built for an archive this preview reads.")
    if not chosen:
        raise ToolFailure("preview_empty", f"No cell archives at or next to cell {cell}.")
    out = []
    for target, (path, offset) in sorted(chosen.items()):
        if target not in replacements and path is None:
            continue
        raw = replacements[target] if target in replacements else path.read_bytes()
        out.append((target, list(iter_arc(raw)), raw, offset))
    return out


def stage_triangles(
    config,
    assets,
    stage,
    layer="model",
    candidate=None,
    max_extent=50_000.0,
    max_triangles=MAX_TRIANGLES,
    above=None,
    cell=None,
):
    """(packed float32 bytes, stats) of one layer of a stage, optionally read from a candidate archive.

    `above` cuts away: model meshes whose lowest point is above it, and
    collision triangles wholly above it (sky layers, ceilings, roofs).
    """
    from .mod_mesh import model_summary
    from .sbc import collision_triangles, collision_vertices, model_triangles, parse_sbc

    if layer not in LAYERS:
        invalid("layer is model, h or e.")
    if not 1 <= max_triangles <= MAX_TRIANGLES or not 0 < max_extent <= 1e7:
        invalid("Triangle budget or extent limit is out of bounds.")
    if above is not None and not -1e7 <= above <= 1e7:
        invalid("The cutaway height is out of bounds.")
    tag = f"st{stage:03d}"
    soups, skipped, cut = [], 0, 0
    for target, entries, raw, (dx, dz) in _archives(config, assets, stage, candidate, cell):
        for _entry, name, kind, offset, packed, _size in entries:
            tail = name.replace("/", chr(92)).rsplit(chr(92), 1)[-1].lower()
            # In open-world cell archives only the cell terrain model is cell-local; water and
            # other models there use another space (docs/MAP_EDITOR_RESEARCH.md, sculpting).
            terrain = re.fullmatch(r"st100_\d{1,3}m\d{1,3}n", tail) is not None
            if (
                layer == "model"
                and kind == MOD_TYPE
                and tail.startswith(tag + "_")
                and (cell is None or terrain)
            ):
                data = zlib.decompress(raw[offset : offset + packed])
                try:
                    summary = model_summary(data)
                except ToolFailure:
                    continue
                for mesh in summary["meshes"]:
                    if not mesh["format_reviewed"]:
                        continue
                    vertices, triangles, _ = model_triangles(data, meshes={mesh["mesh"]})
                    if not triangles:
                        continue
                    xs, zs = [v[0] for v in vertices], [v[2] for v in vertices]
                    if max(xs) - min(xs) > max_extent or max(zs) - min(zs) > max_extent:
                        skipped += len(triangles)  # sky domes, cloud layers, distant backdrops
                        continue
                    if above is not None and min(v[1] for v in vertices) > above:
                        cut += len(triangles)
                        continue
                    soups.append(
                        (target, name, [(x + dx, y, z + dz) for x, y, z in vertices], triangles, (dx, dz))
                    )
            elif layer != "model" and kind == SBC_TYPE and tail.startswith(tag + layer):
                data = zlib.decompress(raw[offset : offset + packed])
                model = parse_sbc(data)
                vertices = [(x + dx, y, z + dz) for x, y, z in collision_vertices(data, model)]
                triangles = [tuple(t["indices"]) for t in collision_triangles(data, model)]
                soups.append((target, name, vertices, triangles, (dx, dz)))
    corners, total, kept = [], 0, 0
    for _target, _name, vertices, triangles, (ox, oz) in soups:
        for tri in triangles:
            points = [vertices[i] for i in tri]
            xs, zs = [p[0] for p in points], [p[2] for p in points]
            # The far-coordinate guard is measured in the archive's own space, so open-world cells far
            # from the world origin are not mistaken for backdrops.
            if (
                max(xs) - min(xs) > max_extent
                or max(zs) - min(zs) > max_extent
                or any(abs(c) > max_extent * 4 for p in points for c in (p[0] - ox, p[1], p[2] - oz))
            ):
                skipped += 1
                continue
            if above is not None and min(p[1] for p in points) > above:
                cut += 1
                continue
            total += 1
            corners.append(points)
    step = max(1, -(-total // max_triangles))
    out = bytearray()
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    for points in corners[::step]:
        for p in points:
            out += struct.pack("<3f", *p)
            for k in range(3):
                lo[k], hi[k] = min(lo[k], p[k]), max(hi[k], p[k])
        kept += 1
    if not kept:
        raise ToolFailure("preview_empty", f"No {layer} triangles to show for stage {stage}.")
    return bytes(out), {
        "stage": stage,
        "layer": layer,
        "candidate": candidate,
        "cell": cell,
        "triangles": kept,
        "decimation": step,
        "sources": sorted({soup[1] for soup in soups}),
        "skipped_large_triangles": skipped,
        "cut_away_triangles": cut,
        "box_min": lo,
        "box_max": hi,
    }


def candidate_points(assets, candidates, limit=50000):
    """World positions in candidate archives: layout records by group, and waypoint nodes.

    For the 3D preview of new land: [{"position", "group"}] from every layout (LOT) entry and every
    waypoint (WAY) entry of the given private archives. Reads only.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse
    from .stage_layout import group_name, record_table
    from .way import parse_way

    if not 1 <= len(candidates) <= 32:
        invalid("Give 1-32 candidate archives.")
    points = []
    for asset_id in candidates:
        _data, raw = assets.read(asset_id, "asset_archive")
        for row in arc_table(raw):
            if row["type_hash"] == 0x15302EF4:
                payload = unpack_entry(raw, row)
                values = {f.path: f.value for f in parse(payload)[1]}
                from .new_cells import record_positions

                for index, record in enumerate(record_table(payload)[2]):
                    for _stem, position in record_positions(values, index):
                        points.append({"position": position, "group": group_name(record["type"])})
            elif row["type_hash"] == 0x5F36B659:
                for node in parse_way(unpack_entry(raw, row))["nodes"]:
                    points.append({"position": list(node["position"]), "group": "waypoint"})
            if len(points) > limit:
                invalid(f"More than {limit} points; give fewer archives.")
    return points
