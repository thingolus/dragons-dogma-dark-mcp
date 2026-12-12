"""Forests on new ground: a shipped cell's trees, scattered.

Trees are records of a cell's `s00` layout (the large static objects) whose name starts with the
object model's name (`om0524_...`). A forest takes the tree records of a donor cell as patterns
and writes copies at scattered places on the new ground, each turned and sized at random.
"""

import math
import random
import re
import struct

from .common import ToolFailure

MAX_TREES = 400
TREE_MIN_HEIGHT = 600.0


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def tree_kinds(archive_raw):
    """{model name: (width, height)} of the trees among the object models of a detail archive.

    Plants are the om05 models (36 tree-shaped ones over the shipped cells); a tree is one at
    least 600 high and at least as high as it is wide, which leaves out the low bushes.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import parse_mod
    from .new_cells import MOD_TYPE, tail_of

    found = {}
    for row in arc_table(archive_raw):
        name = tail_of(row["name"])
        if row["type_hash"] != MOD_TYPE or not re.fullmatch(r"om05\d\d", name):
            continue
        model = parse_mod(unpack_entry(archive_raw, row))
        lo, hi = model["box_min"], model["box_max"]
        width, height = max(hi[0] - lo[0], hi[2] - lo[2]), hi[1] - lo[1]
        if height >= TREE_MIN_HEIGHT and height >= width:
            found[name] = (round(width), round(height))
    return found


def scatter(rect, ground, count, rng, spacing=450.0, max_slope=0.5, min_height=None, clear=(), margin=150.0):
    """Up to `count` places [(x, y, z)] on the ground inside rect (x0, z0, x1, z1), `spacing` apart.

    Places where the ground is missing, steeper than max_slope (rise over run), below min_height
    or inside a clear circle (x, z, radius) are left out.
    """
    x0, z0, x1, z1 = rect
    taken, places = {}, []
    for _ in range(40 * count):
        if len(places) >= count:
            break
        x, z = rng.uniform(x0 + margin, x1 - margin), rng.uniform(z0 + margin, z1 - margin)
        if any(math.hypot(x - cx, z - cz) < radius for cx, cz, radius in clear):
            continue
        key = (int(x // spacing), int(z // spacing))
        if any(
            math.hypot(x - px, z - pz) < spacing
            for a in (-1, 0, 1)
            for b in (-1, 0, 1)
            for px, pz in taken.get((key[0] + a, key[1] + b), ())
        ):
            continue
        y = ground(x, z)
        if y is None or (min_height is not None and y < min_height):
            continue
        around = [ground(x + a, z + b) for a, b in ((100.0, 0.0), (-100.0, 0.0), (0.0, 100.0), (0.0, -100.0))]
        if None in around or math.hypot(around[0] - around[1], around[2] - around[3]) / 200.0 > max_slope:
            continue
        taken.setdefault(key, []).append((x, z))
        places.append((x, y, z))
    return places


def forest_archive(
    assets,
    config,
    cell,
    donor_cell,
    ground,
    trees=120,
    kinds=None,
    max_slope=0.5,
    min_height=None,
    spacing=450.0,
    scale=(0.8, 1.25),
    clear=(),
    seed=1,
):
    """A detail archive for a cell holding a scattered forest of a donor cell's trees.

    ground(x, z) gives the cell's ground height in world coordinates, or None. The archive holds
    one layout, st100_<cell>_s00, and the donor archive's resources, in the form new_cell_props
    gives, so host_objects moves it into a shipped neighbour's detail archive. Each tree is a copy
    of one of the donor's tree records (taken in turn), with a fresh identity, its place, a
    random turn about the upright axis and one random size from `scale` on all three axes.
    kinds names the object models to use (["om0522", "om0524"]); left out, every tree-shaped model of
    the donor's s00 layout is used (tree_kinds).
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse, patch
    from .new_cells import (
        GRASS_TYPE,
        LOT_TYPE,
        NEW_ARCHIVE,
        build_archive,
        cell_sub_target,
        packed_of,
        parse_cell,
    )
    from .stage_check import validate
    from .stage_layout import record_table

    m, n = parse_cell(cell)
    dm, dn = parse_cell(donor_cell)
    donor_id, new_id = f"{dm}m{dn}n", f"{m}m{n}n"
    if type(trees) is not int or not 1 <= trees <= MAX_TREES:
        invalid(f"trees is a whole number from 1 to {MAX_TREES} for a cell.")
    if (
        not isinstance(scale, (list, tuple))
        or len(scale) != 2
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in scale)
        or not 0.25 <= scale[0] <= scale[1] <= 4.0
    ):
        invalid("scale is [smallest, largest], each from 0.25 to 4.")
    for value, low, high, what in ((spacing, 100.0, 5000.0, "spacing"), (max_slope, 0.05, 5.0, "max_slope")):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            invalid(f"{what} is a number from {low:g} to {high:g}.")
    donor_path = config.game / cell_sub_target(dm, dn)
    if not donor_path.is_file():
        invalid(f"Cell {donor_cell} has no detail archive to take trees from.")
    donor = donor_path.read_bytes()
    rows = arc_table(donor)
    layout_row = next(
        (r for r in rows if r["type_hash"] == LOT_TYPE and r["name"].endswith(f"st100_{donor_id}_s00")), None
    )
    if layout_row is None:
        invalid(f"Cell {donor_cell} has no layout of large objects (s00).")
    known = tree_kinds(donor)
    if kinds is not None:
        if not isinstance(kinds, (list, tuple)) or not kinds or not all(isinstance(k, str) for k in kinds):
            invalid('kinds is a list of object model names such as ["om0522", "om0524"].')
        wanted = set(kinds)
    else:
        wanted = set(known)
    payload = unpack_entry(donor, layout_row)
    _meta, fields = parse(payload)
    values = {f.path: f.value for f in fields}
    _a, _b, table = record_table(payload)
    patterns = []
    for record in table:
        name = values.get(f"$/{record['record']}/mName")
        prefix = name.split("_", 1)[0] if isinstance(name, str) else None
        if prefix in wanted and f"$/{record['record']}/mPosition/0" in values:
            patterns.append((record, prefix))
    if not patterns:
        invalid(
            f"Cell {donor_cell} has no trees among its large objects"
            + (f" called {sorted(wanted)}." if kinds is not None else "; name a wooded cell.")
        )
    rng = random.Random(1000003 * seed + 1000 * m + n)
    x0, z0 = 10000.0 * (n - 50), 10000.0 * (m - 50)
    places = scatter(
        (x0, z0, x0 + 10000.0, z0 + 10000.0), ground, trees, rng, spacing, max_slope, min_height, clear
    )
    if not places:
        invalid(f"No place on {cell} takes a tree (ground missing, too steep, too low or cleared).")
    header = bytearray(payload[:12])
    bodies, used = [], {}
    for number, (x, y, z) in enumerate(places):
        record, prefix = patterns[number % len(patterns)]
        single = bytearray(header)
        struct.pack_into("<I", single, 8, 1)
        single += payload[record["start"] : record["end"]]
        struct.pack_into("<i", single, 12 + record["index_offset"] - record["start"], number)
        size = rng.uniform(scale[0], scale[1])
        new = {
            "mPosition/0": x,
            "mPosition/1": y,
            "mPosition/2": z,
            "mAngle/1": rng.uniform(-math.pi, math.pi),
            "mScale/0": size,
            "mScale/1": size,
            "mScale/2": size,
        }
        old = {key: values[f"$/{record['record']}/{key}"] for key in new}
        edits = [
            {
                "path": f"$/0/{key}",
                "expected": old[key],
                "value": struct.unpack("<f", struct.pack("<f", value))[0],
            }
            for key, value in new.items()
            if struct.pack("<f", value) != struct.pack("<f", old[key])
        ]
        patched = patch(bytes(single), edits)[0] if edits else bytes(single)
        bodies.append(patched[12:])
        used[prefix] = used.get(prefix, 0) + 1
    struct.pack_into("<I", header, 8, len(bodies))
    layout = bytes(header) + b"".join(bodies)
    if record_table(layout)[0]["records"] != len(bodies):
        raise ToolFailure("asset_invalid", "The forest layout did not read back as written.")
    cut = layout_row["name"].rfind(f"st100_{donor_id}_s00")
    name = layout_row["name"][:cut] + f"st100_{new_id}_s00"
    entries = [(name, LOT_TYPE, layout, layout_row["quality"])]
    for row in rows:
        if row["type_hash"] in (LOT_TYPE, GRASS_TYPE) or donor_id in row["name"]:
            continue
        entries.append(
            (row["name"], row["type_hash"], unpack_entry(donor, row), row["quality"], packed_of(donor, row))
        )
    raw = build_archive(entries)
    check = validate(raw, None, cell_local=True)
    stored = assets.blob(
        raw,
        {
            "game_path": cell_sub_target(m, n),
            "format": NEW_ARCHIVE,
            "entries": arc_table(raw),
            "donor": cell_sub_target(dm, dn),
            "cell": new_id,
            "kind": "sub",
            "groups": [],
        },
        "asset_archive",
    )
    return {
        "cell": new_id,
        "donor": donor_id,
        "repacked_archive_id": stored["artifact_id"],
        "verdict": check["verdict"],
        "trees": len(bodies),
        "kinds": dict(sorted(used.items())),
        "asked": trees,
    }


def forest_step(assets, config, cells, ground, archives, options, clear=()):
    """Scatter a forest over cells and host it in shipped neighbours' detail archives.

    cells is [(m, n)]; options {like (the donor cell), trees (per cell), kinds, max_slope,
    min_height, spacing, scale, seed}. Returns (rows, archives): one row per cell with its trees
    and host, host None where no shipped cell beside it holds object layouts.
    """
    from .new_cells import host_objects

    if set(options) - {"like", "trees", "kinds", "max_slope", "min_height", "spacing", "scale", "seed"}:
        invalid("forest is {like, trees, kinds, max_slope, min_height, spacing, scale, seed}.")
    if not isinstance(options.get("like"), str):
        invalid("A forest names the shipped cell whose trees it takes (like), such as 50m46n.")
    rows = []
    for m, n in cells:
        try:
            built = forest_archive(
                assets,
                config,
                f"{m}m{n}n",
                options["like"],
                ground,
                trees=options.get("trees", 120),
                kinds=options.get("kinds"),
                max_slope=options.get("max_slope", 0.5),
                min_height=options.get("min_height"),
                spacing=options.get("spacing", 450.0),
                scale=options.get("scale", (0.8, 1.25)),
                clear=clear,
                seed=options.get("seed", 1),
            )
        except ToolFailure as exc:
            if "No place on" not in str(exc):
                raise
            rows.append({"cell": f"{m}m{n}n", "trees": 0, "host": None, "reason": str(exc)})
            continue
        hosted = host_objects(
            assets,
            config,
            built["repacked_archive_id"],
            # continue from what the build changed already; archives for cells the game ships none for stay out
            [
                (a["target"], a["repacked_archive_id"])
                for a in archives
                if (config.game / a["target"]).is_file()
            ],
        )
        if hosted is None:
            rows.append({"cell": built["cell"], "trees": 0, "host": None})
            continue
        changed = [hosted, *hosted.pop("more"), *([hosted["stage"]] if hosted["stage"] else [])]
        for row in changed:
            archives = [a for a in archives if a["target"] != row["target"]] + [row]
        rows.append(
            {
                "cell": built["cell"],
                "trees": built["trees"],
                "kinds": built["kinds"],
                "host": hosted["target"],
                "resources_added": hosted["resources_added"],
            }
        )
    return rows, archives
