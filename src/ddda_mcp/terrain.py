"""Heightfield terrain for stage models (map editor milestones M4/M6).

Copyright (c) 2026 Thingolus. MIT.

Turns a grid of heights into a single-mesh static model in the reviewed
28-byte terrain vertex format, with the triangle facing that shipped
open-world terrain uses: across 238,792 terrain-format triangles in the
st100 cell models, the cross product of (b - a) and (c - a) agrees with the
stored vertex normal on 99.9%. Open-world cell models are cell-local, with
x and z running from 0 to 10,000 per cell.

Heights come from a binary PGM image (P5, 8 or 16 bit; value 0 maps to the
base height and the maximum value to base + range) or from JSON
{"heights": [[...], ...]} holding absolute values. Row 0 lies at the lowest
z; `flip_rows` reverses that. Neighbouring cells are not consulted, so
matching heights along shared edges is the author's job.
"""

import json
import math
import re
import struct

from .common import ToolFailure
from .mod_mesh import parse_mod
from .mod_write import (
    append_static_mesh,
    build_static_mod,
    encode_vertex,
    smooth_normals,
    template_extra,
    writable_format,
)

CELL_SIZE = 10000.0
MAX_SIDE = 255  # 255 x 255 = 65,025 vertices, inside the 16-bit index range
MAX_HEIGHTMAP = 8 * 1024 * 1024


def invalid(message):
    raise ToolFailure("terrain_invalid", message)


def read_pgm(data, base=0.0, height_range=1000.0):
    match = re.match(
        rb"P5(?:\s+|#[^\n]*\n)+(\d{1,5})(?:\s+|#[^\n]*\n)+(\d{1,5})(?:\s+|#[^\n]*\n)+(\d{1,5})\s", data
    )
    if match is None:
        invalid("Expected a binary PGM (P5) heightmap.")
    width, rows, maximum = (int(g) for g in match.groups())
    if not (2 <= width <= MAX_SIDE and 2 <= rows <= MAX_SIDE and 1 <= maximum <= 65535):
        invalid("Heightmaps are 2-255 samples per side with a maximum value of 1-65535.")
    wide = maximum > 255
    body = data[match.end() :]
    if len(body) != width * rows * (2 if wide else 1):
        invalid("PGM pixel data does not match its header.")
    values = struct.unpack(f">{width * rows}H", body) if wide else body
    if max(values) > maximum:
        invalid("PGM holds a value above its declared maximum.")
    scale = height_range / maximum
    return [[base + values[row * width + col] * scale for col in range(width)] for row in range(rows)]


def read_heightmap(data, base=0.0, height_range=1000.0, flip_rows=False):
    if len(data) > MAX_HEIGHTMAP:
        invalid("Heightmap file exceeds 8 MiB.")
    if not (math.isfinite(base) and math.isfinite(height_range)):
        invalid("Base height and range must be finite.")
    if data[:2] == b"P5":
        heights = read_pgm(data, base, height_range)
    else:
        try:
            document = json.loads(data.decode("utf-8"))
            heights = document["heights"]
        except (UnicodeError, ValueError, KeyError, TypeError) as exc:
            raise ToolFailure("terrain_invalid", "Expected a P5 PGM or JSON with a heights grid.") from exc
    heights = check_heights(heights)
    return heights[::-1] if flip_rows else heights


def check_heights(heights):
    if not isinstance(heights, list) or not 2 <= len(heights) <= MAX_SIDE:
        invalid("A heights grid needs 2-255 rows.")
    width = len(heights[0]) if isinstance(heights[0], list) else 0
    if not 2 <= width <= MAX_SIDE:
        invalid("A heights grid needs 2-255 columns.")
    out = []
    for row in heights:
        if not isinstance(row, list) or len(row) != width:
            invalid("Every heights row needs the same number of columns.")
        for value in row:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or abs(value) > 1e7
            ):
                invalid("Heights must be finite numbers within 10,000,000 units.")
        out.append([float(v) for v in row])
    return out


def heightfield_geometry(heights, size_x=CELL_SIZE, size_z=CELL_SIZE, origin=(0.0, 0.0), uv_repeat=1.0):
    """Positions, upward-facing triangles and UVs for a regular grid of heights."""
    heights = check_heights(heights)
    rows, cols = len(heights), len(heights[0])
    if not all(math.isfinite(v) for v in (size_x, size_z, *origin, uv_repeat)) or size_x <= 0 or size_z <= 0:
        invalid("Terrain size, origin and UV repeat must be finite and sizes positive.")
    positions, uvs = [], []
    for row in range(rows):
        for col in range(cols):
            fx, fz = col / (cols - 1), row / (rows - 1)
            positions.append((origin[0] + fx * size_x, heights[row][col], origin[1] + fz * size_z))
            uvs.append((fx * uv_repeat, fz * uv_repeat))
    triangles = []
    for row in range(rows - 1):
        for col in range(cols - 1):
            a = row * cols + col  # (x0, z0)
            b = a + 1  # (x1, z0)
            c = a + cols  # (x0, z1)
            d = c + 1  # (x1, z1)
            triangles += [(a, c, b), (b, c, d)]
    return positions, triangles, uvs


def terrain_model(
    donor_raw,
    heights,
    size_x=CELL_SIZE,
    size_z=CELL_SIZE,
    origin=(0.0, 0.0),
    uv_repeat=1.0,
    template_mesh=None,
    keep_meshes=False,
):
    """A model of the heightfield in the donor's structure and material.

    By default the result holds the terrain as its only mesh. With
    keep_meshes the terrain is added to the donor as one more mesh and every
    donor mesh stays as it is (sky, fog, scenery that is not ground).
    """
    positions, triangles, uvs = heightfield_geometry(heights, size_x, size_z, origin, uv_repeat)
    normals = smooth_normals(positions, triangles)
    if any(n[1] <= 0 for n in normals):
        invalid("Terrain normals do not face upward; the grid is degenerate.")
    vertex_format = writable_format(donor_raw, template_mesh, fallback=not keep_meshes)
    extra = template_extra(donor_raw, template_mesh, fallback=not keep_meshes)
    records = [
        encode_vertex(p, n, uv, extra=extra, vertex_format=vertex_format)
        for p, n, uv in zip(positions, normals, uvs, strict=True)
    ]
    if keep_meshes:
        raw = append_static_mesh(donor_raw, records, triangles, template_mesh)
    else:
        raw = build_static_mod(donor_raw, records, triangles, template_mesh)
    lows = [min(row) for row in heights]
    highs = [max(row) for row in heights]
    return raw, {
        "mesh": parse_mod(raw)["mesh_count"] - 1,
        "rows": len(heights),
        "columns": len(heights[0]),
        "vertices": len(positions),
        "triangles": len(triangles),
        "height_min": min(lows),
        "height_max": max(highs),
        "spacing": [size_x / (len(heights[0]) - 1), size_z / (len(heights) - 1)],
        "edges": {
            "z_min": heights[0],
            "z_max": heights[-1],
            "x_min": [row[0] for row in heights],
            "x_max": [row[-1] for row in heights],
        }
        if max(len(heights), len(heights[0])) <= 33
        else None,
    }


def sample_heights(positions, triangles, rows, cols, size_x=CELL_SIZE, size_z=CELL_SIZE, origin=(0.0, 0.0)):
    """Highest surface height at each grid point; uncovered points take the nearest covered value.

    Returns (heights, covered fraction). Triangles are projected onto x/z, so
    overhangs and walls collapse to the top surface.
    """
    if not (2 <= rows <= MAX_SIDE and 2 <= cols <= MAX_SIDE):
        invalid("Sample grids are 2-255 points per side.")
    if not triangles:
        invalid("There is no geometry to sample.")
    step_x, step_z = size_x / (cols - 1), size_z / (rows - 1)
    grid = [[None] * cols for _ in range(rows)]
    slack = 1e-6
    for a, b, c in triangles:
        pa, pb, pc = positions[a], positions[b], positions[c]
        det = (pb[2] - pc[2]) * (pa[0] - pc[0]) + (pc[0] - pb[0]) * (pa[2] - pc[2])
        if abs(det) < 1e-9:
            continue
        col_lo = max(0, math.ceil((min(pa[0], pb[0], pc[0]) - origin[0]) / step_x - slack))
        col_hi = min(cols - 1, math.floor((max(pa[0], pb[0], pc[0]) - origin[0]) / step_x + slack))
        row_lo = max(0, math.ceil((min(pa[2], pb[2], pc[2]) - origin[1]) / step_z - slack))
        row_hi = min(rows - 1, math.floor((max(pa[2], pb[2], pc[2]) - origin[1]) / step_z + slack))
        for row in range(row_lo, row_hi + 1):
            z = origin[1] + row * step_z
            for col in range(col_lo, col_hi + 1):
                x = origin[0] + col * step_x
                wa = ((pb[2] - pc[2]) * (x - pc[0]) + (pc[0] - pb[0]) * (z - pc[2])) / det
                wb = ((pc[2] - pa[2]) * (x - pc[0]) + (pa[0] - pc[0]) * (z - pc[2])) / det
                wc = 1.0 - wa - wb
                if min(wa, wb, wc) < -1e-4:
                    continue
                y = wa * pa[1] + wb * pb[1] + wc * pc[1]
                if grid[row][col] is None or y > grid[row][col]:
                    grid[row][col] = y
    covered = [(r, c) for r in range(rows) for c in range(cols) if grid[r][c] is not None]
    if not covered:
        invalid("No grid point lies over the geometry; check size and origin.")
    fraction = len(covered) / (rows * cols)
    if fraction < 1.0:
        # breadth-first fill from covered points, so holes take a neighbouring height
        from collections import deque

        queue = deque(covered)
        while queue:
            r, c = queue.popleft()
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= nr < rows and 0 <= nc < cols and grid[nr][nc] is None:
                    grid[nr][nc] = grid[r][c]
                    queue.append((nr, nc))
    return grid, fraction


def heightmap_pgm(heights):
    """16-bit binary PGM plus the base height and range that map it back."""
    heights = check_heights(heights)
    low = min(min(row) for row in heights)
    high = max(max(row) for row in heights)
    span = high - low
    values = [round((v - low) / span * 65535) if span else 0 for row in heights for v in row]
    header = f"P5\n{len(heights[0])} {len(heights)}\n65535\n".encode()
    return header + struct.pack(f">{len(values)}H", *values), low, span


def surface_query(vertices, triangles, buckets=32):
    """Return a function (x, z) -> list of surface heights over that point."""
    if not triangles:
        invalid("There is no geometry to query.")
    xs = [v[0] for v in vertices]
    zs = [v[2] for v in vertices]
    x0, z0 = min(xs), min(zs)
    span_x, span_z = (max(xs) - x0) or 1.0, (max(zs) - z0) or 1.0
    grid = {}

    def slot(x, z):
        return (
            max(0, min(buckets - 1, int((x - x0) / span_x * buckets))),
            max(0, min(buckets - 1, int((z - z0) / span_z * buckets))),
        )

    for triangle in triangles:
        pa, pb, pc = (vertices[i] for i in triangle)
        lo = slot(min(pa[0], pb[0], pc[0]), min(pa[2], pb[2], pc[2]))
        hi = slot(max(pa[0], pb[0], pc[0]), max(pa[2], pb[2], pc[2]))
        for i in range(lo[0], hi[0] + 1):
            for j in range(lo[1], hi[1] + 1):
                grid.setdefault((i, j), []).append((pa, pb, pc))

    def heights(x, z):
        if not (x0 - 1e-3 <= x <= x0 + span_x + 1e-3 and z0 - 1e-3 <= z <= z0 + span_z + 1e-3):
            return []
        out = []
        for pa, pb, pc in grid.get(slot(x, z), ()):
            det = (pb[2] - pc[2]) * (pa[0] - pc[0]) + (pc[0] - pb[0]) * (pa[2] - pc[2])
            if abs(det) < 1e-9:
                continue
            wa = ((pb[2] - pc[2]) * (x - pc[0]) + (pc[0] - pb[0]) * (z - pc[2])) / det
            wb = ((pc[2] - pa[2]) * (x - pc[0]) + (pa[0] - pc[0]) * (z - pc[2])) / det
            if min(wa, wb, 1.0 - wa - wb) >= -1e-4:
                out.append(wa * pa[1] + wb * pb[1] + (1.0 - wa - wb) * pc[1])
        return out

    return heights


LEVEL_STRENGTH = 0.98


def brush_delta(brushes):
    """Height change delta(x, y, z) from round brushes, applied in the order given.

    A brush is {x, z, radius, inner_radius=0, min_y=None, max_y=None} plus
    either `height` (raise or lower by that much) or `level` (pull toward
    that absolute height). Its weight is 1 inside inner_radius with a
    cosine falloff to 0 at radius, and it skips points whose original y is
    outside [min_y, max_y]. A raise brush adds weight * height; a level
    brush moves the height reached so far by weight * strength * (level -
    height). `strength` defaults to 0.98: shipped collision has no
    zero-area triangles (0 of 502,814 sampled), and a full flatten turns
    every vertical face into one, so 2% of the relief is kept.
    Coordinates are those of the file being edited (cell-local for
    open-world cells). The returned function has `reaches(x, z)`, true
    where any brush has weight.
    """
    checked = []
    if not 1 <= len(brushes) <= 64:
        invalid("Give 1-64 brushes.")
    for brush in brushes:
        try:
            x, z, radius = (float(brush[key]) for key in ("x", "z", "radius"))
            height, level = brush.get("height"), brush.get("level")
            if (height is None) == (level is None):
                invalid("A brush needs either height or level.")
            amount = float(level if height is None else height)
            strength = float(brush.get("strength") or LEVEL_STRENGTH)
            if height is not None and brush.get("strength") is not None:
                invalid("Only level brushes take a strength.")
            inner = float(brush.get("inner_radius") or 0.0)
            low, high = brush.get("min_y"), brush.get("max_y")
            low = -math.inf if low is None else float(low)
            high = math.inf if high is None else float(high)
        except (KeyError, TypeError, ValueError) as exc:
            raise ToolFailure("invalid_parameters", "Brushes need x, z, radius and height or level.") from exc
        if (
            not all(math.isfinite(v) for v in (x, z, radius, amount, inner, strength))
            or not 0 < strength <= 1
            or not 0 < radius <= 1e6
            or (height is not None and not 0 < abs(amount) <= 1e5)
            or (level is not None and abs(amount) > 1e6)
            or not 0 <= inner < radius
            or math.isnan(low)
            or math.isnan(high)
            or low > high
        ):
            invalid("Brush radius, height, level, inner_radius or y range is out of bounds.")
        checked.append((x, z, radius, amount, strength if level is not None else None, inner, low, high))

    def delta(x, y, z):
        current = y
        for bx, bz, radius, amount, strength, inner, low, high in checked:
            if not low <= y <= high:
                continue
            distance = math.hypot(x - bx, z - bz)
            if distance >= radius:
                continue
            weight = 1.0
            if distance > inner:
                weight = 0.5 * (1.0 + math.cos(math.pi * (distance - inner) / (radius - inner)))
            current += weight * (amount if strength is None else strength * (amount - current))
        return current - y

    def reaches(x, z):
        return any(math.hypot(x - b[0], z - b[1]) < b[2] for b in checked)

    delta.reaches = reaches
    return delta


MODEL_TYPE, COLLISION_TYPE, WAY_TYPE, LAYOUT_TYPE = 0x58A15856, 0x51FC779F, 0x5F36B659, 0x15302EF4
START_TYPE = 0x671F21DA
START_POSITION = re.compile(r"^(.*:mpArray/\d+/\d+:Pos)/([0-2])$")
SHARED_ARCHIVE = "nativePC/rom/game_main.arc"
CELL_NAME = re.compile(r"st\d{3}[a-z]?_(\d{1,3})m(\d{1,3})n")
STAGE_GEOMETRY = re.compile(r"^scr\\st\d{3}\\(model|collision)\\", re.IGNORECASE)
SCULPT_FORMAT = "ddda_sculpt_v1"


def _shift_layout(payload, delta):
    """Shift LOT placement heights through the named-field patcher. Returns (bytes, stats)."""
    from .encounters import encounter_fields
    from .game_parameters import patch

    _meta, fields = encounter_fields(payload)
    positions = {}
    for field in fields:
        parts = field.path.split("/")
        if len(parts) == 4 and parts[2] == "mPosition":
            positions.setdefault(int(parts[1]), {})[int(parts[3])] = field.value
    edits, largest = [], 0.0
    for record, position in sorted(positions.items()):
        if set(position) != {0, 1, 2}:
            continue
        shift = float(delta(position[0], position[1], position[2]))
        target = struct.unpack("<f", struct.pack("<f", position[1] + shift))[0]
        if target != position[1]:
            edits.append({"path": f"$/{record}/mPosition/1", "expected": position[1], "value": target})
            largest = max(largest, abs(target - position[1]))
    result = payload
    for start in range(0, len(edits), 100):
        result, _changed = patch(result, edits[start : start + 100])
    return result, {"placements": len(positions), "moved": len(edits), "largest_shift": largest}


def _shift_start_points(payload, delta):
    """Shift rStartPos entry/restart heights (the `Pos` of each record). Returns (bytes, stats).

    Party offsets (`OfsPos`) are relative and stay. Records left at the
    origin are unused slots and stay too.
    """
    from .game_parameters import parse, patch

    _meta, fields = parse(payload)
    points = {}
    for field in fields:
        match = START_POSITION.match(field.path)
        if match and isinstance(field.value, float):
            points.setdefault(match.group(1), {})[int(match.group(2))] = field.value
    edits, largest, used = [], 0.0, 0
    for prefix, position in sorted(points.items()):
        if set(position) != {0, 1, 2} or not any(position.values()):
            continue
        used += 1
        shift = float(delta(position[0], position[1], position[2]))
        target = struct.unpack("<f", struct.pack("<f", position[1] + shift))[0]
        if target != position[1]:
            edits.append({"path": f"{prefix}/1", "expected": position[1], "value": target})
            largest = max(largest, abs(target - position[1]))
    result = payload
    for start in range(0, len(edits), 100):
        result, _changed = patch(result, edits[start : start + 100])
    return result, {"points": used, "moved": len(edits), "largest_shift": largest}


def sculpt_archive(assets, archive_id, delta, master=True, anchored=None, only=None):
    """Apply one world-space height change to an archive's geometry, waypoints and placements.

    delta(x, y, z) is in world coordinates. Stage models and collision files
    (entries under scr\\stNNN\\model or \\collision) are deformed in place:
    cell-named entries are cell-local and are converted with the cell's
    origin; other such entries are taken as world coordinates, but only
    when `master` says the archive is a stage's master archive. WAY nodes
    and LOT placements are world coordinates. Entries the change does not
    reach stay byte-identical. Returns None when nothing in the archive
    moves, otherwise the repacked archive id with per-entry statistics.
    `anchored`, when given, replaces delta for waypoints, placements and
    start positions (the stage sculpt passes the change of the ground under
    each point). `only(type_hash, name)`, when given, limits the edit to the
    entries it accepts.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import mesh_positions, parse_mod
    from .mod_write import deform_heights
    from .sbc import deform_collision
    from .way import shift_waypoints

    _, raw = assets.read(archive_id, "asset_archive")
    replacements, changed, not_editable, unknown_space, untouched = [], [], [], 0, 0
    for row in arc_table(raw):
        kind = row["type_hash"]
        if kind not in (MODEL_TYPE, COLLISION_TYPE, WAY_TYPE, LAYOUT_TYPE, START_TYPE):
            continue
        if only is not None and not only(kind, row["name"]):
            continue
        local = delta if kind in (MODEL_TYPE, COLLISION_TYPE) or anchored is None else anchored
        if kind in (MODEL_TYPE, COLLISION_TYPE):
            if STAGE_GEOMETRY.match(row["name"]) is None:
                continue
            cell = CELL_NAME.search(row["name"].rsplit("\\", 1)[-1])
            if cell is not None:
                ox = CELL_SIZE * (int(cell.group(2)) - 50)
                oz = CELL_SIZE * (int(cell.group(1)) - 50)

                def local(x, y, z, ox=ox, oz=oz):
                    return delta(x + ox, y, z + oz)

            elif not master:
                unknown_space += 1
                continue
        payload = unpack_entry(raw, row)
        label = {
            MODEL_TYPE: "mod",
            COLLISION_TYPE: "sbc",
            WAY_TYPE: "way",
            LAYOUT_TYPE: "lot",
            START_TYPE: "stp",
        }[kind]
        try:
            if kind == MODEL_TYPE:
                new, stats = deform_heights(payload, local)
            elif kind == COLLISION_TYPE:
                new, stats = deform_collision(payload, local)
            elif kind == WAY_TYPE:
                new, stats = shift_waypoints(payload, local)
            elif kind == START_TYPE:
                new, stats = _shift_start_points(payload, local)
            else:
                new, stats = _shift_layout(payload, local)
        except ToolFailure as exc:
            left = None
            if kind == MODEL_TYPE:
                try:
                    model = parse_mod(payload)
                    left = 0
                    for mesh in model["meshes"]:
                        try:
                            positions = mesh_positions(payload, model, mesh)
                        except ToolFailure:
                            continue
                        left += sum(1 for p in positions.values() if local(*p))
                except ToolFailure:
                    left = None
            if left != 0:
                not_editable.append(
                    {
                        "entry": row["index"],
                        "name": row["name"],
                        "format": label,
                        "reason": str(exc)[:160],
                        "vertices_left_in_place": left,
                    }
                )
            continue
        if new == payload:
            untouched += 1
            continue
        extracted = assets.extract(archive_id, row["index"])
        blob = assets.blob(new, {"format": SCULPT_FORMAT, "source_entry": extracted["artifact_id"]})
        replacements.append(
            {
                "index": row["index"],
                "artifact_id": blob["artifact_id"],
                "expected_sha256": extracted["content_sha256"],
            }
        )
        changed.append({"entry": row["index"], "name": row["name"], "format": label, **stats})
    if not replacements:
        return None
    repacked = assets.repack(archive_id, replacements)
    return {
        "repacked_archive_id": repacked["artifact_id"],
        "changed": changed,
        "unchanged_entries": untouched,
        "not_editable": not_editable,
        "geometry_in_unknown_coordinates": unknown_space,
    }


def sculpt_stage(assets, config, stage, brushes, max_archives=600, bases=None):
    """Sculpt a stage: find its archives near the brushes and apply sculpt_archive to each.

    Open-world cell archives are considered when their cell lies within one
    cell of a brush; archives without a cell (interior masters, layouts)
    are always considered. Model and collision vertices move by the brush
    change at their own height; waypoint nodes, placements and start
    positions move by the change of the collision surface nearest to them,
    so they keep their height above the ground. The stage's entry points
    live in the shared game_main.arc; a changed copy of it is produced only
    when one of them is under a brush. Nothing is deployed: the result lists
    private repacked archives with the game paths they would replace.
    `bases` ({target: (archive id, bytes)}, from candidate_bases) makes the
    sculpt continue from earlier candidates of those archives instead of
    the installed files.
    """
    from .stage_scene import ground_heights, stage_archive_rows

    delta = brush_delta(brushes)
    ground = {}
    bases = bases or {}
    overrides = {target: raw for target, (_id, raw) in bases.items()}

    def anchored(x, y, z):
        """Change of the ground under a waypoint or placement: the collision height nearest to it."""
        if not delta.reaches(x, z):
            return 0.0
        heights = ground_heights(config, stage, x, z, ground, overrides)["heights"]
        return delta(x, min(heights, key=lambda h: abs(h - y)) if heights else y, z)

    lo_x = min(float(b["x"]) - float(b["radius"]) for b in brushes) - CELL_SIZE
    hi_x = max(float(b["x"]) + float(b["radius"]) for b in brushes) + CELL_SIZE
    lo_z = min(float(b["z"]) - float(b["radius"]) for b in brushes) - CELL_SIZE
    hi_z = max(float(b["z"]) + float(b["radius"]) for b in brushes) + CELL_SIZE
    selected = []
    rows = stage_archive_rows(config, stage)
    # In a stage with cell archives the master holds backdrop models (sea, far
    # terrain) in other coordinate spaces, so only cell-named geometry is edited.
    open_world = any(row["cell_m"] is not None for _path, row in rows)
    for path, row in rows:
        if row["cell_m"] is not None:
            x0 = CELL_SIZE * (row["cell_n"] - 50)
            z0 = CELL_SIZE * (row["cell_m"] - 50)
            if x0 + CELL_SIZE < lo_x or x0 > hi_x or z0 + CELL_SIZE < lo_z or z0 > hi_z:
                continue
        selected.append((path, row))
    if len(selected) > max_archives:
        raise ToolFailure("scene_limit", f"The brushes touch more than {max_archives} archives.")
    archives, problems, totals = [], [], {"mod": 0, "sbc": 0, "way": 0, "lot": 0, "stp": 0}
    unknown_space = 0
    entry_points = f"scr\\st{stage:03d}\\etc\\st{stage:03d}"
    if (config.game / SHARED_ARCHIVE).is_file():
        selected.append((config.game / SHARED_ARCHIVE, {"layer": "shared"}))
    for path, row in selected:
        relative = path.relative_to(config.game).as_posix()
        opened = {"artifact_id": bases[relative][0]} if relative in bases else assets.open(relative)
        if row["layer"] == "shared":
            result = sculpt_archive(
                assets,
                opened["artifact_id"],
                delta,
                master=False,
                anchored=anchored,
                only=lambda kind, name: kind == START_TYPE and name.lower() == entry_points,
            )
        else:
            result = sculpt_archive(
                assets,
                opened["artifact_id"],
                delta,
                master=row["layer"] == "master" and not open_world,
                anchored=anchored,
            )
        if result is None:
            continue
        for entry in result["changed"]:
            totals[entry["format"]] += 1
        unknown_space += result["geometry_in_unknown_coordinates"]
        problems += [{"archive": relative, **p} for p in result["not_editable"]]
        archives.append(
            {
                "target": relative,
                "layer": row["layer"],
                "repacked_archive_id": result["repacked_archive_id"],
                "continued_from": bases[relative][0] if relative in bases else None,
                "changed": result["changed"],
            }
        )
    if not archives:
        raise ToolFailure("invalid_parameters", "The brushes move nothing in this stage.")
    return {
        "stage": stage,
        "archives_considered": len(selected),
        "archives": archives,
        "changed_entries": totals,
        "not_editable": problems[:50],
        "geometry_in_unknown_coordinates": unknown_space,
        "native_acceptance": "unverified",
    }


SCULPT_LIMITS = (
    "Only heights of existing vertices change. Positions inside quest and AI scripts, enemy group "
    "areas, effects, sounds, zones, water and far-distance models are not moved, and neighbouring "
    "archives are edited only where a brush reaches them."
)


def sculpt_report(assets, config, stage, brushes, base_archives=()):
    """sculpt_stage plus an offline check of every produced archive against the game's copy.

    base_archives is [(target, archive id)] of earlier candidates to continue from.
    """
    from .stage_check import candidate_bases, validate
    from .stages import classify

    result = sculpt_stage(
        assets, config, stage, brushes, bases=candidate_bases(config, assets, list(base_archives))
    )
    moved_vertices = 0
    for archive in result["archives"]:
        base = (config.game / archive["target"]).read_bytes()
        _, raw = assets.read(archive["repacked_archive_id"], "asset_archive")
        row = classify(archive["target"].split("nativePC/", 1)[-1])
        cell_local = bool(row and row["cell_m"] is not None and row["layer"] == "split")
        check = validate(raw, base, cell_local=cell_local)
        archive["verdict"] = check["verdict"]
        archive["new_findings"] = [f for f in check["findings"] if not f.get("pre_existing")][:10]
        moved_vertices += sum(e["moved"] for e in archive["changed"] if e["format"] == "mod")
    warnings = []
    stuck = [p for p in result["not_editable"] if p["format"] in ("mod", "sbc")]
    result["consistent"] = not stuck
    if stuck:
        names = ", ".join(sorted({p["name"].rsplit("\\", 1)[-1] for p in stuck})[:6])
        warnings.append(
            f"Not usable as it is: {names} could not be edited and keep their old shape while other "
            "files moved, so what you see and what you stand on would disagree. Reasons are under "
            "not_editable. A level brush at full strength is refused wherever it would flatten a "
            "vertical collision face; use the default strength or a smaller area."
        )
    if moved_vertices < 8:
        warnings.append(
            "Fewer than 8 model vertices lie under the brushes. Sculpting moves existing "
            "vertices only, so large flat polygons cannot be shaped without adding geometry."
        )
    if any(a["layer"] == "shared" for a in result["archives"]):
        warnings.append(
            "An entry point of this stage is under a brush. Entry points live in game_main.arc, "
            "which every stage shares, so a changed copy of that archive is part of this result."
        )
    if result["geometry_in_unknown_coordinates"]:
        warnings.append(
            "Some models or collision files in the affected archives use coordinates that are "
            "not established (water planes, backdrops) and were left as they are."
        )
    return {
        **result,
        "warnings": warnings,
        "next_step": "Check with scripts/stage_profile.py check, giving every archive as a "
        "--target <target> --asset <repacked_archive_id> pair; apply them together.",
        "limitations": SCULPT_LIMITS,
    }


RECORD_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,23}")
RESERVED_RECORDS = {
    "A",
    "B",
    "C",
    "C2",
    "D",
    "D2",
    "DM",
    "E",
    "G",
    "N",
    "P",
    "R1",
    "R2",
    "R3",
    "T",
    "T2",
    "W1",
    "NC1",
    "NC2",
    "NC3",
    "NC4",
    "NC5",
    "NC6",
    "NC7",
}


def sculpt_record_path(folder, name):
    """Path for a new named sculpt record; refuses bad, built-in and already used names."""
    if not isinstance(name, str) or RECORD_NAME.fullmatch(name) is None or name.upper() in RESERVED_RECORDS:
        invalid("Candidate names are 1-24 letters, digits or underscores and not a built-in candidate key.")
    target = folder / f"sculpt_{name}.json"
    if target.exists() or (folder / f"candidate_{name}.json").exists():
        invalid(f"A candidate named {name} already exists.")
    return target


def save_sculpt_record(folder, name, report, brushes):
    """Store a sculpt result as sculpt_<name>.json so the trial scripts can take --candidate <name>."""
    import json

    target = sculpt_record_path(folder, name)
    if report.get("consistent") is False:
        invalid("This sculpt left a model or collision file behind and is not saved as a candidate.")
    folder.mkdir(parents=True, exist_ok=True)
    record = {
        "format": SCULPT_FORMAT,
        "stage": report["stage"],
        "brushes": brushes,
        "archives": [
            {"target": a["target"], "asset": a["repacked_archive_id"], "verdict": a.get("verdict")}
            for a in report["archives"]
        ],
        "changed_entries": report["changed_entries"],
        "native_acceptance": "unverified",
    }
    target.write_text(json.dumps(record, indent=1), encoding="utf-8")
    return target


def terrain_model_layers(
    donor_raw,
    heights,
    size_x=CELL_SIZE,
    size_z=CELL_SIZE,
    origin=(0.0, 0.0),
    uv_repeat=1.0,
    gentle_mesh=0,
    steep_mesh=0,
    slope=0.6,
    keep_original=False,
):
    """A terrain model in two of the donor's materials: gentle ground in one, steep ground in another.

    Each triangle of the heightfield goes to the steep mesh when its rise over run exceeds `slope`,
    else to the gentle mesh; both are appended in their template mesh's material and vertex format,
    then the donor's own meshes are removed (kept with keep_original; the new ones are last). Shared vertices are written once per mesh, with the
    smooth normals of the whole grid, so the two materials meet without a crack.
    """
    from .mod_write import remove_static_mesh

    if not (isinstance(slope, (int, float)) and math.isfinite(slope) and 0.0 < slope <= 20.0):
        invalid("slope (rise over run) is above 0 and at most 20.")
    positions, triangles, uvs = heightfield_geometry(heights, size_x, size_z, origin, uv_repeat)
    normals = smooth_normals(positions, triangles)
    groups = {gentle_mesh: [], steep_mesh: []}
    for tri in triangles:
        a, b, c = (positions[i] for i in tri)
        ux, uy, uz = (b[k] - a[k] for k in range(3))
        vx, vy, vz = (c[k] - a[k] for k in range(3))
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        steep = math.hypot(nx, nz) > slope * abs(ny)
        groups[steep_mesh if steep else gentle_mesh].append(tri)
    raw = donor_raw
    original = parse_mod(donor_raw)["mesh_count"]
    counts = {}
    for template, tris in groups.items():
        if not tris:
            continue
        used = sorted({i for tri in tris for i in tri})
        local = {old: new for new, old in enumerate(used)}
        vertex_format = writable_format(donor_raw, template, fallback=False)
        extra = template_extra(donor_raw, template, fallback=False)
        records = [
            encode_vertex(positions[i], normals[i], uvs[i], extra=extra, vertex_format=vertex_format)
            for i in used
        ]
        raw = append_static_mesh(raw, records, [tuple(local[i] for i in tri) for tri in tris], template)
        counts[template] = len(tris)
    for _ in range(0 if keep_original else original):
        raw = remove_static_mesh(raw, 0)
    if not keep_original:
        from .mod_write import refit_static_bounds

        raw = refit_static_bounds(raw)  # the donor's box and group spheres would stay otherwise
    return raw, {
        "meshes": parse_mod(raw)["mesh_count"],
        "gentle_triangles": len(groups[gentle_mesh]) if gentle_mesh != steep_mesh else len(triangles),
        "steep_triangles": len(groups[steep_mesh]) if gentle_mesh != steep_mesh else 0,
        "slope": slope,
        "templates": {"gentle": gentle_mesh, "steep": steep_mesh},
        "appended": len(counts),
        "vertices": len(positions),
        "triangles": len(triangles),
    }


def append_ground(raw, heights, origin=(0.0, 0.0), uv_repeat=1.0, gentle=None, steep=None, slope=0.6):
    """Add a heightfield to a model as one mesh, or two split by slope; returns (raw, [mesh reports]).

    gentle and steep say whose material each part takes: {"template": mesh of this model}, or
    {"template": mesh, "foreign": (other model bytes, its mesh, material index in this model)}
    for a material brought from another model (see append_static_mesh). Without steep the whole
    ground goes to gentle. Vertices shared by the two parts are written once per mesh with the
    smooth normals of the whole grid, so the materials meet without a crack.
    """
    if not (isinstance(slope, (int, float)) and math.isfinite(slope) and 0.0 < slope <= 20.0):
        invalid("slope (rise over run) is above 0 and at most 20.")
    positions, triangles, uvs = heightfield_geometry(heights, CELL_SIZE, CELL_SIZE, origin, uv_repeat)
    normals = smooth_normals(positions, triangles)
    parts = [(gentle, []), (steep, [])]
    for tri in triangles:
        a, b, c = (positions[i] for i in tri)
        ux, uy, uz = (b[k] - a[k] for k in range(3))
        vx, vy, vz = (c[k] - a[k] for k in range(3))
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        parts[1 if steep is not None and math.hypot(nx, nz) > slope * abs(ny) else 0][1].append(tri)
    reports = []
    for kind, (spec, tris) in zip(("gentle", "steep"), parts, strict=True):
        if not tris:
            continue
        foreign = spec.get("foreign")
        source_raw, source_mesh = (foreign[0], foreign[1]) if foreign else (raw, spec["template"])
        vertex_format = writable_format(source_raw, source_mesh, fallback=False)
        extra = template_extra(source_raw, source_mesh, fallback=False)
        used = sorted({i for tri in tris for i in tri})
        local = {old: new for new, old in enumerate(used)}
        records = [
            encode_vertex(positions[i], normals[i], uvs[i], extra=extra, vertex_format=vertex_format)
            for i in used
        ]
        raw = append_static_mesh(
            raw, records, [tuple(local[i] for i in tri) for tri in tris], spec["template"], foreign=foreign
        )
        reports.append({"part": kind, "mesh": parse_mod(raw)["mesh_count"] - 1, "triangles": len(tris)})
    return raw, reports
