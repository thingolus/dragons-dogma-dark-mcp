"""Draw new ground onto a stage's map-screen tiles (map editor M8).

Copyright (c) 2026 Thingolus. MIT.

Interior stages draw their map screen from tiles in `map\\st<N>\\map<N>_<RRCC>_ID.arc`, one
512 by 512 BC1 texture per archive. A calibration (world units per map pixel, and the world
x / z of tile column 0, row 0) places the world on them; it is not stored in the archives and
has to be measured per stage (docs/MAP_EDITOR_RESEARCH.md, "Interior maps"; Gran Soren:
11.6, x -17568, z -23841). Inside the new ground's footprint each tile pixel is shaded by the
ground's slope and crossed by contour lines in the map's ink colour, blended over the drawn
parchment, and the tile is re-encoded with the built-in BC1 encoder. Tiles the footprint
misses are left alone. Private repacked archives only; nothing is deployed, and the result has
not been seen in the game.
"""

import math
import re

from .common import ToolFailure

INK = (78, 56, 38)
PARCHMENT = (224, 208, 172)  # used under drawn ground where the tile is transparent
# Measured map-screen calibrations: stage -> (world units per pixel, x at tile column 0, z at row 0).
# docs/MAP_EDITOR_RESEARCH.md, "Interior maps", says how each was measured.
KNOWN_CALIBRATIONS = {
    200: (12.2, -15756.0, -18803.0),  # Cassardis
    210: (11.46, -17447.0, -11981.0),  # the Encampment
    220: (11.6, -17568.0, -23841.0),  # Gran Soren
    230: (11.6, -17568.0, -23841.0),  # Gran Soren after the dragon: same map frame as 220
    # The open world: 480,000 units over the 4,096-pixel map (8 by 8 tiles, columns named 01-08), its
    # corner at x -260,000, z -140,000; column 0 would start one tile further west. Fitted against the
    # minimaps' walkable areas (docs/MAP_EDITOR_RESEARCH.md, "The open world's map").
    100: (480000.0 / 4096, -320000.0, -140000.0),
}
LIGHT = (0.45, 0.8, 0.4)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def tile_name(stage, row, col):
    return f"map{stage}_{row:02d}{col:02d}_ID"


def draw_tile(rgba, w, h, row, col, calibration, height_at, contour=50.0, strength=0.55):
    """Return (rgba, touched pixels) with the ground drawn into one tile."""
    scale, x0, z0 = calibration
    out = bytearray(rgba)
    touched = 0
    lx, ly, lz = LIGHT
    norm = math.sqrt(lx * lx + ly * ly + lz * lz)
    for py in range(h):
        z = z0 + (row * h + py + 0.5) * scale
        for px in range(w):
            x = x0 + (col * w + px + 0.5) * scale
            here = height_at(x, z)
            if here is None:
                continue
            east, south = height_at(x + scale, z), height_at(x, z + scale)
            gx = ((east if east is not None else here) - here) / scale
            gz = ((south if south is not None else here) - here) / scale
            nx, ny, nz = -gx, 1.0, -gz
            length = math.sqrt(nx * nx + ny * ny + nz * nz)
            shade = max(0.0, (nx * lx + ny * ly + nz * lz) / (length * norm))
            band = math.floor(here / contour)
            line = any(other is not None and math.floor(other / contour) != band for other in (east, south))
            at = (py * w + px) * 4
            alpha = out[at + 3]
            # Tiles fade to transparent beyond the drawn area; new ground there is drawn on parchment.
            base = list(out[at : at + 3]) if alpha >= 128 else list(PARCHMENT)
            lit = [min(255, int(c * (0.7 + 0.45 * shade))) for c in base]
            if line:
                lit = list(INK)
            mixed = [int(b * (1 - strength) + v * strength) for b, v in zip(base, lit, strict=True)]
            out[at : at + 4] = bytes(mixed) + bytes((max(alpha, 235),))
            touched += 1
    return bytes(out), touched


def redraw_map_tiles(
    config,
    assets,
    stage,
    candidate,
    model_name,
    mesh,
    calibration=None,
    contour=50.0,
    bases=None,
    offset=(0.0, 0.0),
):
    """Draw a candidate model's mesh onto the stage's map tiles; returns private repacked tile archives.

    calibration defaults to the stage's entry in KNOWN_CALIBRATIONS. Only the plain tile of each
    grid position is drawn: the d<NN> and u<NN> variants are other floors of the map (a d01 tile of
    Gran Soren shows one building's lower level on blank parchment), and surface ground does not
    belong on them; they are listed as skipped. `bases` ({target: (archive id, bytes)}, from
    candidate_bases) makes tiles continue from earlier candidates, so drawings accumulate. `offset`
    (x, z) is added to the model's coordinates: open-world cell models are cell-local.
    """
    bases = bases or {}
    if calibration is None:
        calibration = KNOWN_CALIBRATIONS.get(stage)
        if calibration is None:
            raise ToolFailure(
                "map_uncalibrated",
                f"No measured map calibration for stage {stage}; give units_per_pixel, x_at_column_0 and z_at_row_0.",
            )
    from .assets import arc_table, unpack_entry
    from .sbc import model_triangles
    from .stage_check import validate
    from .terrain import surface_query
    from .textures import decode, from_image, texture

    if (
        not isinstance(calibration, (list, tuple))
        or len(calibration) != 3
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in calibration
        )
    ):
        invalid("A calibration is three numbers: units per pixel, x at column 0, z at row 0.")
    scale, x0, z0 = calibration
    if not (0.1 <= scale <= 1000 and abs(x0) <= 1e7 and abs(z0) <= 1e7):
        invalid("Calibration is units per pixel in [0.1, 1000] and an origin within 10,000,000.")
    if not 1.0 <= contour <= 100000:
        invalid("Contour spacing is between 1 and 100,000 units.")
    data, raw = assets.read(candidate, "asset_archive")
    rows = [
        r
        for r in arc_table(raw)
        if r["type_hash"] == 0x58A15856 and r["name"].lower().endswith(model_name.lower())
    ]
    if len(rows) != 1:
        invalid(f"The candidate holds no single model called {model_name}.")
    meshes = set(mesh) if isinstance(mesh, (list, tuple, set)) else {mesh}  # one mesh or several
    vertices, triangles, _ = model_triangles(unpack_entry(raw, rows[0]), meshes=meshes)
    dx, dz = (float(v) for v in offset)
    if dx or dz:
        vertices = [(x + dx, y, z + dz) for x, y, z in vertices]
    if not triangles:
        invalid(f"Mesh {mesh} of {model_name} has no readable triangles.")
    query = surface_query(vertices, triangles)

    def height_at(x, z):
        found = query(x, z)
        return max(found) if found else None

    xs, zs = [v[0] for v in vertices], [v[2] for v in vertices]
    folder = config.game / "nativePC" / "rom" / "map" / f"st{stage}"
    if not folder.is_dir():
        raise ToolFailure("map_missing", f"Stage {stage} has no map tiles.")
    pattern = re.compile(rf"map{stage}_(\d\d)(\d\d)_ID\.arc")
    floors = re.compile(rf"map{stage}_\d{{4}}[du]\w+_ID\.arc")
    results, other_floors = [], []
    for path in sorted(folder.iterdir()):
        match = pattern.fullmatch(path.name)
        if not match:
            if floors.fullmatch(path.name):
                other_floors.append(path.name)
            continue
        row, col = int(match.group(1)), int(match.group(2))
        target = path.relative_to(config.game).as_posix()
        installed = path.read_bytes()
        current = bases[target][1] if target in bases else installed
        table = arc_table(current)
        if len(table) != 1:
            continue
        tex = unpack_entry(current, table[0])
        spec = texture(tex)
        w, h = spec["width"], spec["height"]
        left, top = x0 + col * w * scale, z0 + row * h * scale
        if max(xs) < left or min(xs) > left + w * scale or max(zs) < top or min(zs) > top + h * scale:
            continue
        _w, _h, rgba = decode(tex)
        drawn, touched = draw_tile(rgba, w, h, row, col, calibration, height_at, contour)
        if not touched:
            continue
        new_tex = from_image(tex, w, h, drawn)
        opened = {"artifact_id": bases[target][0]} if target in bases else assets.open(target)
        extracted = assets.extract(opened["artifact_id"], table[0]["index"])
        blob = assets.blob(new_tex, {"format": "ddda_tex_0099", "source_entry": extracted["artifact_id"]})
        repacked = assets.repack(
            opened["artifact_id"],
            [
                {
                    "index": table[0]["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": extracted["content_sha256"],
                }
            ],
        )
        _, packed = assets.read(repacked["artifact_id"], "asset_archive")
        check = validate(packed, installed)
        results.append(
            {
                "target": target,
                "tile": [row, col],
                "pixels_drawn": touched,
                "repacked_archive_id": repacked["artifact_id"],
                "continued_from": bases[target][0] if target in bases else None,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    if not results:
        raise ToolFailure(
            "map_untouched", "The new ground lies on no map tile of this stage with that calibration."
        )
    return {
        "stage": stage,
        "candidate": candidate,
        "game_path": data.get("game_path"),
        "tiles": results,
        "calibration": {"units_per_pixel": scale, "x_at_column_0": x0, "z_at_row_0": z0},
        "other_floor_tiles_skipped": len(other_floors),
        "limitations": "Map-screen tiles only (not the minimap's mm tiles, whose scale is not measured). The "
        "calibration is measured, not read from the game, and a wrong one draws the ground in the wrong "
        "place. The drawing is relief shading and contour lines over the existing parchment; old "
        "drawings under the new ground stay visible through it. Not seen in the game.",
        "native_acceptance": "unverified",
    }
