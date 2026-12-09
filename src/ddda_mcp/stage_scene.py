"""Read-only stage scene builder for the map viewer (milestone M3).

Copyright (c) 2026 Thingolus. MIT.

Builds a placement scene for one stage by parsing its LOT layouts in place.
World-to-grid calibration for st100 was measured locally from 2,827 shipped
placements: cell (m, n) spans world x in [10000*(n-50), +10000) and
z in [10000*(m-50), +10000); every sampled placement fell inside its cell.
Scenes are structural reads; they say nothing about runtime loading.
"""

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


def stage_archive_rows(config, stage):
    root = native_root(config)
    rows = []
    for pattern in ("rom/stage/**/*.arc", "rom/dl1/**/*.arc"):
        for path in sorted(root.glob(pattern)):
            row = classify(path.relative_to(root).as_posix())
            if row is None or row["stage"] != stage or row["domain"] not in {"stage", "dl1"}:
                continue
            rows.append((contained(root, path), row))
            if len(rows) > MAX_SCENE_ARCHIVES:
                raise ToolFailure("scene_limit", "Stage scene covers at most 2,000 archives.")
    if not rows:
        raise ToolFailure("stage_not_found", "No archives classify to this stage.")
    return rows


def build_scene(config, stage):
    placements, cells, sources, failures = [], [], [], []
    for path, row in stage_archive_rows(config, stage):
        raw = path.read_bytes()
        relative = path.relative_to(config.game).as_posix()
        if row["cell_m"] is not None and row["layer"] == "split":
            cells.append(cell_rect(row["cell_m"], row["cell_n"]))
        lots = 0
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
                if len(placements) > MAX_PLACEMENTS:
                    raise ToolFailure("scene_limit", "Stage scene exceeds 100,000 placements.")
        if lots:
            sources.append({"archive": relative, "layer": row["layer"], "lot_entries": lots})
    xs = [p["position"][0] for p in placements if p["position"][0] is not None]
    zs = [p["position"][2] for p in placements if p["position"][2] is not None]
    return {
        "stage": stage,
        "placements": placements,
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
        "groups": groups,
        "cells": len(scene["cells"]),
        "sources": len(scene["sources"]),
        "failures": len(scene["failures"]),
        "extent": scene["extent"],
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
