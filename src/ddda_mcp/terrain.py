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
from .mod_write import build_static_mod, encode_vertex, smooth_normals

CELL_SIZE = 10000.0
MAX_SIDE = 255  # 255 x 255 = 65,025 vertices, inside the 16-bit index range
MAX_HEIGHTMAP = 8 * 1024 * 1024


def invalid(message):
    raise ToolFailure("terrain_invalid", message)


def read_pgm(data, base=0.0, height_range=1000.0):
    match = re.match(rb"P5(?:\s+|#[^\n]*\n)+(\d{1,5})(?:\s+|#[^\n]*\n)+(\d{1,5})(?:\s+|#[^\n]*\n)+(\d{1,5})\s", data)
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
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > 1e7:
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
    donor_raw, heights, size_x=CELL_SIZE, size_z=CELL_SIZE, origin=(0.0, 0.0), uv_repeat=1.0, template_mesh=None
):
    """A single-mesh model of the heightfield in the donor's structure and material."""
    positions, triangles, uvs = heightfield_geometry(heights, size_x, size_z, origin, uv_repeat)
    normals = smooth_normals(positions, triangles)
    if any(n[1] <= 0 for n in normals):
        invalid("Terrain normals do not face upward; the grid is degenerate.")
    records = [encode_vertex(p, n, uv) for p, n, uv in zip(positions, normals, uvs, strict=True)]
    raw = build_static_mod(donor_raw, records, triangles, template_mesh)
    lows = [min(row) for row in heights]
    highs = [max(row) for row in heights]
    return raw, {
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
