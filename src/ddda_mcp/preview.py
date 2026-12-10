"""Triangle soups for the viewer's 3D preview (map editor M9).

Copyright (c) 2026 Thingolus. MIT.

Reads a stage's master archives, or a private candidate built for one of
them, and returns world-space triangles of its models or of one of its
collision files as packed little-endian float32 (x, y, z per corner, three
corners per triangle). Interior stages only: open-world cell geometry is
cell-local and is left out. Meshes larger than `max_extent` (sky domes,
cloud layers) are skipped so the ground stays visible. Read-only; nothing
here changes an archive.
"""

import struct
import zlib

from .common import ToolFailure

MOD_TYPE, SBC_TYPE = 0x58A15856, 0x51FC779F
MAX_TRIANGLES = 200_000
LAYERS = ("model", "h", "e")


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _archives(config, assets, stage, candidate):
    from .stage_scene import iter_arc, stage_archive_rows

    rows = stage_archive_rows(config, stage)
    if any(row["cell_m"] is not None for _path, row in rows):
        raise ToolFailure("preview_unsupported", "The 3D preview covers interior stages, not the open world.")
    masters = {path.relative_to(config.game).as_posix(): path for path, row in rows if row["layer"] == "master"}
    out = []
    for target, path in sorted(masters.items()):
        out.append((target, path.read_bytes()))
    if candidate:
        data, raw = assets.read(candidate, "asset_archive")
        target = data.get("game_path")
        if target not in masters:
            invalid("The candidate was not built for a master archive of this stage.")
        out = [(t, raw if t == target else r) for t, r in out]
    return [(t, list(iter_arc(raw)), raw) for t, raw in out]


def stage_triangles(
    config, assets, stage, layer="model", candidate=None, max_extent=50_000.0, max_triangles=MAX_TRIANGLES, above=None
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
    for target, entries, raw in _archives(config, assets, stage, candidate):
        for _entry, name, kind, offset, packed, _size in entries:
            tail = name.replace("/", chr(92)).rsplit(chr(92), 1)[-1].lower()
            if layer == "model" and kind == MOD_TYPE and tail.startswith(tag + "_"):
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
                    soups.append((target, name, vertices, triangles))
            elif layer != "model" and kind == SBC_TYPE and tail.startswith(tag + layer):
                data = zlib.decompress(raw[offset : offset + packed])
                model = parse_sbc(data)
                vertices = collision_vertices(data, model)
                triangles = [tuple(t["indices"]) for t in collision_triangles(data, model)]
                soups.append((target, name, vertices, triangles))
    corners, total, kept = [], 0, 0
    for _target, _name, vertices, triangles in soups:
        for tri in triangles:
            points = [vertices[i] for i in tri]
            xs, zs = [p[0] for p in points], [p[2] for p in points]
            if max(xs) - min(xs) > max_extent or max(zs) - min(zs) > max_extent or any(
                abs(c) > max_extent * 4 for p in points for c in p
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
        "triangles": kept,
        "decimation": step,
        "sources": sorted({name for _t, name, _v, _tr in soups}),
        "skipped_large_triangles": skipped,
        "cut_away_triangles": cut,
        "box_min": lo,
        "box_max": hi,
    }
