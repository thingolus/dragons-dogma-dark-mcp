"""Creature models from outside geometry: weighted triangles written onto a shipped creature's bones.

Copyright (c) 2026 Thingolus. MIT.

list_bones gives a shipped creature model's bones (joint number, parent, bind position). build_model
reads a geometry file from a creature work folder (JSON: vertices with a position, optional normal
and UV, and one to four joint weights; triangles) and writes a model file there that keeps the
shipped skeleton, materials and part groups and carries the new geometry as its only mesh.
import_creature then takes it like any other changed file. The shipped motions move it, because
the bones are the shipped ones.

In game (12 December 2026, GEN1 to GEN6): a generated robot of 1,169 vertices, weighted to the
goblin's bones and textured with a generated picture, stood, walked, fought and died as the goblin.
tin_robot is that example.
"""

import json
import math
import struct

from .assets import arc_table, unpack_entry
from .common import ToolFailure, contained
from .creatures import MOD, _file_name, invalid, target_of, work_folder
from .mod_skin import build_skinned_mod, default_template, skeleton
from .mod_write import smooth_normals

MAX_GEOMETRY = 48 * 1024 * 1024
VERIFIED = (
    "In game (12 December 2026): generated geometry weighted to the goblin's bones loads, is drawn with "
    "the replaced texture, and moves with the goblin's motions (GEN1 to GEN3, GEN6). The model has one mesh, "
    "on the material and part group of the shipped model's largest mesh in its lowest part group; in "
    "another part group it was not drawn (GEN5). The shipped model's other parts (armour, damage "
    "states, the distance versions) are gone. Shadows, hit volumes against the new shape and other "
    "creatures than the goblin are untried."
)


def _shipped(config, creature, model):
    """(file name, bytes) of a creature's model: the named one, or the one with the most bones."""
    target = target_of(config, creature)
    raw = (config.game / target).read_bytes()
    rows = [row for row in arc_table(raw) if row["type_hash"] == MOD]
    if model:
        row = next((r for r in rows if _file_name(r).lower() == model.lower()), None)
        if row is None:
            invalid(f"{creature} has no model {model}; list_creature_files names them.")
        return _file_name(row), unpack_entry(raw, row)
    best = None
    for row in rows:
        data = unpack_entry(raw, row)
        count = struct.unpack_from("<H", data, 6)[0] if len(data) > 8 else 0
        if best is None or count > best[0]:
            best = (count, _file_name(row), data)
    if best is None or best[0] == 0:
        invalid(f"{creature} has no model with bones.")
    return best[1], best[2]


def list_bones(config, creature, model=""):
    """The bones of a shipped creature model, as build_model addresses them."""
    name, raw = _shipped(config, creature, model)
    rig = skeleton(raw)
    bones = rig["bones"]
    lo = rig["origin"]
    return {
        "creature": creature,
        "model": name,
        "bones": [
            {
                "joint": b["joint"],
                "parent_joint": None if b["parent"] is None else bones[b["parent"]]["joint"],
                "position": [round(c, 3) for c in b["position"]],
            }
            for b in bones
        ],
        "space": "Bind pose in model units (about a centimetre); y is up and the creature faces +z.",
        "position_range": {
            "min": [round(lo[k] - rig["scale"], 2) for k in range(3)],
            "max": [round(lo[k] + rig["scale"], 2) for k in range(3)],
        },
        "note": "Weights name joints by joint number. A joint the shipped motions do not move stays still.",
    }


def build_model(config, creature, work, geometry="model.json", model="", example=False):
    """Write <work>/<model> from the geometry file <work>/<geometry> on the shipped model's bones."""
    name, donor = _shipped(config, creature, model)
    folder = work_folder(config, work)
    rig = skeleton(donor)
    bones = rig["bones"]
    by_joint = {b["joint"]: b["bone"] for b in bones}
    if len(by_joint) != len(bones):
        invalid("The shipped model repeats a joint number; its bones cannot be addressed by joint.")
    written = []
    if example:
        data, pictures = tin_robot(bones), tin_robot_pictures(config, creature)
        folder.mkdir(parents=True, exist_ok=True)
        contained(folder, folder / geometry).write_text(json.dumps(data), encoding="utf-8")
        for relative, picture in pictures.items():
            path = contained(folder, folder / relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(picture)
            written.append(relative)
    else:
        if not folder.is_dir():
            invalid(f"No work folder {work}; export_creature_files makes one.")
        source = contained(folder, folder / geometry)
        if not source.is_file() or source.stat().st_size > MAX_GEOMETRY:
            invalid(f"No geometry file {geometry} in the work folder (JSON, at most 48 MB).")
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ToolFailure("invalid_parameters", f"{geometry} is not JSON: {exc}"[:200]) from exc
    if not isinstance(data, dict) or not isinstance(data.get("vertices"), list):
        invalid('The geometry file is {"vertices": [...], "triangles": [[a, b, c], ...]}.')
    triangles = data.get("triangles")
    if not isinstance(triangles, list) or not all(
        isinstance(t, list) and len(t) == 3 and all(isinstance(i, int) for i in t) for t in triangles
    ):
        invalid("Triangles are lists of three vertex numbers.")
    vertices, used = [], set()
    try:
        positions = [[float(c) for c in v["position"]] for v in data["vertices"]]
        if any(len(p) != 3 for p in positions):
            raise ValueError("a position needs three numbers")
        normals = None
        if any("normal" not in v for v in data["vertices"]):
            if not all(0 <= i < len(positions) for t in triangles for i in t):
                raise ValueError("a triangle names a vertex that does not exist")
            normals = smooth_normals(positions, triangles)
        for number, vertex in enumerate(data["vertices"]):
            weights = []
            for joint, weight in vertex["weights"]:
                if joint not in by_joint:
                    raise ValueError(f"joint {joint} is not in the shipped model")
                if not (isinstance(weight, int | float) and math.isfinite(weight) and weight >= 0):
                    raise ValueError("a weight is a number from 0 up")
                weights.append((by_joint[joint], float(weight)))
                used.add(joint)
            normal = [float(c) for c in vertex["normal"]] if normals is None else normals[number]
            uv = [float(c) for c in vertex.get("uv", (0.0, 0.0))]
            if len(normal) != 3 or len(uv) != 2 or not all(math.isfinite(c) for c in (*normal, *uv)):
                raise ValueError("a normal needs three numbers and a uv two")
            vertices.append({"position": positions[number], "normal": normal, "uv": uv, "weights": weights})
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolFailure("invalid_parameters", f"Vertex data is not usable: {exc}"[:200]) from exc
    from .mod_mesh import parse_mod

    shipped = parse_mod(donor)
    template = default_template(shipped)
    if template is None:
        invalid("The shipped model has no mesh in the skinned vertex format this tool writes.")
    raw = build_skinned_mod(donor, vertices, [tuple(t) for t in triangles], template["mesh"])
    target = contained(folder, folder / name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    lo = [min(p[k] for p in positions) for k in range(3)]
    hi = [max(p[k] for p in positions) for k in range(3)]
    return {
        "creature": creature,
        "work": work,
        "model": name,
        "bytes": len(raw),
        "vertices": len(vertices),
        "triangles": len(triangles),
        "joints_used": sorted(used),
        "joints_unused": sorted(set(by_joint) - used),
        "bounds": {"min": [round(c, 2) for c in lo], "max": [round(c, 2) for c in hi]},
        "material": shipped["materials"][template["material"]]
        if template["material"] < len(shipped["materials"])
        else None,
        "part_group": template["group"],
        "pictures": written,
        "next": "import_creature with this work folder, then spawn_monster or a map candidate.",
        "verified": VERIFIED,
        "native_acceptance": "unverified",
    }


# The example: a tin robot on a two-legged skeleton with the goblin's joint numbers. -----------------

TILES = 4
TEAL, GREY, ORANGE, YELLOW, RED, DARK, FACE, PANEL = range(8)
COLOURS = {
    TEAL: (30, 150, 160),
    GREY: (150, 155, 165),
    ORANGE: (235, 120, 20),
    YELLOW: (240, 200, 40),
    RED: (220, 30, 30),
    DARK: (45, 45, 55),
    FACE: (240, 200, 40),
    PANEL: (30, 150, 160),
}
ROBOT_JOINTS = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 136, 145}


def _sub(a, b):
    return [a[k] - b[k] for k in range(3)]


def _mix(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(a):
    length = math.sqrt(sum(c * c for c in a))
    return [c / length for c in a]


def _tile(tile, u, v):
    edge = 0.02
    return [
        (tile % TILES + edge + u * (1 - 2 * edge)) / TILES,
        (tile // TILES + edge + v * (1 - 2 * edge)) / TILES,
    ]


class _Shape:
    def __init__(self):
        self.vertices, self.triangles = [], []

    def add(self, position, normal, uv, weights):
        self.vertices.append(
            {
                "position": [round(c, 4) for c in position],
                "normal": [round(c, 4) for c in normal],
                "uv": [round(c, 5) for c in uv],
                "weights": [[j, w] for j, w in weights],
            }
        )
        return len(self.vertices) - 1

    def quad(self, corners, tile, weights):
        normal = _unit(_cross(_sub(corners[1], corners[0]), _sub(corners[3], corners[0])))
        ids = [
            self.add(p, normal, _tile(tile, u, v), weights)
            for p, (u, v) in zip(corners, ((0, 0), (0, 1), (1, 1), (1, 0)), strict=True)
        ]
        self.triangles += [[ids[0], ids[1], ids[2]], [ids[0], ids[2], ids[3]]]

    def box(self, lo, hi, tile, weights, front=None):
        (x0, y0, z0), (x1, y1, z1) = lo, hi
        faces = [
            [(x0, y1, z1), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1)],
            [(x1, y1, z0), (x1, y0, z0), (x0, y0, z0), (x0, y1, z0)],
            [(x1, y1, z1), (x1, y0, z1), (x1, y0, z0), (x1, y1, z0)],
            [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
            [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)],
            [(x0, y0, z1), (x0, y0, z0), (x1, y0, z0), (x1, y0, z1)],
        ]
        for number, corners in enumerate(faces):
            self.quad(corners, front if number == 0 and front is not None else tile, weights)

    def tube(self, rings, tile, sides=8, caps=True):
        """A smooth tube through rings of (centre, axis u, axis v, weights); u x v points along the tube."""
        start, count = len(self.vertices), len(rings)
        for r, (centre, au, av, weights) in enumerate(rings):
            for s in range(sides + 1):
                angle = 2 * math.pi * s / sides
                off = [math.cos(angle) * au[k] + math.sin(angle) * av[k] for k in range(3)]
                self.add(
                    [centre[k] + off[k] for k in range(3)],
                    _unit(off),
                    _tile(tile, s / sides, r / (count - 1)),
                    weights,
                )
        for r in range(count - 1):
            for s in range(sides):
                a = start + r * (sides + 1) + s
                b, c, d = a + 1, a + sides + 1, a + sides + 2
                self.triangles += [[a, b, d], [a, d, c]]
        if not caps:
            return
        along = _unit(_sub(rings[-1][0], rings[0][0]))
        for end, sign in ((0, -1.0), (count - 1, 1.0)):
            centre, au, av, weights = rings[end]
            normal = [c * sign for c in along]
            middle = self.add(centre, normal, _tile(tile, 0.5, 0.5), weights)
            rim = []
            for s in range(sides + 1):
                angle = 2 * math.pi * s / sides
                point = [centre[k] + math.cos(angle) * au[k] + math.sin(angle) * av[k] for k in range(3)]
                uv = _tile(tile, 0.5 + 0.4 * math.cos(angle), 0.5 + 0.4 * math.sin(angle))
                rim.append(self.add(point, normal, uv, weights))
            for s in range(sides):
                self.triangles.append(
                    [middle, rim[s], rim[s + 1]] if sign > 0 else [middle, rim[s + 1], rim[s]]
                )


def tin_robot(bones):
    """Geometry of the example robot for a skeleton with the goblin's joint numbers."""
    at = {b["joint"]: b["position"] for b in bones}
    parent = {b["joint"]: None if b["parent"] is None else bones[b["parent"]]["joint"] for b in bones}
    missing = sorted(ROBOT_JOINTS - set(at))
    if missing:
        invalid(f"The example robot needs joints the model lacks: {missing}. It is made for em0100.")
    shape = _Shape()
    x, y, z = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]

    def scaled(axis, size):
        return [c * size for c in axis]

    def limb(chain, radius, tiles, au, av):
        """Tubes joint to joint; the ring at a joint is shared half and half by the two bones."""
        for k in range(len(chain) - 1):
            joint, a, b = chain[k], at[chain[k]], at[chain[k + 1]]
            before, after = parent[joint], chain[k + 1]
            rings = [
                (a, 1.15, [[joint, 0.5], [before, 0.5]]),
                (_mix(a, b, 0.12), 1.0, [[joint, 0.85], [before, 0.15]]),
                (_mix(a, b, 0.3), 1.0, [[joint, 1.0]]),
                (_mix(a, b, 0.7), 0.9, [[joint, 1.0]]),
                (_mix(a, b, 0.88), 0.9, [[joint, 0.85], [after, 0.15]]),
                (b, 1.05, [[joint, 0.5], [after, 0.5]]),
            ]
            shape.tube(
                [(c, scaled(au, radius * f), scaled(av, radius * f), w) for c, f, w in rings],
                tiles[k % 2],
                sides=10,
            )

    shape.box((-17, at[13][1] - 13, -11), (17, at[13][1] + 3, 11), ORANGE, [[13, 1.0]])
    low, mid, high = at[1][1], at[2][1], at[3][1]
    torso = [
        (low + 3, 15, 10, [[1, 1.0]]),
        ((low + mid) / 2 + 2, 19, 12, [[1, 0.5], [2, 0.5]]),
        (mid + 6, 23, 14, [[2, 1.0]]),
        ((mid + high) / 2 + 5, 25, 15, [[2, 0.5], [3, 0.5]]),
        (high + 5, 24, 14, [[3, 1.0]]),
    ]
    shape.tube([([0.0, h, 0.0], scaled(z, d), scaled(x, w), wt) for h, w, d, wt in torso], TEAL, sides=4)
    shape.box((-14, mid - 2, 12), (14, high - 1, 17), TEAL, [[2, 1.0]], front=PANEL)
    shape.box((-12, mid - 4, -22), (12, high - 1, -13), DARK, [[2, 1.0]])
    head = at[4][1]
    shape.tube(
        [([0.0, high + 3, 0.0], scaled(z, 5), scaled(x, 5), [[3, 1.0]]),
         ([0.0, head + 2, 0.0], scaled(z, 5), scaled(x, 5), [[4, 1.0]])],
        GREY,
        caps=False,
    )  # fmt: skip
    shape.box((-17, head + 2, -15), (17, head + 32, 15), YELLOW, [[4, 1.0]], front=FACE)
    shape.box((-12, head - 4, 6), (12, head + 3, 17), GREY, [[145, 1.0]])
    for side in (-1.0, 1.0):
        inner, outer = [side * 17, head + 17, 0.0], [side * 24, head + 17, 0.0]
        au, av = (scaled(y, 5), scaled(z, 5)) if side > 0 else (scaled(z, 5), scaled(y, 5))
        shape.tube([(inner, au, av, [[4, 1.0]]), (outer, au, av, [[4, 1.0]])], RED)
    shape.tube(
        [([0.0, head + 32, 0.0], scaled(z, 1.5), scaled(x, 1.5), [[136, 1.0]]),
         ([0.0, head + 50, 0.0], scaled(z, 1.5), scaled(x, 1.5), [[136, 1.0]])],
        GREY,
        sides=6,
    )  # fmt: skip
    shape.box((-4, head + 49, -4), (4, head + 57, 4), RED, [[136, 1.0]])
    for collar, chain, side in ((5, [6, 7, 8], -1.0), (9, [10, 11, 12], 1.0)):
        shoulder, hand = at[chain[0]], at[chain[2]]
        shape.box(
            (shoulder[0] - 9, shoulder[1] - 9, -9),
            (shoulder[0] + 9, shoulder[1] + 9, 9),
            ORANGE,
            [[collar, 1.0]],
        )
        limb(chain, 6.5, (GREY, TEAL), y if side > 0 else z, z if side > 0 else y)
        lo, hi = sorted((hand[0] - side * 2, hand[0] + side * 16))
        shape.box((lo, hand[1] - 8, -8), (hi, hand[1] + 8, 8), DARK, [[chain[2], 1.0]])
    for chain in ([14, 15, 16], [18, 19, 20]):
        limb(chain, 7.5, (TEAL, GREY), x, z)
        ankle = at[chain[2]]
        shape.box((ankle[0] - 8, 0.0, -8), (ankle[0] + 8, ankle[1] + 3, 22), DARK, [[chain[2], 1.0]])
    return {"vertices": shape.vertices, "triangles": shape.triangles}


def tin_robot_picture(size=1024):
    """The robot's colour picture: a 4 by 4 sheet of riveted plates, one with a face."""
    from .textures import png

    tile = size // TILES
    pixels = bytearray(b"\0\0\0\xff" * (size * size))

    def rect(x0, y0, x1, y1, colour):
        x0, y0, x1, y1 = (max(0, min(size, round(c))) for c in (x0, y0, x1, y1))
        row = bytes((*colour, 255)) * max(0, x1 - x0)
        for yy in range(y0, y1):
            pixels[4 * (yy * size + x0) : 4 * (yy * size + x1)] = row

    def disc(cx, cy, radius, colour):
        for yy in range(round(cy - radius), round(cy + radius) + 1):
            half = math.sqrt(max(0.0, radius * radius - (yy - cy) ** 2))
            rect(cx - half, yy, cx + half, yy + 1, colour)

    for number, colour in COLOURS.items():
        x, y = (number % TILES) * tile, (number // TILES) * tile
        shade = tuple(int(c * 0.55) for c in colour)
        rect(x, y, x + tile, y + tile, shade)
        rect(x + 10, y + 10, x + tile - 10, y + tile - 10, colour)
        for cx, cy in ((26, 26), (tile - 27, 26), (26, tile - 27), (tile - 27, tile - 27)):
            disc(x + cx, y + cy, 7, shade)
        if number == FACE:
            for eye in (0.3, 0.7):
                disc(x + eye * tile, y + 0.36 * tile, 34, (20, 20, 20))
                disc(x + eye * tile, y + 0.36 * tile, 22, (255, 40, 30))
            rect(x + 0.25 * tile, y + 0.68 * tile, x + 0.75 * tile, y + 0.84 * tile, (20, 20, 20))
            for bar in range(1, 6):
                at = x + 0.25 * tile + bar * 0.5 * tile / 6
                rect(at - 2, y + 0.68 * tile, at + 3, y + 0.84 * tile, (230, 230, 230))
        if number == PANEL:
            rect(x + 0.2 * tile, y + 0.25 * tile, x + 0.8 * tile, y + 0.75 * tile, (15, 60, 70))
            rect(x + 0.2 * tile + 8, y + 0.25 * tile + 8, x + 0.8 * tile - 8, y + 0.75 * tile - 8, colour)
            for bar in range(1, 5):
                at = y + 0.25 * tile + bar * 0.1 * tile
                rect(x + 0.26 * tile, at - 3, x + 0.74 * tile, at + 3, (15, 60, 70))
    return png(size, size, bytes(pixels))


def tin_robot_pictures(config, creature):
    """The robot's picture for every colour texture (..._all_BM) of the creature, at each one's size."""
    from .creatures import TEX
    from .textures import decode

    target = target_of(config, creature)
    raw = (config.game / target).read_bytes()
    pictures, made = {}, {}
    for row in arc_table(raw):
        name = _file_name(row) if row["type_hash"] == TEX else ""
        leaf = name.rsplit("/", 1)[-1]
        if not leaf.endswith("_all_BM.tex") or leaf.startswith("d_"):
            continue
        try:
            width, height, _rgba = decode(unpack_entry(raw, row))
        except ToolFailure:
            continue
        if width != height or width < 256:
            continue
        if width not in made:
            made[width] = tin_robot_picture(width)
        pictures[name[:-4] + ".png"] = made[width]
    return pictures
