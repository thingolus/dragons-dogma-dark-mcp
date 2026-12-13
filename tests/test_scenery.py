"""Scenery of your own on open-world ground (synthetic data only)."""

import json
import math

import pytest
from test_sculpt import open_world

from ddda_mcp import scenery
from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import model_summary
from ddda_mcp.mrl import material_summary
from ddda_mcp.new_cells import MOD_TYPE
from ddda_mcp.sbc import collision_summary
from ddda_mcp.scenery_area import scenery_area
from ddda_mcp.stage_scene import ground_heights
from ddda_mcp.textures import decode, new_texture, png, texture

CELL = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
BACK = chr(92)
MRL_TYPE, TEX_TYPE, SBC_TYPE = 0x2749C8A8, 0x241F5DEB, 0x51FC779F


def world(config):
    """The synthetic open world with a material file on its cell: every material binds one texture."""
    open_world(config)
    return bind_material(config)


def bind_material(config):
    from test_mrl import BASE_SLOT, build_mrl
    from test_stage_check import archive as plain_archive

    path = config.game / CELL
    shipped = path.read_bytes()
    rows = arc_table(shipped)
    names = model_summary(unpack_entry(shipped, next(r for r in rows if r["type_hash"] == MOD_TYPE)))[
        "materials"
    ]
    own = BACK.join(["scr", "st100", "model", "textures", "High", "t00_sand_BM"])
    entries = [(own, TEX_TYPE, new_texture(8, 8, bytes([120, 110, 90, 255]) * 64))]
    entries += [
        (r["name"], r["type_hash"], unpack_entry(shipped, r)) for r in rows if r["type_hash"] != MRL_TYPE
    ]
    entries.append(
        (
            BACK.join(["scr", "st100", "model", "m50", "st100_51m52n"]),
            MRL_TYPE,
            build_mrl([own], [(name, [(3, 1, BASE_SLOT)]) for name in names]),
        )
    )
    path.write_bytes(plain_archive(entries))
    return own


def parts(assets, report):
    made = next(a for a in report["archives"] if a["target"] == CELL)
    raw = assets.read(made["repacked_archive_id"], "asset_archive")[1]
    rows = arc_table(raw)
    model = model_summary(unpack_entry(raw, next(r for r in rows if r["type_hash"] == MOD_TYPE)))
    mrl = unpack_entry(raw, next(r for r in rows if r["type_hash"] == MRL_TYPE))
    bound = {
        m["name"]: [t["path"] for t in m["textures"]]
        for m in material_summary(mrl, model["materials"])["materials"]
    }
    return made, raw, rows, model, bound


def test_the_cottage_is_closed_boxes_facing_outwards_with_a_picture_of_four_tiles():
    shape = scenery.cottage()
    assert len(shape["positions"]) == len(shape["normals"]) == len(shape["uvs"])
    volume = 0.0
    for a, b, c in shape["triangles"]:
        p, q, r = (shape["positions"][i] for i in (a, b, c))
        volume += (
            p[0] * (q[1] * r[2] - q[2] * r[1])
            - p[1] * (q[0] * r[2] - q[2] * r[0])
            + p[2] * (q[0] * r[1] - q[1] * r[0])
        ) / 6
    assert volume > 2.0e7  # wound anticlockwise seen from outside, like the ground
    assert all(0.0 < u < 1.0 and 0.0 < v < 1.0 for u, v in shape["uvs"])
    assert min(y for _x, y, _z in shape["positions"]) == -40.0  # the walls reach into the ground
    # the doorway: nothing of the south wall between the door posts below the lintel
    assert not any(abs(z - 250.0) < 1.0 and abs(x) < 74.0 and y < 219.0 for x, y, z in shape["positions"])
    width, height, rgba = scenery.cottage_picture()
    assert (width, height) == (512, 512) and len(rgba) == 4 * 512 * 512
    assert rgba[4 * (300 * 512 + 400) + 3] == 255
    plaster, roof = rgba[4 * (200 * 512 + 100) :][:3], rgba[4 * (100 * 512 + 400) :][:3]
    assert plaster[0] > 180 and plaster[2] > 140 and roof[0] > 2 * roof[2]


def test_a_new_texture_reads_back_as_the_picture():
    rgba = bytes([200, 40, 30, 255]) * (16 * 8)
    raw = new_texture(16, 8, rgba)
    spec = texture(raw)
    assert (spec["width"], spec["height"], spec["mips"], spec["fourcc"]) == (16, 8, 4, "DXT1")
    width, height, back = decode(raw)
    assert (width, height) == (16, 8) and abs(back[0] - 200) < 9 and abs(back[1] - 40) < 5
    with pytest.raises(ToolFailure):
        new_texture(12, 8, bytes(4 * 12 * 8))
    with pytest.raises(ToolFailure):
        new_texture(8, 8, bytes(4 * 64))  # see-through


def test_scenery_is_drawn_with_its_own_picture_and_stood_on(development):
    own = world(development)
    assets = Assets(development, Artifacts(development))
    before = (development.game / CELL).read_bytes()
    faces = {
        r["name"]: collision_summary(unpack_entry(before, r))["triangle_count"]
        for r in arc_table(before)
        if r["type_hash"] == SBC_TYPE
    }
    ground = 250.0
    with pytest.raises(ToolFailure, match="give a height"):  # the synthetic cell has no ground there
        scenery.add_scenery(assets, development, [{"example": "cottage", "at": [25000.0, 15000.0]}])
    report = scenery.add_scenery(
        assets,
        development,
        [{"example": "cottage", "at": [25000.0, 15000.0], "turn": math.pi / 2, "height": ground}],
    )
    (row,) = report["scenery"]
    assert row["cell"] == "51m52n" and row["model"] == "cottage" and row["triangles"] == 160
    assert row["foot"] == pytest.approx(ground, abs=0.1) and row["top"] == pytest.approx(
        ground + 590.0, abs=0.1
    )
    made, raw, rows, model, bound = parts(assets, report)
    assert made["verdict"] == "clean"
    # the picture is a new texture in front of the archive, bound by a new material of the last mesh
    assert rows[0]["name"] == row["texture"] and row["texture"].startswith(
        BACK.join(["scr", "st100", "model", "textures", "Highest", "scn_"])
    )
    assert texture(unpack_entry(raw, rows[0]))["width"] == 512
    assert bound[model["meshes"][-1]["material"]] == [row["texture"]]
    assert bound[model["meshes"][0]["material"]] == [own]
    for r in rows:
        if r["type_hash"] == SBC_TYPE:
            assert collision_summary(unpack_entry(raw, r))["triangle_count"] == faces[r["name"]] + 160
    # the roof ridge is stood on; turned a quarter, it runs north to south
    over = ground_heights(development, 100, 25000.0, 15200.0, {}, {CELL: raw})["heights"]
    assert max(over) == pytest.approx(ground + 280.0 + 200.0 + 18.0, abs=1.0)
    # a second piece continues from the first candidate and shares the texture
    more = scenery.add_scenery(
        assets,
        development,
        [{"example": "cottage", "at": [27000.0, 15000.0], "solid": False, "height": 900.0, "scale": 2.0}],
        base_archives=[(CELL, made["repacked_archive_id"])],
    )
    assert more["scenery"][0]["foot"] == 900.0 and more["scenery"][0]["collision"] == []
    _made, raw2, rows2, model2, _bound = parts(assets, more)
    assert [r["name"] for r in rows2].count(row["texture"]) == 1
    assert len(model2["meshes"]) == len(model["meshes"]) + 1
    for r in rows2:
        if r["type_hash"] == SBC_TYPE:
            assert collision_summary(unpack_entry(raw2, r))["triangle_count"] == faces[r["name"]] + 160


def test_a_model_and_a_picture_come_from_files_of_the_private_folder(development):
    world(development)
    assets = Assets(development, Artifacts(development))
    folder = scenery.folder(development)
    folder.mkdir(parents=True)
    slab = {
        "vertices": [
            {"position": [-100, 50, 100], "uv": [0, 1]},
            {"position": [100, 50, 100], "uv": [1, 1]},
            {"position": [100, 50, -100], "uv": [1, 0]},
            {"position": [-100, 50, -100], "uv": [0, 0]},
        ],
        "triangles": [[0, 1, 2], [0, 2, 3]],
    }
    (folder / "slab.json").write_text(json.dumps(slab))
    (folder / "red.png").write_bytes(png(8, 4, bytes([220, 30, 30, 255]) * 32))
    (folder / "odd.png").write_bytes(png(6, 4, bytes([220, 30, 30, 255]) * 24))
    assert [f["file"] for f in scenery.listing(development)["files"]] == ["odd.png", "red.png", "slab.json"]
    piece = {
        "model": "slab.json",
        "at": [25000.0, 15000.0],
        "picture": "red.png",
        "lift": 100.0,
        "height": 250.0,
    }
    report = scenery.add_scenery(assets, development, [piece])
    (row,) = report["scenery"]
    assert row["triangles"] == 2 and row["model"] == "slab.json"
    _made, raw, rows, model, _bound = parts(assets, report)
    assert texture(unpack_entry(raw, rows[0]))["height"] == 4
    assert model["meshes"][-1]["vertices"] == 4
    # the slab faces up (its normals were worked out) and is stood on, 150 over the ground
    over = ground_heights(development, 100, 25010.0, 15010.0, {}, {CELL: raw})["heights"]
    assert max(over) == pytest.approx(250.0 + 150.0, abs=0.5)
    # without a picture the piece takes the cell's own material and no texture is added
    plain = scenery.add_scenery(
        assets, development, [{"model": "slab.json", "at": [25000.0, 15000.0], "height": 250.0}]
    )
    assert plain["scenery"][0]["texture"] is None
    assert len(parts(assets, plain)[2]) == len(arc_table((development.game / CELL).read_bytes()))
    for bad, match in (
        ({**piece, "picture": "odd.png"}, "powers of two"),
        ({**piece, "model": "../slab.json"}, "private/scenery"),
        ({**piece, "model": "none.json"}, "does not exist"),
        ({**piece, "example": "cottage"}, "one of the two"),
        ({**piece, "stone": {"cell": "51m53n", "texture": "stone10"}}, "not both"),
        ({**piece, "at": [95000.0, 15000.0]}, "ships no terrain"),
        ({**piece, "colour": "red"}, "piece of scenery"),
    ):
        with pytest.raises(ToolFailure, match=match):
            scenery.add_scenery(assets, development, [bad])
    (folder / "slab.json").write_text(json.dumps({**slab, "triangles": [[0, 1, 9]]}))
    with pytest.raises(ToolFailure, match="Triangles"):
        scenery.add_scenery(assets, development, [piece])


def test_an_area_takes_scenery_on_ground_levelled_for_it(development):
    world(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "allow_walked": True,
        "hills": [{"x": 25000.0, "z": 16500.0, "height": 800.0, "radius": 2500.0}],
        "scenery": [{"example": "cottage", "at": [25000.0, 15000.0]}],
    }
    report = scenery_area(assets, development, spec)
    (row,) = report["scenery"]
    assert row["cell"] == "51m52n" and "bound" not in row and row["top"] == pytest.approx(row["foot"] + 590.0)
    raw = parts(assets, report)[1]
    # the hillside around the cottage is level: the same height just outside its four corners
    corners = [
        max(ground_heights(development, 100, 25000.0 + dx, 15000.0 + dz, {}, {CELL: raw})["heights"])
        for dx in (-400.0, 400.0)
        for dz in (-400.0, 400.0)
    ]
    assert max(corners) - min(corners) < 10.0 and row["foot"] == pytest.approx(corners[0], abs=5.0)
    with pytest.raises(ToolFailure, match="at most"):
        scenery_area(assets, development, {**spec, "scenery": spec["scenery"] * 9})


def test_the_archway_and_the_bridge_are_closed_and_leave_their_way_open():
    lows = {"bridge": -40.0, "dock": -400.0}
    assert set(scenery.EXAMPLES) == {
        "cottage",
        "archway",
        "bridge",
        "stairs",
        "wall",
        "fence",
        "watchtower",
        "ruin",
        "dock",
    }
    for name in scenery.EXAMPLES[1:]:
        low = lows.get(name, -40.0)
        shape = scenery.example_shape(name)
        volume = 0.0
        for a, b, c in shape["triangles"]:
            p, q, r = (shape["positions"][i] for i in (a, b, c))
            volume += (
                p[0] * (q[1] * r[2] - q[2] * r[1])
                - p[1] * (q[0] * r[2] - q[2] * r[0])
                + p[2] * (q[0] * r[1] - q[1] * r[0])
            ) / 6
        assert volume > 1.0e5 and min(y for _x, y, _z in shape["positions"]) == low
        assert all(0.0 < u < 1.0 and 0.0 < v < 1.0 for u, v in shape["uvs"])
    arch = scenery.example_shape("archway")["positions"]
    assert not any(abs(x) < 104.0 and y < 319.0 for x, y, _z in arch)  # the opening, 210 wide at its foot
    deck = scenery.example_shape("bridge")["positions"]
    assert not any(abs(x) < 174.0 and y > 0.5 for x, y, _z in deck)  # nothing stands on the deck's middle
    assert max(z for _x, _y, z in deck) == 1000.0 and max(x for x, _y, _z in deck) == 205.0
    steps = scenery.example_shape("stairs")["positions"]
    tops = sorted({y for _x, y, _z in steps if y > 0})
    assert (
        tops[0] == 15.0
        and tops[-1] == 300.0
        and all(b - a == 15.0 for a, b in zip(tops, tops[1:], strict=False))
    )
    assert max(y for _x, y, z in scenery.example_shape("wall")["positions"] if z < 20.0) == 300.0  # the walk
    tower = scenery.example_shape("watchtower")["positions"]
    assert not any(abs(x) < 74.0 and y < 219.0 and z > 200.0 and y > 7.0 for x, y, z in tower)  # the doorway
    with pytest.raises(ToolFailure, match="examples are"):
        scenery.scenery_options({"example": "castle", "at": [0, 0]})


def test_scenery_on_new_land_goes_into_the_shipped_cell_that_holds_its_ground(development):
    from ddda_mcp.new_cells import new_land
    from ddda_mcp.stage_scene import ground_heights

    world(development)
    assets = Assets(development, Artifacts(development))
    piece = {"example": "archway", "at": [35000.0, 15000.0]}  # on empty cell 51m53n, east of the shipped one
    with pytest.raises(ToolFailure) as empty:
        scenery.add_scenery(assets, development, [piece])
    assert "ships no terrain" in str(empty.value)
    land = new_land(assets, development, {"cell": "51m53n", "donor_cell": "51m52n", "base_height": 700.0})
    base = [(a["target"], a["repacked_archive_id"]) for a in land["archives"] if a["target"] == CELL]
    raw = assets.read(base[0][1], "asset_archive")[1]
    found = ground_heights(development, 100, 35000.0, 15000.0, {}, {CELL: raw})
    assert found["heights"] == [700.0] and found["sources"] == ["51m52n"]
    report = scenery.add_scenery(assets, development, [piece], base)
    (row,) = report["scenery"]
    assert (row["cell"], row["host"]) == ("51m53n", "51m52n") and row["foot"] == pytest.approx(700.0)
    assert row["collision"]
    assert [a["target"] for a in report["archives"]] == [CELL]


def test_a_kit_is_its_pieces_turned_as_one_at_one_height(development):
    world(development)
    assets = Assets(development, Artifacts(development))
    pieces = scenery.kit_pieces("fort", [0.0, 0.0], math.pi / 2)
    assert len(pieces) == 15 <= scenery.MAX_KIT_PIECES and all(len(k) <= 16 for k in scenery.KITS.values())
    gate = next(p for p in pieces if p["example"] == "archway")
    # the gate stood south of the middle; a quarter turn anticlockwise seen from above puts it east
    assert gate["at"] == pytest.approx([1200.0, 0.0], abs=1e-6) and gate["turn"] == pytest.approx(math.pi / 2)
    with pytest.raises(ToolFailure, match="kits are"):
        scenery.kit_pieces("castle", [0.0, 0.0])
    report = scenery.add_kit(assets, development, "camp", [25000.0, 15000.0], height=900.0)
    assert report["kit"] == "camp" and [r["model"] for r in report["scenery"]] == ["fence"] * 3 + ["ruin"]
    assert {r["foot"] for r in report["scenery"]} == {900.0} and report["foot"] == 900.0
    assert [a["target"] for a in report["archives"]] == [CELL]
