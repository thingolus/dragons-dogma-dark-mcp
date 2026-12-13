"""A new area on a scenery cell, built in one call (synthetic data only)."""

import pytest
from test_sculpt import archive, open_world

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import model_summary
from ddda_mcp.new_cells import MOD_TYPE
from ddda_mcp.sbc import collision_summary, model_triangles
from ddda_mcp.scenery_area import AREA_FOLDER, lower_area_models, scenery_area
from ddda_mcp.stage_scene import ground_heights

CELL = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"


def test_a_scenery_cell_is_rebuilt_with_only_the_new_ground_in_its_collision(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    report = scenery_area(assets, development, {"cell": "51m52n", "base_height": 250.0, "edge_blend": 0})
    assert report["cells"] == ["51m52n"] and report["region_models_lowered"] == []
    made = {a["target"]: a for a in report["archives"]}
    assert set(made) == {CELL} and made[CELL]["verdict"] == "clean"
    raw = assets.read(made[CELL]["repacked_archive_id"], "asset_archive")[1]
    for row in arc_table(raw):
        if row["type_hash"] == 0x51FC779F:
            assert collision_summary(unpack_entry(raw, row))["triangle_count"] == 8192
    found = ground_heights(development, 100, 25000.0, 15000.0, {}, {CELL: raw})["heights"]
    assert found == [pytest.approx(250.0, abs=0.5)]


def test_walked_cells_and_unknown_keys_are_refused(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {"cell": "51m52n", "depth": 1})
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {"cell": "51m53n"})
    from test_stage_check import archive as plain_archive

    from ddda_mcp.new_cells import cell_lot_target, cell_target

    # a shipped cell with collision and no terrain model (48m61n is the game's one) has no ground to rebuild
    bare = development.game / cell_target(58, 58)
    kept = bare.read_bytes()
    others = [
        (r["name"], r["type_hash"], unpack_entry(kept, r))
        for r in arc_table(kept)
        if r["type_hash"] != 0x58A15856
    ]
    bare.write_bytes(plain_archive([*others, ("scr/st100/etc/keep", 0x241F5DEB, b"TEX\0" + bytes(12))]))
    with pytest.raises(ToolFailure, match="no terrain model"):
        scenery_area(assets, development, {"cell": "58m58n"})
    bare.write_bytes(kept)
    lot = development.game / cell_lot_target(51, 52)
    lot.parent.mkdir(parents=True, exist_ok=True)
    lot.write_bytes(b"ARC")
    with pytest.raises(ToolFailure, match="not a scenery cell"):
        scenery_area(assets, development, {"cell": "51m52n"})


def test_region_models_over_the_area_are_lowered_under_the_new_ground(development):
    files = open_world(development)
    cell = files["stage/stage100/split/m50/n50/st100_51m52n.arc"]
    row = next(r for r in arc_table(cell) if r["type_hash"] == MOD_TYPE)
    model = unpack_entry(cell, row)
    positions, _triangles, _stats = model_triangles(model)
    top = max(p[1] for p in positions)
    folder = development.game / AREA_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "area_index00_high.arc").write_bytes(
        archive([("scr/st100/model/st100_area00_h", MOD_TYPE, model)])
    )
    assets = Assets(development, Artifacts(development))
    box = model_summary(model)
    rect = (box["box_min"][0], box["box_min"][2], box["box_max"][0], box["box_max"][2])
    made = lower_area_models(assets, development, rect, lambda x, z: top - 500.0, margin=100.0)
    assert [a["target"] for a in made] == [f"{AREA_FOLDER}/area_index00_high.arc"]
    assert made[0]["verdict"] == "clean" and made[0]["region_vertices_moved"] > 0
    raw = assets.read(made[0]["repacked_archive_id"], "asset_archive")[1]
    lowered, _t, _s = model_triangles(unpack_entry(raw, arc_table(raw)[0]))
    assert max(p[1] for p in lowered) <= top - 600.0 + 0.5
    assert lower_area_models(assets, development, rect, lambda x, z: top + 5000.0) == []


def test_a_scenery_area_can_get_waypoint_tiles_on_the_rebuilt_ground(development):
    from ddda_mcp.way import parse_way

    open_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "51m52n", "base_height": 250.0, "edge_blend": 0, "waypoints": True, "minimap": False}
    report = scenery_area(assets, development, spec)
    assert report["waypoints"] and all(t["verdict"] == "clean" for t in report["waypoints"])
    targets = [a["target"] for a in report["archives"]]
    assert all(t["target"] in targets and t["target"].endswith("_way.arc") for t in report["waypoints"])
    tile = max(report["waypoints"], key=lambda t: t["nodes"])
    raw = assets.read(tile["repacked_archive_id"], "asset_archive")[1]
    nodes = parse_way(unpack_entry(raw, arc_table(raw)[0]))["nodes"]
    inside = [
        n["position"] for n in nodes if 20500 < n["position"][0] < 29500 and 10500 < n["position"][2] < 19500
    ]
    assert inside and all(abs(p[1] - 250.0) < 1.0 for p in inside)


def test_a_scenery_cell_that_ships_a_minimap_tile_gets_it_redrawn(development):
    from test_new_cells import shipped_minimap_tile

    from ddda_mcp.new_cells import cell_way_target, world_cells
    from ddda_mcp.textures import decode

    open_world(development)
    name = shipped_minimap_tile(development, 51, 52)
    listing = world_cells(development)
    assert listing["scenery_minimap_cells"] == ["51m52n"] and "51m52n" not in listing["scenery_cells"]
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "hills": [{"x": 25000.0, "z": 15000.0, "height": 3000.0, "radius": 2500.0}],
    }
    report = scenery_area(assets, development, spec)
    assert report["minimap"] == {"drawn": ["51m52n"], "not_shown": []}
    assert not any("used by the game" in w for w in report["warnings"])
    tile = next(a for a in report["archives"] if a["target"] == cell_way_target(51, 52))
    assert tile["verdict"] == "clean" and tile["shipped"] is True
    raw = assets.read(tile["repacked_archive_id"], "asset_archive")[1]
    row = next(r for r in arc_table(raw) if r["name"] == name)
    width, height, rgba = decode(unpack_entry(raw, row))
    assert (width, height) == (256, 256)
    light = [rgba[4 * (256 * y + x)] > 128 for y in range(256) for x in range(256)]
    assert light[256 * 20 + 20] and 0.5 < sum(light) / 65536 < 1.0
    # a cell without a shipped tile is reported, not drawn; minimap False leaves the tile alone
    (development.game / cell_way_target(51, 52)).unlink()
    assert scenery_area(assets, development, spec)["minimap"] == {"drawn": [], "not_shown": ["51m52n"]}
    shipped_minimap_tile(development, 51, 52)
    off = scenery_area(assets, development, {**spec, "minimap": False})
    assert off["minimap"] == {"drawn": [], "not_shown": []}
    assert all(a["target"] != cell_way_target(51, 52) for a in off["archives"])


def test_objects_for_a_scenery_area_go_into_a_shipped_neighbours_detail_archive(development):
    from test_stage_check import archive as plain_archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.game_parameters import patch
    from ddda_mcp.new_cells import cell_sub_target
    from ddda_mcp.stage_layout import record_table

    open_world(development)
    layout, _ = patch(
        lot([light_record(0)]),
        [
            {"path": f"$/0/mPosition/{a}", "expected": 0.0, "value": v}
            for a, v in ((0, 22500.0), (1, 40.0), (2, 4000.0))
        ],
    )
    sub = development.game / cell_sub_target(50, 52)
    sub.parent.mkdir(parents=True, exist_ok=True)
    sub.write_bytes(
        plain_archive(
            [
                ("scr/st100/etc/st100_50m52n_s00", 0x15302EF4, layout),
                ("scr/st100/etc/st100_50m52n_p07", 0x15302EF4, layout),
                ("rom/om/f01/om0511", 0x73850D05, b"ARCS" + bytes(52)),
            ]
        )
    )
    # The scenery cell ships a detail archive of its own with no layouts in it (22 cells do): in
    # game (NC83) records added there showed nothing, so it is passed over as a host.
    own = development.game / cell_sub_target(51, 52)
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_bytes(plain_archive([("rom/om/f01/om0511", 0x73850D05, b"ARCS" + bytes(52))]))
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "props": [{"cell": "51m52n", "donor": "50m52n"}],
    }
    report = scenery_area(assets, development, spec)
    (host,) = report["object_hosts"]
    assert host["target"] == cell_sub_target(50, 52) and host["hosts"] == "51m52n"
    assert report["props"][0]["records"] == 2
    targets = [a["target"] for a in report["archives"]]
    assert cell_sub_target(50, 52) in targets and cell_sub_target(51, 52) not in targets
    hosted = next(a for a in report["archives"] if a["target"] == cell_sub_target(50, 52))
    raw = assets.read(hosted["repacked_archive_id"], "asset_archive")[1]
    for row in arc_table(raw):
        if row["type_hash"] == 0x15302EF4:
            _meta, _fields, records = record_table(unpack_entry(raw, row))
            assert len(records) == 2  # the host's own record and the area's
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {**spec, "props": [{"cell": "58m58n", "donor": "50m52n"}]})


def test_walked_borders_report_where_the_ground_can_be_walked_across():
    from ddda_mcp.scenery_area import walked_borders

    # cell 52m61n: x 110,000-120,000, z 20,000-30,000. South of it the ground is level west of
    # x 115,000 and a 45 degree slope east of it; nothing is known north; east is not walked.
    def height(x, z):
        if z > 30000:
            return None
        if z < 20000 and x > 115000:
            return 1000.0 + (20000 - z)
        return 1000.0

    rows = walked_borders([52, 52], [61, 61], {(51, 61), (53, 61)}, height)
    assert [r["side"] for r in rows] == ["south", "north"]
    south, north = rows
    assert south["walked_cells"] == ["51m61n"] and south["border"] == {"z": 20000.0}
    assert south["passable_share"] == 0.53 and south["longest_passable"]["x"] == [110500.0, 115000.0]
    assert south["height_outside"] == [1000.0, 1150.0]
    assert (
        north["passable_share"] == 0.0 and "longest_passable" not in north and north["height_outside"] is None
    )
    assert walked_borders([52, 52], [61, 61], set(), height) == []


def test_border_height_takes_the_level_walked_side():
    from ddda_mcp.scenery_area import border_height

    def height(x, z):  # south: level at 1,200 west of x 114,000, a cliff east of it; west: level at 900
        if x < 110000:
            return 900.0
        if z < 20000:
            return 1200.0 if x < 114000 else 1200.0 + (20000 - z) * 2
        return None

    assert border_height([52, 52], [61, 61], {(51, 61)}, height) == (1200.0, "south", 7)
    assert border_height([52, 52], [61, 61], {(51, 61), (52, 60)}, height) == (900.0, "west", 19)
    assert border_height([52, 52], [61, 61], {(53, 61)}, height) is None


def test_a_sea_cell_whose_collision_has_no_floor_group_becomes_an_island(development):
    from test_stage_check import archive as plain_archive

    from ddda_mcp.sbc import build_sbc, parse_sbc

    open_world(development)
    path = development.game / CELL
    shipped = path.read_bytes()
    entries = []
    for row in arc_table(shipped):
        data = unpack_entry(shipped, row)
        if row["type_hash"] == 0x51FC779F and "st100h_" in row["name"]:
            # the main collision file of a sea cell: a water sheet (flag word 0x600) and nothing else
            sheet = [
                (0.0, 300.0, 0.0),
                (10000.0, 300.0, 0.0),
                (10000.0, 300.0, 10000.0),
                (0.0, 300.0, 10000.0),
            ]
            data = build_sbc(sheet, [(0, 2, 1), (0, 3, 2)], group_flags=0x600)
        entries.append((row["name"], row["type_hash"], data))
    path.write_bytes(plain_archive(entries))
    assets = Assets(development, Artifacts(development))
    report = scenery_area(assets, development, {"cell": "51m52n", "base_height": 400.0, "edge_blend": 0})
    made = {a["target"]: a for a in report["archives"]}
    raw = assets.read(made[CELL]["repacked_archive_id"], "asset_archive")[1]
    for row in arc_table(raw):
        if row["type_hash"] == 0x51FC779F and "st100h_" in row["name"]:
            data = unpack_entry(raw, row)
            model = parse_sbc(data)
            assert collision_summary(data)["triangle_count"] == 8192 and model["part_count"] == 1
            assert [g["flags"] for g in collision_summary(data)["groups"]] in (["0x1"], [1])
    assert ground_heights(development, 100, 25000.0, 15000.0, {}, {CELL: raw})["heights"] == [
        pytest.approx(400.0, abs=0.5)
    ]


def test_ground_from_draws_the_area_in_another_cells_grass_and_rock(development):
    from test_mrl import BASE_SLOT, build_mrl
    from test_stage_check import archive as plain_archive

    from ddda_mcp.mrl import material_summary

    open_world(development)
    path = development.game / CELL
    shipped = path.read_bytes()
    rows = arc_table(shipped)
    model = unpack_entry(shipped, next(r for r in rows if r["type_hash"] == MOD_TYPE))
    names = model_summary(model)["materials"]
    back = chr(92)
    folder = back.join(["scr", "st100", "model", "textures", "High", ""])
    own, far = folder + "t00_sand_BM", folder + "t00_grass_rock_NM"

    def cell(m, n, texture):
        # the same model under another cell's name, with a material file binding one texture
        tail = f"st100_{m}m{n}n"
        entries = [(texture, 0x241F5DEB, b"TEX" + bytes(1) + texture.encode())]
        for r in rows:
            name = r["name"].replace("51m52n", f"{m}m{n}n")
            if r["type_hash"] != 0x2749C8A8:
                entries.append((name, r["type_hash"], unpack_entry(shipped, r)))
        entries.append(
            (
                back.join(["scr", "st100", "model", "m50", tail]),
                0x2749C8A8,
                build_mrl([texture], [(nm, [(3, 1, BASE_SLOT)]) for nm in names]),
            )
        )
        return plain_archive(entries)

    path.write_bytes(cell(51, 52, own))
    donor = development.game / CELL.replace("51m52n", "51m53n")
    donor.write_bytes(cell(51, 53, far))
    assets = Assets(development, Artifacts(development))
    report = scenery_area(
        assets,
        development,
        {
            "cell": "51m52n",
            "base_height": 250.0,
            "edge_blend": 0,
            "ground_from": "51m53n",
            "allow_walked": True,
        },
    )
    made = {a["target"]: a for a in report["archives"]}
    raw = assets.read(made[CELL]["repacked_archive_id"], "asset_archive")[1]
    after = arc_table(raw)
    assert after[0]["name"] == far and sum(1 for r in after if r["name"] == far) == 1
    new_model = model_summary(unpack_entry(raw, next(r for r in after if r["type_hash"] == MOD_TYPE)))
    new_mrl = unpack_entry(raw, next(r for r in after if r["type_hash"] == 0x2749C8A8))
    (mesh,) = new_model["meshes"]  # the old meshes are gone; the ground is one mesh in the brought material
    bound = {
        m["name"]: [t["path"] for t in m["textures"]]
        for m in material_summary(new_mrl, new_model["materials"])["materials"]
    }
    assert mesh["material"].endswith("_n") and bound[mesh["material"]] == [far]
    assert report["ground_from"] == "51m53n" and report["loose_textures"] == []  # no area packs in this world
    with pytest.raises(ToolFailure, match="no terrain archive"):
        scenery_area(assets, development, {"cell": "51m52n", "base_height": 250.0, "ground_from": "40m40n"})


def test_far_view_adds_a_coarse_copy_of_the_ground_to_models_that_span_the_cell(development):
    from test_stage_check import archive as plain_archive

    from ddda_mcp.mod_write import refit_static_bounds
    from ddda_mcp.scenery_area import STAGE_ARCHIVE, far_view_models
    from ddda_mcp.terrain import append_ground

    open_world(development)
    shipped = (development.game / CELL).read_bytes()
    row = next(r for r in arc_table(shipped) if r["type_hash"] == MOD_TYPE)
    # a model spanning cell 50m50n stands in for the world far model
    model, _parts = append_ground(
        unpack_entry(shipped, row), [[0.0, 0.0], [0.0, 0.0]], (0.0, 0.0), 1.0, {"template": 0}
    )
    model = refit_static_bounds(model)
    back = chr(92)
    master = development.game / STAGE_ARCHIVE
    kept = [
        (r["name"], r["type_hash"], unpack_entry(master.read_bytes(), r))
        for r in arc_table(master.read_bytes())
    ]
    kept = [e for e in kept if not e[0].endswith("st100_all00")]
    master.write_bytes(
        plain_archive(kept + [(back.join(["scr", "st100", "model", "st100_all00"]), MOD_TYPE, model)])
    )
    assets = Assets(development, Artifacts(development))
    before = model_summary(model)
    made = far_view_models(assets, development, [(50, 50)], lambda x, z: 400.0)
    (entry,) = [a for a in made if a["target"] == STAGE_ARCHIVE]
    assert entry["far_view_cells"] == ["50m50n"]
    raw = assets.read(entry["repacked_archive_id"], "asset_archive")[1]
    after = model_summary(
        unpack_entry(raw, next(r for r in arc_table(raw) if r["name"].endswith("st100_all00")))
    )
    assert len(after["meshes"]) == len(before["meshes"]) + 1
    assert after["meshes"][-1]["vertices"] == 17 * 17 and after["box_max"][1] >= 250.0
    # a tower on the cell adds a column inside its shaft, reaching nearly its top
    from ddda_mcp.structures import tower_options

    tower = tower_options({"at": [4000.0, 5000.0], "height": 9000.0})
    made = far_view_models(assets, development, [(50, 50)], lambda x, z: 400.0, towers=[tower])
    (entry,) = [a for a in made if a["target"] == STAGE_ARCHIVE]
    raw = assets.read(entry["repacked_archive_id"], "asset_archive")[1]
    tall = model_summary(
        unpack_entry(raw, next(r for r in arc_table(raw) if r["name"].endswith("st100_all00")))
    )
    assert len(tall["meshes"]) == len(before["meshes"]) + 2
    assert tall["box_max"][1] == pytest.approx(400.0 + 9000.0 - 60.0, abs=1.0)
    # a cell the model does not span, or ground that is missing, adds nothing
    assert far_view_models(assets, development, [(60, 60)], lambda x, z: 400.0) == []
    assert far_view_models(assets, development, [(50, 50)], lambda x, z: None) == []


def test_grass_is_planted_in_the_grass_file_of_a_shipped_cell_beside_the_area(development):
    from test_grass import seed_grass
    from test_stage_check import archive as plain_archive

    from ddda_mcp.grass import parse_grass, tuft_positions
    from ddda_mcp.new_cells import GRASS_TYPE, cell_sub_target

    open_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "51m52n", "base_height": 250.0, "edge_blend": 0, "grass": True}
    bare = scenery_area(assets, development, spec)
    assert bare["grass"] == [{"cell": "51m52n", "host": None, "tufts": 0, "blocks": 0}]
    assert any("No grass on 51m52n" in w for w in bare["warnings"])
    sub = development.game / cell_sub_target(50, 52)  # the cell north of the area
    sub.parent.mkdir(parents=True, exist_ok=True)
    name = "scr/st100/model/grass/grass/st100_50m52n"
    sub.write_bytes(plain_archive([(name, GRASS_TYPE, seed_grass())]))
    report = scenery_area(assets, development, {**spec, "grass": {"density": 0.00004, "min_height": 200.0}})
    (row,) = report["grass"]
    assert row["host"] == "50m52n" and row["blocks"] == 9 and 3000 < row["tufts"] <= 4000
    hosted = next(a for a in report["archives"] if a["target"] == cell_sub_target(50, 52))
    assert hosted["verdict"] == "clean"
    raw = assets.read(hosted["repacked_archive_id"], "asset_archive")[1]
    grass = parse_grass(unpack_entry(raw, next(r for r in arc_table(raw) if r["type_hash"] == GRASS_TYPE)))
    assert len(grass["blocks"]) == 10
    for block in grass["blocks"][1:]:
        for _kind, x, y, z in tuft_positions(block):  # in 50m52n's coordinates: the area is one cell south
            assert 0 <= x <= 10000 and 10000 <= z <= 20000 and y == pytest.approx(250.0, abs=1.5)
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {**spec, "grass": {"height": 3}})


def test_a_landform_shapes_a_scenery_area_and_gives_towers_a_summit(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "landform": {"kind": "continent", "seed": 3, "peak": 3000},
    }
    report = scenery_area(assets, development, spec)
    form = report["landform"]
    assert form["kind"] == "continent" and form["hills"] > 20
    sx, sz = form["summit"]
    assert 20000.0 < sx < 30000.0 and 10000.0 < sz < 20000.0
    raw = assets.read(report["archives"][0]["repacked_archive_id"], "asset_archive")[1]
    top = ground_heights(development, 100, sx, sz, {}, {CELL: raw})["heights"]
    rim = ground_heights(development, 100, 20100.0, 10100.0, {}, {CELL: raw})["heights"]
    assert max(top) > 2500.0 and max(rim) == pytest.approx(250.0, abs=20.0)
    with pytest.raises(ToolFailure):  # a summit needs a landform
        scenery_area(
            assets, development, {"cell": "51m52n", "base_height": 250.0, "towers": [{"at": "summit"}]}
        )
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {"cell": "51m52n", "landform": {"kind": "moon"}})
