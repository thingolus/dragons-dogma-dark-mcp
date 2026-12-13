"""New open-world cells: land where the game has none yet (map editor M10).

Copyright (c) 2026 Thingolus. MIT.

The executable names 1,320 open-world cells for each kind of cell archive (terrain, layout, detail,
waypoints): the full grid m 40..72 by n 30..69 (read from its strings; docs/MAP_EDITOR_RESEARCH.md,
"New cells"). Only 418 of those cells have a terrain archive on disk; the game skips the others. A
new terrain archive at a registered, empty cell's path is therefore new land that needs no change
to the executable, if the game loads a cell archive that appears where it had none. That is the
assumption this module makes possible to test; nothing here has been seen in the game.

A new cell is built from a donor cell's archive: its material file and the textures that material
binds (inside the donor archive), a 65 by 65 heightfield mesh in the donor's terrain material, and
both collision files generated from that mesh (the walked-on file in the floor group, the second
file with the donor's kind). Heights are a base height plus round hills, faded into the
neighbouring cells' ground near the borders so the new land meets the old. The cell has no
placements, waypoints, effects or sounds. The result is a private archive for a path that does not
exist yet; the journaled profile adds it and removes it again on restore.
"""

import hashlib
import math
import re
import struct
import zlib
from collections import Counter

from .common import ToolFailure

MAX_SIDE = 4  # cells along each side of a block of new land
REGISTERED_M = range(40, 73)
REGISTERED_N = range(30, 70)
NEW_ARCHIVE = "ddda_new_archive_v1"
MOD_TYPE, MRL_TYPE, SBC_TYPE, TEX_TYPE = 0x58A15856, 0x2749C8A8, 0x51FC779F, 0x241F5DEB
SIDE = 65
# Ambient sound and effect resources a terrain cell carries (XFS sequence, SPAC bank, DNRS, SREQ,
# zon zone, EFL effect list, epv): shared by the cells of a region, named by region, not by cell.
AMBIENCE_TYPES = {0x271D08FE, 0x7E33A16C, 0x2D12E086, 0x1BCC4966, 0x1B520B68, 0x6D5AE854, 0x12191BA1}
STEPS = SIDE - 1
CELL = 10000.0


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


POSITION_STEMS = ("mPosition", "target/mPos")


def record_positions(values, record):
    """The position fields of one layout record: [(stem, [x, y, z])] for mPosition and target/mPos.

    Most records keep their place in mPosition; target-only records (letter t, 3,418 shipped) keep it
    in target/mPos and have no mPosition.
    """
    found = []
    for stem in POSITION_STEMS:
        position = [values.get(f"$/{record}/{stem}/{axis}") for axis in range(3)]
        if None not in position:
            found.append((stem, position))
    return found


def tail_of(name):
    """The last segment of an entry name, whatever the separator."""
    return re.split(r"[\\/]", name)[-1]


TARGET_POSITION = re.compile(r"\$/\d+/target/mPos/[012]")


def patch_positions(raw, edits):
    """Write position edits to a layout: mPosition through the reviewed editor, target/mPos directly.

    Target-only records keep their place in a nested AI sensor target (cAISensorTargetGeneralPoint)
    whose fields the reviewed editor reads but does not mark writable. Only the allowlisted
    target/mPos floats are written here, at the offsets the reviewed parser reports, after checking
    the stored value; the result is parsed again and every value compared.
    """
    from .game_parameters import parse, patch

    direct = [e for e in edits if TARGET_POSITION.fullmatch(e["path"])]
    typed = [e for e in edits if not TARGET_POSITION.fullmatch(e["path"])]
    for start in range(0, len(typed), 100):
        raw, _applied = patch(raw, typed[start : start + 100])
    if direct:
        fields = {f.path: f for f in parse(raw)[1]}
        out = bytearray(raw)
        for edit in direct:
            field = fields.get(edit["path"])
            if field is None or field.type != "f32" or field.size != 4:
                invalid(f"{edit['path']} is not a reviewed 32-bit float in this layout.")
            if out[field.offset : field.offset + 4] != struct.pack("<f", edit["expected"]):
                raise ToolFailure("parameter_conflict", f"{edit['path']} does not hold the expected value.")
            struct.pack_into("<f", out, field.offset, edit["value"])
        raw = bytes(out)
        again = {f.path: f.value for f in parse(raw)[1]}
        for edit in direct:
            if again.get(edit["path"]) != struct.unpack("<f", struct.pack("<f", edit["value"]))[0]:
                raise ToolFailure("asset_invalid", f"{edit['path']} did not read back as written.")
    return raw


def _model_meshes(assets, archive_id, cell):
    """Mesh numbers of a new cell's terrain model (one, or two with grass and rock)."""
    from .assets import arc_table, unpack_entry
    from .mod_mesh import parse_mod

    _data, raw = assets.read(archive_id, "asset_archive")
    row = next(
        r for r in arc_table(raw) if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{cell}")
    )
    return list(range(parse_mod(unpack_entry(raw, row))["mesh_count"]))


def grass_and_rock(model_raw, mrl_raw):
    """(gentle, steep) writable mesh numbers whose materials bind grass and rock textures, or None."""
    from .mod_mesh import model_summary
    from .mod_write import WRITABLE
    from .mrl import material_summary

    if mrl_raw is None:
        return None
    summary = model_summary(model_raw)
    bound = {
        entry["name"]: " ".join((b["path"] or "").lower() for b in entry["textures"])
        for entry in material_summary(mrl_raw, summary["materials"])["materials"]
    }
    writable = [m for m in summary["meshes"] if WRITABLE.get(int(m["format"], 16)) == m["stride"]]

    def by_texture(word):
        return next((m["mesh"] for m in writable if word in bound.get(m.get("material"), "")), None)

    gentle, steep = by_texture("grass"), by_texture("rock")
    return (gentle, steep) if gentle is not None and steep is not None else None


def ground_donor(config, cell):
    """A shipped cell's grass and rock materials, for ground built elsewhere (borrow_ground).

    {donor, model, mrl, gentle, steep, textures: archive entries the two materials bind}. Refused
    when the cell has no terrain archive, no material file, or no writable grass and rock meshes.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary
    from .mrl import material_summary

    m, n = parse_cell(cell)
    path = config.game / cell_target(m, n)
    if not path.is_file():
        invalid(f"Cell {cell} has no terrain archive to take ground materials from.")
    raw = path.read_bytes()
    rows = arc_table(raw)
    tail = f"st100_{m}m{n}n"
    model_row = next((r for r in rows if r["type_hash"] == MOD_TYPE and r["name"].endswith(tail)), None)
    mrl_row = next((r for r in rows if r["type_hash"] == MRL_TYPE and r["name"].endswith(tail)), None)
    if model_row is None or mrl_row is None:
        invalid(f"Cell {cell} has no terrain model with a material file.")
    model, mrl = unpack_entry(raw, model_row), unpack_entry(raw, mrl_row)
    layers = grass_and_rock(model, mrl)
    if layers is None:
        invalid(f"Cell {cell} has no writable grass and rock meshes; name a cell of green hills.")
    summary = model_summary(model)
    used = {summary["meshes"][i]["material"] for i in layers}
    wanted = {
        b["path"].lower()
        for entry in material_summary(mrl, summary["materials"])["materials"]
        if entry["name"] in used
        for b in entry["textures"]
        if b["path"]
    }
    return {
        "donor": f"{m}m{n}n",
        "bound": sorted(wanted),
        "model": model,
        "mrl": mrl,
        "gentle": layers[0],
        "steep": layers[1] if layers[1] != layers[0] else None,
        "textures": [
            (r["name"], r["type_hash"], unpack_entry(raw, r), r["quality"], packed_of(raw, r))
            for r in rows
            if r["type_hash"] == TEX_TYPE and r["name"].lower() in wanted
        ],
    }


def borrow_ground(model_raw, mrl_raw, held_textures, ground, heights, template, uv_repeat=8.0, slope=0.6):
    """Add a cell-sized heightfield to a cell's model in another cell's grass and rock materials.

    ground is ground_donor's result. Returns (model, material file, texture entries the archive
    lacks, parts [{part, mesh, triangles, material}]). The materials come into the material file
    under their own names, or with _n added when the name is taken.
    """
    from .mod_mesh import model_summary
    from .mod_write import add_material_name
    from .mrl import append_materials, name_hash, parse_mrl
    from .terrain import append_ground

    summary = model_summary(model_raw)
    donor_meshes = {mesh["mesh"]: mesh for mesh in model_summary(ground["model"])["meshes"]}
    taken = {m["name_hash"] for m in parse_mrl(mrl_raw)["materials"]} | {
        name_hash(name) for name in summary["materials"]
    }
    out, names, wanted, specs = model_raw, {}, [], {}
    for part in ("gentle", "steep"):
        mesh = ground.get(part)
        if mesh is None:
            continue
        source = donor_meshes[mesh]["material"]
        if source not in names:
            name = source
            while name_hash(name) in taken:
                name += "_n"
            taken.add(name_hash(name))
            out, index = add_material_name(out, name)
            names[source] = (name, index)
            wanted.append((source, name))
        specs[part] = {"template": template, "foreign": (ground["model"], mesh, names[source][1])}
    new_mrl, mrl_report = append_materials(mrl_raw, ground["mrl"], wanted)
    out, parts = append_ground(
        out, heights, (0.0, 0.0), uv_repeat, specs["gentle"], specs.get("steep"), slope
    )
    material_of = {v[1]: v[0] for v in names.values()}
    for part in parts:
        part["material"] = material_of[specs[part["part"]]["foreign"][2]]
    bound = {path.lower() for m in mrl_report["materials"] for path in m["textures"]}
    held = {name.lower() for name in held_textures}
    textures = [e for e in ground["textures"] if e[0].lower() in bound and e[0].lower() not in held]
    return out, new_mrl, textures, parts


def parse_cell(cell):
    match = re.fullmatch(r"(\d{2})m(\d{2})n", cell or "")
    if match is None:
        invalid("Name a cell as <m>m<n>n, for example 48m48n.")
    return int(match.group(1)), int(match.group(2))


def cell_target(m, n):
    return f"nativePC/rom/stage/stage100/split/m{m // 10 * 10}/n{n // 10 * 10}/st100_{m}m{n}n.arc"


_SURFACES = {}  # (asset store, archive id) -> ((dx, dz), query); stored archives never change


def new_cell_surface(assets, asset_id):
    """((x, z) offset, cell-local surface query) of a new-cell terrain candidate, built once per archive."""
    from .assets import arc_table, unpack_entry
    from .sbc import model_triangles
    from .stage_scene import GRID_BASE, GRID_SCALE
    from .terrain import surface_query

    key = (str(assets.root), asset_id)
    if key in _SURFACES:
        return _SURFACES[key]
    data, raw = assets.read(asset_id, "asset_archive")
    if data.get("format") != NEW_ARCHIVE or data.get("kind", "terrain") != "terrain":
        invalid("Ground archives must be new-cell terrain candidates (add_world_cell).")
    gm, gn = parse_cell(data.get("cell"))
    row = next(
        (r for r in arc_table(raw) if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{gm}m{gn}n")),
        None,
    )
    if row is None:
        invalid("A ground archive has no terrain model.")
    vertices, triangles, _ = model_triangles(unpack_entry(raw, row))
    if len(_SURFACES) > 256:
        _SURFACES.clear()
    _SURFACES[key] = (
        (GRID_SCALE * (gn - GRID_BASE), GRID_SCALE * (gm - GRID_BASE)),
        surface_query(vertices, triangles),
    )
    return _SURFACES[key]


def packed_of(raw, row):
    """An archive entry's compressed stream as stored, to copy it without compressing it again."""
    return raw[row["offset"] : row["offset"] + row["packed_size"]]


def build_archive(entries):
    """ARC v7 bytes from [(name, type_hash, payload, quality)]; payloads deflated, stored contiguously in table order."""
    if not 1 <= len(entries) <= 8192:
        invalid("An archive holds 1-8192 entries.")
    table = bytearray(80 * len(entries))
    body = bytearray()
    # Every shipped v7 archive starts its payloads at a 32 KiB multiple (0x8000 here).
    start = max(0x8000, (8 + len(table) + 0x7FFF) & ~0x7FFF)
    for number, entry in enumerate(entries):
        # (name, type, payload, quality) or with a fifth item: the payload's compressed stream as a
        # shipped archive stores it, kept as it is (callers verify every entry after building).
        name, kind, payload, quality = entry[:4]
        encoded = name.encode("ascii")
        if len(encoded) >= 64:
            invalid(f"Entry name too long: {name}")
        packed = entry[4] if len(entry) > 4 and entry[4] is not None else zlib.compress(payload, 6)
        offset = start + len(body)
        struct.pack_into(
            "<64sIIII", table, 80 * number, encoded, kind, len(packed), len(payload) | (quality << 29), offset
        )
        body += packed  # contiguous, as in every shipped archive
    header = b"ARC\0" + struct.pack("<HH", 7, len(entries))
    return bytes(header + table + b"\0" * (start - 8 - len(table)) + body)


def check_hills(hills):
    for hill in hills:
        values = [hill.get(k) for k in ("x", "z", "height", "radius")]
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values
        ):
            invalid("A hill is {x, z, height, radius} (world coordinates) with finite numbers.")
        if hill["radius"] <= 0 or abs(hill["height"]) > 100000:
            invalid("A hill needs a positive radius and a height within 100,000.")


def cell_terrain_surface(config, m, n):
    """(x, z) -> heights of an installed cell's terrain model (cell-local), or None without one."""
    from .assets import arc_table, unpack_entry
    from .sbc import model_triangles
    from .terrain import surface_query

    path = config.game / cell_target(m, n)
    if not path.is_file():
        return None
    raw = path.read_bytes()
    row = next(
        (r for r in arc_table(raw) if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{m}m{n}n")),
        None,
    )
    if row is None:
        return None
    try:
        vertices, triangles, _ = model_triangles(unpack_entry(raw, row))
    except ToolFailure:
        return None
    return surface_query(vertices, triangles)


def block_heights(
    config, m, n, cells_m=1, cells_n=1, base_height=None, hills=(), edge_blend=3000.0, shape_from=None
):
    """Heights over a block of cells from (m, n) north and east: 64 steps per cell, one shared grid.

    Base + hills (world coordinates), fitted to the land outside the block's border. With
    shape_from (a cell name), the ground of the block of the same size starting at that cell is
    copied instead of a flat base: its walked-on ground at the same place in the block, shifted so
    its median height meets the base height. Returns (grid, stats); rows follow z and columns
    follow x, as in terrain_model.
    """
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights

    x0, z0 = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    size_x, size_z = CELL * cells_n, CELL * cells_m
    cache = {}

    def old_ground(x, z):
        try:
            return ground_heights(config, 100, x, z, cache)["heights"]
        except ToolFailure:
            return []

    if base_height is None:
        border = []
        for k in range(1, 20 * max(cells_m, cells_n)):
            for x, z in (
                (x0 + size_x * k / (20 * max(cells_m, cells_n)), z0 - 1.0),
                (x0 + size_x * k / (20 * max(cells_m, cells_n)), z0 + size_z + 1.0),
                (x0 - 1.0, z0 + size_z * k / (20 * max(cells_m, cells_n))),
                (x0 + size_x + 1.0, z0 + size_z * k / (20 * max(cells_m, cells_n))),
            ):
                found = old_ground(x, z)
                if found:
                    border.append(max(found))
        if not border:
            invalid("No neighbouring ground to take a height from; give base_height.")
        border.sort()
        base_height = border[len(border) // 2]
    if not (
        isinstance(base_height, (int, float))
        and not isinstance(base_height, bool)
        and math.isfinite(base_height)
        and abs(base_height) <= 1e6
    ):
        invalid("base_height must be a finite number within 1,000,000.")
    check_hills(hills)
    rows, cols = STEPS * cells_m + 1, STEPS * cells_n + 1
    shape, shape_stats = None, None
    if shape_from is not None:
        sm, sn = parse_cell(shape_from)
        sx, sz = GRID_SCALE * (n - sn), GRID_SCALE * (m - sm)  # new place minus copied place
        # The visible terrain models of the copied cells: collision also holds trunks, rocks and walls.
        terrain = {}
        for cm in range(sm, sm + cells_m):
            for cn in range(sn, sn + cells_n):
                terrain[(cm, cn)] = cell_terrain_surface(config, cm, cn)
        shape = []
        for r in range(rows):
            z = z0 + size_z * r / (rows - 1) - sz
            line = []
            for c in range(cols):
                x = x0 + size_x * c / (cols - 1) - sx
                cm = min(sm + cells_m - 1, int((z - GRID_SCALE * (sm - GRID_BASE)) // GRID_SCALE) + sm)
                cn = min(sn + cells_n - 1, int((x - GRID_SCALE * (sn - GRID_BASE)) // GRID_SCALE) + sn)
                surface = terrain.get((cm, cn))
                found = (
                    surface(x - GRID_SCALE * (cn - GRID_BASE), z - GRID_SCALE * (cm - GRID_BASE))
                    if surface
                    else []
                )
                line.append(max(found) if found else None)
            shape.append(line)
        known = sorted(v for line in shape for v in line if v is not None)
        if len(known) < rows * cols // 4:
            invalid(
                f"The block at {shape_from} has ground under fewer than a quarter of the points; pick a cell with land."
            )
        shift = float(base_height) - known[len(known) // 2]
        shape = [[None if v is None else v + shift for v in line] for line in shape]
        shape_stats = {
            "from": shape_from,
            "shift": round(shift, 1),
            "points_without_ground": rows * cols - len(known),
        }
    grid = []
    for r in range(rows):
        z = z0 + size_z * r / (rows - 1)
        row = []
        for c in range(cols):
            x = x0 + size_x * c / (cols - 1)
            h = float(base_height) if shape is None or shape[r][c] is None else shape[r][c]
            for hill in hills:
                d = math.hypot(x - hill["x"], z - hill["z"])
                if d < hill["radius"]:
                    h += hill["height"] * (0.5 + 0.5 * math.cos(math.pi * d / hill["radius"]))
            row.append(h)
        grid.append(row)
    stats = {"base_height": base_height, "edge_blend": None, "shape": shape_stats}
    if edge_blend:
        if not 0 < edge_blend <= min(size_x, size_z) / 2:
            invalid("edge_blend is a distance above 0 and at most half the block's shorter side.")
        grid, stats["edge_blend"] = border_blend(grid, x0, z0, size_x, size_z, float(edge_blend), old_ground)
    return grid, stats


def cell_heights(config, m, n, base_height=None, hills=(), edge_blend=3000.0):
    """A 65 by 65 heights grid over cell m, n (a block of one cell)."""
    return block_heights(config, m, n, 1, 1, base_height, hills, edge_blend)


def fill_gaps(values):
    """Interpolate missing differences between found ones; before the first and after the last, hold the nearest."""
    found = [i for i, v in enumerate(values) if v is not None]
    out = list(values)
    for i in range(found[0]):
        out[i] = values[found[0]]
    for i in range(found[-1] + 1, len(values)):
        out[i] = values[found[-1]]
    for a, b in zip(found, found[1:], strict=False):
        for i in range(a + 1, b):
            out[i] = values[a] + (values[b] - values[a]) * (i - a) / (b - a)
    return out


def border_blend(grid, x0, z0, size_x, size_z, width, old_ground):
    """Fit the grid's border to the neighbours' ground and fade that correction inward; returns (grid, stats).

    The neighbours' ground is read just past each border (1 unit outside the area). A border where at
    least a quarter of the points have ground is joined: its difference to the new height is filled
    along the border where ground is missing. An open border (no neighbour) takes a straight ramp
    between its corner differences, which come from the joined borders. The four border profiles are
    spread over the area with a Coons patch (exact on all four borders, smooth inside), and the
    correction fades out over `width` from the nearest joined border, so open sides keep the new
    heights away from the corners.
    """
    rows, cols = len(grid), len(grid[0])
    last_r, last_c = rows - 1, cols - 1

    def outside(x, z, now):
        found = old_ground(x, z)
        return min(found, key=lambda h: abs(h - now)) - now if found else None

    def xs(c):
        return x0 + size_x * c / last_c

    def zs(r):
        return z0 + size_z * r / last_r

    sides = {
        "south": [outside(xs(c), z0 - 1.0, grid[0][c]) for c in range(cols)],
        "north": [outside(xs(c), z0 + size_z + 1.0, grid[last_r][c]) for c in range(cols)],
        "west": [outside(x0 - 1.0, zs(r), grid[r][0]) for r in range(rows)],
        "east": [outside(x0 + size_x + 1.0, zs(r), grid[r][last_c]) for r in range(rows)],
    }
    found = {name: sum(v is not None for v in values) for name, values in sides.items()}
    joined = {name for name, count in found.items() if count >= len(sides[name]) // 4}
    if not joined:
        return grid, {"border_points_with_ground": found, "joined": [], "largest_change": 0.0}
    profiles = {name: fill_gaps(sides[name]) for name in joined}
    # Each corner: the joined borders meeting there agree on one correction. Ground found at the
    # corner wins over a value a border only held from further along; with ground on both, the
    # larger correction. A border whose end was held ramps from the corner to its first ground,
    # so no step runs along the other border.
    corners = {}
    for corner, (a, ia), (b, ib) in (
        ("sw", ("south", 0), ("west", 0)),
        ("se", ("south", last_c), ("east", 0)),
        ("nw", ("north", 0), ("west", last_r)),
        ("ne", ("north", last_c), ("east", last_r)),
    ):
        ends = [(name, i) for name, i in ((a, ia), (b, ib)) if name in profiles]
        real = [profiles[name][i] for name, i in ends if sides[name][i] is not None]
        values = real or [profiles[name][i] for name, i in ends]
        corners[corner] = max(values, key=abs) if values else 0.0
        for name, i in ends:
            raw_side, profile = sides[name], profiles[name]
            if raw_side[i] is not None:
                profile[i] = corners[corner]
                continue
            step = 1 if i == 0 else -1
            k = i
            while 0 <= k < len(raw_side) and raw_side[k] is None:
                k += step
            run = abs(k - i)
            for j in range(run):
                t = j / run
                profile[i + step * j] = corners[corner] * (1 - t) + profile[k] * t
    ends = {"south": ("sw", "se"), "north": ("nw", "ne"), "west": ("sw", "nw"), "east": ("se", "ne")}
    for name, (first, second) in ends.items():
        if name not in profiles:
            a, b = corners[first], corners[second]
            count = len(sides[name])
            profiles[name] = [a + (b - a) * i / (count - 1) for i in range(count)]
    south, north, west, east = (profiles[name] for name in ("south", "north", "west", "east"))
    out = [list(row) for row in grid]
    largest = 0.0
    for r in range(rows):
        v = r / last_r
        for c in range(cols):
            u = c / last_c
            coons = (
                (1 - v) * south[c]
                + v * north[c]
                + (1 - u) * west[r]
                + u * east[r]
                - (
                    (1 - u) * (1 - v) * south[0]
                    + u * (1 - v) * south[last_c]
                    + (1 - u) * v * north[0]
                    + u * v * north[last_c]
                )
            )
            distance = {
                "south": v * size_z,
                "north": (1 - v) * size_z,
                "west": u * size_x,
                "east": (1 - u) * size_x,
            }
            edge = min(distance[name] for name in joined)
            t = min(1.0, edge / width)
            change = coons * (1 - t * t * (3 - 2 * t))
            out[r][c] += change
            largest = max(largest, abs(change))
    return out, {
        "border_points_with_ground": found,
        "joined": sorted(joined),
        "largest_change": round(largest, 1),
    }


def new_world_cells(
    assets,
    config,
    cell,
    donor_cell,
    cells_m=1,
    cells_n=1,
    base_height=None,
    hills=(),
    edge_blend=3000.0,
    uv_repeat=8.0,
    template_mesh=None,
    ambience=False,
    materials=None,
    slope=0.6,
    shape_from=None,
    host=True,
    far_terrain=True,
    ground="host",
    level=(),
):
    """Build private archives for a block of new open-world cells from `cell` north (m) and east (n).

    ground says which material the drawn ground (the mesh hosted in a shipped neighbour's model)
    takes: "host" is the neighbour's own main ground material; "donor" brings the donor cell's
    material into the neighbour's model and material file, with the textures the donor archive
    holds for it. With materials (two by slope) the donor's two materials are always brought.

    Every cell of the block must be registered and empty. The block shares one heights grid, so
    neighbouring new cells meet exactly; the block's outer border is fitted to the land outside it.
    level lists towers (structures.tower_options) whose ground is levelled first.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary, parse_mod
    from .mrl import material_summary
    from .sbc import collision_from_model, parse_sbc
    from .stage_check import validate
    from .terrain import terrain_model

    m0, n0 = parse_cell(cell)
    if not (
        isinstance(cells_m, int)
        and isinstance(cells_n, int)
        and 1 <= cells_m <= MAX_SIDE
        and 1 <= cells_n <= MAX_SIDE
    ):
        invalid(f"A block of new cells is 1-{MAX_SIDE} cells on each side.")
    if not (isinstance(uv_repeat, (int, float)) and math.isfinite(uv_repeat) and 0 < uv_repeat <= 1000):
        invalid("uv_repeat is above 0 and at most 1,000.")
    block = [(m0 + i, n0 + j) for i in range(cells_m) for j in range(cells_n)]
    for m, n in block:
        if m not in REGISTERED_M or n not in REGISTERED_N:
            invalid(f"Cell {m}m{n}n is outside the grid the game registers (m 40-72, n 30-69).")
        if (config.game / cell_target(m, n)).exists():
            invalid(
                f"Cell {m}m{n}n already has a terrain archive; edit it with replace_stage_ground instead."
            )
    dm, dn = parse_cell(donor_cell)
    donor_target = cell_target(dm, dn)
    donor_path = config.game / donor_target
    if not donor_path.is_file():
        invalid(f"Donor cell {donor_cell} has no terrain archive.")
    donor = donor_path.read_bytes()
    rows = arc_table(donor)
    donor_id = f"{dm}m{dn}n"

    def named(kind, prefix, required=True):
        tail = f"{prefix}{donor_id}" + ("_mrg00" if kind == SBC_TYPE else "")
        found = [r for r in rows if r["type_hash"] == kind and r["name"].rsplit(chr(92), 1)[-1] == tail]
        if len(found) > 1 or (required and not found):
            invalid(f"The donor archive has no single {tail} entry of that kind.")
        return found[0] if found else None

    model_row, mrl_row = named(MOD_TYPE, "st100_"), named(MRL_TYPE, "st100_", False)
    h_row, e_row = named(SBC_TYPE, "st100h_"), named(SBC_TYPE, "st100e_", False)
    donor_model = unpack_entry(donor, model_row)
    summary = model_summary(donor_model)
    if template_mesh is None:
        from .mod_write import WRITABLE

        writable = [
            mesh["mesh"]
            for mesh in summary["meshes"]
            if WRITABLE.get(int(mesh["format"], 16)) == mesh["stride"]
        ]
        if not writable:
            invalid(f"The donor model {donor_id} has no mesh in a writable vertex format.")
        template_mesh = writable[0]
    donor_sbc = {row["name"]: parse_sbc(unpack_entry(donor, row)) for row in (h_row, e_row) if row}
    mrl = unpack_entry(donor, mrl_row) if mrl_row else None
    wanted = set()
    if mrl is not None:
        material = material_summary(mrl, summary["materials"])
        wanted = {b["path"].lower() for m in material["materials"] for b in m["textures"] if b["path"]}
    textures = [r for r in rows if r["type_hash"] == TEX_TYPE and r["name"].lower() in wanted]
    # Two materials by slope: "auto" takes the donor's grass and rock meshes by the textures their
    # materials bind; {"gentle": mesh, "steep": mesh} names them; None keeps one material.
    layers, material_note = None, None
    if materials is not None:
        from .mod_write import WRITABLE

        writable = [m for m in summary["meshes"] if WRITABLE.get(int(m["format"], 16)) == m["stride"]]
        if materials == "auto":
            bound = {}
            if mrl is not None:
                for entry in material["materials"]:
                    bound[entry["name"]] = " ".join((b["path"] or "").lower() for b in entry["textures"])

            def by_texture(word):
                return next((m["mesh"] for m in writable if word in bound.get(m.get("material"), "")), None)

            gentle, steep = by_texture("grass"), by_texture("rock")
            if gentle is not None and steep is not None:
                layers = (gentle, steep)
            else:
                material_note = "the donor has no writable grass and rock meshes; one material is used"
        elif isinstance(materials, dict) and set(materials) <= {"gentle", "steep"}:
            numbers = {m["mesh"] for m in writable}
            gentle, steep = materials.get("gentle"), materials.get("steep")
            if gentle not in numbers or steep not in numbers:
                invalid(f"gentle and steep are writable meshes of the donor model: {sorted(numbers)}.")
            layers = (gentle, steep)
        else:
            invalid('materials is "auto" or {"gentle": mesh, "steep": mesh}.')
    # With ambience, the donor's regional sounds and effects come along (never ones named after the donor).
    extras = [r for r in rows if ambience and r["type_hash"] in AMBIENCE_TYPES and donor_id not in r["name"]]
    grid, height_stats = block_heights(
        config, m0, n0, cells_m, cells_n, base_height, hills, edge_blend, shape_from
    )
    if level:
        from .structures import level_ground, tower_footprint

        x0, z0 = CELL * (n0 - 50), CELL * (m0 - 50)
        for tower in level:
            reach = tower_footprint(tower) + 200.0
            if not (
                x0 + reach <= tower["at"][0] <= x0 + CELL * cells_n - reach
                and z0 + reach <= tower["at"][1] <= z0 + CELL * cells_m - reach
            ):
                invalid(
                    "A tower or a piece of scenery stands on the new land with its whole foot, 200 inside its border."
                )
        grid = [list(row) for row in grid]
        level_ground(grid, (x0, z0), (CELL * cells_n, CELL * cells_m), level)

    reports, hosted = [], []
    for m, n in block:
        new_id = f"{m}m{n}n"
        r0, c0 = STEPS * (m - m0), STEPS * (n - n0)
        heights = [row[c0 : c0 + STEPS + 1] for row in grid[r0 : r0 + STEPS + 1]]
        if layers:
            from .terrain import terrain_model_layers

            model, terrain_stats = terrain_model_layers(
                donor_model, heights, CELL, CELL, (0.0, 0.0), uv_repeat, layers[0], layers[1], slope
            )
        else:
            model, terrain_stats = terrain_model(
                donor_model, heights, CELL, CELL, (0.0, 0.0), uv_repeat, template_mesh
            )
        parse_mod(model)

        def generated(row, model=model, m=m):
            parsed = donor_sbc[row["name"]]
            # Shipped cell collision parts carry the cell's own m as their group (418 of 418 h files).
            return collision_from_model(model, group_flags=1, group_id=m, kind=parsed["kind"])

        h_new, h_stats = generated(h_row)

        def rename(name, new_id=new_id, m=m):
            out = name.replace(donor_id, new_id)
            return (
                out.replace(f"{chr(92)}m{dm // 10 * 10}{chr(92)}", f"{chr(92)}m{m // 10 * 10}{chr(92)}")
                if new_id in out
                else out
            )

        entries = [
            (r["name"], r["type_hash"], unpack_entry(donor, r), r["quality"], packed_of(donor, r))
            for r in textures + extras
        ]
        if mrl_row:
            entries.append((rename(mrl_row["name"]), MRL_TYPE, mrl, mrl_row["quality"]))
        entries.append((rename(model_row["name"]), MOD_TYPE, model, model_row["quality"]))
        entries.append((rename(h_row["name"]), SBC_TYPE, h_new, h_row["quality"]))
        e_new = generated(e_row)[0] if e_row else None
        if e_row:
            entries.append((rename(e_row["name"]), SBC_TYPE, e_new, e_row["quality"]))
        hosted.append((m, n, h_new, e_new, heights))
        raw = build_archive(entries)
        table = arc_table(raw)
        for (name, kind, payload, *_rest), row in zip(entries, table, strict=True):
            if row["name"] != name or row["type_hash"] != kind or unpack_entry(raw, row) != payload:
                raise ToolFailure("asset_invalid", "The new cell archive did not read back as written.")
        check = validate(raw, None, cell_local=True)
        target = cell_target(m, n)
        stored = assets.blob(
            raw,
            {
                "game_path": target,
                "format": NEW_ARCHIVE,
                "entries": table,
                "donor": donor_target,
                "cell": new_id,
            },
            "asset_archive",
        )
        reports.append(
            {
                "cell": new_id,
                "target": target,
                "repacked_archive_id": stored["artifact_id"],
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
                "entries": [row["name"] for row in table],
                "terrain": terrain_stats,
                "collision_triangles": h_stats.get("triangles"),
            }
        )
    if ground not in ("host", "donor"):
        invalid('ground is "host" or "donor".')
    brought = None
    if (layers or ground == "donor") and mrl is not None:
        brought = {
            "donor": donor_id,
            "model": donor_model,
            "mrl": mrl,
            "gentle": layers[0] if layers else template_mesh,
            "steep": layers[1] if layers and layers[1] != layers[0] else None,
            "slope": slope,
            "textures": [
                (r["name"], r["type_hash"], unpack_entry(donor, r), r["quality"], packed_of(donor, r))
                for r in textures
            ],
        }
    hosts = host_collision(assets, config, hosted, uv_repeat, brought) if host else []
    far_model = lower_far_terrain(assets, config, m0, n0, cells_m, cells_n, grid) if far_terrain else None
    far = sorted(cell for h in hosts if h["cells_away"] > 1 for cell in h["far_cells"])
    return {
        "cells": reports,
        "collision_hosts": hosts,
        "far_terrain": far_model,
        "deep_cells": far,
        "warnings": (
            [
                f"{len(far)} new cell(s) are more than one cell from shipped land ({', '.join(far)}). In "
                "game they are drawn and solid (NC47-NC49), but the game never finishes loading when it "
                "starts there: put entry points only on cells next to shipped land (diagonals included), "
                "and note that a save made on a deeper cell does not load."
            ]
            if far
            else []
        )
        + (
            [
                "The party cannot walk from one new cell into the next: in game (DEEP1, DEEP3, 13 December "
                "2026) it was held 535 units inside the cell it arrived on, towards the next new cell and "
                "towards empty cells alike, while the ground beyond was drawn. Each new cell is reached by "
                "its own entry point; cells further out are scenery to look at."
            ]
            if len(block) > 1
            else []
        ),
        "block": {"first": f"{m0}m{n0}n", "cells_m": cells_m, "cells_n": cells_n},
        "donor": donor_id,
        "heights": {**height_stats, "min": min(min(r) for r in grid), "max": max(max(r) for r in grid)},
        "textures_copied": len(textures),
        "ambience_entries": len(extras),
        "materials": {"gentle": layers[0], "steep": layers[1], "slope": slope} if layers else material_note,
        "donor_parts_missing": [
            name for name, row in (("material", mrl_row), ("second collision", e_row)) if row is None
        ],
        "limitations": "In-game (11 December 2026): the game does not read a new cell's own archive at all "
        "(no model drawn, no collision), so each new cell's ground mesh and collision are added to the nearest "
        "shipped cell's model and collision files (collision_hosts); that is what the player sees and stands "
        "on, in the host's ground material. The new cell's archive is kept as the editor's record of the cell. "
        "Arriving on new land needs the area textures as loose files (area_texture_files). No placements, "
        "waypoints, effects, sounds or map tile unless added by the other new-land steps.",
        "native_acceptance": "unverified",
    }


AREA_TEXTURE_PACKS = tuple(f"nativePC/rom/stage/stage100/area/area_index{n:02d}_high.arc" for n in range(6))
FAR_TERRAIN_ARCHIVE = "nativePC/rom/stage/stage100/stage100.arc"
FAR_TERRAIN_MODEL = "st100_all00"


def lower_far_terrain(assets, config, m0, n0, cells_m, cells_n, grid, margin=150.0, reach=2600.0):
    """Put the open world's far-terrain model just under a block of new land.

    stage100.arc holds st100_all00, a coarse model of the whole world that stays drawn under the
    detailed cells. It runs through the empty cells too: in game (11 December 2026) new ground
    lower than it was hidden under a dark surface, with the party's name tags showing through.
    The vertices of every far triangle that reaches over the block (on a grid of 2,500 to 5,000
    here) move down to the lowest new ground within `reach` of them, less `margin`, so the far
    surface stays below the new ground between its sparse vertices. That includes vertices just
    outside the block, which leaves a dip in the far terrain around the new land. Vertices are only ever lowered: raising them (tried in game) drew
    huge sloped slabs between the raised vertices and the far terrain outside the block. Returns
    a repacked stage100.arc, or None when nothing had to move.
    """
    import hashlib

    from .assets import arc_table, unpack_entry
    from .mod_write import deform_heights
    from .sbc import model_triangles
    from .stage_check import validate

    path = config.game / FAR_TERRAIN_ARCHIVE
    if not path.is_file():
        return None
    opened = assets.open(FAR_TERRAIN_ARCHIVE)
    _data, installed = assets.read(opened["artifact_id"], "asset_archive")
    row = next(
        (
            r
            for r in arc_table(installed)
            if r["type_hash"] == MOD_TYPE and r["name"].split(chr(92))[-1] == FAR_TERRAIN_MODEL
        ),
        None,
    )
    if row is None:
        return None
    x0, z0 = CELL * (n0 - 50), CELL * (m0 - 50)
    x1, z1 = x0 + CELL * cells_n, z0 + CELL * cells_m
    step = CELL / STEPS
    rows, cols = len(grid), len(grid[0])
    span = int(reach // step)

    def lowest(x, z):
        # lowest new ground within reach of the nearest point of the block
        r = round((min(max(z, z0), z1) - z0) / step)
        c = round((min(max(x, x0), x1) - x0) / step)
        values = [
            grid[i][j]
            for i in range(max(0, r - span), min(rows, r + span + 1))
            for j in range(max(0, c - span), min(cols, c + span + 1))
        ]
        return min(values)

    original = unpack_entry(installed, row)
    # Every vertex of a far triangle that reaches over the block goes down, the ones outside it
    # too: a triangle from a high vertex outside to a lowered one inside still cuts through the
    # air over the new land (seen in game as tilted slabs overhead).
    positions, triangles, _stats = model_triangles(original)
    targets = {}
    for triangle in triangles:
        corners = [positions[i] for i in triangle]
        if (
            min(p[0] for p in corners) > x1
            or max(p[0] for p in corners) < x0
            or min(p[2] for p in corners) > z1
            or max(p[2] for p in corners) < z0
        ):
            continue
        for x, _y, z in corners:
            targets[(round(x, 1), round(z, 1))] = lowest(x, z) - margin

    def delta(x, y, z):
        goal = targets.get((round(x, 1), round(z, 1)))
        return 0.0 if goal is None else min(0.0, goal - y)

    model, stats = deform_heights(original, delta)
    if not stats.get("moved"):
        return None
    blob = assets.blob(model, {"format": "ddda_far_terrain_v1"})
    packed = assets.repack(
        opened["artifact_id"],
        [
            {
                "index": row["index"],
                "artifact_id": blob["artifact_id"],
                "expected_sha256": hashlib.sha256(original).hexdigest(),
            }
        ],
    )
    _meta, raw = assets.read(packed["artifact_id"], "asset_archive")
    check = validate(raw, installed, cell_local=False)
    return {
        "target": FAR_TERRAIN_ARCHIVE,
        "repacked_archive_id": packed["artifact_id"],
        "shipped": True,
        "far_vertices_moved": stats["moved"],
        "largest_raise": stats.get("largest_raise"),
        "largest_drop": stats.get("largest_drop"),
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
    }


LOOSE_TEXTURE = "ddda_loose_texture_v1"
LOOSE_TEXTURE_ROOT = "nativePC/scr/st100/model/textures/"


def area_texture_files(assets, config, only=None):
    """The open world's area-pack textures as loose files: [{target, repacked_archive_id, loose}].

    Terrain base colours stream from area_index*_high.arc, chosen by the region the player is
    in. Arriving inside a new cell, the game finds no pack loaded for a neighbour's Highest
    texture, falls back to nativePC/<resource path>.tex and stops with a fatal "Failed open
    file" when that is missing. In-game (11 December 2026) the 73 textures of the six packs
    supplied this way let the game arrive and run on new land. The files are copies of the
    installed packs' entries (about 52 MB), private like every other candidate. only (lower-case
    entry names) narrows the list to those textures.
    """
    from .assets import arc_table, unpack_entry

    rows, seen = [], set()
    for relative in AREA_TEXTURE_PACKS:
        path = config.game / relative
        if not path.is_file():
            continue
        raw = path.read_bytes()
        for row in arc_table(raw):
            name = row["name"].replace(chr(92), "/")
            target = f"nativePC/{name}.tex"
            if (
                row["type_hash"] != TEX_TYPE
                or not target.startswith(LOOSE_TEXTURE_ROOT)
                or target.lower() in seen
                or (only is not None and row["name"].lower() not in only)
            ):
                continue
            seen.add(target.lower())
            blob = assets.blob(
                unpack_entry(raw, row),
                {"format": LOOSE_TEXTURE, "game_path": target, "pack": relative, "entry": row["name"]},
            )
            rows.append({"target": target, "repacked_archive_id": blob["artifact_id"], "loose": True})
    return rows  # empty when the installation has no area packs


def host_collision(assets, config, cells, uv_repeat=8.0, ground=None):
    """Append new cells' collision and ground mesh to the nearest shipped cells' files.

    ground brings materials from a donor for the drawn ground instead of the host's own:
    {donor, model, mrl, gentle: mesh, steep: mesh or None, slope, textures: archive entries}.

    cells is [(m, n, walked-on sbc bytes, detailed sbc bytes or None, heights grid or None)].
    With a heights grid the ground is also added to the host's terrain model as one more mesh in
    the host's main ground material, offset by whole cells: in game a new cell's own model is not
    drawn (a player stood on hosted collision at 47,000 with nothing under them), while a mesh
    added to a shipped cell's model is. The game reads collision
    only for cells it shipped with (in-game: an invalid collision file in a new cell does not even
    stall the load, and the player falls through a valid one), but collision is cell-local without
    bounds and an appended part is accepted. So each new cell's triangles go into its nearest
    shipped cell's files as one part, offset by whole cells, in that file's plain-ground surface
    group. Returns one repacked archive per host. The host must be loaded for the ground to hold:
    in game that is so for a neighbour (51m60n hosted by 50m60n), and not from two or three cells
    away, where the player is held at the arrival point with no ground (far_cells).
    """
    import hashlib
    import struct

    from .assets import arc_table, unpack_entry
    from .sbc import append_collision_part, collision_triangles, collision_vertices, parse_sbc
    from .stage_check import validate

    built = {
        (int(match.group(1)), int(match.group(2)))
        for path in (config.game / "nativePC/rom/stage/stage100/split").glob("m*/n*/st100_*.arc")
        if (match := re.fullmatch(r"st100_(\d{2})m(\d{2})n\.arc", path.name))
    }
    if not built:
        invalid("No shipped open-world cell was found to host the new collision.")
    usable = {}

    def can_host(cell):
        if cell not in usable:
            path = config.game / cell_target(*cell)
            usable[cell] = any(
                r["type_hash"] == SBC_TYPE and f"st100h_{cell[0]}m{cell[1]}n" in r["name"]
                for r in arc_table(path.read_bytes())
            )
        return usable[cell]

    by_host = {}
    for m, n, h_raw, e_raw, *more in cells:
        heights = more[0] if more else None
        nearest = sorted(
            built, key=lambda c: (max(abs(c[0] - m), abs(c[1] - n)), abs(c[0] - m) + abs(c[1] - n), c)
        )
        host = next((c for c in nearest if can_host(c)), None)
        if host is None:
            invalid(
                "No shipped open-world cell with walked-on collision was found to host the new collision."
            )
        by_host.setdefault(host, []).append((m, n, h_raw, e_raw, heights))
    reports = []
    for (hm, hn), items in sorted(by_host.items()):
        target = cell_target(hm, hn)
        opened = assets.open(target)
        _data, installed = assets.read(opened["artifact_id"], "asset_archive")
        replacements, counts = [], {}
        for letter, pick in (("h", 2), ("e", 3)):
            row = next(
                (
                    r
                    for r in arc_table(installed)
                    if r["type_hash"] == SBC_TYPE and f"st100{letter}_{hm}m{hn}n" in r["name"]
                ),
                None,
            )
            sources = [(m, n, item) for m, n, *rest in items if (item := (rest[pick - 2])) is not None]
            if row is None or not sources:
                continue
            original = unpack_entry(installed, row)
            out = original
            for m, n, source in sources:
                model = parse_sbc(out)
                words = [
                    struct.unpack_from("<I", out, model["groups_off"] + 32 * g)[0]
                    for g in range(model["group_count"])
                ]
                if 1 in words:
                    group = words.index(1)  # plain ground, the group the new cell's own file uses
                else:
                    used = Counter(f["group"] for f in collision_faces_of(out, model))
                    group = used.most_common(1)[0][0] if used else 0
                parsed = parse_sbc(source)
                dx, dz = CELL * (n - hn), CELL * (m - hm)
                vertices = [(x + dx, y, z + dz) for x, y, z in collision_vertices(source, parsed)]
                triangles = [tri["indices"] for tri in collision_triangles(source, parsed)]
                out = append_collision_part(out, vertices, triangles, group_index=group)
                counts[letter] = counts.get(letter, 0) + len(triangles)
            blob = assets.blob(out, {"format": "ddda_hosted_collision_v1", "host": f"{hm}m{hn}n"})
            replacements.append(
                {
                    "index": row["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": hashlib.sha256(original).hexdigest(),
                }
            )
        if not replacements:
            invalid(f"The shipped cell {hm}m{hn}n has no collision file to host new ground.")
        drawn, textures = _host_ground_mesh(assets, installed, hm, hn, items, uv_repeat, replacements, ground)
        packed = assets.repack(opened["artifact_id"], replacements)
        meta, raw = assets.read(packed["artifact_id"], "asset_archive")
        if textures:
            # the brought materials' textures the host archive lacks go in front, as shipped archives order them
            rows = arc_table(raw)
            kept = [
                (r["name"], r["type_hash"], unpack_entry(raw, r), r["quality"], packed_of(raw, r))
                for r in rows
            ]
            raw = build_archive(list(textures) + kept)
            packed = assets.blob(
                raw,
                {
                    "game_path": target,
                    "entries": arc_table(raw),
                    "base_id": packed["artifact_id"],
                    "base_sha256": meta["sha256"],
                    "changes": [],
                },
                "asset_archive",
            )
        check = validate(raw, installed, cell_local=True)
        reports.append(
            {
                "cell": f"{hm}m{hn}n",
                "target": target,
                "repacked_archive_id": packed["artifact_id"],
                "shipped": True,
                "hosts": [f"{m}m{n}n" for m, n, *_ in items],
                "cells_away": max(max(abs(m - hm), abs(n - hn)) for m, n, *_ in items),
                "far_cells": [f"{m}m{n}n" for m, n, *_ in items if max(abs(m - hm), abs(n - hn)) > 1],
                "triangles_added": counts,
                "ground_meshes": drawn,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    return reports


def _host_ground_mesh(assets, installed, hm, hn, items, uv_repeat, replacements, ground=None):
    """Add each hosted cell's ground to the host's terrain model; returns (what was added, textures to add)."""
    import hashlib

    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary
    from .mod_write import WRITABLE, add_material_name, refit_static_bounds
    from .mrl import append_materials, name_hash, parse_mrl
    from .terrain import append_ground

    grids = [(m, n, heights) for m, n, _h, _e, heights in items if heights is not None]
    rows = arc_table(installed)
    row = next(
        (r for r in rows if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{hm}m{hn}n")), None
    )
    if not grids or row is None:
        return [], []
    original = unpack_entry(installed, row)
    summary = model_summary(original)
    writable = [mesh for mesh in summary["meshes"] if WRITABLE.get(int(mesh["format"], 16)) == mesh["stride"]]
    if not writable:
        return [], []
    # The host's largest writable mesh is its main ground; its material is already loaded with the host.
    template = max(writable, key=lambda mesh: mesh.get("vertices", 0))["mesh"]
    out, added, textures = original, [], []
    gentle, steep, slope, names = {"template": template}, None, 0.6, {}
    mrl_row = next(
        (r for r in rows if r["type_hash"] == MRL_TYPE and r["name"].endswith(f"st100_{hm}m{hn}n")), None
    )
    if ground is not None and mrl_row is not None:
        donor_meshes = {mesh["mesh"]: mesh for mesh in model_summary(ground["model"])["meshes"]}
        host_mrl = unpack_entry(installed, mrl_row)
        taken = {m["name_hash"] for m in parse_mrl(host_mrl)["materials"]} | {
            name_hash(name) for name in summary["materials"]
        }
        wanted, specs = [], {}
        for part in ("gentle", "steep"):
            mesh = ground.get(part)
            if mesh is None:
                continue
            source = donor_meshes[mesh]["material"]
            if source not in names:
                name = source
                while name_hash(name) in taken:
                    name += "_n"
                taken.add(name_hash(name))
                out, index = add_material_name(out, name)
                names[source] = (name, index)
                wanted.append((source, name))
            specs[part] = {"template": template, "foreign": (ground["model"], mesh, names[source][1])}
        new_mrl, mrl_report = append_materials(host_mrl, ground["mrl"], wanted)
        gentle, steep, slope = specs["gentle"], specs.get("steep"), ground["slope"]
        blob = assets.blob(new_mrl, {"format": "ddda_hosted_materials_v1", "host": f"{hm}m{hn}n"})
        replacements.append(
            {
                "index": mrl_row["index"],
                "artifact_id": blob["artifact_id"],
                "expected_sha256": hashlib.sha256(host_mrl).hexdigest(),
            }
        )
        bound = {path.lower() for m in mrl_report["materials"] for path in m["textures"]}
        held = {r["name"].lower() for r in rows if r["type_hash"] == TEX_TYPE}
        textures = [e for e in ground["textures"] if e[0].lower() in bound and e[0].lower() not in held]
    material_of = {v[1]: v[0] for v in names.values()}
    for m, n, heights in grids:
        out, parts = append_ground(
            out, heights, (CELL * (n - hn), CELL * (m - hm)), uv_repeat, gentle, steep, slope
        )
        for part in parts:
            spec = gentle if part["part"] == "gentle" else steep
            entry = {"cell": f"{m}m{n}n", "mesh": part["mesh"], "triangles": part["triangles"]}
            if "foreign" in spec:
                entry["material"] = material_of[spec["foreign"][2]]
                entry["from"] = ground["donor"]
            added.append(entry)
    out = refit_static_bounds(out)
    blob = assets.blob(out, {"format": "ddda_hosted_ground_v1", "host": f"{hm}m{hn}n"})
    replacements.append(
        {
            "index": row["index"],
            "artifact_id": blob["artifact_id"],
            "expected_sha256": hashlib.sha256(original).hexdigest(),
        }
    )
    return added, textures


GPL_TYPE = 0x2A37242D


def host_objects(assets, config, detail_archive_id, base_archives=(), any_hour=False):
    """Move a new cell's object layouts into a shipped neighbour's detail archive.

    The game loads object layouts only for cells it shipped with (in game, 11 December 2026: a
    new cell's detail archive showed nothing, while the same records appended to the shipped
    neighbour's own layouts put its trees, rocks and bushes on the new land). Layout positions are
    world coordinates, so the records need no change. Each layout st100_<new>_<letter><number>
    goes to st100_<host>_<letter><number>: appended record by record when the host has that
    layout (record identities that clash get fresh ones), added as a new entry otherwise, in
    which case the host cell is also listed in that set's group in stage100.arc (gpl layout ids;
    the s layouts have no group). An enemy or NPC set copied under a fresh number has no group
    yet: the donor set's group is cloned under that number with its areas moved to the new place
    (gpl.clone_group; any_hour clears its time-of-day condition). Shipped cells keep every enemy
    and NPC layout in a layout archive (lot/), with a second copy in the detail archive and, for
    enemies, a third in the terrain archive; so e and n layouts go to the nearest neighbour that
    has a layout archive (the enemy host, named in the entry) and are written to all three of its
    archives (more). Resources the host archive lacks are added. The object host is the nearest
    shipped cell with a detail archive, at most one cell away. Returns {host archive, stage
    archive or None, more: [other archives], ...}, or None when no neighbour has a detail archive.
    """
    import struct

    from .assets import arc_table, unpack_entry
    from .gpl import add_layout_ids, clone_group, group_numbers
    from .stage_check import candidate_bases, validate
    from .stage_layout import record_table

    data, raw = assets.read(detail_archive_id, "asset_archive")
    if data.get("format") != NEW_ARCHIVE or data.get("kind") != "sub":
        invalid("Give a new cell's detail archive (add_world_cell_props).")
    m, n = parse_cell(data["cell"])
    new_id = f"{m}m{n}n"
    near = sorted(
        ((m + a, n + b) for a in (-1, 0, 1) for b in (-1, 0, 1) if (a, b) != (0, 0)),
        key=lambda c: (abs(c[0] - m) + abs(c[1] - n), c),
    )

    # The host must already hold object layouts. In game (NC83) records added to a rebuilt scenery
    # cell's own detail archive, which shipped with textures only, showed nothing.
    def holds_layouts(c):
        path = config.game / cell_sub_target(*c)
        return path.is_file() and any(r["type_hash"] == LOT_TYPE for r in arc_table(path.read_bytes()))

    host = next((c for c in [(m, n), *near] if holds_layouts(c)), None)
    if host is None:
        return None
    hm, hn = host
    host_id = f"{hm}m{hn}n"
    enemy_host = next((c for c in near if (config.game / cell_lot_target(*c)).is_file()), None)
    target = cell_sub_target(hm, hn)
    bases = candidate_bases(config, assets, list(base_archives), 64)
    shipped = (config.game / target).read_bytes()
    if target in bases:  # another new cell is hosted here already: continue from that archive
        opened = {"artifact_id": bases[target][0]}
    else:
        opened = assets.open(target)
    host_meta, installed = assets.read(opened["artifact_id"], "asset_archive")
    host_rows = arc_table(installed)
    by_name = {(r["name"].lower(), r["type_hash"]): r for r in host_rows}
    merged, added, registered, layouts = {}, [], {}, []
    sources = {g["set"]: g for g in data.get("groups") or []}
    enemy_entries, skipped = [], []
    for row in arc_table(raw):
        payload = unpack_entry(raw, row)
        match = (
            re.search(rf"st100_{new_id}_([a-z])(\d+)$", row["name"]) if row["type_hash"] == LOT_TYPE else None
        )
        if match is None:
            if (row["name"].lower(), row["type_hash"]) not in by_name:
                added.append((row["name"], row["type_hash"], payload, row["quality"], packed_of(raw, row)))
            continue
        letter, number = match.group(1), int(match.group(2))
        if letter in ("e", "n"):
            if enemy_host is None:
                skipped.append(tail_of(row["name"]))
                continue
            em, en = enemy_host
            name = row["name"][: match.start()] + f"st100_{em}m{en}n_{letter}{match.group(2)}"
            enemy_entries.append((letter, (name, LOT_TYPE, payload, row["quality"])))
            registered.setdefault(letter, set()).add((number, en, em))
            layouts.append(
                {
                    "entry": tail_of(name),
                    "records": record_table(payload)[0]["records"],
                    "merged": False,
                    "host": f"{em}m{en}n",
                }
            )
            continue
        # the digits are kept as written: s00 is not s0
        name = row["name"][: match.start()] + f"st100_{host_id}_{letter}{match.group(2)}"
        existing = by_name.get((name.lower(), LOT_TYPE))
        if existing is None:
            added.append((name, LOT_TYPE, payload, row["quality"]))
            if letter != "s":
                registered.setdefault(letter, set()).add((number, hn, hm))
            layouts.append(
                {"entry": tail_of(name), "records": record_table(payload)[0]["records"], "merged": False}
            )
            continue
        base = merged.get(existing["index"], unpack_entry(installed, existing))
        _m, _f, old_rows = record_table(base)
        _m, _f, new_rows = record_table(payload)
        used = {r["index"] for r in old_rows}
        fresh = max(used | {0}) + 1
        out = bytearray(base)
        for record in new_rows:
            body = bytearray(payload[record["start"] : record["end"]])
            identity = record["index"]
            if identity in used:
                identity, fresh = fresh, fresh + 1
            used.add(identity)
            struct.pack_into("<i", body, record["index_offset"] - record["start"], identity)
            out += body
        struct.pack_into("<I", out, 8, len(old_rows) + len(new_rows))
        if record_table(bytes(out))[0]["records"] != len(old_rows) + len(new_rows):
            raise ToolFailure("asset_invalid", "The merged layout did not read back as written.")
        merged[existing["index"]] = bytes(out)
        layouts.append({"entry": tail_of(name), "records": len(new_rows), "merged": True})
    if enemy_host == host:
        added += [e for _letter, e in enemy_entries if (e[0].lower(), LOT_TYPE) not in by_name]
    entries = [
        (r["name"], r["type_hash"], merged[r["index"]], r["quality"])
        if r["index"] in merged
        else (r["name"], r["type_hash"], unpack_entry(installed, r), r["quality"], packed_of(installed, r))
        for r in host_rows
    ] + added
    archive = build_archive(entries)
    table = arc_table(archive)
    for (name, kind, payload, *_rest), row in zip(entries, table, strict=True):
        if row["name"] != name or row["type_hash"] != kind or unpack_entry(archive, row) != payload:
            raise ToolFailure("asset_invalid", "The host detail archive did not read back as written.")
    check = validate(archive, shipped, cell_local=True)
    stored = assets.blob(
        archive,
        {
            "game_path": target,
            "entries": table,
            "base_id": opened["artifact_id"],
            "base_sha256": host_meta["sha256"],
            "changes": [],
        },
        "asset_archive",
    )
    stage = None
    if registered:
        if FAR_TERRAIN_ARCHIVE in bases:
            stage_id, stage_raw = bases[FAR_TERRAIN_ARCHIVE]
        else:
            stage_id = assets.open(FAR_TERRAIN_ARCHIVE)["artifact_id"]
            _meta, stage_raw = assets.read(stage_id, "asset_archive")
        replacements, listed = [], []
        for row in arc_table(stage_raw):
            letter = row["name"].rsplit("_", 1)[-1]
            if (
                row["type_hash"] != GPL_TYPE
                or tail_of(row["name"]) != f"st100_{letter}"
                or letter not in registered
            ):
                continue
            old = unpack_entry(stage_raw, row)
            new, known, wanted = old, group_numbers(old), []
            for number, split_x, split_z in sorted(registered[letter]):
                source = sources.get(number)
                if number in known or source is None:
                    wanted.append((number, 100, split_x, split_z))
                    continue
                new, cloned = clone_group(
                    new,
                    source["group_from"],
                    number,
                    [(100, split_x, split_z)],
                    offset=tuple(float(v) for v in source["offset"]),
                    any_hour=any_hour,
                )
                listed.append({"list": f"st100_{letter}", **cloned, "cloned": True})
            if wanted:
                new, done = add_layout_ids(new, wanted)
                listed += [{"list": f"st100_{letter}", **d} for d in done]
            if new != old:
                blob = assets.blob(new, {"format": "ddda_layout_groups_v1"})
                replacements.append(
                    {
                        "index": row["index"],
                        "artifact_id": blob["artifact_id"],
                        "expected_sha256": hashlib.sha256(old).hexdigest(),
                    }
                )
        if replacements:
            packed = assets.repack(stage_id, replacements)
            stage = {
                "target": FAR_TERRAIN_ARCHIVE,
                "repacked_archive_id": packed["artifact_id"],
                "shipped": True,
                "layout_ids": listed,
            }
    more = []

    def extend(extra_target, extra, after=None):
        """Add entries to another shipped archive of the enemy host (continuing from this build's copy)."""
        if not extra or not (config.game / extra_target).is_file():
            return
        if extra_target in bases:
            base_id = bases[extra_target][0]
        else:
            base_id = assets.open(extra_target)["artifact_id"]
        base_meta, base_raw = assets.read(base_id, "asset_archive")
        base_rows = arc_table(base_raw)
        held = {(r["name"].lower(), r["type_hash"]) for r in base_rows}
        fresh = [e for e in extra if (e[0].lower(), e[1]) not in held]
        if not fresh:
            return
        kept = [
            (r["name"], r["type_hash"], unpack_entry(base_raw, r), r["quality"], packed_of(base_raw, r))
            for r in base_rows
        ]
        at = len(kept)
        if after is not None:
            at = max((i for i, r in enumerate(base_rows) if r["type_hash"] == after), default=at - 1) + 1
        rebuilt = build_archive(kept[:at] + fresh + kept[at:])
        extra_check = validate(rebuilt, (config.game / extra_target).read_bytes(), cell_local=True)
        blob = assets.blob(
            rebuilt,
            {
                "game_path": extra_target,
                "entries": arc_table(rebuilt),
                "base_id": base_id,
                "base_sha256": base_meta["sha256"],
                "changes": [],
            },
            "asset_archive",
        )
        more.append(
            {
                "cell": f"{enemy_host[0]}m{enemy_host[1]}n",
                "target": extra_target,
                "repacked_archive_id": blob["artifact_id"],
                "shipped": True,
                "layouts_added": [tail_of(e[0]) for e in fresh],
                "verdict": extra_check["verdict"],
                "new_findings": [f for f in extra_check["findings"] if not f.get("pre_existing")][:10],
            }
        )

    if enemy_entries:
        everything = [e for _letter, e in enemy_entries]
        extend(cell_lot_target(*enemy_host), everything)
        if enemy_host != host:
            extend(cell_sub_target(*enemy_host), everything)
        # shipped terrain archives list their enemy layouts right after the collision files
        extend(cell_target(*enemy_host), [e for letter, e in enemy_entries if letter == "e"], after=SBC_TYPE)
    return {
        "cell": host_id,
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "shipped": True,
        "hosts": new_id,
        "more": more,
        "enemy_host": f"{enemy_host[0]}m{enemy_host[1]}n" if enemy_host else None,
        "layouts_without_host": skipped,
        "layouts": layouts,
        "resources_added": sum(1 for e in added if e[1] != LOT_TYPE),
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "stage": stage,
    }


def collision_faces_of(raw, model):
    from .sbc import collision_faces

    return collision_faces(raw, model)


def new_world_cell(
    assets,
    config,
    cell,
    donor_cell,
    base_height=None,
    hills=(),
    edge_blend=3000.0,
    uv_repeat=8.0,
    template_mesh=None,
    ambience=False,
    materials=None,
    slope=0.6,
    shape_from=None,
):
    """One new cell: new_world_cells for a block of one, with that cell's report at the top level."""
    block = new_world_cells(
        assets,
        config,
        cell,
        donor_cell,
        1,
        1,
        base_height,
        hills,
        edge_blend,
        uv_repeat,
        template_mesh,
        ambience=ambience,
        materials=materials,
        slope=slope,
        shape_from=shape_from,
    )
    return {
        **block["cells"][0],
        **{k: v for k, v in block.items() if k not in ("cells", "archives", "block")},
    }


def world_cells(config):
    """The registered open-world grid: which cells have a terrain archive, and which empty ones touch land."""
    root = config.game / "nativePC/rom/stage/stage100/split"
    built = set()
    if root.is_dir():
        for path in root.glob("m*/n*/st100_*.arc"):
            match = re.fullmatch(r"st100_(\d{2})m(\d{2})n\.arc", path.name)
            if match:
                built.add((int(match.group(1)), int(match.group(2))))
    registered = {(m, n) for m in REGISTERED_M for n in REGISTERED_N}

    def name(cell):
        return f"{cell[0]}m{cell[1]}n"

    empty = sorted(registered - built)
    touching = []
    for m, n in empty:
        sides = [
            side
            for side, (dm, dn) in (("south", (-1, 0)), ("north", (1, 0)), ("west", (0, -1)), ("east", (0, 1)))
            if (m + dm, n + dn) in built
        ]
        if sides:
            touching.append({"cell": name((m, n)), "land_on": sides})
    scenery = sorted(
        name((m, n))
        for m, n in built & registered
        if not (config.game / cell_lot_target(m, n)).is_file()
        and not (config.game / cell_way_target(m, n)).is_file()
    )
    walked = {c for c in built & registered if name(c) not in set(scenery)}
    beside = []
    for cell in scenery:
        m, n = parse_cell(cell)
        sides = [
            side
            for side, (dm, dn) in (("south", (-1, 0)), ("north", (1, 0)), ("west", (0, -1)), ("east", (0, 1)))
            if (m + dm, n + dn) in walked
        ]
        if sides:
            beside.append({"cell": cell, "walked_on": sides})
    rows = []
    for m in reversed(REGISTERED_M):
        rows.append(f"{m} " + "".join("#" if (m, n) in built else "." for n in REGISTERED_N))
    return {
        "registered": {
            "m": [REGISTERED_M[0], REGISTERED_M[-1]],
            "n": [REGISTERED_N[0], REGISTERED_N[-1]],
            "cells": len(registered),
        },
        "built": len(built & registered),
        "built_cells": sorted(name(c) for c in built & registered),
        "unregistered_files": sorted(name(c) for c in built - registered),
        "empty_next_to_land": touching,
        "scenery_cells": scenery,
        "scenery_next_to_walked": beside,
        "scenery_note": (
            "Cells with terrain but no waypoint tile and no layout archive of their own: backdrop the game's "
            "characters never walk. Rebuilding one (replace_world_region) gives a new area on a cell the game "
            "shipped with, where enemies are set and an entry point works; seen in game on 52m61n (NC64). "
            "scenery_next_to_walked lists those that share a border with a cell the game does walk: the party "
            "walked off 52m61n over such a border, and can walk in where the old ground there is not too steep."
        ),
        "scenery_minimap_cells": scenery_minimap_cells(config, built & registered),
        "scenery_minimap_note": (
            "Cells with terrain, a shipped minimap tile and nothing that walks (no layout archive, no waypoint). "
            "build_scenery_area takes them as scenery cells and redraws the tile, so an area there has enemies, "
            "a place-name banner and a minimap. " + SCENERY_MINIMAP_VERIFIED
        ),
        "minimap_cells": minimap_cells(config),
        "minimap_note": (
            "Empty cells the game ships a minimap tile for. The game shows a minimap only on tiles it shipped, "
            "so these are the empty cells where new land gets one (new_land redraws the tile). "
            + MINIMAP_VERIFIED
        ),
        "grid": rows,
        "grid_key": "# terrain archive, . registered and empty; rows are m from 72 down to 40, columns n from 30 to 69",
        "source": "The registered grid comes from the executable's cell archive path strings (docs/MAP_EDITOR_RESEARCH.md, New cells).",
    }


LOT_TYPE = 0x15302EF4
MAX_LAYOUT_ENTRIES = 16


def cell_lot_target(m, n):
    return f"nativePC/rom/stage/stage100/lot/m{m // 10 * 10}/st100_{m}m{n}n_lot.arc"


_SET_NUMBERS: dict = {}  # layout folder -> (file stamps, numbers)


def shipped_set_numbers(config):
    """The e### and n## numbers used by the open world's shipped layout entries."""
    from .assets import arc_table

    root = config.game / "nativePC/rom/stage/stage100/lot"
    paths = sorted(root.glob("m*/st100_*_lot.arc")) if root.is_dir() else []
    # Kept while the layout archives are the same files (name, size, change time): reading all of
    # them is a few seconds of every build.
    stamp = tuple((str(path), (stat := path.stat()).st_size, stat.st_mtime_ns) for path in paths)
    kept = _SET_NUMBERS.get(str(root))
    if kept is None or kept[0] != stamp:
        used = {"e": set(), "n": set()}
        for path in paths:
            for row in arc_table(path.read_bytes()):
                match = re.search(r"_([en])(\d+)$", row["name"])
                if match and row["type_hash"] == LOT_TYPE:
                    used[match.group(1)].add(int(match.group(2)))
        kept = _SET_NUMBERS[str(root)] = (stamp, used)
    return {letter: set(numbers) for letter, numbers in kept[1].items()}


def taken_set_numbers(config):
    """Set numbers a copied enemy or NPC set cannot take: used by a shipped layout or by a group."""
    from .assets import arc_table, unpack_entry
    from .gpl import group_numbers

    used = shipped_set_numbers(config)
    path = config.game / FAR_TERRAIN_ARCHIVE
    if path.is_file():
        raw = path.read_bytes()
        for row in arc_table(raw):
            letter = row["name"].rsplit("_", 1)[-1]
            if row["type_hash"] == GPL_TYPE and letter in used and tail_of(row["name"]) == f"st100_{letter}":
                used[letter] |= group_numbers(unpack_entry(raw, row))
    return used


def layout_entries(config, cell):
    """The layout entries of an installed cell's layout archive: name, records and their kinds."""
    from .assets import arc_table, unpack_entry
    from .stage_layout import group_name, record_table

    m, n = parse_cell(cell)
    path = config.game / cell_lot_target(m, n)
    if not path.is_file():
        return {"cell": f"{m}m{n}n", "entries": []}
    raw = path.read_bytes()
    entries = []
    for row in arc_table(raw):
        if row["type_hash"] != LOT_TYPE:
            continue
        _meta, _fields, table = record_table(unpack_entry(raw, row))
        kinds = Counter(group_name(t["type"]) for t in table)
        entries.append(
            {"entry": row["name"].rsplit(chr(92), 1)[-1], "records": len(table), "kinds": dict(kinds)}
        )
    return {"cell": f"{m}m{n}n", "entries": entries}


def new_cell_layout(
    assets, config, cell, donor_cell, ground_archive_id, entries=None, keep_set_numbers=False, used_sets=None
):
    """A layout archive for a new cell: copies of a donor cell's layout entries, moved onto the new ground.

    Every record moves by the offset between the two cells, so each group keeps its arrangement
    inside the cell; its height becomes the new ground's height under it plus the height it had above
    the donor's ground. `ground_archive_id` is the new cell's own terrain candidate (add_world_cell).
    Each copied entry gets a set number (the e### or n## at the end of its name) that no shipped
    layout uses, unless keep_set_numbers. Record identities and all other fields stay as they are.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse, patch
    from .sbc import model_triangles
    from .stage_check import validate
    from .stage_layout import group_name, record_table
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .terrain import surface_query

    m, n = parse_cell(cell)
    dm, dn = parse_cell(donor_cell)
    target = cell_lot_target(m, n)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    if (config.game / target).exists():
        invalid(f"Cell {cell} already has a layout archive; edit it with edit_stage_layout instead.")
    ground, ground_raw = assets.read(ground_archive_id, "asset_archive")
    if ground.get("format") != NEW_ARCHIVE or ground.get("cell") != f"{m}m{n}n":
        invalid(f"The ground archive is not a new-cell terrain candidate for {cell}.")
    donor_path = config.game / cell_lot_target(dm, dn)
    if not donor_path.is_file():
        invalid(f"Donor cell {donor_cell} has no layout archive.")
    donor = donor_path.read_bytes()
    layouts = [r for r in arc_table(donor) if r["type_hash"] == LOT_TYPE]
    names = {r["name"].rsplit(chr(92), 1)[-1]: r for r in layouts}
    chosen = list(names) if entries is None else list(entries)
    if not 1 <= len(chosen) <= MAX_LAYOUT_ENTRIES or len(set(chosen)) != len(chosen):
        invalid(f"Choose 1-{MAX_LAYOUT_ENTRIES} distinct layout entries of the donor.")
    missing = [name for name in chosen if name not in names]
    if missing:
        invalid(f"The donor layout archive has no entries {missing}; it has {sorted(names)}.")

    model_row = next(
        (
            r
            for r in arc_table(ground_raw)
            if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{m}m{n}n")
        ),
        None,
    )
    if model_row is None:
        invalid("The ground archive has no terrain model.")
    vertices, triangles, _ = model_triangles(unpack_entry(ground_raw, model_row))
    new_surface = surface_query(vertices, triangles)
    x0, z0 = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    dx, dz = GRID_SCALE * (n - dn), GRID_SCALE * (m - dm)
    cache = {}
    used = shipped_set_numbers(config) if used_sets is None else used_sets  # shared within one run
    out_entries, report = [], []
    for name in chosen:
        row = names[name]
        raw = unpack_entry(donor, row)
        _meta, fields = parse(raw)
        values = {f.path: f.value for f in fields}
        _m, _f, table = record_table(raw)
        edits, moved = [], []
        for record in range(len(table)):
            old = [values.get(f"$/{record}/mPosition/{axis}") for axis in range(3)]
            if None in old:
                continue
            x, z = old[0] + dx, old[2] + dz
            try:
                under_old = [
                    h
                    for h in ground_heights(config, 100, old[0], old[2], cache)["heights"]
                    if h <= old[1] + 50
                ]
            except ToolFailure:
                under_old = []
            above = old[1] - max(under_old) if under_old else 0.0
            under_new = new_surface(x - x0, z - z0)
            if not under_new:
                invalid(f"Record {record} of {name} would stand outside the new ground.")
            y = max(under_new) + above
            new = [x, y, z]
            edits += [
                {"path": f"$/{record}/mPosition/{axis}", "expected": old[axis], "value": float(new[axis])}
                for axis in range(3)
                if float(new[axis]) != old[axis]
            ]
            moved.append(
                {"record": record, "kind": group_name(table[record]["type"]), "from": old, "to": new}
            )
        for start in range(0, len(edits), 100):
            raw, _applied = patch(raw, edits[start : start + 100])
        match = re.search(r"_([en])(\d+)$", name)
        letter = match.group(1) if match else "e"
        if keep_set_numbers and match:
            number = int(match.group(2))
        else:
            number = max(used[letter] | {-1}) + 1
            used[letter].add(number)
        new_name = row["name"][: -len(name)] + f"st100_{m}m{n}n_{letter}{number}"
        new_name = new_name.replace(
            f"{chr(92)}m{dm // 10 * 10}{chr(92)}", f"{chr(92)}m{m // 10 * 10}{chr(92)}"
        )
        out_entries.append((new_name, LOT_TYPE, raw, row["quality"]))
        report.append({"from": name, "entry": new_name.rsplit(chr(92), 1)[-1], "records": moved})
    raw = build_archive(out_entries)
    table = arc_table(raw)
    for (name, kind, payload, *_rest), row in zip(out_entries, table, strict=True):
        if row["name"] != name or row["type_hash"] != kind or unpack_entry(raw, row) != payload:
            raise ToolFailure("asset_invalid", "The new layout archive did not read back as written.")
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {
            "game_path": target,
            "format": NEW_ARCHIVE,
            "entries": table,
            "donor": cell_lot_target(dm, dn),
            "cell": f"{m}m{n}n",
            "kind": "lot",
        },
        "asset_archive",
    )
    return {
        "cell": f"{m}m{n}n",
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "entries": report,
        "limitations": "Set numbers (e###/n##) repeat across neighbouring cells in shipped layouts, so they may "
        "identify encounter sets the game tracks; a fresh number makes a new set whose save and respawn "
        "behaviour is unknown. Copied NPC entries may duplicate story characters. No waypoints are added, "
        "so enemies may not path. Whether the game loads a layout archive for a cell that shipped none is unverified.",
        "native_acceptance": "unverified",
    }


WAY_TYPE = 0x5F36B659
WAY_STEP_X, WAY_STEP_Z = 87500 / 9, 320000 / 33
WAY_TOP = 300000.0


def cell_way_target(m, n):
    return f"nativePC/rom/stage/stage100/split_way/m{m // 10 * 10}/n{n // 10 * 10}/st100_{m}m{n}n_way.arc"


def way_rectangle(m, n):
    """World x/z rectangle of waypoint tile m, n: (x0, z0, x1, z1).

    Waypoint tiles use their own grid (docs/MAP_EDITOR_RESEARCH.md, WAY): all 309 shipped tiles store
    exactly this rectangle (111) or one that contains it (198).
    """
    x0 = WAY_STEP_X * (n - 50) - 50000 / 9
    z0 = WAY_STEP_Z * (m - 50) - 100000 / 33
    return x0, z0, x0 + WAY_STEP_X, z0 + WAY_STEP_Z


def minimap_number(m, n):
    """Number of the minimap texture of waypoint tile m, n: mm100_<number>_ID (all shipped tiles fit)."""
    return 100 * (m - 40) + (n - 29)


def minimap_template(config):
    """(texture bytes, entry quality) of a shipped 256 by 256 minimap tile, used as the format to write."""
    from .assets import arc_table, unpack_entry
    from .textures import texture

    root = config.game / "nativePC/rom/stage/stage100/split_way"
    for path in sorted(root.glob("m*/n*/st100_*_way.arc")) if root.is_dir() else ():
        raw = path.read_bytes()
        for row in arc_table(raw):
            if row["type_hash"] == TEX_TYPE and "minimap" in row["name"].lower():
                data = unpack_entry(raw, row)
                spec = texture(data)
                if (spec["width"], spec["height"], spec["fourcc"]) == (256, 256, "DXT1"):
                    return data, row["quality"]
    return None, 0


def render_minimap(ground, rect, walkable=0.45, samples=128, size=256):
    """RGBA of a minimap mask over rect (x0, z0, x1, z1); row 0 is the smallest z (north on the map: +z is south).

    Shipped tiles are masks: compared with the collision under them, white marks gentle ground
    (median slope 0.19), black steep ground and places with no ground (median slope 0.69), greys
    mostly gentle ground such as paths. This draws white where the ground's slope is at most
    `walkable` and black elsewhere; no greys. A shipped tile covers the terrain cell of its name
    with row 0 at its smallest z: drawn that way from the installed ground, four tiles agree with
    the shipped masks on 50-86% of pixels (the low one has many paths).
    """
    x0, z0, x1, z1 = rect
    heights = []
    for i in range(samples):
        z = z0 + (i + 0.5) * (z1 - z0) / samples
        heights.append([ground(x0 + (j + 0.5) * (x1 - x0) / samples, z) for j in range(samples)])
    dx, dz = (x1 - x0) / samples, (z1 - z0) / samples
    mask = []
    for i in range(samples):
        row = []
        for j in range(samples):
            h = heights[i][j]
            if h is None:
                row.append(False)
                continue
            slope = 0.0
            for a, b, step in ((i, j + 1, dx), (i, j - 1, dx), (i + 1, j, dz), (i - 1, j, dz)):
                if 0 <= a < samples and 0 <= b < samples and heights[a][b] is not None:
                    slope = max(slope, abs(heights[a][b] - h) / step)
            row.append(slope <= walkable)
        mask.append(row)
    rgba = bytearray()
    for y in range(size):
        line = mask[y * samples // size]
        for x in range(size):
            value = 255 if line[x * samples // size] else 0
            rgba += bytes((value, value, value, 255))
    return bytes(rgba)


def new_cell_waypoints(
    assets,
    config,
    cell,
    ground_archive_ids=(),
    spacing=540.0,
    max_slope=1.0,
    minimap=True,
    walkable=0.45,
    overrides=None,
):
    """A waypoint tile for a registered tile name that has none: a node grid on the ground, linked to neighbours.

    Nodes stand every `spacing` units on the highest ground under them: new-cell terrain candidates
    (ground_archive_ids, from add_world_cell) and the installed terrain collision. Each node links to
    its eight neighbours where both exist and the rise over the run is at most max_slope. With
    minimap, the archive also gets the tile's minimap texture drawn from the ground's slope
    (render_minimap; it covers the terrain cell of the same name). The tile has no links into neighbouring tiles (see link_waypoint_tiles).
    overrides ({cell archive target: bytes}) stands in for installed cell archives whose ground was
    rebuilt in the same build: nodes then stand on the rebuilt ground, not the installed one.
    """
    from .assets import arc_table, unpack_entry
    from .stage_check import validate
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .way import build_way, edge_cost, parse_way

    m, n = parse_cell(cell)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    target = cell_way_target(m, n)
    if (config.game / target).exists():
        invalid(f"Waypoint tile {cell} already exists; edit it with edit_waypoints instead.")
    if not (isinstance(spacing, (int, float)) and 200.0 <= spacing <= 2000.0):
        invalid("spacing is 200-2,000 units (shipped tiles average about 540).")
    if not (isinstance(max_slope, (int, float)) and 0.1 <= max_slope <= 5.0):
        invalid("max_slope (rise over run) is 0.1-5.")
    if not (isinstance(walkable, (int, float)) and 0.05 <= walkable <= 5.0):
        invalid("walkable (the minimap's slope limit, rise over run) is 0.05-5.")
    if len(ground_archive_ids) > 16:
        invalid("Give at most 16 new-cell ground archives.")
    surfaces = [new_cell_surface(assets, asset_id) for asset_id in ground_archive_ids]
    cache = {}

    def ground(x, z):
        found = []
        for (ox, oz), query in surfaces:
            if 0.0 <= x - ox <= CELL and 0.0 <= z - oz <= CELL:
                found += query(x - ox, z - oz)
        try:
            found += ground_heights(config, 100, x, z, cache, overrides)["heights"]
        except ToolFailure:
            pass
        return max(found) if found else None

    x0, z0, x1, z1 = way_rectangle(m, n)
    cols, rows = max(2, round((x1 - x0) / spacing)), max(2, round((z1 - z0) / spacing))
    grid, nodes = {}, []
    for r in range(rows):
        for c in range(cols):
            x = x0 + (c + 0.5) * (x1 - x0) / cols
            z = z0 + (r + 0.5) * (z1 - z0) / rows
            y = ground(x, z)
            if y is not None:
                grid[(r, c)] = len(nodes)
                nodes.append({"position": (x, y, z), "flags": 0, "edges": [], "refs": []})
    if not nodes:
        invalid(f"There is no ground in waypoint tile {cell}; build the new cells first and give them.")
    if len(nodes) > 4096:
        invalid("Too many nodes for one tile; use a larger spacing.")
    links = 0
    for (r, c), ident in grid.items():
        a = nodes[ident]["position"]
        for dr, dc in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
            other = grid.get((r + dr, c + dc))
            if other is None:
                continue
            b = nodes[other]["position"]
            run = math.hypot(b[0] - a[0], b[2] - a[2])
            if abs(b[1] - a[1]) <= max_slope * run:
                nodes[ident]["edges"].append({"target": other, "cost": edge_cost(a, b)})
                links += 1
    raw_way = build_way(nodes, ((x0, 0.0, z0), (x1, WAY_TOP, z1)))
    parse_way(raw_way)
    name = f"scr{chr(92)}st100{chr(92)}etc{chr(92)}st100h_{m}m{n}n_mrg00"
    entries = [(name, WAY_TYPE, raw_way, 0)]
    drawn = None
    if minimap:
        from .textures import from_image

        template, quality = minimap_template(config)
        if template is None:
            invalid("No shipped minimap tile was found to take the texture format from; pass minimap=False.")
        cx, cz = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)  # the terrain cell, not the tile
        rgba = render_minimap(ground, (cx, cz, cx + CELL, cz + CELL), walkable)
        texture_name = f"id{chr(92)}minimap{chr(92)}st100{chr(92)}mm100_{minimap_number(m, n):04d}_ID"
        entries.append((texture_name, TEX_TYPE, from_image(template, 256, 256, rgba), quality))
        drawn = {"entry": texture_name, "walkable_share": round(rgba[0::4].count(255) / 65536, 3)}
    raw = build_archive(entries)
    for (entry_name, kind, payload, *_rest), row in zip(entries, arc_table(raw), strict=True):
        if row["name"] != entry_name or row["type_hash"] != kind or unpack_entry(raw, row) != payload:
            raise ToolFailure("asset_invalid", "The new waypoint archive did not read back as written.")
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {
            "game_path": target,
            "format": NEW_ARCHIVE,
            "entries": arc_table(raw),
            "cell": f"{m}m{n}n",
            "kind": "way",
        },
        "asset_archive",
    )
    isolated = sum(1 for node in nodes if not node["edges"])
    return {
        "cell": f"{m}m{n}n",
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "tile": {"x": [x0, x1], "z": [z0, z1], "grid": [rows, cols]},
        "nodes": len(nodes),
        "links": links // 2,
        "isolated_nodes": isolated,
        "minimap": drawn,
        "limitations": "No links into neighbouring tiles (shipped tiles reference each other's nodes) until "
        "link_waypoint_tiles; node flags 0; the minimap is a two-level slope mask without the paths shipped tiles show. Whether the game loads a waypoint tile it shipped none for, and paths on it, is unverified.",
        "native_acceptance": "unverified",
    }


MAX_TRIAL_ARCHIVES = 32  # what the offline trial check accepts in one candidate


MINIMAP_VERIFIED = (
    "In game (13 December 2026, EL14-EL17): on empty cell 51m59n, whose shipped waypoint archive carries minimap tile "
    "mm100_1130, the replaced tile shows on the minimap over the new land. A tile added to a new waypoint archive "
    "(51m60n) or to a shipped one that had none (52m59n) stays black: the game shows only the tiles it shipped."
)


def shipped_minimap_entry(config, m, n):
    """Archive row of the minimap tile the game ships for cell m, n (in that cell's waypoint archive), or None."""
    from .assets import arc_table

    path = config.game / cell_way_target(m, n)
    if not path.exists():
        return None
    wanted = f"mm100_{minimap_number(m, n):04d}_ID".lower()
    for row in arc_table(path.read_bytes()):
        if row["type_hash"] == TEX_TYPE and tail_of(row["name"]).lower() == wanted:
            return row
    return None


def minimap_cells(config):
    """Empty cells (no shipped terrain) the game ships a minimap tile for: the only new land a minimap shows on."""
    cells = []
    for m in REGISTERED_M:
        for n in REGISTERED_N:
            if not (config.game / cell_target(m, n)).exists() and shipped_minimap_entry(config, m, n):
                cells.append(f"{m}m{n}n")
    return cells


SCENERY_MINIMAP_VERIFIED = (
    "In game (13 December 2026, EL22): sea cell 60m52n, which ships terrain, a minimap tile and no layouts or "
    "waypoints, rebuilt as an island by build_scenery_area: a copied goblin set on it fought the party, the place "
    "name's banner showed on walking into its circle, and the minimap showed the redrawn tile."
)


def scenery_minimap_cells(config, built):
    """Cells with terrain that ship a minimap tile and nothing that walks: no layout archive and no waypoint.

    These are scenery like the cells with no waypoint archive at all (their archive holds the tile, and for a
    few an empty waypoint table), so build_scenery_area rebuilds them, and their minimap can be redrawn.
    """
    from .assets import arc_table, unpack_entry
    from .way import parse_way

    cells = []
    for m, n in sorted(built):
        path = config.game / cell_way_target(m, n)
        if (config.game / cell_lot_target(m, n)).is_file() or not path.is_file():
            continue
        raw = path.read_bytes()
        rows = arc_table(raw)
        wanted = f"mm100_{minimap_number(m, n):04d}_ID".lower()
        if not any(r["type_hash"] == TEX_TYPE and tail_of(r["name"]).lower() == wanted for r in rows):
            continue
        try:
            if any(r["type_hash"] == WAY_TYPE and parse_way(unpack_entry(raw, r))["nodes"] for r in rows):
                continue
        except (ToolFailure, ValueError, KeyError, IndexError):
            continue
        cells.append(f"{m}m{n}n")
    return cells


def new_cell_minimap(
    assets, config, cell, ground_archive_ids=(), walkable=0.45, base_archive_id=None, overrides=None
):
    """Redraw the minimap tile the game ships for a cell, from the ground there (new-cell candidates and installed terrain).

    The game shows a minimap only for the tiles it shipped (331 of them); 17 belong to cells with no
    terrain, which is where new land can have a minimap. The tile covers the terrain cell of its
    name; image row 0 is the cell's smallest z (north on the map). White marks ground whose slope
    is at most `walkable`, black steeper ground and places with none. Returns the cell's shipped
    waypoint archive with that one texture replaced; every other entry is copied as stored.
    base_archive_id: a candidate for the same archive to build on (e.g. one with linked waypoints).
    """
    from .assets import arc_table, unpack_entry
    from .stage_check import validate
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .textures import from_image

    m, n = parse_cell(cell)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    if not (isinstance(walkable, (int, float)) and 0.05 <= walkable <= 5.0):
        invalid("walkable (the minimap's slope limit, rise over run) is 0.05-5.")
    if len(ground_archive_ids) > 16:
        invalid("Give at most 16 new-cell ground archives.")
    shipped = shipped_minimap_entry(config, m, n)
    if shipped is None:
        invalid(
            f"The game ships no minimap tile for cell {cell}, and it shows only the tiles it shipped "
            "(a tile added to an archive stays black in game)."
        )
    target = cell_way_target(m, n)
    base_id = base_archive_id or assets.open(target)["artifact_id"]
    meta, raw = assets.read(base_id, "asset_archive")
    if meta.get("game_path") != target:
        invalid(f"base_archive_id is not a candidate for {target}.")
    rows = arc_table(raw)
    at = next(
        (
            i
            for i, r in enumerate(rows)
            if r["type_hash"] == TEX_TYPE and r["name"].lower() == shipped["name"].lower()
        ),
        None,
    )
    if at is None:
        invalid("The base archive no longer holds the cell's minimap tile.")
    surfaces = [new_cell_surface(assets, asset_id) for asset_id in ground_archive_ids]
    cache = {}

    def ground(x, z):
        found = []
        for (ox, oz), query in surfaces:
            if 0.0 <= x - ox <= CELL and 0.0 <= z - oz <= CELL:
                found += query(x - ox, z - oz)
        try:
            found += ground_heights(config, 100, x, z, cache, overrides)["heights"]
        except ToolFailure:
            pass
        return max(found) if found else None

    cx, cz = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    rgba = render_minimap(ground, (cx, cz, cx + CELL, cz + CELL), walkable)
    old = unpack_entry(raw, rows[at])
    texture = from_image(old, 256, 256, rgba)
    entries = [
        (r["name"], r["type_hash"], unpack_entry(raw, r), r["quality"], packed_of(raw, r)) for r in rows
    ]
    entries[at] = (rows[at]["name"], TEX_TYPE, texture, rows[at]["quality"])
    rebuilt = build_archive(entries)
    for (name, kind, payload, *_rest), row in zip(entries, arc_table(rebuilt), strict=True):
        if row["name"] != name or row["type_hash"] != kind or unpack_entry(rebuilt, row) != payload:
            raise ToolFailure("asset_invalid", "The waypoint archive did not read back as written.")
    check = validate(rebuilt, (config.game / target).read_bytes(), cell_local=True)
    stored = assets.blob(
        rebuilt,
        {
            "game_path": target,
            "entries": arc_table(rebuilt),
            "base_id": base_id,
            "base_sha256": meta["sha256"],
            "changes": [{"entry": rows[at]["name"], "change": "minimap tile redrawn"}],
        },
        "asset_archive",
    )
    return {
        "cell": cell,
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "shipped": True,
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "minimap": {"entry": rows[at]["name"], "walkable_share": round(rgba[0::4].count(255) / 65536, 3)},
        "native_acceptance": MINIMAP_VERIFIED,
    }


def way_tiles_over(m0, n0, cells_m, cells_n):
    """Waypoint tile names whose rectangles overlap a block of terrain cells (registered names only)."""
    from .stage_scene import GRID_BASE, GRID_SCALE

    x0, z0 = GRID_SCALE * (n0 - GRID_BASE), GRID_SCALE * (m0 - GRID_BASE)
    x1, z1 = x0 + GRID_SCALE * cells_n, z0 + GRID_SCALE * cells_m
    tiles = []
    for m in REGISTERED_M:
        for n in REGISTERED_N:
            a0, b0, a1, b1 = way_rectangle(m, n)
            if a0 < x1 and a1 > x0 and b0 < z1 and b1 > z0:
                tiles.append((m, n))
    return tiles


LAND_ENTRANCE_VERIFIED = (
    "In game (11 December 2026, NC45, NC46): a walk-in door beside Gran Soren's west gate took the party "
    "to a new entry point on new land in 51m60n, and a door on the new land took it back to shipped ground."
)


def _land_entrance(assets, config, spec, block, archives):
    """The entrance step of new_land: a door on shipped ground to a new entry point on the block, and a way back."""
    from .stage_scene import GRID_BASE, GRID_SCALE

    m0, n0 = parse_cell(spec["cell"])
    surfaces = [new_cell_surface(assets, c["repacked_archive_id"]) for c in block["cells"]]

    def ground(x, z, what):
        found = []
        for (ox, oz), surface in surfaces:
            found += surface(x - ox, z - oz)
        if not found:
            invalid(f"{what} is not on the new land.")
        return max(found)

    middle = [GRID_SCALE * (n0 - GRID_BASE) + 5000.0, GRID_SCALE * (m0 - GRID_BASE) + 5000.0]
    deep = set(block.get("deep_cells") or ())
    return entrance_step(assets, config, spec["entrance"], middle, ground, deep, archives)


def entrance_step(
    assets, config, entrance, default_arrive, ground, deep, archives, also=(), verified=LAND_ENTRANCE_VERIFIED
):
    """A door in any stage to a new entry point on built ground, and optionally a door there leading back.

    ground(x, z, what) gives the built ground's height or refuses; deep names cells an arrival must
    avoid; archives is the build so far, continued for game_main.arc, the open world's master archive
    and the targets in `also` (cell archives whose new ground the entrance check should read).
    Returns (report, archives).
    """
    from .entrances import add_entrance
    from .stage_scene import GRID_BASE, GRID_SCALE

    if not isinstance(entrance, dict) or not isinstance(entrance.get("door"), dict):
        invalid("entrance needs door: {stage, center, size, height, turn}.")
    door = dict(entrance["door"])
    door_stage = door.pop("stage", 100)
    arrive = entrance.get("arrive") or default_arrive
    if not (
        isinstance(arrive, list) and len(arrive) == 2 and all(isinstance(v, (int, float)) for v in arrive)
    ):
        invalid("entrance.arrive is [x, z] on the new land.")
    ax, az = float(arrive[0]), float(arrive[1])
    at = f"{int(az // GRID_SCALE) + GRID_BASE}m{int(ax // GRID_SCALE) + GRID_BASE}n"
    if at in deep:
        invalid(
            f"The arrival is on {at}, more than one cell from shipped land: the game does not finish loading "
            "there. Arrive on a cell next to shipped land and walk in."
        )
    if arrival_detail_cell(config, int(at[:2]), int(at[3:5])) is None:
        invalid(
            f"The arrival is on {at}, and neither it nor any cell around it ships a detail archive: the game "
            "does not finish loading there. Arrive on another cell of the area and walk over."
        )
    targets = ("nativePC/rom/game_main.arc", "nativePC/rom/stage/stage100/stage100.arc", *also)

    def bases():
        return [(a["target"], a["repacked_archive_id"]) for a in archives if a["target"] in targets]

    def merge(rows):
        named = {a["target"] for a in rows}
        return [a for a in archives if a["target"] not in named] + [{**a, "shipped": True} for a in rows]

    way_in = add_entrance(
        assets,
        config,
        door_stage,
        door,
        100,
        {"position": [ax, ground(ax, az, "The arrival") + 5.0, az], "angle": entrance.get("angle", 0.0)},
        base_archives=[b for b in bases() if door_stage == 100 or b[0] == targets[0]],
    )
    archives = merge(way_in["archives"])
    result = {"door": way_in["door"], "arrival": way_in["arrival"]}
    back = entrance.get("back")
    if back is not None:
        if not isinstance(back, dict) or not isinstance(back.get("at"), list) or len(back["at"]) != 2:
            invalid("entrance.back needs at: [x, z] on the new land, and to_stage and to_entry.")
        bx, bz = float(back["at"][0]), float(back["at"][1])
        size = back.get("size", [500.0, 500.0])
        if not isinstance(size, list) or len(size) != 2:
            invalid("entrance.back.size is [along x, along z].")
        if math.hypot(bx - ax, bz - az) < max(size) + 200:
            invalid("The way back is too close to the arrival: the party would walk straight back out.")
        corners = [
            ground(bx + u * size[0] / 2, bz + v * size[1] / 2, "The way back")
            for u in (-1, 0, 1)
            for v in (-1, 0, 1)
        ]
        way_back = add_entrance(
            assets,
            config,
            100,
            {
                "center": [bx, min(corners) - 100.0, bz],
                "size": size,
                "height": max(corners) - min(corners) + 700.0,
                "turn": back.get("turn", 0.0),
            },
            back.get("to_stage", 100),
            {"record": back.get("to_entry")},
            base_archives=bases(),
        )
        archives = merge(way_back["archives"])
        result["back"] = {"door": way_back["door"], "arrival": way_back["arrival"]}
    result["verified"] = verified
    return result, archives


def _land_guards(assets, config, guards, archives, also=()):
    """The guards step of new_land: copies of stage-wide enemy sets on shipped ground beside the block.

    `also` names cell archives of the build whose rebuilt ground the enemies stand on."""
    from .stage_enemies import add_stage_enemy_set

    if (
        not isinstance(guards, list)
        or not 1 <= len(guards) <= 3
        or not all(isinstance(g, dict) for g in guards)
    ):
        invalid("guards is a list of one to three {set, at, radius, any_hour}.")
    reports = []
    for guard in guards:
        unknown = set(guard) - {"set", "at", "radius", "any_hour", "cell"}
        if unknown or "set" not in guard or "at" not in guard:
            invalid("A guard is {set, at [x, z], radius, any_hour, cell}.")
        made = add_stage_enemy_set(
            assets,
            config,
            guard["set"],
            guard["at"],
            guard.get("radius", 600.0),
            bool(guard.get("any_hour", False)),
            base_archives=[
                (a["target"], a["repacked_archive_id"])
                for a in archives
                if a["target"] == FAR_TERRAIN_ARCHIVE or a["target"] in also
            ],
            cell=guard.get("cell"),
        )
        named = {a["target"] for a in made["archives"]}
        archives = [a for a in archives if a["target"] not in named] + [
            {**a, "shipped": True} for a in made["archives"]
        ]
        reports.append({k: v for k, v in made.items() if k not in ("archives", "apply_with")})
    return reports, archives


def new_land(assets, config, spec):
    """New land in one go: a block of new cells, optionally a copied layout, and waypoint tiles over it.

    spec: cell, donor_cell, cells_m, cells_n, base_height, hills, edge_blend, uv_repeat;
    layout_donor (a cell whose layout is copied onto the block's first cell), layout_entries and
    keep_set_numbers, or layouts: [{cell, donor, entries, keep_set_numbers}] for any new cells;
    props: [{cell, donor, letters, entries, any_hour}] copies a donor cell's objects onto a new cell
    (new_cell_props; entries picks layouts such as ["e104"]; any_hour lets a copied enemy set's cloned
    group be out at all hours). Enemy and NPC sets are written the way shipped cells hold them, but in
    game none appeared on new land (11 December 2026, NC36-NC39): the report carries a warning;
    name: a place name (or {text, texts, radius}) shown over the block (place_areas.name_place);
    entrance: {door: {stage, center [x, y, z], size, height, turn}, arrive [x, z], angle, back: {at [x, z],
    to_stage, to_entry, size}}: a walk-in door area in any stage that leads to a new entry point on the
    block, and optionally a door area on the block leading back to an existing entry point (entrances.py);
    guards: [{set, at [x, z], radius, any_hour, cell}], at most three: copies of stage-wide enemy sets (or,
    with cell, of that cell's set) placed on shipped ground, for example just across the border
    (stage_enemies.py); enemies are not set on new land;
    shape_from: a cell whose block of the same size lends its ground shape (block_heights);
    landform: {kind "continent", seed, shore, peak, peaks, roughness} generates hills for the whole
    block (landforms.continent: a landmass with bays, a mountain range and foothills; give a
    base_height about 1,000 under the sea), added under the spec's own hills; a tower's at may then
    be "summit", the highest mountain;
    grass: true or {density, max_slope, min_height, like, seed} plants grass tufts on the new ground, in
    the grass file of a shipped cell beside each new cell (scenery_area.grass_step);
    forest: true or {like, trees, kinds, max_slope, min_height, spacing, scale, seed} scatters the trees of
    a shipped cell (default: donor_cell) over each new cell (forest.forest_step); towers: [{at [x, z],
    height, radius, ramp_width, gradient, sides, start_angle, parapet, stone}], at most two round towers
    with a ramp to the top, added where the land itself is held (structures.towers_step; the ground is
    levelled under them first); far_view (bool): a coarse copy of the new ground, and a column
    for each tower, in the region models and the world far model (scenery_area.far_view_models);
    minimap (default on): redraw the shipped minimap tile of each new cell that has one (new_cell_minimap, slope
    limit `walkable`); the other cells are listed as not_shown, since the game shows no tile it did not ship.
    map: draw the new cells on the world map (contour, default 500); waypoints (bool) with spacing, max_slope, minimap, walkable, and
    link_waypoints (default on), reach and bridge_old_ground for link_waypoint_tiles. The
    archives together stay within the trial check's 32: waypoint tiles with the most nodes first,
    the rest listed as left out.
    """
    planned = (
        spec.get("cells_m", 1) * spec.get("cells_n", 1)
        if all(isinstance(spec.get(k, 1), int) for k in ("cells_m", "cells_n"))
        else 0
    )
    planned += len(spec.get("layouts") or []) + bool(spec.get("layout_donor")) + len(spec.get("props") or [])
    planned += 3 if spec.get("name") else 0
    planned += 2 if spec.get("entrance") else 0
    planned += 1 if spec.get("guards") else 0
    if planned > MAX_TRIAL_ARCHIVES:
        invalid(
            f"This new land would need {planned} archives before waypoints; one trial candidate holds at most {MAX_TRIAL_ARCHIVES}."
        )
    hills, landform = list(spec.get("hills") or ()), None
    if spec.get("landform") is not None:
        from .landforms import continent

        form = spec["landform"]
        if not isinstance(form, dict) or form.get("kind", "continent") != "continent":
            invalid('landform is {kind: "continent", seed, shore, peak, peaks, roughness}.')
        m0, n0 = parse_cell(spec["cell"])
        made, summit = continent(
            (CELL * (n0 - 50), CELL * (m0 - 50)),
            (CELL * spec.get("cells_n", 1), CELL * spec.get("cells_m", 1)),
            {k: v for k, v in form.items() if k != "kind"},
        )
        hills = made + hills  # the spec's own hills are added on top of the generated ones
        landform = {"kind": "continent", "hills": len(made), "summit": list(summit)}
    spots = []
    if spec.get("scenery"):
        from .scenery import level_spots, scenery_items

        # checked here, before the land is built; the ground is levelled under each piece
        spots = level_spots(config, scenery_items(spec["scenery"]))
    towers = spec.get("towers") or []
    if towers:
        from .structures import MAX_TOWERS, tower_options

        if not isinstance(towers, list) or len(towers) > MAX_TOWERS:
            invalid(f"towers is a list of at most {MAX_TOWERS} towers.")
        if any(isinstance(t, dict) and t.get("at") == "summit" for t in towers):
            if landform is None:
                invalid('A tower at "summit" needs a landform; give at as [x, z].')
            towers = [
                {**t, "at": landform["summit"]} if isinstance(t, dict) and t.get("at") == "summit" else t
                for t in towers
            ]
        towers = [tower_options(t) for t in towers]
    block = new_world_cells(
        assets,
        config,
        spec["cell"],
        spec["donor_cell"],
        spec.get("cells_m", 1),
        spec.get("cells_n", 1),
        spec.get("base_height"),
        hills,
        spec.get("edge_blend", 3000.0),
        spec.get("uv_repeat", 8.0),
        ambience=spec.get("ambience", False) is True,
        materials=spec.get("materials"),  # "auto" (grass and rock) rendered dark with gaps in game
        slope=spec.get("slope", 0.6),
        shape_from=spec.get("shape_from"),
        ground=spec.get("ground", "host"),
        level=towers + spots,
    )
    archives = list(block["cells"]) + list(block["collision_hosts"])
    far_model = block.get("far_terrain")
    if far_model:
        archives.append(far_model)
    report = {**block, "layout": None, "waypoints": [], "left_out": [], "shipped_tiles": []}
    if landform:
        report["landform"] = landform
    layouts = list(spec.get("layouts") or [])
    if spec.get("layout_donor"):
        layouts.insert(
            0,
            {
                "cell": block["cells"][0]["cell"],
                "donor": spec["layout_donor"],
                "entries": spec.get("layout_entries"),
                "keep_set_numbers": spec.get("keep_set_numbers", False),
            },
        )
    if len(layouts) > 16 or not all(isinstance(item, dict) for item in layouts):
        invalid("layouts is a list of up to 16 {cell, donor, entries, keep_set_numbers}.")
    by_cell = {c["cell"]: c for c in block["cells"]}
    used_sets = taken_set_numbers(config)  # one counter: no two copied entries share a set number
    report["layouts"] = []
    for item in layouts:
        cell = item.get("cell")
        if cell not in by_cell:
            invalid(f"A layout's cell {cell} is not one of the new cells.")
        if any(done["cell"] == cell for done in report["layouts"]):
            invalid(f"Two layouts for cell {cell}; give one with several entries.")
        built = new_cell_layout(
            assets,
            config,
            cell,
            item.get("donor"),
            by_cell[cell]["repacked_archive_id"],
            item.get("entries"),
            item.get("keep_set_numbers", False) is True,
            used_sets=used_sets,
        )
        report["layouts"].append(built)
        archives.append(built)
    report["layout"] = report["layouts"][0] if report["layouts"] else None
    props = list(spec.get("props") or [])
    if len(props) > 16 or not all(isinstance(item, dict) for item in props):
        invalid("props is a list of up to 16 {cell, donor, letters}.")
    report["props"] = []
    report["object_hosts"] = []
    for item in props:
        cell = item.get("cell")
        if cell not in by_cell:
            invalid(f"A props cell {cell} is not one of the new cells.")
        if any(done["cell"] == cell for done in report["props"]):
            invalid(f"Two props entries for cell {cell}.")
        built = new_cell_props(
            assets,
            config,
            cell,
            item.get("donor"),
            by_cell[cell]["repacked_archive_id"],
            tuple(item.get("letters") or PROP_LETTERS),
            used_sets=used_sets,
            only=item.get("entries"),
        )
        report["props"].append(built)
        # the game reads object layouts only for shipped cells: host them in a neighbour's archive
        # continue from what this build already changed: collision hosts, the stage archive, earlier hosts
        earlier = {a["target"]: a["repacked_archive_id"] for a in archives if a.get("shipped")}
        if far_model:
            earlier[far_model["target"]] = far_model["repacked_archive_id"]
        hosted = host_objects(
            assets,
            config,
            built["repacked_archive_id"],
            base_archives=list(earlier.items()),
            any_hour=item.get("any_hour", False) is True,
        )
        if hosted is None:
            archives.append(built)
            report["warnings"] = list(report.get("warnings") or []) + [
                f"No shipped cell next to {cell} has a detail archive to host its objects; in game they will not appear."
            ]
            continue
        stage_row = hosted.pop("stage")
        for row in hosted.pop("more"):
            # the same file as a collision host continues from it and replaces it in the list
            for a in archives:
                if a["target"] == row["target"]:
                    for key in ("hosts", "cells_away", "far_cells", "triangles_added", "ground_meshes"):
                        if key in a:
                            row.setdefault(key, a[key])
            archives = [a for a in archives if a["target"] != row["target"]] + [row]
            report["collision_hosts"] = [
                row if h["target"] == row["target"] else h for h in report["collision_hosts"]
            ]
        if any(row.get("host") for row in hosted["layouts"]):
            report["warnings"] = list(report.get("warnings") or []) + [
                "Enemy and NPC sets were copied and their groups cloned, but in game (11 December 2026) "
                "no enemy placed on new land appeared, not even a shipped set moved there; sets moved on "
                "shipped ground do appear."
            ]
        if hosted["layouts_without_host"]:
            report["warnings"] = list(report.get("warnings") or []) + [
                f"No shipped cell next to {cell} has a layout archive to host its enemies and NPCs "
                f"({', '.join(hosted['layouts_without_host'])}); they are left out."
            ]
        report["object_hosts"] = [a for a in report["object_hosts"] if a["target"] != hosted["target"]] + [
            hosted
        ]
        archives = [a for a in archives if a["target"] != hosted["target"]] + [hosted]
        if stage_row:
            archives = [a for a in archives if a["target"] != stage_row["target"]] + [stage_row]
            far_model = stage_row
    report["name"] = None

    def within_budget(count, what):
        if count > MAX_TRIAL_ARCHIVES:
            invalid(f"{what} make {count} archives; one trial candidate holds at most {MAX_TRIAL_ARCHIVES}.")

    within_budget(len(archives) + (3 if spec.get("name") else 0), "The cells, layouts, objects and name")
    if spec.get("name"):
        from .place_areas import name_place
        from .stage_scene import GRID_BASE, GRID_SCALE

        naming = spec["name"] if isinstance(spec["name"], dict) else {"text": spec["name"]}
        m0, n0 = parse_cell(spec["cell"])
        size_x, size_z = GRID_SCALE * spec.get("cells_n", 1), GRID_SCALE * spec.get("cells_m", 1)
        centre = [
            GRID_SCALE * (n0 - GRID_BASE) + size_x / 2,
            (report["heights"]["min"] + report["heights"]["max"]) / 2,
            GRID_SCALE * (m0 - GRID_BASE) + size_z / 2,
        ]
        report["name"] = name_place(
            assets,
            config,
            100,
            naming.get("text"),
            centre,
            naming.get("radius") or 0.55 * max(size_x, size_z),
            texts=naming.get("texts"),
            # the far-terrain step changed the same stage archive: continue from it
            base_archives=[(far_model["target"], far_model["repacked_archive_id"])] if far_model else (),
        )
        named = {a["target"] for a in report["name"]["archives"]}
        archives = [a for a in archives if a["target"] not in named] + report["name"]["archives"]
    if spec.get("grass"):
        from .scenery_area import grass_step

        options = spec["grass"] if isinstance(spec["grass"], dict) else {}
        if set(options) - {"density", "max_slope", "min_height", "like", "seed"}:
            invalid("grass is true or {density, max_slope, min_height, like, seed}.")
        surfaces = [new_cell_surface(assets, c["repacked_archive_id"]) for c in block["cells"]]

        def top(x, z):
            found = [h for (ox, oz), surface in surfaces for h in surface(x - ox, z - oz)]
            return max(found) if found else None

        report["grass"], archives = grass_step(
            assets,
            config,
            sorted(parse_cell(c["cell"]) for c in block["cells"]),
            top,
            archives,
            density=options.get("density"),
            max_slope=options.get("max_slope", spec.get("slope", 0.6)),
            min_height=options.get("min_height"),
            like=options.get("like") or spec["donor_cell"],
            seed=options.get("seed", 1),
        )
        bare = [row["cell"] for row in report["grass"] if row["host"] is None]
        if bare:
            report["warnings"] = list(report.get("warnings") or []) + [
                f"No grass on {', '.join(bare)}: no shipped cell beside it has a detail archive with a grass file."
            ]
        within_budget(len(archives), "The cells, layouts, objects, name and grass")
    if spec.get("forest") or spec.get("towers") or spec.get("far_view") or spec.get("scenery"):
        from .forest import forest_step
        from .structures import tower_footprint, towers_step

        surfaces = [new_cell_surface(assets, c["repacked_archive_id"]) for c in block["cells"]]

        def stood_on(x, z):
            found = [h for (ox, oz), surface in surfaces for h in surface(x - ox, z - oz)]
            return max(found) if found else None

        if spec.get("forest"):
            options = dict(spec["forest"]) if isinstance(spec["forest"], dict) else {}
            options.setdefault("like", spec["donor_cell"])
            clear = [
                (t["at"][0], t["at"][1], tower_footprint(t) + 1000.0) for t in towers
            ]  # canopies are wide
            if spec.get("scenery"):
                from .scenery import footprint, scenery_items

                clear += [
                    (s["at"][0], s["at"][1], footprint(config, s) + 600.0)
                    for s in scenery_items(spec["scenery"])
                ]
            entrance = spec.get("entrance") if isinstance(spec.get("entrance"), dict) else {}
            for point in (entrance.get("arrive"), (entrance.get("back") or {}).get("at")):
                if isinstance(point, (list, tuple)) and len(point) == 2:
                    clear.append((point[0], point[1], 600.0))
            report["forest"], archives = forest_step(
                assets,
                config,
                sorted(parse_cell(c["cell"]) for c in block["cells"]),
                stood_on,
                archives,
                options,
                clear,
            )
            bare = [row["cell"] for row in report["forest"] if row["host"] is None]
            if bare:
                report["warnings"] = list(report.get("warnings") or []) + [
                    f"No forest on {', '.join(bare)}: no shipped cell beside it holds objects, or no place took a tree."
                ]
        if towers:
            # the land is held in shipped neighbours' models and collision files; so is a tower on it
            hosts = {new: h["cell"] for h in report["collision_hosts"] for new in h["hosts"]}
            for tower in towers:
                reach = tower_footprint(tower)
                around = [
                    stood_on(tower["at"][0] + dx * reach, tower["at"][1] + dz * reach)
                    for dx, dz in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
                ]
                if None in around:
                    invalid("A tower stands on the new land with its whole foot.")
                if max(around) - min(around) > 150.0:
                    report["warnings"] = list(report.get("warnings") or []) + [
                        f"The ground under the tower at {tower['at'][0]:g}, {tower['at'][1]:g} differs by "
                        f"{max(around) - min(around):.0f} in height after levelling, so the ramp's "
                        "start may hang or lie buried."
                    ]
            report["towers"], archives = towers_step(assets, config, towers, stood_on, archives, hosts)
            report["collision_hosts"] = [
                next((a for a in archives if a["target"] == h["target"]), h)
                for h in report["collision_hosts"]
            ]
            for row in report["towers"]:
                row.pop("bound")  # every area texture is added as a loose file below
        if spec.get("scenery"):
            from .scenery import scenery_items, scenery_step

            hosts = {new: h["cell"] for h in report["collision_hosts"] for new in h["hosts"]}
            report["scenery"], archives = scenery_step(
                assets, config, scenery_items(spec["scenery"]), stood_on, archives, hosts
            )
            report["collision_hosts"] = [
                next((a for a in archives if a["target"] == h["target"]), h)
                for h in report["collision_hosts"]
            ]
            for row in report["scenery"]:
                row.pop("bound")
        if spec.get("far_view"):
            # a coarse copy of the new ground (and a column per tower) in what is drawn from afar
            from .scenery_area import far_view_models

            far_view = far_view_models(
                assets,
                config,
                [parse_cell(c["cell"]) for c in block["cells"]],
                stood_on,
                [(a["target"], a["repacked_archive_id"]) for a in archives if a.get("shipped")],
                towers=towers,
            )
            named = {f["target"] for f in far_view}
            archives = [a for a in archives if a["target"] not in named] + [
                {**f, "shipped": True} for f in far_view
            ]
            report["far_view"] = [{k: f[k] for k in ("target", "far_view_cells")} for f in far_view]
        within_budget(len(archives), "The cells, layouts, objects, name, grass, forest, towers and far view")
    if spec.get("entrance"):
        report["entrance"], archives = _land_entrance(assets, config, spec, block, archives)
        within_budget(len(archives), "The cells, layouts, objects, name and entrance")
    if spec.get("guards"):
        report["guards"], archives = _land_guards(assets, config, spec["guards"], archives)
        within_budget(len(archives), "The cells, layouts, objects, name, entrance and guards")
    if spec.get("waypoints"):
        m0, n0 = parse_cell(spec["cell"])
        ground = [c["repacked_archive_id"] for c in block["cells"]]
        tiles = []
        for m, n in way_tiles_over(m0, n0, spec.get("cells_m", 1), spec.get("cells_n", 1)):
            path = config.game / cell_way_target(m, n)
            if path.exists():
                from .assets import arc_table

                if any(r["type_hash"] == WAY_TYPE for r in arc_table(path.read_bytes())):
                    report["shipped_tiles"].append(f"{m}m{n}n")  # joined and extended when linking
                else:
                    report["left_out"].append(
                        {
                            "tile": f"{m}m{n}n",
                            "reason": "the shipped archive here holds only a minimap; adding waypoints to it "
                            "(a new entry in a shipped archive) is not supported",
                        }
                    )
                continue
            try:
                tiles.append(
                    new_cell_waypoints(
                        assets,
                        config,
                        f"{m}m{n}n",
                        ground,
                        spec.get("spacing", 540.0),
                        spec.get("max_slope", 1.0),
                        spec.get("minimap", True),
                        spec.get("walkable", 0.45),
                    )
                )
            except ToolFailure as exc:
                report["left_out"].append({"tile": f"{m}m{n}n", "reason": str(exc)})
        tiles.sort(key=lambda t: -t["nodes"])
        room = max(0, MAX_TRIAL_ARCHIVES - len(archives))
        report["left_out"] += [
            {"tile": t["cell"], "reason": "over the 32-archive trial limit"} for t in tiles[room:]
        ]
        tiles = tiles[:room]
        report["waypoints"] = tiles
        report["linked"] = None
        if (tiles or report["shipped_tiles"]) and spec.get("link_waypoints", True):
            options = {
                "reach": spec.get("reach"),
                "shipped_cells": report["shipped_tiles"],
                "max_slope": spec.get("max_slope", 1.0),
                "ground_archive_ids": ground,
                "spacing": spec.get("spacing", 540.0),
                "bridge_old_ground": spec.get("bridge_old_ground", False),
                "bridge_distance": spec.get("bridge_distance", 6000.0),
            }
            ids = [t["repacked_archive_id"] for t in tiles]
            linked = link_waypoint_tiles(assets, config, ids, include_shipped=True, **options)
            if len(archives) + len(linked["archives"]) > MAX_TRIAL_ARCHIVES:
                options["shipped_cells"] = []
                if ids:
                    linked = link_waypoint_tiles(assets, config, ids, include_shipped=False, **options)
                else:
                    linked = {
                        "archives": [],
                        "links": [],
                        "shipped_tiles_changed": [],
                        "shipped_tiles_extended": {},
                    }
                report["left_out"].append(
                    {
                        "tile": "shipped neighbours",
                        "reason": "joining them would pass the 32-archive trial limit",
                    }
                )
            report["linked"] = {k: v for k, v in linked.items() if k != "archives"}
            report["left_out"] += [
                {"tile": c, "reason": "shipped tile not changed (no new ground or nodes within reach)"}
                for c in report["shipped_tiles"]
                if c not in linked["shipped_tiles_changed"]
            ]
            tiles = linked["archives"]
            report["waypoints"] = tiles
        archives += tiles
    report["minimap"] = {"drawn": [], "not_shown": []}
    if spec.get("minimap", True):
        # The game shows a minimap only on tiles it shipped; redraw those of the new cells that have one.
        ground_ids = [c["repacked_archive_id"] for c in block["cells"]]
        for cell in block["cells"]:
            cm, cn = parse_cell(cell["cell"])
            if shipped_minimap_entry(config, cm, cn) is None:
                report["minimap"]["not_shown"].append(cell["cell"])
                continue
            target = cell_way_target(cm, cn)
            earlier = next((a for a in archives if a["target"] == target), None)
            if earlier is None and len(archives) >= MAX_TRIAL_ARCHIVES:
                report["minimap"]["not_shown"].append(cell["cell"])
                continue
            tile = new_cell_minimap(
                assets,
                config,
                cell["cell"],
                ground_ids,
                spec.get("walkable", 0.45),
                earlier["repacked_archive_id"] if earlier else None,
            )
            if earlier:
                earlier["repacked_archive_id"] = tile["repacked_archive_id"]
                earlier["minimap"] = tile["minimap"]
            else:
                archives.append(tile)
            report["minimap"]["drawn"].append(cell["cell"])
        report["minimap"]["note"] = "The game shows a minimap only on the tiles it shipped. " + (
            MINIMAP_VERIFIED
            if report["minimap"]["drawn"]
            else "None of these cells has one, so the minimap stays black here."
        )
    report["map_tiles"] = []
    if spec.get("map"):
        # Draw every new cell on the world map (stage 100's measured calibration); shared tiles accumulate.
        from .map_tiles import redraw_map_tiles
        from .stage_check import candidate_bases

        drawn = {}
        for cell in block["cells"]:
            cm, cn = parse_cell(cell["cell"])
            bases = candidate_bases(
                config, assets, [(t, a["repacked_archive_id"]) for t, a in drawn.items()], 64
            )
            result = redraw_map_tiles(
                config,
                assets,
                100,
                cell["repacked_archive_id"],
                f"st100_{cell['cell']}",
                _model_meshes(assets, cell["repacked_archive_id"], cell["cell"]),
                contour=spec.get("contour", 500.0),
                bases=bases,
                offset=(CELL * (cn - 50), CELL * (cm - 50)),
            )
            for tile in result["tiles"]:
                drawn[tile["target"]] = tile
        report["map_tiles"] = list(drawn.values())
        archives += report["map_tiles"]
    within_budget(len(archives), "The new land")
    if spec.get("loose_textures", True) is True:
        # Arriving inside new land asks for the area packs' textures as loose files (see the function).
        report["loose_textures"] = area_texture_files(assets, config)
        archives = archives + report["loose_textures"]
    report["archives"] = archives
    return report


def new_ground_query(assets, ground_archive_ids):
    """(x, z) -> highest height of the given new-cell terrain candidates there, or None."""

    surfaces = [new_cell_surface(assets, asset_id) for asset_id in ground_archive_ids]

    def query(x, z):
        found = []
        for (ox, oz), surface in surfaces:
            if 0.0 <= x - ox <= CELL and 0.0 <= z - oz <= CELL:
                found += surface(x - ox, z - oz)
        return max(found) if found else None

    return query


def extend_tile(way, cell, new_ground, spacing=540.0, max_slope=1.0, old_ground=None):
    """Add nodes on new ground inside a shipped tile's rectangle where it has none; returns nodes added.

    Points of a spacing grid over the tile that stand on new ground (or, with old_ground, on any
    ground: the bridge across old land the shipped network leaves empty) and have no node within
    0.75 spacing get a node, linked to the grid neighbours among the added nodes and to existing
    nodes within 1.5 spacing (both directions, walkable slope). Existing ids do not change. Returns
    the nodes added and how many of them link to an existing node.
    """
    from .way import edge_cost

    nodes = way["nodes"]
    x0, z0, x1, z1 = way_rectangle(*cell)
    cols, rows = max(2, round((x1 - x0) / spacing)), max(2, round((z1 - z0) / spacing))
    old_count = len(nodes)
    grid = {}
    for r in range(rows):
        for c in range(cols):
            x = x0 + (c + 0.5) * (x1 - x0) / cols
            z = z0 + (r + 0.5) * (z1 - z0) / rows
            y = new_ground(x, z)
            if y is None and old_ground is not None:
                y = old_ground(x, z)
            if y is None:
                continue
            if any(
                math.hypot(nd["position"][0] - x, nd["position"][2] - z) < 0.75 * spacing
                for nd in nodes[:old_count]
            ):
                continue
            grid[(r, c)] = len(nodes)
            nodes.append({"position": (x, y, z), "flags": 0, "edges": [], "refs": []})

    def link(i, j):
        a, b = nodes[i]["position"], nodes[j]["position"]
        run = math.hypot(b[0] - a[0], b[2] - a[2])
        if abs(b[1] - a[1]) > max_slope * max(run, 1.0):
            return
        if any(e["target"] == j for e in nodes[i]["edges"]) or any(
            e["target"] == i for e in nodes[j]["edges"]
        ):
            return
        if len(nodes[i]["edges"]) >= 64 or len(nodes[j]["edges"]) >= 64:
            return  # both directions or neither, as shipped edges are symmetric
        for s, d in ((i, j), (j, i)):
            nodes[s]["edges"] = list(nodes[s]["edges"]) + [
                {"target": d, "cost": edge_cost(nodes[s]["position"], nodes[d]["position"])}
            ]

    for (r, c), i in grid.items():
        for dr, dc in ((0, 1), (1, -1), (1, 0), (1, 1)):
            j = grid.get((r + dr, c + dc))
            if j is not None:
                link(i, j)
        p = nodes[i]["position"]
        for j in range(old_count):
            q = nodes[j]["position"]
            if math.hypot(q[0] - p[0], q[2] - p[2]) <= 1.5 * spacing:
                link(i, j)
    joined = sum(1 for nd in nodes[old_count:] if any(e["target"] < old_count for e in nd["edges"]))
    return {"nodes": len(nodes) - old_count, "joined_to_existing": joined}


def link_waypoint_tiles(
    assets,
    config,
    tile_archive_ids,
    reach=None,
    max_slope=1.0,
    include_shipped=True,
    ground_archive_ids=(),
    spacing=540.0,
    bridge_old_ground=False,
    bridge_distance=6000.0,
    shipped_cells=(),
):
    """Join new waypoint tiles to each other and to the shipped tiles around them.

    Shipped tiles link across their borders with references {node index, tag} where the tag is
    (dm + 1) * 3 + (dn + 1) for the neighbour's direction, and every such link is mirrored by one
    back (40,622 of 40,623). For each pair of neighbouring tiles, every node within `reach` of the
    other tile's rectangle is linked to the nearest node of the other tile within `reach` whose
    rise over the run is at most max_slope, in both directions. With ground_archive_ids (the new
    cells), shipped neighbours first gain nodes on the new ground inside their rectangles
    (extend_tile), so the old network reaches the new land. New tiles are rebuilt; shipped
    neighbours that change are repacked from the installed archives (their other bytes stay).
    The shipped network often stops well short of the old edge (on the slopes north of NC2, 4,000
    to 6,000 units); bridge_old_ground also puts nodes on the old ground in between, up to
    bridge_distance from the new cells, which changes where the game's AI may walk in a shipped area.
    """
    from .assets import arc_table, unpack_entry
    from .stage_check import validate
    from .way import build_way, parse_way

    if len(tile_archive_ids) > 32 or len(set(tile_archive_ids)) != len(tile_archive_ids):
        invalid("Give up to 32 distinct new waypoint tile archives.")
    if not tile_archive_ids and not (shipped_cells and ground_archive_ids):
        invalid("Give new waypoint tiles, or shipped tile cells to extend over new ground.")
    if reach is None:
        # Across a tile border the nearest nodes are about one grid step apart.
        reach = min(3000.0, max(900.0, 1.7 * spacing))
    if not (isinstance(reach, (int, float)) and 100.0 <= reach <= 3000.0):
        invalid("reach is 100-3,000 units.")
    if not (isinstance(bridge_distance, (int, float)) and 0.0 <= bridge_distance <= 30000.0):
        invalid("bridge_distance is 0-30,000 units.")
    tiles = {}  # (m, n) -> {"way": parsed, "new": bool, ...}
    for asset_id in tile_archive_ids:
        data, raw = assets.read(asset_id, "asset_archive")
        if data.get("format") != NEW_ARCHIVE or data.get("kind") != "way":
            invalid("Tile archives must be new waypoint tiles (add_world_waypoints).")
        cell = parse_cell(data.get("cell"))
        if cell in tiles:
            invalid(f"Two archives are tile {data.get('cell')}.")
        if data.get("linked"):
            invalid(
                f"Tile {data.get('cell')} was linked already; link the tiles add_world_waypoints returned."
            )
        rows = arc_table(raw)
        way_row = next(r for r in rows if r["type_hash"] == WAY_TYPE)
        tiles[cell] = {
            "new": True,
            "id": asset_id,
            "data": data,
            "raw": raw,
            "row": way_row,
            "way": parse_way(unpack_entry(raw, way_row)),
        }
    wanted = set()
    if include_shipped:
        wanted = {(m + dm, n + dn) for m, n in tiles for dm in (-1, 0, 1) for dn in (-1, 0, 1)}
        wanted |= {parse_cell(c) for c in shipped_cells}
    for other in sorted(wanted):
        if other in tiles:
            continue
        path = config.game / cell_way_target(*other)
        if not path.is_file():
            continue
        raw = path.read_bytes()
        way_row = next((r for r in arc_table(raw) if r["type_hash"] == WAY_TYPE), None)
        if way_row is not None:
            tiles[other] = {
                "new": False,
                "raw": raw,
                "row": way_row,
                "way": parse_way(unpack_entry(raw, way_row)),
            }

    extended = Counter()
    first_added = {}  # shipped tile -> index of its first added node
    if ground_archive_ids:
        new_ground = new_ground_query(assets, ground_archive_ids)
        from .stage_scene import ground_heights

        cache = {}

        rects = []
        for asset_id in ground_archive_ids:
            gm, gn = parse_cell(assets.read(asset_id, "asset_archive")[0].get("cell"))
            rects.append((CELL * (gn - 50), CELL * (gm - 50)))

        def old_ground(x, z):
            near = min(
                math.hypot(max(rx - x, 0.0, x - rx - CELL), max(rz - z, 0.0, z - rz - CELL))
                for rx, rz in rects
            )
            if near > bridge_distance:
                return None
            try:
                found = ground_heights(config, 100, x, z, cache)["heights"]
            except ToolFailure:
                return None
            return max(found) if found else None

        for cell, tile in tiles.items():
            if not tile["new"]:
                first_added[cell] = len(tile["way"]["nodes"])
                added_nodes = extend_tile(
                    tile["way"],
                    cell,
                    new_ground,
                    spacing,
                    max_slope,
                    old_ground if bridge_old_ground else None,
                )
                if added_nodes["nodes"]:
                    extended[cell] = added_nodes

    def rect_distance(point, cell):
        x0, z0, x1, z1 = way_rectangle(*cell)
        dx = max(x0 - point[0], 0.0, point[0] - x1)
        dz = max(z0 - point[2], 0.0, point[2] - z1)
        return math.hypot(dx, dz)

    added, changed = Counter(), set(extended)
    cells = sorted(tiles)
    directions = []
    for a in cells:
        for b in cells:
            if a >= b or max(abs(a[0] - b[0]), abs(a[1] - b[1])) != 1:
                continue
            if not (tiles[a]["new"] or tiles[b]["new"] or a in extended or b in extended):
                continue  # two shipped tiles neither of which grew: leave their links alone
            if tiles[a]["new"] or tiles[b]["new"]:
                directions.append((a, b, False))
            else:  # two shipped tiles: link from each one's added nodes only, so old links stay as shipped
                directions += [(a, b, True), (b, a, True)]
    for a, b, both_shipped in directions:
        tag_ab = (b[0] - a[0] + 1) * 3 + (b[1] - a[1] + 1)
        tag_ba = (a[0] - b[0] + 1) * 3 + (a[1] - b[1] + 1)
        nodes_a, nodes_b = tiles[a]["way"]["nodes"], tiles[b]["way"]["nodes"]
        near_b = [
            (j, node["position"])
            for j, node in enumerate(nodes_b)
            if rect_distance(node["position"], a) <= reach
        ]
        for i, node in enumerate(nodes_a):
            p = node["position"]
            if rect_distance(p, b) > reach:
                continue
            if both_shipped and i < first_added.get(a, len(nodes_a)):
                continue  # an old shipped node: only added nodes link between two shipped tiles
            best = None
            for j, q in near_b:
                run = math.hypot(q[0] - p[0], q[2] - p[2])
                if (
                    run <= reach
                    and abs(q[1] - p[1]) <= max_slope * max(run, 1.0)
                    and (best is None or run < best[0])
                ):
                    best = (run, j)
            if best is None:
                continue
            j = best[1]
            refs_a = [tuple(r) for r in node["refs"]]
            refs_b = [tuple(r) for r in nodes_b[j]["refs"]]
            have_ab, have_ba = (j, tag_ab) in refs_a, (i, tag_ba) in refs_b
            if have_ab and have_ba:
                continue
            if (not have_ab and len(refs_a) >= 255) or (not have_ba and len(refs_b) >= 255):
                continue
            if not have_ab:
                node["refs"] = refs_a + [(j, tag_ab)]
            if not have_ba:
                nodes_b[j]["refs"] = refs_b + [(i, tag_ba)]
            added[(min(a, b), max(a, b))] += 1
            changed.update((a, b))

    def name(cell):
        return f"{cell[0]}m{cell[1]}n"

    archives = []
    for cell in sorted(changed | {c for c in tiles if tiles[c]["new"]}):
        tile = tiles[cell]
        way = tile["way"]
        grown = cell in extended
        rebuilt = build_way(
            [
                {"position": nd["position"], "flags": nd["flags"], "edges": nd["edges"], "refs": nd["refs"]}
                for nd in way["nodes"]
            ],
            way["bounds"],
            None if grown else way.get("levels"),
        )
        if tile["new"]:
            rows = arc_table(tile["raw"])
            entries = [
                (
                    r["name"],
                    r["type_hash"],
                    rebuilt if r["index"] == tile["row"]["index"] else unpack_entry(tile["raw"], r),
                    r["quality"],
                )
                for r in rows
            ]
            raw = build_archive(entries)
            check = validate(raw, None, cell_local=True)
            metadata = {k: v for k, v in tile["data"].items() if k in ("game_path", "format", "cell", "kind")}
            stored = assets.blob(
                raw, {**metadata, "entries": arc_table(raw), "linked": True}, "asset_archive"
            )
            target = metadata["game_path"]
        else:
            target = cell_way_target(*cell)
            opened = assets.open(target)
            replacement = assets.blob(rebuilt)
            expected = hashlib.sha256(unpack_entry(tile["raw"], tile["row"])).hexdigest()
            stored = assets.repack(
                opened["artifact_id"],
                [
                    {
                        "index": tile["row"]["index"],
                        "artifact_id": replacement["artifact_id"],
                        "expected_sha256": expected,
                    }
                ],
            )
            _data, raw = assets.read(stored["artifact_id"], "asset_archive")
            check = validate(raw, tile["raw"], cell_local=True)
        archives.append(
            {
                "cell": name(cell),
                "target": target,
                "repacked_archive_id": stored["artifact_id"],
                "shipped": not tile["new"],
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    return {
        "archives": archives,
        "links": [{"tiles": [name(a), name(b)], "links": count} for (a, b), count in sorted(added.items())],
        "shipped_tiles_changed": sorted(name(c) for c in changed if not tiles[c]["new"]),
        "shipped_tiles_extended": {name(c): count for c, count in sorted(extended.items())},
        "limitations": "Links follow the shipped pattern (mirrored references between neighbouring tiles) but are "
        "chosen by distance only; whether the game's pathfinding crosses them is unverified.",
        "native_acceptance": "unverified",
    }


GRASS_TYPE = 0x11C35522
PROP_LETTERS = ("p", "t", "s")


def cell_sub_target(m, n):
    return f"nativePC/rom/stage/stage100/split_sub/m{m // 10 * 10}/n{n // 10 * 10}/st100_{m}m{n}n_sub.arc"


def arrival_detail_cell(config, m, n):
    """The cell among (m, n) and its eight neighbours that ships a detail archive, or None.

    In game an arrival finished loading only where there is one: on 60m54n (NC88, NC91, NC92) and
    on the untouched shipped cell 70m51n (NC111), which have none around them, the loading screen
    stayed, while every arrival that worked had one. Walking onto such a cell is fine.
    """
    around = [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1)]
    for dm, dn in sorted(around, key=lambda d: (abs(d[0]) + abs(d[1]), d)):
        if (config.game / cell_sub_target(m + dm, n + dn)).is_file():
            return f"{m + dm}m{n + dn}n"
    return None


def new_cell_props(
    assets,
    config,
    cell,
    donor_cell,
    ground_archive_id,
    letters=PROP_LETTERS,
    max_records=4096,
    used_sets=None,
    only=None,
    rebuilt=False,
):
    """A detail archive for a new cell: a donor cell's object layouts and the resources they use.

    With rebuilt, the cell is a shipped one whose ground was rebuilt (scenery_area) and the ground
    archive is that repacked cell archive.

    Detail archives (split_sub) hold object layouts named st100_<cell>_<letter><number> (p
    placeables, t target-only records, s lights, e and n enemies and NPCs) together with the object
    models, materials, collision, sounds and effects those use, and a per-cell grass file. This
    copies every resource entry of the donor's archive, keeps the layouts whose letter is in
    `letters` (t layouts are AI target points whose position sits in a nested object; patch_positions moves it) (renamed to the new cell), moves each record by the offset between the cells and sets
    it on the new ground at the height it had above the donor's ground. The grass file, whose
    format is not decoded, is left out. `only` keeps just the named layouts (["e104", "p10"]).
    An enemy or NPC set gets the lowest number no shipped set or group uses; its group is cloned
    under that number when the objects are hosted (host_objects). st100_e has three free group
    slots (292-294), so at most three enemy sets fit in one installation.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse
    from .sbc import model_triangles
    from .stage_check import validate
    from .stage_layout import record_table
    from .stage_scene import GRID_BASE, GRID_SCALE, ground_heights
    from .terrain import surface_query

    m, n = parse_cell(cell)
    dm, dn = parse_cell(donor_cell)
    target = cell_sub_target(m, n)
    if m not in REGISTERED_M or n not in REGISTERED_N:
        invalid(f"Cell {cell} is outside the grid the game registers (m 40-72, n 30-69).")
    if (config.game / target).exists() and not rebuilt:
        invalid(f"Cell {cell} already has a detail archive.")
    if not set(letters) <= {"p", "t", "s", "e", "n"} or not letters:
        invalid(
            "letters are some of p (placeables), t (AI target points), s (lights), e (enemies), n (NPCs)."
        )
    ground, ground_raw = assets.read(ground_archive_id, "asset_archive")
    if not rebuilt and (
        ground.get("format") != NEW_ARCHIVE
        or ground.get("cell") != f"{m}m{n}n"
        or ground.get("kind", "terrain") != "terrain"
    ):
        invalid(f"The ground archive is not a new-cell terrain candidate for {cell}.")
    donor_path = config.game / cell_sub_target(dm, dn)
    if not donor_path.is_file():
        invalid(f"Donor cell {donor_cell} has no detail archive.")
    donor = donor_path.read_bytes()
    rows = arc_table(donor)
    model_row = next(
        (
            r
            for r in arc_table(ground_raw)
            if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{m}m{n}n")
        ),
        None,
    )
    if model_row is None:
        invalid("The ground archive has no terrain model.")
    vertices, triangles, _ = model_triangles(unpack_entry(ground_raw, model_row))
    new_surface = surface_query(vertices, triangles)
    x0, z0 = GRID_SCALE * (n - GRID_BASE), GRID_SCALE * (m - GRID_BASE)
    dx, dz = GRID_SCALE * (n - dn), GRID_SCALE * (m - dm)
    donor_id, new_id = f"{dm}m{dn}n", f"{m}m{n}n"
    cache = {}
    entries, layouts, dropped, total, moved = [], [], [], 0, 0
    if used_sets is None:
        used_sets = taken_set_numbers(config) if set(letters) & {"e", "n"} else {"e": set(), "n": set()}
    if only is not None and not (
        isinstance(only, (list, tuple)) and only and all(isinstance(v, str) for v in only)
    ):
        invalid('only is a list of layout names such as ["e104", "p10"].')
    for row in rows:
        payload = unpack_entry(donor, row)
        if row["type_hash"] == GRASS_TYPE:
            dropped.append({"entry": row["name"], "reason": "grass (format not decoded)"})
            continue
        if row["type_hash"] == LOT_TYPE:
            match = re.search(rf"st100_{donor_id}_([a-z])(\d+)$", row["name"])
            if (
                match is None
                or match.group(1) not in letters
                or (only is not None and match.group(1) + match.group(2) not in only)
            ):
                dropped.append({"entry": row["name"], "reason": "layout not chosen"})
                continue
            _meta, fields = parse(payload)
            values = {f.path: f.value for f in fields}
            _a, _b, table = record_table(payload)
            total += len(table)
            if total > max_records:
                invalid(f"More than {max_records} records to move; choose fewer letters.")
            edits, lifts = [], []
            for record in range(len(table)):
                for stem, old in record_positions(values, record):
                    x, z = old[0] + dx, old[2] + dz
                    try:
                        under = [
                            h
                            for h in ground_heights(config, 100, old[0], old[2], cache)["heights"]
                            if h <= old[1] + 50
                        ]
                    except ToolFailure:
                        under = []
                    above = old[1] - max(under) if under else 0.0
                    surface = new_surface(x - x0, z - z0)
                    if not surface:
                        invalid(
                            f"Record {record} of {tail_of(row['name'])} would stand outside the new ground."
                        )
                    new = [x, max(surface) + above, z]
                    lifts.append(new[1] - old[1])
                    moved += 1
                    edits += [
                        {
                            "path": f"$/{record}/{stem}/{axis}",
                            "expected": old[axis],
                            "value": float(new[axis]),
                        }
                        for axis in range(3)
                        if float(new[axis]) != old[axis]
                    ]
            payload = patch_positions(payload, edits)
            letter, number = match.group(1), match.group(2)
            if letter in ("e", "n"):  # set numbers: a fresh one, as add_world_cell_layout gives
                number = str(next(i for i in range(100000) if i not in used_sets[letter]))
                used_sets[letter].add(int(number))
            name = row["name"][: match.start()] + f"st100_{new_id}_{letter}{number}"
            entry = {
                "from": row["name"][match.start() :],
                "entry": name[match.start() :],
                "records": len(table),
            }
            if letter in ("e", "n"):
                # the set's group (same number as the donor's set) is cloned for the new place by host_objects
                lifts.sort()
                entry["group_from"] = int(match.group(2))
                entry["set"] = int(number)
                entry["offset"] = [dx, lifts[len(lifts) // 2] if lifts else 0.0, dz]
            layouts.append(entry)
            entries.append((name, row["type_hash"], payload, row["quality"]))
            continue
        if donor_id in row["name"]:
            dropped.append({"entry": row["name"], "reason": "named after the donor cell; meaning not known"})
            continue
        entries.append((row["name"], row["type_hash"], payload, row["quality"], packed_of(donor, row)))
    if not layouts:
        invalid(f"The donor's detail archive has no layouts with letters {list(letters)}.")
    raw = build_archive(entries)
    table = arc_table(raw)
    for (name, kind, payload, *_rest), row in zip(entries, table, strict=True):
        if row["name"] != name or row["type_hash"] != kind or unpack_entry(raw, row) != payload:
            raise ToolFailure("asset_invalid", "The new detail archive did not read back as written.")
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {
            "game_path": target,
            "format": NEW_ARCHIVE,
            "entries": table,
            "donor": cell_sub_target(dm, dn),
            "cell": new_id,
            "kind": "sub",
            "groups": [
                {k: e[k] for k in ("entry", "group_from", "set", "offset")}
                for e in layouts
                if "group_from" in e
            ],
        },
        "asset_archive",
    )
    return {
        "cell": new_id,
        "target": target,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        "layouts": layouts,
        "records": total,
        "positions_moved": moved,
        "resources": len(entries) - len(layouts),
        "left_out": dropped,
        "limitations": "Objects keep their arrangement inside the cell, which was made for the donor's ground: on new "
        "ground they may stand on slopes or overlap. No grass. Whether the game loads a detail archive for a cell that "
        "shipped none is unverified.",
        "native_acceptance": "unverified",
    }
