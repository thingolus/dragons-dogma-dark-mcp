"""Built structures on rebuilt ground: geometry generated here, drawn and stood on.

A structure is plain triangles added to a cell's terrain model (in one of the materials the model
already has) and to its collision files, the same two places the rebuilt ground itself goes.
"""

import math

from .common import ToolFailure

MAX_TOWER_HEIGHT = 60000.0
MAX_TOWERS = 2


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        invalid(f"{what} is a number.")
    if not low <= value <= high:
        invalid(f"{what} is between {low:g} and {high:g}.")
    return float(value)


def tower_options(spec):
    """Check a tower's options and fill in the defaults: {at, height, radius, ramp_width, gradient, ...}."""
    if not isinstance(spec, dict) or set(spec) - {
        "at", "height", "radius", "ramp_width", "gradient", "sides", "start_angle", "parapet", "stone",
    }:  # fmt: skip
        invalid(
            "A tower is {at [x, z], height, radius, ramp_width, gradient, sides, start_angle, parapet, stone}."
        )
    stone = spec.get("stone")
    if stone is not None and not (
        isinstance(stone, dict)
        and set(stone) == {"cell", "texture"}
        and all(isinstance(v, str) and v for v in stone.values())
    ):
        invalid('stone is {cell, texture}: a shipped cell and a word of a texture name, such as "stone10".')
    at = spec.get("at")
    if not isinstance(at, (list, tuple)) or len(at) != 2:
        invalid("A tower stands at [x, z] in world units.")
    sides = spec.get("sides", 32)
    if type(sides) is not int or not 8 <= sides <= 64:
        invalid("sides is a whole number from 8 to 64.")
    return {
        "at": [_number(at[0], -1e6, 1e6, "at x"), _number(at[1], -1e6, 1e6, "at z")],
        "height": _number(spec.get("height", 30000.0), 500.0, MAX_TOWER_HEIGHT, "height"),
        "radius": _number(spec.get("radius", 900.0), 200.0, 3000.0, "radius"),
        "ramp_width": _number(spec.get("ramp_width", 450.0), 150.0, 1500.0, "ramp_width"),
        "gradient": _number(spec.get("gradient", 0.28), 0.05, 0.5, "gradient"),
        "sides": sides,
        "start_angle": _number(spec.get("start_angle", 0.0), -7.0, 7.0, "start_angle"),
        "parapet": _number(spec.get("parapet", 110.0), 0.0, 400.0, "parapet"),
        "stone": dict(stone) if stone else None,
    }


def stone_donor(config, cell, word):
    """A material of a shipped cell's terrain model, picked by a word in a texture name it binds.

    Returns {cell, model, mrl, mesh, material, bound (lower-case texture paths), textures (the
    archive's entries among them)}. Only meshes in a writable vertex format qualify.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary
    from .mod_write import WRITABLE
    from .mrl import material_summary
    from .new_cells import MOD_TYPE, MRL_TYPE, TEX_TYPE, cell_target, packed_of, parse_cell, tail_of

    m, n = parse_cell(cell)
    path = config.game / cell_target(m, n)
    if not path.is_file():
        invalid(f"Cell {cell} has no terrain archive to take a material from.")
    raw = path.read_bytes()
    rows = arc_table(raw)
    tail = f"st100_{m}m{n}n"
    model_row = next((r for r in rows if r["type_hash"] == MOD_TYPE and r["name"].endswith(tail)), None)
    mrl_row = next((r for r in rows if r["type_hash"] == MRL_TYPE and r["name"].endswith(tail)), None)
    if model_row is None or mrl_row is None:
        invalid(f"Cell {cell} has no terrain model with a material file.")
    model, mrl = unpack_entry(raw, model_row), unpack_entry(raw, mrl_row)
    summary = model_summary(model)
    bound = {
        entry["name"]: [b["path"].lower() for b in entry["textures"] if b["path"]]
        for entry in material_summary(mrl, summary["materials"])["materials"]
    }
    mesh = next(
        (
            mesh
            for mesh in summary["meshes"]
            if WRITABLE.get(int(mesh["format"], 16)) == mesh["stride"]
            and any(word.lower() in tail_of(path) for path in bound.get(mesh.get("material"), ()))
        ),
        None,
    )
    if mesh is None:
        invalid(f"No writable mesh of cell {cell} binds a texture with '{word}' in its name.")
    wanted = set(bound[mesh["material"]])
    return {
        "cell": f"{m}m{n}n",
        "model": model,
        "mrl": mrl,
        "mesh": mesh["mesh"],
        "material": mesh["material"],
        "bound": sorted(wanted),
        "textures": [
            (r["name"], r["type_hash"], unpack_entry(raw, r), r["quality"], packed_of(raw, r))
            for r in rows
            if r["type_hash"] == TEX_TYPE and r["name"].lower() in wanted
        ],
    }


def tower_footprint(options):
    """Radius of the ground a tower stands on, ramp included."""
    return options["radius"] + options["ramp_width"]


def tower_geometry(options, depth=300.0, thickness=60.0, uv_size=600.0):
    """A round tower with a ramp winding up around it to the top.

    Returns {positions, normals, uvs, triangles, turns, walk}: positions are relative to the foot
    of the tower (y 0 is the ground it stands on, x east, z south); every face has its own
    vertices and the triangles face outwards, wound like the ground's. The shaft reaches `depth`
    below the ground. The ramp starts in the ground at start_angle, climbs anticlockwise seen from
    above at `gradient` (rise over run along its middle line), keeps a low wall on its outer
    edge and ends in a level landing flush with the flat top, whose battlements (a low wall with
    every other piece raised) are open there.
    walk is the length of the ramp's middle line.
    """
    radius, width, height = options["radius"], options["ramp_width"], options["height"]
    sides, parapet, gradient = options["sides"], options["parapet"], options["gradient"]
    outer, middle = radius + width, radius + width / 2
    positions, normals, uvs, triangles = [], [], [], []

    def quad(a, b, c, d, u0, u1, v0, v1):
        """a, b, c, d anticlockwise seen from outside; texture u runs from a to b, v from a to d."""
        ux, uy, uz = (b[k] - a[k] for k in range(3))
        vx, vy, vz = (d[k] - a[k] for k in range(3))
        normal = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        size = math.sqrt(sum(c * c for c in normal)) or 1.0
        normal = tuple(c / size for c in normal)
        base = len(positions)
        # whole turns of the texture are dropped: UVs are 16-bit floats
        u0, u1 = u0 - math.floor(min(u0, u1)), u1 - math.floor(min(u0, u1))
        v0, v1 = v0 - math.floor(min(v0, v1)), v1 - math.floor(min(v0, v1))
        positions.extend((a, b, c, d))
        normals.extend((normal,) * 4)
        uvs.extend(((u0, v0), (u1, v0), (u1, v1), (u0, v1)))
        triangles.extend(((base, base + 1, base + 2), (base, base + 2, base + 3)))

    def ring(r, y, angle):
        return (r * math.cos(angle), y, -r * math.sin(angle))  # anticlockwise seen from above (+z is south)

    step = 2 * math.pi / sides
    around = max(1, round(2 * math.pi * radius / uv_size))
    # shaft, in bands so that the texture keeps its size
    bands = max(1, math.ceil((height + depth) / (2 * uv_size)))
    for band in range(bands):
        y0 = -depth + (height + depth) * band / bands
        y1 = -depth + (height + depth) * (band + 1) / bands
        for k in range(sides):
            a0, a1 = k * step, (k + 1) * step
            quad(
                ring(radius, y0, a0), ring(radius, y0, a1), ring(radius, y1, a1), ring(radius, y1, a0),
                around * k / sides, around * (k + 1) / sides, 0.0, (y1 - y0) / uv_size,
            )  # fmt: skip
    # flat top
    for k in range(sides):
        a0, a1 = k * step, (k + 1) * step
        base = len(positions)
        corners = ((0.0, height, 0.0), ring(radius, height, a0), ring(radius, height, a1))
        positions.extend(corners)
        normals.extend(((0.0, 1.0, 0.0),) * 3)
        uvs.extend((p[0] / uv_size, p[2] / uv_size) for p in corners)
        triangles.append((base, base + 1, base + 2))
    # ramp: `landing` level segments at the top, the climb below them
    landing = max(2, sides // 8)
    rise = gradient * middle * step  # per segment
    climb = math.ceil((height + 150.0) / rise)  # starts 150 or more below the ground
    start = options["start_angle"]
    low = height - climb * rise

    def top(i):
        return min(height, low + i * rise)

    count = climb + landing
    for i in range(count):
        a0, a1 = start + i * step, start + (i + 1) * step
        y0, y1 = top(i), top(i + 1)
        u0, u1 = i * middle * step / uv_size, (i + 1) * middle * step / uv_size
        inner0, inner1 = ring(radius, y0, a0), ring(radius, y1, a1)
        edge0, edge1 = ring(outer, y0, a0), ring(outer, y1, a1)
        quad(edge0, edge1, inner1, inner0, u0, u1, 0.0, width / uv_size)  # walked on
        under = [(p[0], p[1] - thickness, p[2]) for p in (inner0, inner1, edge1, edge0)]
        quad(*under, u0, u1, 0.0, width / uv_size)
        wall0, wall1 = (edge0[0], y0 + parapet, edge0[2]), (edge1[0], y1 + parapet, edge1[2])
        quad(under[3], under[2], wall1, wall0, u0, u1, 0.0, (thickness + parapet) / uv_size)  # outer face
        if parapet:
            inside = outer - min(40.0, width / 4)
            in0, in1 = ring(inside, y0, a0), ring(inside, y1, a1)
            up0, up1 = (in0[0], y0 + parapet, in0[2]), (in1[0], y1 + parapet, in1[2])
            quad(in1, in0, up0, up1, u1, u0, 0.0, parapet / uv_size)  # the wall's inner face
            quad(up0, wall0, wall1, up1, 0.0, 40.0 / uv_size, u0, u1)  # its top
    # the ramp's far end, closed
    end = start + count * step
    quad(
        ring(outer, height - thickness, end), ring(radius, height - thickness, end),
        ring(radius, height + parapet, end), ring(outer, height + parapet, end),
        0.0, width / uv_size, 0.0, (thickness + parapet) / uv_size,
    )  # fmt: skip
    # battlements around the top, open along the landing: a low wall with every other piece raised
    if parapet:
        inside = radius - min(40.0, radius / 4)
        open_from = (start + climb * step) % (2 * math.pi)

        def is_open(k):
            return (k % sides * step + step / 2 - open_from) % (2 * math.pi) < landing * step

        for k in range(sides):
            if is_open(k):
                continue
            a0, a1 = k * step, (k + 1) * step
            top = height + parapet * (2.2 if k % 2 == 0 else 1.0)
            v = (top - height) / uv_size
            u0, u1 = around * k / sides, around * (k + 1) / sides
            quad(
                ring(inside, height, a1), ring(inside, height, a0),
                ring(inside, top, a0), ring(inside, top, a1),
                u1, u0, 0.0, v,
            )  # fmt: skip
            quad(
                ring(radius, height, a0), ring(radius, height, a1),
                ring(radius, top, a1), ring(radius, top, a0),
                u0, u1, 0.0, v,
            )  # fmt: skip
            quad(
                ring(inside, top, a0), ring(radius, top, a0),
                ring(radius, top, a1), ring(inside, top, a1),
                0.0, 40.0 / uv_size, u0, u1,
            )  # fmt: skip
            # the ends that stand free: beside the opening, and above a lower neighbour
            for other, angle, first, second in ((k - 1, a0, inside, radius), (k + 1, a1, radius, inside)):
                low = height if is_open(other) else height + parapet * (2.2 if other % 2 == 0 else 1.0)
                if low < top:
                    quad(
                        ring(first, low, angle), ring(second, low, angle),
                        ring(second, top, angle), ring(first, top, angle),
                        0.0, 40.0 / uv_size, 0.0, (top - low) / uv_size,
                    )  # fmt: skip
    return {
        "positions": positions,
        "normals": normals,
        "uvs": uvs,
        "triangles": triangles,
        "turns": round(climb * step / (2 * math.pi), 2),
        "walk": round(climb * step * middle * math.hypot(1.0, gradient) + landing * step * middle),
    }


def tower_far_geometry(options, inset=60.0, sides=12, uv_size=2400.0):
    """A plain column a little smaller than the tower's shaft, for the models drawn from far away.

    Those models are drawn near as well, so the column stays inside the shaft and under its top.
    Returns {positions, normals, uvs, triangles} as tower_geometry does, the foot at y 0.
    """
    radius, top = options["radius"] - inset, options["height"] - inset
    positions, normals, uvs, triangles = [], [], [], []
    bands = max(1, math.ceil(top / (4 * uv_size)))
    for band in range(bands):
        y0, y1 = top * band / bands, top * (band + 1) / bands
        for k in range(sides):
            a0, a1 = 2 * math.pi * k / sides, 2 * math.pi * (k + 1) / sides
            base = len(positions)
            for angle, y in ((a0, y0), (a1, y0), (a1, y1), (a0, y1)):
                positions.append((radius * math.cos(angle), y, -radius * math.sin(angle)))
                normals.append((math.cos(angle), 0.0, -math.sin(angle)))
                uvs.append((2.0 * (angle - a0) / (a1 - a0), (y - y0) / uv_size))
            triangles.extend(((base, base + 1, base + 2), (base, base + 2, base + 3)))
    for k in range(sides):
        a0, a1 = 2 * math.pi * k / sides, 2 * math.pi * (k + 1) / sides
        base = len(positions)
        positions.extend(
            (
                (0.0, top, 0.0),
                (radius * math.cos(a0), top, -radius * math.sin(a0)),
                (radius * math.cos(a1), top, -radius * math.sin(a1)),
            )
        )
        normals.extend(((0.0, 1.0, 0.0),) * 3)
        uvs.extend(((0.5, 0.5), (0.0, 0.0), (1.0, 0.0)))
        triangles.append((base, base + 1, base + 2))
    return {"positions": positions, "normals": normals, "uvs": uvs, "triangles": triangles}


def level_ground(heights, origin, size, towers, fade=1500.0):
    """Level a heights grid (rows from the lowest z) under each tower's footprint; returns the levels.

    Inside the footprint and 200 around it the ground takes the height it had under the middle
    of the tower; over `fade` beyond that it returns to its own shape.
    """
    rows, cols = len(heights), len(heights[0])
    x0, z0 = origin
    levels = []
    for tower in towers:
        tx, tz = tower["at"]
        fc, fr = (tx - x0) / size[0] * (cols - 1), (tz - z0) / size[1] * (rows - 1)
        c, r = min(cols - 2, max(0, int(fc))), min(rows - 2, max(0, int(fr)))
        wc, wr = fc - c, fr - r
        level = (
            heights[r][c] * (1 - wc) * (1 - wr)
            + heights[r][c + 1] * wc * (1 - wr)
            + heights[r + 1][c] * (1 - wc) * wr
            + heights[r + 1][c + 1] * wc * wr
        )
        pad = tower_footprint(tower) + 200.0
        for row in range(rows):
            z = z0 + size[1] * row / (rows - 1)
            for col in range(cols):
                x = x0 + size[0] * col / (cols - 1)
                d = math.hypot(x - tx, z - tz)
                if d >= pad + fade:
                    continue
                t = max(0.0, (d - pad) / fade)
                t = t * t * (3 - 2 * t)
                heights[row][col] = level + (heights[row][col] - level) * t
        levels.append(level)
    return levels


SEP = chr(92)
BASE_SLOT = "cd06f347"
PICTURE_CELL = "55m52n"


def picture_donor(config, model, mrl):
    """A material that binds one base-colour texture and nothing else, on a writable mesh.

    The model's own if it has one, else one of cell 55m52n's terrain model. Returns {model, mrl,
    mesh, material, path (the texture path it binds)}.
    """
    from .assets import arc_table, unpack_entry
    from .mod_mesh import model_summary
    from .mod_write import WRITABLE
    from .mrl import material_summary
    from .new_cells import MOD_TYPE, MRL_TYPE, cell_target, parse_cell

    def pick(model, mrl):
        summary = model_summary(model)
        for entry in material_summary(mrl, summary["materials"])["materials"]:
            bound = [b for b in entry["textures"] if b["path"]]
            if len(bound) != 1 or bound[0]["slot_hash"] != BASE_SLOT or not entry["name"]:
                continue
            for mesh in summary["meshes"]:
                if (
                    mesh.get("material") == entry["name"]
                    and WRITABLE.get(int(mesh["format"], 16)) == mesh["stride"]
                ):
                    return {
                        "model": model,
                        "mrl": mrl,
                        "mesh": mesh["mesh"],
                        "material": entry["name"],
                        "path": bound[0]["path"],
                    }
        return None

    found = pick(model, mrl) if mrl is not None else None
    if found is None:
        m, n = parse_cell(PICTURE_CELL)
        path = config.game / cell_target(m, n)
        if path.is_file():
            raw = path.read_bytes()
            rows = arc_table(raw)
            tail = f"st100_{PICTURE_CELL}"
            model_row = next(
                (r for r in rows if r["type_hash"] == MOD_TYPE and r["name"].endswith(tail)), None
            )
            mrl_row = next((r for r in rows if r["type_hash"] == MRL_TYPE and r["name"].endswith(tail)), None)
            if model_row and mrl_row:
                found = pick(unpack_entry(raw, model_row), unpack_entry(raw, mrl_row))
    if found is None:
        invalid("No material with a single base-colour texture was found to carry the picture.")
    return found


def towers_step(assets, config, towers, ground, archives, hosts=None):
    """Add towers to rebuilt cells: drawn in the cell's terrain model, stood on through its collision.

    towers are tower_options results; ground(x, z) gives the rebuilt ground's height. Each tower
    goes whole into the cell its middle stands in (a model may reach over its cell's border), in
    the material of that model's rock mesh, or of its first writable mesh without one; with
    stone {cell, texture} in a material of that shipped cell's terrain model instead, which
    comes into the cell's model and material file with the textures the archive lacks (the
    row's bound lists what it binds, for the loose area textures). hosts {new cell: shipped
    cell} names, for land on cells the game shipped empty, the shipped cell whose model and
    collision files hold that land (new_land's collision_hosts); the tower goes there too.
    Returns (rows, archives).
    """
    pieces = [
        {"at": tower["at"], "shape": tower_geometry(tower), "stone": tower.get("stone"), "what": "tower"}
        for tower in towers
    ]
    rows, archives = place_shapes(assets, config, pieces, ground, archives, hosts)
    for row, tower, piece in zip(rows, towers, pieces, strict=True):
        row.update(
            top=round(row["foot"] + tower["height"], 1),
            ramp_turns=piece["shape"]["turns"],
            ramp_walk=piece["shape"]["walk"],
        )
    return rows, archives


def place_shapes(assets, config, pieces, ground, archives, hosts=None):
    """Add shapes to cells: drawn in the cell's terrain model, stood on through its collision.

    A piece is {at [x, z], shape {positions, normals, uvs, triangles, and optionally collision
    {positions, triangles} to stand on instead of the drawn triangles} relative to its foot, lift,
    stone, picture, solid, what}; ground(x, z) gives the ground's height there. Each goes whole
    into the cell its middle stands in, which must be among archives. The material is the model's
    rock (or its first writable mesh's); with stone {cell, texture} a material of that shipped
    cell; with picture {name, width, height, rgba} a copy of a plain one-texture material bound
    to a new texture of that picture, added to the archive. solid False leaves the collision
    alone. hosts is as for towers_step. Returns (rows, archives).
    """
    import hashlib

    from .assets import arc_table, unpack_entry
    from .mod_mesh import parse_mod
    from .mod_write import (
        add_material_name,
        append_static_mesh,
        encode_vertex,
        refit_static_bounds,
        template_extra,
        writable_format,
    )
    from .mrl import append_materials, name_hash, parse_mrl
    from .new_cells import MOD_TYPE, MRL_TYPE, TEX_TYPE, build_archive, cell_target, grass_and_rock, packed_of
    from .new_place import SBC_TYPE
    from .sbc import append_collision_part, parse_sbc
    from .stage_check import validate
    from .textures import new_texture

    rows = []
    for piece in pieces:
        tx, tz = piece["at"]
        what = piece.get("what", "model")
        m, n = 50 + math.floor(tz / 10000.0), 50 + math.floor(tx / 10000.0)
        stands_on = f"{m}m{n}n"
        if hosts and stands_on in hosts:
            m, n = (int(v) for v in hosts[stands_on][:-1].split("m"))
        cell = f"{m}m{n}n"
        target = cell_target(m, n)
        current = next((a for a in archives if a["target"] == target), None)
        foot = ground(tx, tz)
        if current is None or foot is None:
            invalid(f"The {what} at {tx:g}, {tz:g} does not stand on new ground.")
        foot += piece.get("lift", 0.0)
        raw = assets.read(current["repacked_archive_id"], "asset_archive")[1]
        table = arc_table(raw)
        model_row = next(
            (r for r in table if r["type_hash"] == MOD_TYPE and r["name"].endswith(f"st100_{cell}")), None
        )
        if model_row is None:
            invalid(f"Cell {cell} has no terrain model.")
        original = unpack_entry(raw, model_row)
        mrl_row = next(
            (r for r in table if r["type_hash"] == MRL_TYPE and r["name"] == model_row["name"]), None
        )
        layers = grass_and_rock(original, unpack_entry(raw, mrl_row) if mrl_row else None)
        template = layers[1] if layers else None
        shape = piece["shape"]
        cx, cz = 10000.0 * (n - 50), 10000.0 * (m - 50)
        local = [(x + tx - cx, y + foot, z + tz - cz) for x, y, z in shape["positions"]]
        model, mesh_count, foreign, donor, new_mrl = original, 0, None, None, None
        brought, material = [], "rock" if layers else "ground"
        if piece.get("stone") or piece.get("picture"):
            if mrl_row is None:
                invalid(f"Cell {cell} has no material file to bring a material into.")
            old_mrl = unpack_entry(raw, mrl_row)
            taken = {mat["name_hash"] for mat in parse_mrl(old_mrl)["materials"]} | {
                name_hash(held) for held in parse_mod(original)["materials"]
            }
            if piece.get("stone"):
                donor = stone_donor(config, piece["stone"]["cell"], piece["stone"]["texture"])
                source, paths = donor, None
                brought = donor["textures"]
            else:
                picture = piece["picture"]
                source = picture_donor(config, original, old_mrl)
                path = SEP.join(("scr", "st100", "model", "textures", "Highest", picture["name"] + "_BM"))
                paths = {source["path"].lower(): path}
                brought = [
                    (path, TEX_TYPE, new_texture(picture["width"], picture["height"], picture["rgba"]), 2)
                ]
            name = source["material"]
            while name_hash(name) in taken:
                name += "_n"
            material = name
            model, index = add_material_name(model, name)
            new_mrl, _report = append_materials(old_mrl, source["mrl"], [(source["material"], name)], paths)
            foreign = (source["model"], source["mesh"], index)
            template = None
            vertex_format = writable_format(source["model"], source["mesh"], fallback=False)
            extra = template_extra(source["model"], source["mesh"], fallback=False)
        else:
            vertex_format = writable_format(original, template, fallback=False)
            extra = template_extra(original, template, fallback=False)
        # a mesh indexes at most 65,535 vertices; faces own their vertices, so cut between faces
        faces = shape["triangles"]
        at = 0
        while at < len(faces):
            used, part = {}, []
            while at < len(faces) and len(used) <= 60000:
                part.append(tuple(used.setdefault(i, len(used)) for i in faces[at]))
                at += 1
            records = [
                encode_vertex(
                    local[i], shape["normals"][i], shape["uvs"][i], extra=extra, vertex_format=vertex_format
                )
                for i in used
            ]
            model = append_static_mesh(model, records, part, template, foreign=foreign)
            mesh_count += 1
        model = refit_static_bounds(model)
        replacements = [(model_row, original, model, "ddda_mod_0212_structure_v1")]
        if new_mrl is not None:
            replacements.append((mrl_row, old_mrl, new_mrl, "ddda_hosted_materials_v1"))
        collisions = []
        for row in table if piece.get("solid", True) else ():
            if row["type_hash"] != SBC_TYPE or not row["name"].endswith(
                (f"st100h_{cell}_mrg00", f"st100e_{cell}_mrg00")
            ):
                continue
            old = unpack_entry(raw, row)
            info = parse_sbc(old)
            words = [
                int.from_bytes(old[info["groups_off"] + 32 * g : info["groups_off"] + 32 * g + 4], "little")
                for g in range(info["group_count"])
            ]
            if 1 not in words:
                continue
            new = old
            # a shape may be stood on through simpler triangles than it is drawn with (stairs: a ramp)
            walked = shape.get("collision")
            solid_faces = walked["triangles"] if walked else faces
            solid_at = (
                [(x + tx - cx, y + foot, z + tz - cz) for x, y, z in walked["positions"]] if walked else local
            )
            for start in range(0, len(solid_faces), 30000):
                part_faces = solid_faces[start : start + 30000]
                used = {}
                part = [tuple(used.setdefault(i, len(used)) for i in tri) for tri in part_faces]
                new = append_collision_part(
                    new, [solid_at[i] for i in used], part, group_index=words.index(1),
                    part_group_id=info["parts"][0]["group"],
                )  # fmt: skip
            replacements.append((row, old, new, "ddda_collision_structure_v1"))
            collisions.append(row["name"].replace(SEP, "/").rsplit("/", 1)[-1])
        if not collisions and piece.get("solid", True):
            invalid(f"Cell {cell} has no collision file with a floor group for the {what}.")
        packed = assets.repack(
            current["repacked_archive_id"],
            [
                {
                    "index": row["index"],
                    "artifact_id": assets.blob(new, {"format": label})["artifact_id"],
                    "expected_sha256": hashlib.sha256(old).hexdigest(),
                }
                for row, old, new, label in replacements
            ],
        )
        packed_raw = assets.read(packed["artifact_id"], "asset_archive")[1]
        held = {r["name"].lower() for r in arc_table(packed_raw) if r["type_hash"] == TEX_TYPE}
        lacking = [e for e in brought if e[0].lower() not in held]
        if lacking:
            # the brought material's textures go in front, as shipped archives order them
            kept = [
                (
                    r["name"],
                    r["type_hash"],
                    unpack_entry(packed_raw, r),
                    r["quality"],
                    packed_of(packed_raw, r),
                )
                for r in arc_table(packed_raw)
            ]
            packed_raw = build_archive(lacking + kept)
            packed = assets.blob(
                packed_raw,
                {
                    "game_path": target,
                    "entries": arc_table(packed_raw),
                    "base_id": packed["artifact_id"],
                    "base_sha256": hashlib.sha256(
                        assets.read(packed["artifact_id"], "asset_archive")[1]
                    ).hexdigest(),
                    "changes": [],
                },
                "asset_archive",
            )
        check = validate(packed_raw, (config.game / target).read_bytes(), cell_local=True)
        made = {
            **current,
            "repacked_archive_id": packed["artifact_id"],
            "verdict": check["verdict"],
            "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
        }
        archives = [a for a in archives if a["target"] != target] + [made]
        heights = [y for _x, y, _z in shape["positions"]]
        rows.append(
            {
                "cell": stands_on,
                "host": cell if cell != stands_on else None,
                "at": [tx, tz],
                "foot": round(foot, 1),
                "top": round(foot + max(heights), 1),
                "triangles": len(faces),
                "meshes": mesh_count,
                "material": material,
                "bound": donor["bound"] if donor else [],
                "texture": brought[0][0] if piece.get("picture") else None,
                "collision": collisions,
            }
        )
    return rows, archives
