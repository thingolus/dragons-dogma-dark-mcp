"""Towers on rebuilt ground (synthetic data only)."""

import math

import pytest
from test_sculpt import open_world

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import model_summary
from ddda_mcp.new_cells import MOD_TYPE
from ddda_mcp.sbc import collision_summary
from ddda_mcp.scenery_area import scenery_area
from ddda_mcp.stage_scene import ground_heights
from ddda_mcp.structures import level_ground, tower_geometry, tower_options

CELL = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"


def face_normal(shape, tri):
    a, b, c = (shape["positions"][i] for i in tri)
    u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])


def test_a_tower_is_a_shaft_with_a_walkable_ramp_winding_up_to_its_top():
    options = tower_options({"at": [0, 0], "height": 6000.0})
    shape = tower_geometry(options)
    ys = [p[1] for p in shape["positions"]]
    assert min(ys) == -300.0 and max(ys) == pytest.approx(6000.0 + 2.2 * options["parapet"])
    assert len(shape["positions"]) == len(shape["normals"]) == len(shape["uvs"])
    assert all(abs(u) <= 16 and abs(v) <= 16 for u, v in shape["uvs"])  # half-float UVs keep their precision
    outer = options["radius"] + options["ramp_width"]
    walked = 0
    for tri in shape["triangles"]:
        normal = face_normal(shape, tri)
        corners = [shape["positions"][i] for i in tri]
        size = math.sqrt(sum(c * c for c in normal))
        assert size > 1.0
        # every face looks the way its stored normal does, so nothing is drawn inside out
        stored = shape["normals"][tri[0]]
        assert sum(a * b for a, b in zip(normal, stored, strict=True)) / size > 0.99
        radii = [math.hypot(p[0], p[2]) for p in corners]
        if normal[1] / size > 0.5 and max(radii) > options["radius"] + 1 and max(radii) > outer - 1:
            # the walked face of the ramp: no steeper than the party climbs, at its inner edge too
            assert math.hypot(normal[0], normal[2]) / normal[1] < 0.4
            walked += 1
    assert walked > 2 * 32 * shape["turns"]
    assert shape["turns"] == pytest.approx(6150.0 / (0.28 * 1125.0 * 2 * math.pi), abs=0.05)
    with pytest.raises(ToolFailure):
        tower_options({"at": [0, 0], "height": 10.0})
    with pytest.raises(ToolFailure):
        tower_options({"at": [0, 0], "colour": "grey"})


def test_ground_is_levelled_under_a_tower_and_fades_back_beyond_it():
    heights = [[100.0 + 10.0 * c for c in range(33)] for _r in range(33)]
    tower = tower_options({"at": [5000.0, 5000.0], "radius": 500.0, "ramp_width": 300.0})
    (level,) = level_ground(heights, (0.0, 0.0), (10000.0, 10000.0), [tower])
    assert level == pytest.approx(260.0)
    assert heights[16][16] == heights[16][18] == heights[14][16] == pytest.approx(260.0)  # within 1,000
    assert heights[16][0] == 100.0 and heights[16][32] == 420.0  # far away: untouched
    assert 260.0 < heights[16][21] < 100.0 + 210.0  # fading back to the slope


def test_a_tower_is_drawn_in_the_cells_model_and_stood_on_through_its_collision(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "towers": [{"at": [25000.0, 15000.0], "height": 3000.0, "radius": 600.0, "ramp_width": 300.0}],
    }
    report = scenery_area(assets, development, spec)
    (row,) = report["towers"]
    assert row["cell"] == "51m52n" and row["foot"] == 250.0 and row["top"] == 3250.0
    made = next(a for a in report["archives"] if a["target"] == CELL)
    assert made["verdict"] == "clean"
    raw = assets.read(made["repacked_archive_id"], "asset_archive")[1]
    model = next(
        unpack_entry(raw, r)
        for r in arc_table(raw)
        if r["type_hash"] == MOD_TYPE and r["name"].endswith("51m52n")
    )
    summary = model_summary(model)
    assert summary["box_max"][1] == pytest.approx(3250.0 + 242.0, abs=1.0)
    for r in arc_table(raw):
        if r["type_hash"] == 0x51FC779F:
            assert collision_summary(unpack_entry(raw, r))["triangle_count"] == 8192 + row["triangles"]
    # the flat top is stood on, above the ground the tower stands on
    found = ground_heights(development, 100, 25100.0, 15100.0, {}, {CELL: raw})["heights"]
    assert max(found) == pytest.approx(3250.0, abs=0.5) and min(found) < 260.0
    with pytest.raises(ToolFailure):  # too near the area's edge
        scenery_area(assets, development, {**spec, "towers": [{"at": [20500.0, 15000.0]}]})
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {**spec, "towers": [{"at": [25000.0, 15000.0]}] * 3})


def test_a_tower_can_take_a_stone_material_from_another_cells_terrain_model(development):
    from test_mrl import BASE_SLOT, build_mrl
    from test_stage_check import archive as plain_archive

    from ddda_mcp.mrl import material_summary

    open_world(development)
    path = development.game / CELL
    shipped = path.read_bytes()
    rows = arc_table(shipped)
    names = model_summary(unpack_entry(shipped, next(r for r in rows if r["type_hash"] == MOD_TYPE)))[
        "materials"
    ]
    back = chr(92)
    folder = back.join(["scr", "st100", "model", "textures", "High", ""])
    own, stone = folder + "t00_sand_BM", folder + "f08_stone10_BM"

    def cell(m, n, texture):
        # the same model under another cell's name, with a material file binding one texture
        entries = [(texture, 0x241F5DEB, b"TEX" + bytes(1) + texture.encode())]
        for r in rows:
            if r["type_hash"] != 0x2749C8A8:
                entries.append(
                    (r["name"].replace("51m52n", f"{m}m{n}n"), r["type_hash"], unpack_entry(shipped, r))
                )
        entries.append(
            (
                back.join(["scr", "st100", "model", "m50", f"st100_{m}m{n}n"]),
                0x2749C8A8,
                build_mrl([texture], [(nm, [(3, 1, BASE_SLOT)]) for nm in names]),
            )
        )
        return plain_archive(entries)

    path.write_bytes(cell(51, 52, own))
    (development.game / CELL.replace("51m52n", "51m53n")).write_bytes(cell(51, 53, stone))
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "allow_walked": True,
        "towers": [
            {"at": [25000.0, 15000.0], "height": 2000.0, "stone": {"cell": "51m53n", "texture": "stone10"}}
        ],
    }
    report = scenery_area(assets, development, spec)
    assert report["towers"][0]["material"].endswith("_n") and "bound" not in report["towers"][0]
    assert report["loose_textures"] == []  # no area packs in this world
    made = next(a for a in report["archives"] if a["target"] == CELL)
    raw = assets.read(made["repacked_archive_id"], "asset_archive")[1]
    after = arc_table(raw)
    assert after[0]["name"] == stone  # the texture came along, in front
    model = model_summary(unpack_entry(raw, next(r for r in after if r["type_hash"] == MOD_TYPE)))
    mrl = unpack_entry(raw, next(r for r in after if r["type_hash"] == 0x2749C8A8))
    bound = {
        m["name"]: [t["path"] for t in m["textures"]]
        for m in material_summary(mrl, model["materials"])["materials"]
    }
    ground, tower = model["meshes"][0], model["meshes"][-1]
    assert bound[ground["material"]] == [own] and bound[tower["material"]] == [stone]
    with pytest.raises(ToolFailure, match="binds a texture"):
        bad = {**spec["towers"][0], "stone": {"cell": "51m53n", "texture": "marble"}}
        scenery_area(assets, development, {**spec, "towers": [bad]})
