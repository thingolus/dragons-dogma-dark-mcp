"""A second layer of ground over an open-world cell that ships terrain. MIT, Thingolus.

The game creates enemies and NPCs by cell, not by height: an empty cell takes none, but new
ground at another height over a cell that ships terrain takes all of them (trials EL38, SKY2).
add_ground_layer adds such ground beside what the cell already has: one more mesh in the
cell's terrain model and one more part in its collision files. Nothing is removed or cut.
"""

from .common import ToolFailure

MAX_POINTS = 65
VERIFIED = (
    "In game (SKY2, 13 December 2026): a flat 60 m platform with a 1.2 m rim, 150 m above walked cell "
    "55m51n. The party arrived on it by a door (add_entrance with a height), a copied guard "
    "(add_stage_npc) walked up and talked, sixteen copied goblins (add_stage_enemy_set) attacked and "
    "were fought on it, and the minimap showed the cell's shipped tile."
)
LIMITS = (
    "The layer is one mesh in the material of one of the cell's terrain meshes, single-sided: it is "
    "ground to stand on, with no underside or edge faces. Seen in game once, on one cell, at one "
    "height; the place-name banner, the view from below and from far away, a layer below the shipped "
    "ground and layers on neighbouring cells meeting at a border were not looked at. The cell's "
    "waypoints stay on the old ground. The minimap shows the cell's shipped tile, not the layer."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        invalid(f"{what} is a number from {low:g} to {high:g}.")
    return float(value)


def layer_options(spec):
    """Check a layer: {cell, origin [x, z], size [x, z], height, rim, relief, points, uv_repeat, mesh}.

    origin is the corner with the smallest x and z, in world units; the rectangle lies inside the
    cell. height is the layer's level. rim (default 120, 0 for none) raises the outer tenth so that
    nobody walks off. relief, instead of rim, is rows of offsets added to height (2-65 rows of
    2-65 values, first row at the smallest z). points (2-65, default 33) is the grid of a layer
    without relief. mesh names the terrain mesh whose material the layer takes.
    """
    from .preview import parse_cell

    allowed = {"cell", "origin", "size", "height", "rim", "relief", "points", "uv_repeat", "mesh"}
    if not isinstance(spec, dict) or set(spec) - allowed:
        invalid("A layer is {cell, origin, size, height, rim, relief, points, uv_repeat, mesh}.")
    m, n = parse_cell(spec.get("cell"))
    x0, z0 = (n - 50) * 10000.0, (m - 50) * 10000.0
    pairs = {}
    for key in ("origin", "size"):
        value = spec.get(key)
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            invalid(f"{key} is [x, z] in world units.")
        pairs[key] = value
    size = [_number(v, 1.0, 10000.0, "A side of size") for v in pairs["size"]]
    origin = [_number(v, -1e6, 1e6, "origin") for v in pairs["origin"]]
    if not (
        x0 <= origin[0]
        and origin[0] + size[0] <= x0 + 10000.0
        and z0 <= origin[1]
        and origin[1] + size[1] <= z0 + 10000.0
    ):
        invalid(
            f"The rectangle must lie inside cell {m}m{n}n: x {x0:g} to {x0 + 10000:g}, "
            f"z {z0:g} to {z0 + 10000:g}. Add a layer per cell for more."
        )
    height = _number(spec.get("height"), -1e6, 1e6, "height")
    relief = spec.get("relief")
    if relief is not None:
        if spec.get("rim") is not None or spec.get("points") is not None:
            invalid("Give relief, or rim and points, not both.")
        if (
            not isinstance(relief, list)
            or not 2 <= len(relief) <= MAX_POINTS
            or any(not isinstance(row, list) or len(row) != len(relief[0]) for row in relief)
            or not 2 <= len(relief[0]) <= MAX_POINTS
        ):
            invalid(f"relief is 2-{MAX_POINTS} rows of 2-{MAX_POINTS} offsets each, all rows equally long.")
        grid = [[height + _number(v, -20000.0, 20000.0, "A relief offset") for v in row] for row in relief]
        rim = 0.0
    else:
        rim = _number(spec.get("rim", 120.0), 0.0, 2000.0, "rim")
        points = spec.get("points", 33)
        if type(points) is not int or not 2 <= points <= MAX_POINTS:
            invalid(f"points is a whole number from 2 to {MAX_POINTS}.")
        if rim and points < 12:
            invalid("A rim needs at least 12 points a side; give more points or rim 0.")

        def level(column, row):
            u, v = column / (points - 1), row / (points - 1)
            edge = min(u, v, 1.0 - u, 1.0 - v)
            return height + (rim * (1.0 - edge / 0.1) if edge < 0.1 else 0.0)

        grid = [[level(column, row) for column in range(points)] for row in range(points)]
    mesh = spec.get("mesh")
    if mesh is not None and (type(mesh) is not int or not 0 <= mesh <= 4095):
        invalid("mesh is the number of a terrain mesh of the cell (inspect_stage_ground lists them).")
    return {
        "cell": f"{m}m{n}n",
        "origin": origin,
        "size": size,
        "height": height,
        "rim": rim,
        "grid": grid,
        "uv_repeat": _number(spec.get("uv_repeat", max(0.01, max(size) / 2000.0)), 0.01, 500.0, "uv_repeat"),
        "mesh": mesh,
    }


def add_ground_layer(assets, config, spec, base_archives=(), base_limit=16):
    """Add ground at another height over a shipped open-world cell; private candidate archives only."""
    from .new_place import ground_options, replace_stage_ground
    from .stage_check import candidate_bases
    from .stage_scene import ground_heights

    config.require_development()
    options = layer_options(spec)
    cell = options["cell"]
    try:
        found = ground_options(config, 100, cell)
    except ToolFailure:
        found = {"models": [], "collision": []}
    model = next((m for m in found["models"] if m["name"] == f"st100_{cell}"), None)
    if model is None:
        invalid(
            f"Cell {cell} ships no terrain, so nothing that walks is created over it at any height. "
            "list_world_cells names the cells that do."
        )
    writable = [m["mesh"] for m in model["meshes"] if m["writable"]]
    if options["mesh"] is None:
        if not writable:
            raise ToolFailure(
                "asset_unsupported", f"No mesh of st100_{cell} is in a format this tool writes."
            )
        template = writable[0]
    elif options["mesh"] not in writable:
        invalid(f"Mesh {options['mesh']} of st100_{cell} cannot be copied; the writable ones are {writable}.")
    else:
        template = options["mesh"]
    names = [
        c["name"] for c in found["collision"] if c["name"] in (f"st100h_{cell}_mrg00", f"st100e_{cell}_mrg00")
    ]
    if f"st100h_{cell}_mrg00" not in names:
        raise ToolFailure(
            "asset_unsupported", f"Cell {cell} has no floor collision file to add the layer to."
        )
    names.sort(key=lambda name: name != f"st100h_{cell}_mrg00")

    # what the cell holds under the rectangle now, other candidates of this build included
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    (x0, z0), (sx, sz), grid = options["origin"], options["size"], options["grid"]
    cache, below, nearest = {}, [], None
    rows, columns = len(grid), len(grid[0])
    for i in range(5):
        for j in range(5):
            x, z = x0 + sx * (0.5 + j) / 5.0, z0 + sz * (0.5 + i) / 5.0
            level = grid[round((0.5 + i) / 5.0 * (rows - 1))][round((0.5 + j) / 5.0 * (columns - 1))]
            for old in ground_heights(config, 100, x, z, cache, overrides)["heights"]:
                below.append(old)
                if nearest is None or abs(level - old) < abs(nearest):
                    nearest = level - old
    warnings = []
    if nearest is not None and abs(nearest) < 300.0:
        warnings.append(
            f"The layer comes within {abs(nearest):.0f} units of ground the cell already has; "
            "the two would be walked as one or cut through each other."
        )
    if below and max(below) > max(max(row) for row in grid):
        warnings.append(
            "Ground the cell already has lies above the layer. The placing tools stand enemies, NPCs and "
            "objects on the highest ground at a point unless given a height."
        )

    report = replace_stage_ground(
        assets,
        config,
        100,
        {
            "model": f"st100_{cell}",
            "heights": grid,
            "size_x": sx,
            "size_z": sz,
            "origin": [x0, z0],
            "uv_repeat": options["uv_repeat"],
            "template_mesh": template,
            "remove_meshes": [],
            "collision": names,
            "cut_regions": [],
            "cell": cell,
        },
        list(base_archives),
        base_limit=base_limit,
    )
    return {
        "stage": 100,
        "cell": cell,
        "layer": {
            "origin": [x0, z0],
            "size": [sx, sz],
            "height": options["height"],
            "highest": max(max(row) for row in grid),
            "rim": options["rim"],
            "grid": [rows, columns],
            "material_of_mesh": template,
            "new_mesh": report["model"].get("new_mesh"),
        },
        "ground_there_now": (
            {"lowest": round(min(below), 1), "highest": round(max(below), 1)} if below else None
        ),
        "collision": [c["entry"] for c in report["collision"]],
        "archives": report["archives"],
        "warnings": warnings + list(report["warnings"]),
        "verified": VERIFIED,
        "limitations": LIMITS,
    }
