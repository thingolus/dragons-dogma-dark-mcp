"""New scenery: a model of your own, with its own picture, standing on open-world ground. MIT, Thingolus.

A model is plain triangles (a JSON or glTF file in private/scenery/, or the built-in cottage). It is
added to the terrain model of the cell it stands in and, unless solid is off, to that cell's
collision files, so it is drawn and stood on like the ground. Its colours come from a PNG picture
of its own (a new texture and a new material in the cell's archive), from a shipped cell's material
(stone) or from the cell's rock.
"""

import functools
import hashlib
import json
import math

from .common import ToolFailure, contained

MAX_SCENERY = 8
MAX_TRIANGLES = 60000
MAX_FILE = 32 * 1024 * 1024
EXAMPLES = ("cottage", "archway", "bridge", "stairs", "wall", "fence", "watchtower", "ruin", "dock")
VERIFIED = (
    "In game (12 and 13 December 2026, SCN1 to SCN6): the cottage stood on shipped ground beside Gran "
    "Soren's west bridge, on the island scenery area and on new land over an empty cell, drawn in its "
    "own picture; its walls stopped the party and the party walked in through its doorway. Models "
    "from files go the same way but none was tried; stone and plain rock were seen on towers only. "
    "The archway stood on that bridge and was walked through (TP1); the plank bridge lay on its deck "
    "and the party walked along it (BR1). Stairs, wall, fence, watchtower, ruin and dock stood on new "
    "land (MD1 to MD4): the party walked up the stairs' ramp, and stood on its landing and on the wall's "
    "walk. Models from files stood there too and carried the player on slopes of 0.15 to 0.4 (MD5). The "
    "fort kit stood on new land and the party walked in through its gate (KIT1)."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def folder(config):
    return config.root / "private" / "scenery"


def _number(value, low, high, what):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        invalid(f"{what} is a number from {low:g} to {high:g}.")
    return float(value)


def _file(config, name, suffixes):
    if not isinstance(name, str) or not name or len(name) > 100:
        invalid("A file is named by its name inside private/scenery/.")
    root = folder(config)
    try:
        path = contained(root, root / name)
    except ToolFailure:
        invalid("A file is named by its name inside private/scenery/.")
    if path.suffix.lower() not in suffixes:
        invalid(f"The file ends in {' or '.join(suffixes)}.")
    if not path.is_file():
        invalid(f"private/scenery/{name} does not exist.")
    if path.stat().st_size > MAX_FILE:
        invalid(f"private/scenery/{name} is larger than 32 MiB.")
    return path


def scenery_options(spec):
    """Check one piece of scenery and fill in the defaults.

    {model (a .json, .gltf or .glb file in private/scenery/) or example (one of EXAMPLES),
    at [x, z],
    turn (radians, anticlockwise seen from above), scale, lift (above the ground), height (the
    foot's own height instead of the ground's), solid, picture (a .png in private/scenery/) or
    stone {cell, texture}}.
    """
    allowed = {"model", "example", "at", "turn", "scale", "lift", "height", "solid", "picture", "stone"}
    if not isinstance(spec, dict) or set(spec) - allowed:
        invalid(f"A piece of scenery is {{{', '.join(sorted(allowed))}}}.")
    if (spec.get("model") is None) == (spec.get("example") is None):
        invalid("Give a model file or an example, one of the two.")
    if spec.get("example") is not None and spec["example"] not in EXAMPLES:
        invalid(f"The examples are: {', '.join(EXAMPLES)}.")
    if spec.get("picture") is not None and spec.get("stone") is not None:
        invalid("Give a picture or a stone, not both.")
    stone = spec.get("stone")
    if stone is not None and not (
        isinstance(stone, dict)
        and set(stone) == {"cell", "texture"}
        and all(isinstance(v, str) and v for v in stone.values())
    ):
        invalid('stone is {cell, texture}: a shipped cell and a word of a texture name, such as "stone10".')
    at = spec.get("at")
    if not isinstance(at, (list, tuple)) or len(at) != 2:
        invalid("Scenery stands at [x, z] in world units.")
    if type(spec.get("solid", True)) is not bool:
        invalid("solid is true or false.")
    height = spec.get("height")
    return {
        "model": spec.get("model"),
        "example": spec.get("example"),
        "at": [_number(at[0], -1e6, 1e6, "at x"), _number(at[1], -1e6, 1e6, "at z")],
        "turn": _number(spec.get("turn", 0.0), -7.0, 7.0, "turn"),
        "scale": _number(spec.get("scale", 1.0), 0.01, 100.0, "scale"),
        "lift": _number(spec.get("lift", 0.0), -5000.0, 60000.0, "lift"),
        "height": None if height is None else _number(height, -1e6, 1e6, "height"),
        "solid": spec.get("solid", True),
        "picture": spec.get("picture"),
        "stone": dict(stone) if stone else None,
    }


def scenery_items(scenery):
    """Check a builder's scenery list; [] when there is none."""
    if scenery is None or scenery == []:
        return []
    if not isinstance(scenery, list) or len(scenery) > MAX_SCENERY:
        invalid(f"scenery is a list of at most {MAX_SCENERY} pieces.")
    return [scenery_options(spec) for spec in scenery]


def listing(config):
    """The files of private/scenery/ with what they are."""
    root = folder(config)
    files = []
    for path in sorted(root.iterdir()) if root.is_dir() else ():
        kind = {".json": "model", ".gltf": "model", ".glb": "model", ".png": "picture"}.get(
            path.suffix.lower()
        )
        if kind and path.is_file():
            files.append({"file": path.name, "kind": kind, "bytes": path.stat().st_size})
    return {
        "folder": "private/scenery",
        "files": files[:200],
        "examples": list(EXAMPLES),
        "verified": VERIFIED,
    }


def read_model(config, name):
    """A model file of private/scenery/ as {positions, normals, uvs, triangles}.

    .json is {vertices: [{position [x, y, z], normal, uv [u, v]}], triangles: [[a, b, c]]} (normal
    and uv may be left out); .gltf (with embedded buffers) and .glb are read as by
    import_model_gltf. Units are the game's (about a centimetre), y up, x east, z south; a
    triangle's corners run anticlockwise seen from outside; v 0 is the picture's top.
    """
    from .mod_write import read_gltf, smooth_normals

    path = _file(config, name, (".json", ".gltf", ".glb"))
    data = path.read_bytes()
    if path.suffix.lower() == ".json":
        try:
            document = json.loads(data)
            vertices, faces = document["vertices"], document["triangles"]
            positions = [tuple(float(c) for c in v["position"]) for v in vertices]
            normals = [tuple(float(c) for c in v["normal"]) if "normal" in v else None for v in vertices]
            uvs = [tuple(float(c) for c in v.get("uv", (0.0, 0.0))) for v in vertices]
            triangles = [tuple(int(i) for i in tri) for tri in faces]
        except (ValueError, KeyError, TypeError) as exc:
            raise ToolFailure(
                "invalid_parameters",
                "The model is {vertices: [{position, normal, uv}], triangles: [[a, b, c]]}.",
            ) from exc
        if any(len(p) != 3 for p in positions) or any(len(uv) != 2 for uv in uvs):
            invalid("A position has three numbers and a uv two.")
        if any(n is None for n in normals):
            if any(len(t) != 3 or not all(0 <= i < len(positions) for i in t) for t in triangles):
                invalid("Triangles name three vertices of the model.")
            smooth = smooth_normals(positions, triangles)
            normals = [n if n is not None else smooth[i] for i, n in enumerate(normals)]
        if any(len(n) != 3 for n in normals):
            invalid("A normal has three numbers.")
    else:
        geometry = read_gltf(data)
        positions = [tuple(p) for p in geometry["positions"]]
        triangles = [tuple(t) for t in geometry["triangles"]]
        normals = geometry["normals"] or smooth_normals(positions, triangles)
        uvs = geometry["uvs"] or [(0.0, 0.0)] * len(positions)
    if not 3 <= len(positions) <= 3 * MAX_TRIANGLES or not 1 <= len(triangles) <= MAX_TRIANGLES:
        invalid(f"A model has 1-{MAX_TRIANGLES} triangles.")
    for tri in triangles:
        if len(tri) != 3 or len(set(tri)) != 3 or not all(0 <= i < len(positions) for i in tri):
            invalid("Triangles name three different vertices of the model.")
    if not all(math.isfinite(c) and abs(c) <= 1e6 for p in positions for c in p):
        invalid("Positions are finite numbers.")
    if not all(math.isfinite(c) and abs(c) <= 64.0 for uv in uvs for c in uv):
        invalid("uv values are between -64 and 64.")
    return {"positions": positions, "normals": normals, "uvs": uvs, "triangles": triangles}


def read_picture(config, name):
    """A PNG of private/scenery/ as {name, width, height, rgba}; sides are powers of two up to 2048."""
    from .textures import read_png

    width, height, rgba = read_png(_file(config, name, (".png",)).read_bytes())
    return picture(width, height, rgba)


def picture(width, height, rgba):
    if not all(4 <= side <= 2048 and side & (side - 1) == 0 for side in (width, height)):
        invalid("A picture's sides are powers of two from 4 to 2048 (512 by 512, 1024 by 512 and so on).")
    if any(rgba[i] < 128 for i in range(3, len(rgba), 4)):
        invalid("A picture has no see-through parts.")
    name = "scn_" + hashlib.sha256(bytes(rgba) + bytes((width % 251, height % 251))).hexdigest()[:12]
    return {"name": name, "width": width, "height": height, "rgba": bytes(rgba)}


def placed(shape, turn, scale):
    """The shape turned about its upright axis (anticlockwise seen from above) and scaled."""
    c, s = math.cos(turn), math.sin(turn)

    def turned(points):
        return [((x * c + z * s) * scale, y * scale, (z * c - x * s) * scale) for x, y, z in points]

    out = {
        "positions": turned(shape["positions"]),
        "normals": [(x * c + z * s, y, z * c - x * s) for x, y, z in shape["normals"]],
        "uvs": shape["uvs"],
        "triangles": shape["triangles"],
    }
    if shape.get("collision"):
        walked = shape["collision"]
        out["collision"] = {"positions": turned(walked["positions"]), "triangles": walked["triangles"]}
    return out


def piece(config, options):
    """What structures.place_shapes takes for one checked piece of scenery."""
    if options["example"]:
        shape, image = example_shape(options["example"]), None
        if not options["stone"]:
            image = picture(*cottage_picture())
    else:
        shape = read_model(config, options["model"])
        image = read_picture(config, options["picture"]) if options["picture"] else None
    return {
        "at": options["at"],
        "shape": placed(shape, options["turn"], options["scale"]),
        "lift": options["lift"],
        "stone": options["stone"],
        "picture": image,
        "solid": options["solid"],
        "what": "scenery",
    }


def footprint(config, options):
    """Radius around a piece's place that its model reaches, for keeping trees off it."""
    shape = example_shape(options["example"]) if options["example"] else read_model(config, options["model"])
    return options["scale"] * max(math.hypot(x, z) for x, _y, z in shape["positions"])


def level_spots(config, items):
    """What structures.level_ground takes to level the ground under each piece that stands on it."""
    return [
        {"at": options["at"], "radius": footprint(config, options), "ramp_width": 0.0}
        for options in items
        if options["height"] is None
    ]


def _rows(rows, items):
    for row, options in zip(rows, items, strict=True):
        row["model"] = options["example"] or options["model"]
        row["solid"] = options["solid"]
    return rows


def _cell(name):
    return int(name[:2]), int(name[3:5])


def scenery_step(assets, config, items, ground, archives, hosts=None):
    """Add checked scenery to cells being built (a scenery area or new land); returns (rows, archives)."""
    from .structures import place_shapes

    def foot(options):
        return lambda x, z: options["height"] if options["height"] is not None else ground(x, z)

    rows = []
    for options in items:
        made, archives = place_shapes(
            assets, config, [piece(config, options)], foot(options), archives, hosts
        )
        rows += made
    return _rows(rows, items), archives


def add_scenery(assets, config, scenery, base_archives=(), base_limit=16, most=MAX_SCENERY):
    """Add scenery to the open world as it is installed (or to earlier candidates); private archives only.

    scenery is a list of scenery_options specs. Each piece goes into the terrain archive of the
    cell it stands in, which the game must ship with a terrain model: walked cells and scenery
    cells. On new land (build_new_land) the piece goes into the shipped cell that holds that
    land's ground, which must be among base_archives; an empty cell without new land is refused.
    Without height the foot stands on the highest surface at its place.
    """
    from .new_cells import cell_target
    from .stage_check import candidate_bases
    from .stage_scene import ground_heights
    from .structures import place_shapes

    config.require_development()
    if not isinstance(scenery, list) or not 1 <= len(scenery) <= most:
        invalid(f"scenery is a list of 1-{most} pieces.")
    items = [scenery_options(spec) for spec in scenery]
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    archives = [
        {"target": target, "repacked_archive_id": asset_id} for target, (asset_id, _raw) in bases.items()
    ]
    cache, rows, warnings = {}, [], []
    for options in items:
        x, z = options["at"]
        m, n = 50 + math.floor(z / 10000.0), 50 + math.floor(x / 10000.0)
        target, hosts = cell_target(m, n), None
        found = ground_heights(config, 100, x, z, cache, overrides)
        heights = found["heights"]
        if not (config.game / target).is_file():
            # new land: its ground is kept in a shipped cell's files, and so is what stands on it
            held = [c for c in found["sources"] if cell_target(*_cell(c)) in overrides]
            if not held:
                invalid(
                    f"Cell {m}m{n}n at {x:g}, {z:g} ships no terrain. For scenery on new land give that "
                    "land's archives (build_new_land) as base_archives, or name it in build_new_land's scenery."
                )
            hosts = {f"{m}m{n}n": held[0]}
        elif not any(a["target"] == target for a in archives):
            archives.append({"target": target, "repacked_archive_id": assets.open(target)["artifact_id"]})
        if options["height"] is None and not heights:
            invalid(f"No ground was found at {x:g}, {z:g}; give a height.")
        foot = options["height"] if options["height"] is not None else max(heights)
        if len(heights) > 1 and options["height"] is None:
            warnings.append(
                f"{len(heights)} surfaces lie over {x:g}, {z:g} ({', '.join(f'{h:.0f}' for h in heights)}); "
                "the scenery stands on the highest. Give a height for another."
            )
        made, archives = place_shapes(
            assets, config, [piece(config, options)], lambda _x, _z, foot=foot: foot, archives, hosts
        )
        rows += made
    for row in rows:
        row.pop("bound", None)
    return {
        "stage": 100,
        "scenery": _rows(rows, items),
        "archives": archives,
        "warnings": warnings,
        "verified": VERIFIED,
        "limitations": "The model is part of the cell's ground: it does not move, break or fade, and is drawn "
        "only as far as the cell is (about three cells). One picture per piece; the game's light falls on it "
        "as on rock.",
    }


# Kits: several built-in models placed together, as (model, x, z, turn) about the kit's own place.
# A wall's parapet faces south with no turn, so each side is turned to face outwards.

_HALF_PI = math.pi / 2.0
KITS = {
    # a walled yard 24 m square: a gate in the south wall, stairs up to the north wall's walk, a
    # watchtower in the north-east corner and a cottage
    "fort": (
        ("wall", -700.0, 1200.0, 0.0),
        ("wall", 700.0, 1200.0, 0.0),
        ("archway", 0.0, 1200.0, 0.0),
        *(("wall", x, -1200.0, math.pi) for x in (-700.0, 0.0, 700.0)),
        *(("wall", 1200.0, z, _HALF_PI) for z in (-700.0, 0.0, 700.0)),
        *(("wall", -1200.0, z, -_HALF_PI) for z in (-700.0, 0.0, 700.0)),
        ("stairs", -500.0, -550.0, math.pi),
        ("watchtower", 800.0, -800.0, 0.0),
        ("cottage", -550.0, 500.0, _HALF_PI),
    ),
    # a fenced camp 10 m square, open to the south, around a ruin
    "camp": (
        ("fence", 0.0, -500.0, 0.0),
        ("fence", 500.0, 0.0, _HALF_PI),
        ("fence", -500.0, 0.0, _HALF_PI),
        ("ruin", 0.0, -50.0, 0.0),
    ),
    # three cottages facing a green, a fence behind them and an archway at the way in
    "village": (
        ("cottage", -900.0, 0.0, _HALF_PI),
        ("cottage", 900.0, 0.0, -_HALF_PI),
        ("cottage", 0.0, -900.0, 0.0),
        ("fence", -700.0, -1350.0, 0.0),
        ("fence", 700.0, -1350.0, 0.0),
        ("archway", 0.0, 1100.0, 0.0),
    ),
}
MAX_KIT_PIECES = 16


def kit_pieces(kit, at, turn=0.0, height=None):
    """The scenery specs of a kit standing at [x, z], turned as one about that place."""
    if kit not in KITS:
        invalid(f"The kits are: {', '.join(KITS)}.")
    middle = scenery_options({"example": "cottage", "at": at, "turn": turn, "height": height})
    (x0, z0), c, s = middle["at"], math.cos(middle["turn"]), math.sin(middle["turn"])
    return [
        {
            "example": model,
            "at": [x0 + x * c + z * s, z0 + z * c - x * s],
            "turn": math.atan2(math.sin(own + middle["turn"]), math.cos(own + middle["turn"])),
            **({} if middle["height"] is None else {"height": middle["height"]}),
        }
        for model, x, z, own in KITS[kit]
    ]


def add_kit(assets, config, kit, at, turn=0.0, height=None, base_archives=(), base_limit=16):
    """Add a kit of built-in models as one group; every piece stands at one height.

    Without height that is the highest ground at the kit's own place, so the walls of a fort meet
    and its stairs reach the walk. The ground under a kit should be level: a warning names how far
    it is not. Returns add_scenery's report with the kit's name and foot.
    """
    from .stage_check import candidate_bases
    from .stage_scene import ground_heights

    config.require_development()
    pieces = kit_pieces(kit, at, turn, height)
    warnings = []
    if height is None:
        bases = candidate_bases(config, assets, list(base_archives), base_limit)
        overrides = {target: raw for target, (_id, raw) in bases.items()}
        cache = {}

        def top(x, z):
            found = ground_heights(config, 100, x, z, cache, overrides)["heights"]
            return max(found) if found else None

        height = top(float(at[0]), float(at[1]))
        if height is None:
            invalid(f"No ground was found at {at[0]:g}, {at[1]:g}; give a height.")
        around = [h for h in (top(*piece["at"]) for piece in pieces) if h is not None]
        spread = max(abs(h - height) for h in around) if around else 0.0
        if spread > 40.0 or len(around) < len(pieces):
            warnings.append(
                f"The ground under the {kit} is not level: it differs by up to {spread:.0f} from the middle"
                + ("" if len(around) == len(pieces) else ", and some pieces stand over no ground")
                + ". Pieces reach 40 below their foot, so some will hang or lie buried. Level the ground "
                "first (a scenery area or new land with base_height), or give a height."
            )
        for piece in pieces:
            piece["height"] = height
    report = add_scenery(assets, config, pieces, base_archives, base_limit, most=MAX_KIT_PIECES)
    report["kit"], report["foot"] = kit, round(height, 1)
    # a piece standing on another finds several surfaces under it; the kit sets the height itself
    report["warnings"] = warnings + [w for w in report["warnings"] if "surfaces lie over" not in w]
    return report


# The built-in example: a small timber-framed cottage, walked into through its door.

TILE = {"wall": (0, 0), "roof": (1, 0), "wood": (0, 1), "stone": (1, 1)}
PICTURE_SIZE = 512


def _tile(name, inset=3.0 / PICTURE_SIZE):
    col, row = TILE[name]
    return (col * 0.5 + inset, row * 0.5 + inset, col * 0.5 + 0.5 - inset, row * 0.5 + 0.5 - inset)


class _Faces:
    def __init__(self):
        self.positions, self.normals, self.uvs, self.triangles = [], [], [], []

    def face(self, corners, tile, uvs):
        a, b, c = corners[0], corners[1], corners[-1]
        e, f = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
        normal = (e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0])
        length = math.sqrt(sum(v * v for v in normal)) or 1.0
        normal = tuple(v / length for v in normal)
        u0, v0, u1, v1 = _tile(tile)
        base = len(self.positions)
        for corner, (u, v) in zip(corners, uvs, strict=True):
            self.positions.append(tuple(float(v_) for v_ in corner))
            self.normals.append(normal)
            self.uvs.append((u0 + (u1 - u0) * u, v0 + (v1 - v0) * v))
        for k in range(1, len(corners) - 1):
            self.triangles.append((base, base + k, base + k + 1))

    def quad(self, bl, br, tr, tl, tile):
        """Corners anticlockwise seen from outside, starting at the bottom left."""
        self.face((bl, br, tr, tl), tile, ((0, 1), (1, 1), (1, 0), (0, 0)))

    def tri(self, left, right, top, tile):
        self.face((left, right, top), tile, ((0, 1), (1, 1), (0.5, 0)))

    def solid(self, corner, side, top=None):
        """Six faces of a block; corner(i, j, k) with i, j, k 0 or 1 along axes turned like x, y, z."""
        c, top = corner, top or side
        self.quad(c(0, 0, 1), c(1, 0, 1), c(1, 1, 1), c(0, 1, 1), side)
        self.quad(c(1, 0, 0), c(0, 0, 0), c(0, 1, 0), c(1, 1, 0), side)
        self.quad(c(1, 0, 1), c(1, 0, 0), c(1, 1, 0), c(1, 1, 1), side)
        self.quad(c(0, 0, 0), c(0, 0, 1), c(0, 1, 1), c(0, 1, 0), side)
        self.quad(c(0, 1, 1), c(1, 1, 1), c(1, 1, 0), c(0, 1, 0), top)
        self.quad(c(0, 0, 0), c(1, 0, 0), c(1, 0, 1), c(0, 0, 1), top)

    def box(self, x0, x1, y0, y1, z0, z1, side, top=None):
        self.solid(lambda i, j, k: ((x0, x1)[i], (y0, y1)[j], (z0, z1)[k]), side, top)

    def shape(self):
        return {
            "positions": self.positions,
            "normals": self.normals,
            "uvs": self.uvs,
            "triangles": self.triangles,
        }


def cottage():
    """A cottage 6 m by 5 m with a doorway in its south wall, a tiled roof and a chimney.

    Returns {positions, normals, uvs, triangles}; y 0 is the ground it stands on (the walls reach
    40 below it), every face has its own vertices and the uvs point into cottage_picture's tiles.
    """
    f = _Faces()
    w, d, h, t, low = 300.0, 250.0, 280.0, 30.0, -40.0
    door, lintel, ridge, eave, thick = 75.0, 220.0, h + 200.0, 60.0, 18.0
    for x0, x1 in ((-w, 0.0), (0.0, w)):
        f.box(x0, x1, low, h, -d, -d + t, "wall", "wood")
    for x0, x1 in ((-w, -w + t), (w - t, w)):
        f.box(x0, x1, low, h, -d + t, 0.0, "wall", "wood")
        f.box(x0, x1, low, h, 0.0, d - t, "wall", "wood")
    f.box(-w, -door, low, h, d - t, d, "wall", "wood")
    f.box(door, w, low, h, d - t, d, "wall", "wood")
    f.box(-door, door, lintel, h, d - t, d, "wood")
    f.tri((w, h, d), (w, h, -d), (w, ridge, 0.0), "wall")
    f.tri((w - t, h, -d), (w - t, h, d), (w - t, ridge, 0.0), "wall")
    f.tri((-w, h, -d), (-w, h, d), (-w, ridge, 0.0), "wall")
    f.tri((-w + t, h, d), (-w + t, h, -d), (-w + t, ridge, 0.0), "wall")
    drop = 200.0 * (d + eave) / d
    out = w + 40.0
    # the south slope runs from the ridge down to its eave; the north one is the same turned round
    f.solid(lambda i, j, k: ((-out, out)[i], ridge - drop * k + thick * j, (d + eave) * k), "wood", "roof")
    f.solid(lambda i, j, k: ((out, -out)[i], ridge - drop * k + thick * j, -(d + eave) * k), "wood", "roof")
    f.box(150.0, 215.0, h + 40.0, ridge + 110.0, -150.0, -85.0, "stone")
    f.box(-95.0, 95.0, low, 6.0, d, d + 55.0, "stone")
    return f.shape()


def archway():
    """A stone gateway: two pillars and a lintel over an opening 2.4 m wide and 3.2 m high.

    The opening faces south and north (it is walked through along z); y 0 is the ground.
    """
    f = _Faces()
    inner, outer, deep, low, top = 120.0, 190.0, 50.0, -40.0, 320.0
    for x0, x1 in ((-outer, -inner), (inner, outer)):
        f.box(x0, x1, low, top, -deep, deep, "stone")
        f.box(x0 - 15.0, x1 + 15.0, low, 30.0, -deep - 15.0, deep + 15.0, "stone")
    f.box(-outer - 20.0, outer + 20.0, top, top + 70.0, -deep - 10.0, deep + 10.0, "stone")
    f.box(-outer - 35.0, outer + 35.0, top + 70.0, top + 95.0, -deep - 25.0, deep + 25.0, "stone", "roof")
    return f.shape()


def bridge():
    """A plank bridge 4 m wide and 20 m long with stone posts and wooden rails, running north to south.

    y 0 is the deck's top, so with height it spans a gap at that height; the deck is 40 thick.
    """
    f = _Faces()
    half, length, rail = 200.0, 1000.0, 95.0
    f.box(-half, half, -40.0, 0.0, -length, length, "wood")
    for x0, x1 in ((-half, -half + 20.0), (half - 20.0, half)):
        f.box(x0, x1, rail - 15.0, rail, -length, length, "wood")
        for k in range(6):
            z = -length + 20.0 + k * (2.0 * length - 40.0) / 5.0
            f.box(x0 - 5.0, x1 + 5.0, 0.0, rail + 10.0, z - 20.0, z + 20.0, "stone")
    return f.shape()


STEP_RISE, STEP_RUN, STEPS = 15.0, 50.0, 20


def stairs():
    """Stone stairs 3 m wide: 20 steps of 15 up and 50 along, to a landing 3 m above the ground.

    The foot is at z -500 and the landing at z 500 to 600 (south with no turn), so the top meets
    the walk of a wall standing behind it; y 0 is the ground. The steps are drawn; what carries
    the party is a ramp over them, rising 0.3 for each unit along (the party did not climb steps
    15 high in game, and slid off a ramp of 0.5: MD1, MD3).
    """
    f, top, foot = _Faces(), STEP_RISE * STEPS, -STEP_RUN * STEPS / 2.0
    for k in range(STEPS):
        z = foot + STEP_RUN * k
        f.box(-150.0, 150.0, -40.0, STEP_RISE * (k + 1), z, z + STEP_RUN, "stone")
    f.box(-150.0, 150.0, -40.0, top, -foot, -foot + 100.0, "stone")
    ramp = _Faces()
    ramp.solid(lambda i, j, k: ((-150.0, 150.0)[i], (-40.0, top * k)[j], (foot, -foot)[k]), "stone")
    ramp.box(-150.0, 150.0, -40.0, top, -foot, -foot + 100.0, "stone")
    walked = ramp.shape()
    return {**f.shape(), "collision": {"positions": walked["positions"], "triangles": walked["triangles"]}}


def wall():
    """A stone wall 10 m long, 1 m thick and 3 m high with a walk on top and a parapet along its south side.

    It runs east to west; pieces placed 1,000 apart along that line join end to end. y 0 is the ground.
    """
    f = _Faces()
    f.box(-500.0, 500.0, -40.0, 300.0, -50.0, 50.0, "stone")
    for k in range(5):
        x = -500.0 + 200.0 * k
        f.box(x, x + 100.0, 300.0, 380.0, 25.0, 50.0, "stone")
    return f.shape()


def fence():
    """A wooden fence 10 m long and 1.1 m high: five posts and two rails, running east to west."""
    f = _Faces()
    for k in range(5):
        x = -492.0 + 246.0 * k
        f.box(x - 8.0, x + 8.0, -40.0, 110.0, -8.0, 8.0, "wood")
    for low in (40.0, 85.0):
        f.box(-500.0, 500.0, low, low + 12.0, -4.0, 4.0, "wood")
    return f.shape()


def watchtower():
    """A square stone tower 5 m across and 8 m high, hollow, with a doorway in its south wall and battlements."""
    f = _Faces()
    half, t, low, top, door, lintel = 250.0, 40.0, -40.0, 800.0, 75.0, 220.0
    f.box(-half, half, low, top, -half, -half + t, "stone")
    for x0, x1 in ((-half, -half + t), (half - t, half)):
        f.box(x0, x1, low, top, -half + t, half - t, "stone")
    f.box(-half, -door, low, top, half - t, half, "stone")
    f.box(door, half, low, top, half - t, half, "stone")
    f.box(-door, door, lintel, top, half - t, half, "stone")
    f.box(-half - 15.0, half + 15.0, top, top + 30.0, -half - 15.0, half + 15.0, "stone", "wood")
    for x in (-half - 15.0, -50.0, half - 85.0):
        for z in (-half - 15.0, half - 15.0):
            f.box(x, x + 100.0, top + 30.0, top + 110.0, z, z + 30.0, "stone")
    for z in (-half - 15.0, -50.0, half - 85.0):
        for x in (-half - 15.0, half - 15.0):
            f.box(x, x + 30.0, top + 30.0, top + 110.0, z, z + 100.0, "stone")
    f.box(-95.0, 95.0, low, 6.0, half, half + 55.0, "stone")
    return f.shape()


def ruin():
    """A ruin 8 m by 6 m: a paved floor, a broken corner of wall, three columns and one fallen."""
    f = _Faces()
    f.box(-400.0, 400.0, -40.0, 6.0, -300.0, 300.0, "stone")
    for x0, x1, top in ((-400.0, -220.0, 260.0), (-220.0, -60.0, 170.0), (-60.0, 60.0, 80.0)):
        f.box(x0, x1, 6.0, top, -300.0, -250.0, "stone")
    for z0, z1, top in ((-250.0, -90.0, 230.0), (-90.0, 50.0, 120.0)):
        f.box(-400.0, -350.0, 6.0, top, z0, z1, "stone")
    for x, z, top in ((250.0, -200.0, 340.0), (250.0, 0.0, 210.0), (250.0, 200.0, 95.0)):
        f.box(x - 40.0, x + 40.0, 6.0, 30.0, z - 40.0, z + 40.0, "stone")
        f.box(x - 28.0, x + 28.0, 30.0, top, z - 28.0, z + 28.0, "stone")
    f.box(-120.0, 150.0, 6.0, 62.0, 120.0, 176.0, "stone")
    return f.shape()


def dock():
    """A wooden pier 3 m wide and 16 m long on posts that reach 4 m below it, running north to south.

    y 0 is the deck's top, so with height it stands over water at that height.
    """
    f = _Faces()
    f.box(-150.0, 150.0, -30.0, 0.0, -800.0, 800.0, "wood")
    for k in range(5):
        z = -780.0 + 390.0 * k
        for x in (-150.0, 120.0):
            f.box(x, x + 30.0, -400.0, 45.0, z - 15.0, z + 15.0, "wood")
    return f.shape()


def example_shape(name):
    """The built-in model of that name: {positions, normals, uvs, triangles} in cottage_picture's tiles."""
    return {
        "cottage": cottage,
        "archway": archway,
        "bridge": bridge,
        "stairs": stairs,
        "wall": wall,
        "fence": fence,
        "watchtower": watchtower,
        "ruin": ruin,
        "dock": dock,
    }[name]()


def _noise(x, y):
    value = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 255) / 255.0


def _shade(colour, factor):
    return tuple(max(0, min(255, int(c * factor))) for c in colour)


def _wall(x, y):
    timber = _shade((78, 54, 34), 0.85 + 0.3 * _noise(x // 3, y))
    if x < 16 or x >= 240 or y < 16 or y >= 240 or 126 <= y < 140:
        return timber
    if 84 <= x < 172 and 36 <= y < 108:
        if x < 90 or x >= 166 or y < 42 or y >= 102 or 125 <= x < 131 or 69 <= y < 75:
            return timber
        return _shade((58, 78, 98), 0.85 + 0.3 * _noise(x // 8, y // 8))
    return _shade((226, 214, 186), 0.9 + 0.1 * _noise(x, y))


def _roof(x, y):
    row = y // 32
    shifted = x + (16 if row % 2 else 0)
    factor = 0.72 + 0.28 * _noise(shifted // 32, row)
    if y % 32 < 4:
        factor *= 0.5
    elif shifted % 32 < 2:
        factor *= 0.6
    return _shade((160, 68, 46), factor * (0.94 + 0.06 * _noise(x, y)))


def _wood(x, y):
    factor = 0.78 + 0.22 * _noise(x // 32, 7)
    if x % 32 < 2:
        factor *= 0.55
    return _shade((124, 86, 52), factor * (0.92 + 0.08 * _noise(x, y // 6)))


def _stone(x, y):
    row = y // 32
    shifted = x + (32 if row % 2 else 0)
    if y % 32 < 3 or shifted % 64 < 3:
        return (88, 86, 82)
    return _shade((150, 146, 140), (0.78 + 0.22 * _noise(shifted // 64, row)) * (0.93 + 0.07 * _noise(x, y)))


@functools.lru_cache(maxsize=1)
def cottage_picture():
    """The cottage's colours as (width, height, RGBA): plaster wall, roof tiles, planks and stone, 2 by 2."""
    size, half = PICTURE_SIZE, PICTURE_SIZE // 2
    painters = {(0, 0): _wall, (1, 0): _roof, (0, 1): _wood, (1, 1): _stone}
    pixels = bytearray(4 * size * size)
    for y in range(size):
        for x in range(size):
            colour = painters[(x // half, y // half)](x % half, y % half)
            pixels[4 * (y * size + x) : 4 * (y * size + x) + 4] = bytes((*colour, 255))
    return size, size, bytes(pixels)
