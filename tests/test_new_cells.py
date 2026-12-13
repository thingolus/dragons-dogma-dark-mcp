"""New open-world cells built where the registered grid has no terrain archive (synthetic data only)."""

import math

import pytest
from test_mrl import BASE_SLOT, build_mrl
from test_sculpt import MOD, SBC, archive, build_sbc, grid, open_world

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import model_summary
from ddda_mcp.new_cells import (
    border_blend,
    build_archive,
    cell_target,
    fill_gaps,
    new_world_cell,
    world_cells,
)
from ddda_mcp.sbc import model_triangles, parse_sbc
from ddda_mcp.stage_check import preflight
from ddda_mcp.terrain import surface_query

MRL, TEX = 0x2749C8A8, 0x241F5DEB


def detail_archive(config, cell):
    """Give a cell of the synthetic world a detail archive, which an arrival needs somewhere around it."""
    from ddda_mcp.new_cells import cell_sub_target

    path = config.game / cell_sub_target(int(cell[:2]), int(cell[3:5]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(archive([]))


def donor_world(config):
    """Synthetic world: cell 51m52n with a material, a texture it binds, an unrelated texture and both collision files."""
    files = open_world(config)
    raw = files["stage/stage100/split/m50/n50/st100_51m52n.arc"]
    rows = arc_table(raw)
    model = unpack_entry(
        raw, next(r for r in rows if r["name"].endswith("st100_51m52n") and r["type_hash"] == MOD)
    )
    materials = model_summary(model)["materials"]
    texture = "scr\\st100\\model\\textures\\High\\t00_rock_NM"
    mrl = build_mrl([texture], [(name, [(3, 1, BASE_SLOT)]) for name in materials])
    vertices, triangles = grid(6)
    donor = archive(
        [
            (texture, TEX, b"TEX\0bound"),
            ("scr\\st100\\model\\textures\\High\\t00_other_NM", TEX, b"TEX\0unbound"),
            ("scr\\st100\\model\\m50\\st100_51m52n", MRL, mrl),
            ("scr\\st100\\model\\m50\\st100_51m52n", MOD, model),
            ("scr\\st100\\collision\\m50\\marge\\st100h_51m52n_mrg00", SBC, build_sbc(vertices, triangles)),
            ("scr\\st100\\collision\\m50\\marge\\st100e_51m52n_mrg00", SBC, build_sbc(vertices, triangles)),
        ]
    )
    (config.game / "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc").write_bytes(donor)
    return texture


def test_world_cells_lists_scenery_cells_without_waypoints_or_layouts(development):
    from ddda_mcp.new_cells import cell_lot_target

    donor_world(development)
    listing = world_cells(development)
    assert listing["scenery_cells"] == ["51m52n", "58m58n"]
    walked = set(listing["built_cells"]) - set(listing["scenery_cells"])
    for row in listing["scenery_next_to_walked"]:
        m, n = int(row["cell"][:2]), int(row["cell"][3:5])
        steps = {"south": (-1, 0), "north": (1, 0), "west": (0, -1), "east": (0, 1)}
        assert row["walked_on"] and all(
            f"{m + steps[s][0]}m{n + steps[s][1]}n" in walked for s in row["walked_on"]
        )
    lot = development.game / cell_lot_target(51, 52)
    lot.parent.mkdir(parents=True, exist_ok=True)
    lot.write_bytes(b"ARC")
    assert world_cells(development)["scenery_cells"] == ["58m58n"]


def test_world_cells_lists_the_registered_grid_and_empty_cells_beside_land(development):
    open_world(development)  # terrain archives at 51m52n and 58m58n
    report = world_cells(development)
    assert report["registered"]["cells"] == 33 * 40 and report["built"] == 2
    touching = {c["cell"]: c["land_on"] for c in report["empty_next_to_land"]}
    assert touching["51m53n"] == ["west"] and touching["50m52n"] == ["north"] and "51m52n" not in touching
    assert len(report["grid"]) == 33 and report["grid"][72 - 51].split()[1][52 - 30] == "#"


def test_a_new_cell_is_built_from_a_donor_and_checked_as_a_new_file(development):
    texture = donor_world(development)
    assets = Assets(development, Artifacts(development))
    hill = {"x": 35000.0, "z": 15000.0, "height": 400.0, "radius": 2000.0}  # the middle of cell 51m53n
    report = new_world_cell(
        assets, development, "51m53n", "51m52n", base_height=10.0, hills=[hill], edge_blend=0
    )
    target = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m53n.arc"
    assert report["target"] == target and report["verdict"] == "clean" and report["donor_parts_missing"] == []
    data, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    names = [r["name"] for r in arc_table(raw)]
    assert names == [
        texture,
        "scr\\st100\\model\\m50\\st100_51m53n",
        "scr\\st100\\model\\m50\\st100_51m53n",
        "scr\\st100\\collision\\m50\\marge\\st100h_51m53n_mrg00",
        "scr\\st100\\collision\\m50\\marge\\st100e_51m53n_mrg00",
    ]
    model = unpack_entry(raw, arc_table(raw)[2])
    vertices, triangles, _ = model_triangles(model)
    surface = surface_query(vertices, triangles)
    assert max(surface(5000.0, 5000.0)) == pytest.approx(410.0, abs=1e-3)  # cell-local: hill centre
    assert max(surface(100.0, 100.0)) == pytest.approx(10.0, abs=1e-3)
    h = parse_sbc(unpack_entry(raw, arc_table(raw)[3]))
    assert h["triangle_count"] == 2 * 64 * 64
    ok, reports = preflight(development, assets, [(target, report["repacked_archive_id"])])
    assert ok and reports[0]["new_file"] and reports[0]["problems"] == []
    # Once a file exists at the path the candidate is no longer a new cell.
    (development.game / target).write_bytes(raw)
    ok, reports = preflight(development, assets, [(target, report["repacked_archive_id"])])
    assert not ok and "already exists" in reports[0]["problems"][0]
    with pytest.raises(ToolFailure):
        new_world_cell(assets, development, "51m53n", "51m52n", base_height=10.0)


def test_new_cells_refuse_unregistered_or_missing_cells_and_bad_hills(development):
    donor_world(development)
    assets = Assets(development, Artifacts(development))
    for cell, donor, extra in (
        ("39m52n", "51m52n", {}),  # outside the registered grid
        ("51m70n", "51m52n", {}),
        ("51m53n", "51m54n", {}),  # donor has no archive
        ("51m53n", "51m52n", {"hills": [{"x": 0.0, "z": 0.0, "height": 1.0, "radius": 0.0}]}),
        ("5153", "51m52n", {}),
    ):
        with pytest.raises(ToolFailure):
            new_world_cell(assets, development, cell, donor, base_height=0.0, **extra)


def test_without_a_base_height_the_neighbours_border_ground_is_used(development):
    donor_world(development)  # donor floor: a grid near the corner of 51m52n at height 0 and 5
    assets = Assets(development, Artifacts(development))
    with pytest.raises(ToolFailure):
        new_world_cell(assets, development, "45m45n", "51m52n")  # nothing around it


def test_border_blend_fits_joined_borders_and_ramps_open_ones():
    from ddda_mcp.new_cells import SIDE

    flat = [[100.0] * SIDE for _ in range(SIDE)]

    def ground(x, z):
        return [160.0] if x > 10000.0 else []  # only the east border has land, 60 above

    out, stats = border_blend(flat, 0.0, 0.0, 10000.0, 10000.0, 3000.0, ground)
    assert stats["joined"] == ["east"] and stats["border_points_with_ground"]["east"] == SIDE
    assert all(row[-1] == pytest.approx(160.0) for row in out)
    assert all(row[0] == pytest.approx(100.0) for row in out)  # beyond the fade
    assert out[0][-2] > 150.0  # the open south border ramps with the corner, no cliff
    assert fill_gaps([None, 2.0, None, None, 8.0, None]) == [2.0, 2.0, 4.0, 6.0, 8.0, 8.0]


def test_build_archive_round_trips_and_targets_follow_the_cell_folders():
    raw = build_archive([("a\\b", MOD, b"x" * 100, 0), ("c\\d", SBC, b"", 2)])
    rows = arc_table(raw)
    assert [r["name"] for r in rows] == ["a\\b", "c\\d"] and rows[1]["quality"] == 2
    assert unpack_entry(raw, rows[0]) == b"x" * 100
    # streams are contiguous in table order with nothing after the last, as in shipped archives
    assert rows[1]["offset"] == rows[0]["offset"] + rows[0]["packed_size"]
    assert len(raw) == rows[1]["offset"] + rows[1]["packed_size"]
    assert cell_target(48, 48) == "nativePC/rom/stage/stage100/split/m40/n40/st100_48m48n.arc"
    with pytest.raises(ToolFailure):
        build_archive([("x" * 64, MOD, b"", 0)])


def test_the_preview_shows_a_new_cell_beside_its_neighbours(development):
    from ddda_mcp.preview import stage_triangles

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    report = new_world_cell(assets, development, "51m53n", "51m52n", base_height=10.0, edge_blend=0)
    _data, stats = stage_triangles(
        development, assets, 100, "model", report["repacked_archive_id"], cell="51m52n"
    )
    assert "scr\\st100\\model\\m50\\st100_51m53n" in stats["sources"]
    assert stats["box_max"][0] == pytest.approx(40000.0)  # the new cell reaches x 30000-40000


def test_a_block_of_new_cells_shares_one_grid_and_meets_without_a_seam(development):
    from ddda_mcp.new_cells import new_world_cells

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    hill = {
        "x": 40000.0,
        "z": 15000.0,
        "height": 300.0,
        "radius": 4000.0,
    }  # on the border of 51m53n and 51m54n
    report = new_world_cells(
        assets, development, "51m53n", "51m52n", 1, 2, base_height=20.0, hills=[hill], edge_blend=0
    )
    assert [c["cell"] for c in report["cells"]] == ["51m53n", "51m54n"]
    assert all(c["verdict"] == "clean" for c in report["cells"])

    def surface(index):
        _, raw = assets.read(report["cells"][index]["repacked_archive_id"], "asset_archive")
        row = next(r for r in arc_table(raw) if r["type_hash"] == MOD)
        vertices, triangles, _ = model_triangles(unpack_entry(raw, row))
        return surface_query(vertices, triangles)

    west, east = surface(0), surface(1)
    for z in (1000.0, 5000.0, 9000.0):
        assert max(west(10000.0, z)) == pytest.approx(max(east(0.0, z)), abs=1e-3)
    assert max(west(10000.0, 5000.0)) == pytest.approx(320.0, abs=1e-3)
    ok, reports = preflight(
        development, assets, [(c["target"], c["repacked_archive_id"]) for c in report["cells"]]
    )
    assert ok and all(r["new_file"] for r in reports)
    for bad in (
        {"cells_m": 5},
        {"cells_n": 0},
        {"cell": "51m51n", "cells_n": 2},
    ):  # 51m52n inside the block has land
        args = {"cell": "51m53n", "cells_m": 1, "cells_n": 1, **bad}
        with pytest.raises(ToolFailure):
            new_world_cells(
                assets, development, args["cell"], "51m52n", args["cells_m"], args["cells_n"], base_height=0.0
            )


def test_the_preview_takes_several_candidates_for_a_block_of_new_cells(development):
    from ddda_mcp.new_cells import new_world_cells
    from ddda_mcp.preview import stage_triangles

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    report = new_world_cells(assets, development, "51m53n", "51m52n", 1, 2, base_height=10.0, edge_blend=0)
    ids = [c["repacked_archive_id"] for c in report["cells"]]
    _data, stats = stage_triangles(development, assets, 100, "model", ids, cell="51m53n")
    assert {"scr\\st100\\model\\m50\\st100_51m53n", "scr\\st100\\model\\m50\\st100_51m54n"} <= set(
        stats["sources"]
    )
    assert stats["box_max"][0] == pytest.approx(50000.0)
    with pytest.raises(ToolFailure):
        stage_triangles(development, assets, 100, "model", [ids[0], ids[0]], cell="51m53n")


def test_a_new_cell_gets_a_layout_copied_from_a_donor_onto_its_ground(development):
    from test_stage_layout import light_record, lot, target_record

    from ddda_mcp.game_parameters import parse, patch
    from ddda_mcp.new_cells import new_cell_layout

    donor_world(development)
    layout = lot([light_record(0), target_record(1)])
    layout, _ = patch(
        layout,
        [{"path": f"$/0/mPosition/{a}", "expected": 0.0, "value": v} for a, v in ((0, 2500.0), (2, 4000.0))],
    )
    donor_lot = development.game / "nativePC/rom/stage/stage100/lot/m50/st100_50m50n_lot.arc"
    from test_stage_check import archive

    donor_lot.write_bytes(archive([("scr\\st100\\etc\\st100_50m50n_e145", 0x15302EF4, layout)]))
    assets = Assets(development, Artifacts(development))
    ground = new_world_cell(assets, development, "50m51n", "51m52n", base_height=10.0, edge_blend=0)
    report = new_cell_layout(assets, development, "50m51n", "50m50n", ground["repacked_archive_id"])
    target = "nativePC/rom/stage/stage100/lot/m50/st100_50m51n_lot.arc"
    assert report["target"] == target and report["verdict"] == "clean"
    assert report["entries"][0]["entry"] == "st100_50m51n_e146"  # e145 is taken by the shipped layout
    _, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    row = arc_table(raw)[0]
    assert row["name"] == "scr\\st100\\etc\\st100_50m51n_e146"
    values = {f.path: f.value for f in parse(unpack_entry(raw, row))[1]}
    assert [values[f"$/0/mPosition/{a}"] for a in range(3)] == pytest.approx(
        [12500.0, 10.0, 4000.0], abs=1e-3
    )
    ok, reports = preflight(development, assets, [(target, report["repacked_archive_id"])])
    assert ok and reports[0]["new_file"]
    kept = new_cell_layout(
        assets, development, "50m51n", "50m50n", ground["repacked_archive_id"], keep_set_numbers=True
    )
    assert kept["entries"][0]["entry"] == "st100_50m51n_e145"
    for cell, donor, ground_id, entries in (
        ("50m52n", "50m50n", ground["repacked_archive_id"], None),  # ground built for another cell
        ("50m51n", "50m49n", ground["repacked_archive_id"], None),  # donor has no layout archive
        ("50m51n", "50m50n", ground["repacked_archive_id"], ["st100_50m50n_e999"]),
    ):
        with pytest.raises(ToolFailure):
            new_cell_layout(assets, development, cell, donor, ground_id, entries)


def test_way_rectangle_matches_the_shipped_tile_grid():
    from ddda_mcp.new_cells import way_rectangle

    x0, z0, x1, z1 = way_rectangle(70, 40)  # a shipped tile that stores exactly its rectangle
    assert (x0, z0, x1, z1) == pytest.approx((-102777.78, 190909.09, -93055.56, 200606.06), abs=0.01)


def test_a_waypoint_tile_is_generated_on_new_and_old_ground(development):
    from ddda_mcp.new_cells import cell_way_target, new_cell_waypoints, way_rectangle
    from ddda_mcp.way import parse_way

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    hill = {"x": 32000.0, "z": 15000.0, "height": 5000.0, "radius": 1500.0}  # inside tile 51m53n
    ground = new_world_cell(
        assets, development, "51m53n", "51m52n", base_height=10.0, hills=[hill], edge_blend=0
    )
    ids = [ground["repacked_archive_id"]]
    report = new_cell_waypoints(
        assets,
        development,
        "51m53n",
        ids,
        spacing=1000.0,
        minimap=False,
    )
    assert report["target"] == cell_way_target(51, 53) and report["verdict"] == "clean"
    _, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    row = arc_table(raw)[0]
    assert row["name"] == "scr\\st100\\etc\\st100h_51m53n_mrg00"
    way = parse_way(unpack_entry(raw, row))
    x0, z0, x1, z1 = way_rectangle(51, 53)
    assert way["bounds"][0][0] == pytest.approx(x0) and way["bounds"][1][2] == pytest.approx(z1)
    assert len(way["nodes"]) == report["nodes"] > 0
    for node in way["nodes"]:
        x, y, z = node["position"]
        assert x0 < x < x1 and z0 < z < z1
        if 30000.0 < x < 40000.0 and math.hypot(x - 32000.0, z - 15000.0) > 1500.0:
            assert y == pytest.approx(10.0, abs=1e-3)  # on the new cell's flat ground
    steep = new_cell_waypoints(
        assets,
        development,
        "51m53n",
        ids,
        spacing=1000.0,
        max_slope=0.1,
        minimap=False,
    )
    assert steep["links"] < report["links"]
    ok, reports = preflight(development, assets, [(report["target"], report["repacked_archive_id"])])
    assert ok and reports[0]["new_file"]
    for cell, ids in (("45m45n", []), ("39m53n", []), ("51m53n", ["0" * 32])):
        with pytest.raises((ToolFailure, KeyError, OSError)):
            new_cell_waypoints(assets, development, cell, ids)


def test_a_corner_held_by_one_border_does_not_put_a_step_along_the_other():
    from ddda_mcp.new_cells import SIDE

    flat = [[100.0] * SIDE for _ in range(SIDE)]

    def ground(x, z):
        if x < 0.0:
            return [400.0]  # land all along the west border, 300 higher
        if z < 0.0 and x > 5000.0:
            return [100.0]  # land only on the east half of the south border, level
        return []

    out, stats = border_blend(flat, 0.0, 0.0, 10000.0, 10000.0, 3000.0, ground)
    assert stats["joined"] == ["south", "west"]
    assert all(row[0] == pytest.approx(400.0) for row in out)
    for r in range(SIDE):  # no cliff between the border column and the next
        assert abs(out[r][1] - out[r][0]) < 40.0


def test_new_cells_take_their_own_m_as_collision_group_and_shipped_archive_layout(development):
    donor_world(development)
    assets = Assets(development, Artifacts(development))
    report = new_world_cell(assets, development, "50m52n", "51m52n", base_height=10.0, edge_blend=0)
    _, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    assert min(r["offset"] for r in rows) == 0x8000
    for row in rows:
        if row["type_hash"] == SBC:
            assert {p["group"] for p in parse_sbc(unpack_entry(raw, row))["parts"]} == {50}


def test_the_preview_shows_new_land_with_no_installed_cell_beside_it(development):
    from ddda_mcp.preview import stage_triangles

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    report = new_world_cell(assets, development, "45m45n", "51m52n", base_height=10.0, edge_blend=0)
    _data, stats = stage_triangles(
        development, assets, 100, "model", report["repacked_archive_id"], cell="45m45n"
    )
    assert stats["sources"] == ["scr\\st100\\model\\m40\\st100_45m45n"]
    with pytest.raises(ToolFailure):
        stage_triangles(development, assets, 100, "model", None, cell="45m45n")


def test_a_trial_profile_adds_a_new_cell_and_restore_removes_it_and_its_folders(development, monkeypatch):
    from ddda_mcp.mods import Mods

    monkeypatch.setattr("ddda_mcp.mods.require_closed", lambda: None)
    donor_world(development)
    assets = Assets(development, Artifacts(development))
    report = new_world_cell(assets, development, "70m65n", "51m52n", base_height=10.0, edge_blend=0)
    target = development.game / report["target"]
    folder = development.game / "nativePC/rom/stage/stage100/split/m70"
    assert not folder.exists()
    mods = Mods(development, assets.artifacts, assets)
    mod = mods.register("new cell", [{"target": report["target"], "asset_id": report["repacked_archive_id"]}])
    profile = mods.compose("new cell", [mod["artifact_id"]])
    mods.apply(profile["artifact_id"])
    assert target.is_file()
    assert mods.restore()["verified"]
    assert not target.exists() and not folder.exists()
    assert (development.game / "nativePC/rom/stage/stage100/split").is_dir()  # shipped folders stay


def test_preflight_reports_a_replacement_for_a_missing_file_instead_of_failing(development):
    donor_world(development)
    assets = Assets(development, Artifacts(development))
    installed = development.game / "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
    archive_id = assets.open(installed.relative_to(development.game).as_posix())["artifact_id"]
    installed.unlink()
    ok, reports = preflight(
        development, assets, [("nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc", archive_id)]
    )
    assert not ok and reports[0]["problems"] == ["no installed archive at this path to replace"]


def test_new_land_builds_cells_layout_and_waypoints_within_the_trial_limit(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.new_cells import new_land, way_tiles_over

    donor_world(development)
    layout = lot([light_record(0)])
    (development.game / "nativePC/rom/stage/stage100/lot/m50/st100_50m50n_lot.arc").write_bytes(
        archive([("scr/st100/etc/st100_50m50n_e145", 0x15302EF4, layout)])
    )
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "50m51n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "layout_donor": "50m50n",
        "waypoints": True,
        "minimap": False,
    }
    report = new_land(assets, development, spec)
    tiles = way_tiles_over(50, 51, 1, 1)
    assert (50, 51) in tiles and len(tiles) <= 4
    assert report["layout"]["verdict"] == "clean" and report["waypoints"]
    assert len(report["archives"]) == 1 + 1 + len(report["collision_hosts"]) + len(report["waypoints"]) <= 16
    assert {t["cell"] for t in report["waypoints"]} | {t["tile"] for t in report["left_out"]} == {
        f"{m}m{n}n" for m, n in tiles
    }
    ok, _ = preflight(
        development, assets, [(a["target"], a["repacked_archive_id"]) for a in report["archives"]]
    )
    assert ok


def minimap_template_archive(config):
    """A shipped-style waypoint archive holding a 256 by 256 BC1 minimap tile (synthetic)."""
    import struct

    from test_stage_check import archive

    header = struct.pack(
        "<4s4I", b"TEX\0", 0x20000099, 1 + (256 << 6) + (256 << 19), 1 + (20 << 8) + (1 << 16), 20
    )
    texture = header + b"\0" * (256 * 256 // 2)
    path = config.game / "nativePC/rom/stage/stage100/split_way/m50/n50/st100_58m58n_way.arc"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(archive([("id\\minimap\\st100\\mm100_1829_ID", 0x241F5DEB, texture)]))


def shipped_minimap_tile(config, m, n, extra=()):
    """A shipped waypoint archive for cell m, n holding its 256 by 256 BC1 minimap tile (synthetic)."""
    import struct

    from test_stage_check import archive

    from ddda_mcp.new_cells import cell_way_target, minimap_number

    header = struct.pack(
        "<4s4I", b"TEX\0", 0x20000099, 1 + (256 << 6) + (256 << 19), 1 + (20 << 8) + (1 << 16), 20
    )
    texture = header + b"\0" * (256 * 256 // 2)
    path = config.game / cell_way_target(m, n)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = f"id\\minimap\\st100\\mm100_{minimap_number(m, n):04d}_ID"
    path.write_bytes(archive([*extra, (name, 0x241F5DEB, texture)]))
    return name


def test_the_shipped_minimap_tile_of_an_empty_cell_is_redrawn_from_the_new_ground(development):
    from ddda_mcp.new_cells import cell_way_target, minimap_cells, new_cell_minimap
    from ddda_mcp.stage_check import preflight
    from ddda_mcp.textures import decode

    donor_world(development)
    other = ("scr\\st100\\etc\\note", 0x12345678, b"kept as stored")
    name = shipped_minimap_tile(development, 51, 53, [other])
    assets = Assets(development, Artifacts(development))
    assert minimap_cells(development) == ["51m53n"]  # no terrain there, and a shipped tile
    hill = {"x": 32000.0, "z": 15000.0, "height": 5000.0, "radius": 1500.0}
    ground = new_world_cell(
        assets, development, "51m53n", "51m52n", base_height=10.0, hills=[hill], edge_blend=0
    )
    report = new_cell_minimap(assets, development, "51m53n", [ground["repacked_archive_id"]])
    assert report["target"] == cell_way_target(51, 53) and report["minimap"]["entry"] == name
    _, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    assert [r["name"] for r in rows] == [other[0], name]
    assert unpack_entry(raw, rows[0]) == other[2]
    w, h, rgba = decode(unpack_entry(raw, rows[1]))
    assert (w, h) == (256, 256)

    def pixel(u, v):  # u along x, v along z; row 0 is the cell's smallest z
        return rgba[4 * (int(v * 255) * 256 + int(u * 255))]

    assert pixel(0.2 + 0.1, 0.5) == 0  # the hill's steep flank
    assert pixel(0.9, 0.1) == 255 and pixel(0.9, 0.9) == 255  # flat new ground
    assert 0.5 < report["minimap"]["walkable_share"] < 1.0
    ok, _ = preflight(development, assets, [(report["target"], report["repacked_archive_id"])])
    assert ok
    with pytest.raises(ToolFailure):  # 51m54n ships no tile, and an added one stays black in game
        new_cell_minimap(assets, development, "51m54n", [ground["repacked_archive_id"]])


def test_new_land_redraws_the_minimap_where_the_game_ships_a_tile(development):
    from ddda_mcp.new_cells import cell_way_target, new_land

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "51m53n", "donor_cell": "51m52n", "base_height": 10.0, "edge_blend": 0}
    without = new_land(assets, development, spec)
    assert without["minimap"]["drawn"] == [] and without["minimap"]["not_shown"] == ["51m53n"]
    assert cell_way_target(51, 53) not in [a["target"] for a in without["archives"]]
    shipped_minimap_tile(development, 51, 53)
    report = new_land(assets, development, spec)
    assert report["minimap"]["drawn"] == ["51m53n"] and report["minimap"]["not_shown"] == []
    tile = next(a for a in report["archives"] if a["target"] == cell_way_target(51, 53))
    assert tile["minimap"]["walkable_share"] > 0.9
    assert new_land(assets, development, {**spec, "minimap": False})["minimap"]["drawn"] == []


def test_new_waypoint_tiles_carry_a_minimap_drawn_from_the_ground_slope(development):
    from ddda_mcp.new_cells import minimap_number, new_cell_waypoints
    from ddda_mcp.textures import decode

    donor_world(development)
    minimap_template_archive(development)
    assets = Assets(development, Artifacts(development))
    hill = {"x": 32000.0, "z": 15000.0, "height": 5000.0, "radius": 1500.0}
    ground = new_world_cell(
        assets, development, "51m53n", "51m52n", base_height=10.0, hills=[hill], edge_blend=0
    )
    report = new_cell_waypoints(
        assets, development, "51m53n", [ground["repacked_archive_id"]], spacing=1000.0
    )
    assert minimap_number(51, 53) == 1124 and report["minimap"]["entry"].endswith("mm100_1124_ID")
    _, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    row = next(r for r in arc_table(raw) if r["name"].endswith("mm100_1124_ID"))
    w, h, rgba = decode(unpack_entry(raw, row))
    assert (w, h) == (256, 256)

    def pixel(u, v):  # u east, v north; row 0 is the south edge of the terrain cell
        return rgba[4 * (int(v * 255) * 256 + int(u * 255))]

    assert pixel(0.2 + 0.1, 0.5) == 0  # the hill's steep flank
    assert pixel(0.9, 0.1) == 255 and pixel(0.9, 0.9) == 255  # flat new ground
    assert 0.5 < report["minimap"]["walkable_share"] < 1.0


def test_linking_joins_new_tiles_to_each_other_and_extends_shipped_neighbours(development):
    from ddda_mcp.new_cells import cell_way_target, link_waypoint_tiles, new_cell_waypoints
    from ddda_mcp.way import parse_way

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    cells = new_world_cells_for(assets, development)
    ids = [c["repacked_archive_id"] for c in cells]
    a = new_cell_waypoints(assets, development, "51m54n", ids, spacing=1000.0, minimap=False)
    b = new_cell_waypoints(assets, development, "51m55n", ids, spacing=1000.0, minimap=False)
    report = link_waypoint_tiles(
        assets,
        development,
        [a["repacked_archive_id"], b["repacked_archive_id"]],
        reach=1500.0,
        ground_archive_ids=ids,
        spacing=1000.0,
    )
    pairs = {tuple(x["tiles"]): x["links"] for x in report["links"]}
    assert pairs[("51m54n", "51m55n")] > 0
    tiles = {}
    for arch in report["archives"]:
        _, raw = assets.read(arch["repacked_archive_id"], "asset_archive")
        row = next(r for r in arc_table(raw) if r["type_hash"] == 0x5F36B659)
        tiles[arch["cell"]] = parse_way(unpack_entry(raw, row))
    tag = (0 + 1) * 3 + (1 + 1)  # 51m54n -> 51m55n: dm 0, dn +1
    back = (0 + 1) * 3 + (-1 + 1)
    for i, node in enumerate(tiles["51m54n"]["nodes"]):
        for index, t in node["refs"]:
            if t == tag:
                assert (i, back) in [tuple(r) for r in tiles["51m55n"]["nodes"][index]["refs"]]
    # The shipped tile 50m50n is not next to these tiles; nothing shipped changes.
    assert report["shipped_tiles_changed"] == [] and all(not x["shipped"] for x in report["archives"])
    assert cell_way_target(51, 54) in [x["target"] for x in report["archives"]]
    ok, _ = preflight(
        development, assets, [(x["target"], x["repacked_archive_id"]) for x in report["archives"]]
    )
    assert ok


def new_world_cells_for(assets, config):
    from ddda_mcp.new_cells import new_world_cells

    return new_world_cells(assets, config, "51m53n", "51m52n", 1, 3, base_height=10.0, edge_blend=0)["cells"]


def test_new_land_puts_layouts_on_any_new_cell_and_refuses_others(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.new_cells import new_land

    donor_world(development)
    (development.game / "nativePC/rom/stage/stage100/lot/m50/st100_50m50n_lot.arc").write_bytes(
        archive([("scr/st100/etc/st100_50m50n_e145", 0x15302EF4, lot([light_record(0)]))])
    )
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "50m51n", "donor_cell": "51m52n", "cells_n": 2, "base_height": 10.0, "edge_blend": 0}
    report = new_land(assets, development, {**spec, "layouts": [{"cell": "50m52n", "donor": "50m50n"}]})
    assert [item["cell"] for item in report["layouts"]] == ["50m52n"]
    assert report["layouts"][0]["target"].endswith("st100_50m52n_lot.arc")
    for layouts in (
        [{"cell": "51m53n", "donor": "50m50n"}],
        [{"cell": "50m52n", "donor": "50m50n"}] * 2,
        ["x"],
    ):
        with pytest.raises(ToolFailure):
            new_land(assets, development, {**spec, "layouts": layouts})


def test_a_new_cell_gets_a_donor_cells_objects_moved_onto_its_ground(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.game_parameters import parse, patch
    from ddda_mcp.new_cells import GRASS_TYPE, cell_sub_target, new_cell_props, new_land

    donor_world(development)
    layout, _ = patch(
        lot([light_record(0)]),
        [
            {"path": f"$/0/mPosition/{a}", "expected": 0.0, "value": v}
            for a, v in ((0, 2500.0), (1, 40.0), (2, 4000.0))
        ],
    )
    sub = development.game / cell_sub_target(50, 50)
    sub.parent.mkdir(parents=True, exist_ok=True)
    sub.write_bytes(
        archive(
            [
                ("scr/st100/etc/st100_50m50n_p00", 0x15302EF4, layout),
                ("scr/st100/etc/st100_50m50n_e01", 0x15302EF4, layout),
                ("scr/st100/model/grass/grass/st100_50m50n", GRASS_TYPE, b"PGRS"),
                ("rom/om/f01/om0511", 0x73850D05, b"ARCS" + bytes(52)),
            ]
        )
    )
    assets = Assets(development, Artifacts(development))
    ground = new_world_cell(assets, development, "50m51n", "51m52n", base_height=10.0, edge_blend=0)
    report = new_cell_props(assets, development, "50m51n", "50m50n", ground["repacked_archive_id"])
    assert report["target"] == cell_sub_target(50, 51) and report["verdict"] == "clean"
    assert [x["entry"] for x in report["layouts"]] == ["st100_50m51n_p00"]  # e01 is not a chosen letter
    assert report["resources"] == 1 and {x["reason"] for x in report["left_out"]} == {
        "grass (format not decoded)",
        "layout not chosen",
    }
    _, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    row = next(r for r in arc_table(raw) if r["name"].endswith("_p00"))
    values = {f.path: f.value for f in parse(unpack_entry(raw, row))[1]}
    # Moved one cell east; no donor ground under it, so it stands on the new ground plus nothing.
    assert [values[f"$/0/mPosition/{a}"] for a in range(3)] == pytest.approx(
        [12500.0, 10.0, 4000.0], abs=1e-3
    )
    ok, reports = preflight(development, assets, [(report["target"], report["repacked_archive_id"])])
    assert ok and reports[0]["new_file"]
    both = new_cell_props(assets, development, "50m51n", "50m50n", ground["repacked_archive_id"], ("p", "e"))
    assert len(both["layouts"]) == 2
    for args in (
        ("50m51n", "50m49n", ground["repacked_archive_id"]),
        ("50m52n", "50m50n", ground["repacked_archive_id"]),
    ):
        with pytest.raises(ToolFailure):
            new_cell_props(assets, development, *args)
    with pytest.raises(ToolFailure):
        new_cell_props(assets, development, "50m51n", "50m50n", ground["repacked_archive_id"], ("x",))
    land = new_land(
        assets,
        development,
        {
            "cell": "50m51n",
            "donor_cell": "51m52n",
            "base_height": 10.0,
            "edge_blend": 0,
            "props": [{"cell": "50m51n", "donor": "50m50n"}],
        },
    )
    assert (
        land["props"][0]["target"] == cell_sub_target(50, 51) and len(land["archives"]) == 3
    )  # cell, host, props


def test_linked_tiles_are_not_linked_twice_and_reach_follows_spacing(development):
    from ddda_mcp.new_cells import link_waypoint_tiles, new_cell_waypoints

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    ids = [c["repacked_archive_id"] for c in new_world_cells_for(assets, development)]
    a = new_cell_waypoints(assets, development, "51m54n", ids, spacing=1000.0, minimap=False)
    b = new_cell_waypoints(assets, development, "51m55n", ids, spacing=1000.0, minimap=False)
    tiles = [a["repacked_archive_id"], b["repacked_archive_id"]]
    report = link_waypoint_tiles(
        assets, development, tiles, ground_archive_ids=ids, spacing=1000.0
    )  # reach from spacing
    assert report["links"] and all(x["links"] > 0 for x in report["links"])
    again = [x["repacked_archive_id"] for x in report["archives"]]
    with pytest.raises(ToolFailure):
        link_waypoint_tiles(assets, development, again, ground_archive_ids=ids, spacing=1000.0)
    with pytest.raises(ToolFailure):
        link_waypoint_tiles(assets, development, [])


def test_new_land_reports_shipped_archives_that_hold_only_a_minimap(development):
    from test_stage_check import archive

    from ddda_mcp.new_cells import cell_way_target, new_land

    donor_world(development)
    path = development.game / cell_way_target(51, 54)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(archive([("id/minimap/st100/mm100_1125_ID", 0x241F5DEB, b"TEX")]))
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m53n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "waypoints": True,
        "minimap": False,
        "spacing": 1000.0,
    }
    report = new_land(assets, development, spec)
    reasons = {x["tile"]: x["reason"] for x in report["left_out"]}
    assert "only a minimap" in reasons["51m54n"]
    assert "51m54n" not in report["shipped_tiles"]


def test_ambience_brings_the_donors_regional_sounds_but_nothing_named_after_it(development):
    from test_stage_check import archive

    donor_world(development)
    path = development.game / "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
    raw = path.read_bytes()
    extra = [
        ("sound/se/stage/st100/f05_01/bg_st100_f05_01", 0x2D12E086, b"DNRS" + bytes(12)),
        ("sound/se/stage/st100/x/bg_st100_51m52n", 0x2D12E086, b"DNRS" + bytes(12)),
    ]
    path.write_bytes(
        archive([(r["name"], r["type_hash"], unpack_entry(raw, r)) for r in arc_table(raw)] + extra)
    )
    assets = Assets(development, Artifacts(development))
    plain = new_world_cell(assets, development, "51m53n", "51m52n", base_height=10.0, edge_blend=0)
    loud = new_world_cell(
        assets, development, "51m53n", "51m52n", base_height=10.0, edge_blend=0, ambience=True
    )
    assert plain["ambience_entries"] == 0 and loud["ambience_entries"] == 1
    _, packed = assets.read(loud["repacked_archive_id"], "asset_archive")
    names = [r["name"] for r in arc_table(packed)]
    assert "sound/se/stage/st100/f05_01/bg_st100_f05_01" in names and not any(
        "bg_st100_51m52n" in n for n in names
    )
    assert loud["verdict"] == "clean"


def test_candidate_points_lists_layout_records_and_waypoint_nodes(development):
    from ddda_mcp.new_cells import new_cell_waypoints
    from ddda_mcp.preview import candidate_points

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    ground = new_world_cell(assets, development, "51m53n", "51m52n", base_height=10.0, edge_blend=0)
    tile = new_cell_waypoints(
        assets, development, "51m53n", [ground["repacked_archive_id"]], spacing=1000.0, minimap=False
    )
    points = candidate_points(assets, [ground["repacked_archive_id"], tile["repacked_archive_id"]])
    assert len(points) == tile["nodes"] and {p["group"] for p in points} == {"waypoint"}
    with pytest.raises(ToolFailure):
        candidate_points(assets, [])


def test_new_land_can_name_its_block(development):
    from test_place_areas import NAMES, spn
    from test_stage_check import archive
    from test_workbench import labelled_gmd

    from ddda_mcp.new_cells import new_land
    from ddda_mcp.place_areas import SPN_TYPE

    donor_world(development)
    rom = development.game / "nativePC/rom"
    master = rom / "stage/stage100/stage100.arc"
    raw = master.read_bytes()
    master.write_bytes(
        archive(
            [(r["name"], r["type_hash"], unpack_entry(raw, r)) for r in arc_table(raw)]
            + [("scr/st100/etc/st100", SPN_TYPE, spn())]
        )
    )
    labels = [(n, f"map_list_area{n}") for n in range(len(NAMES))]
    (rom / "bbsrpg_core.arc").write_bytes(
        archive([("id/DDN/message/common/map_placelist_eng", 0x242BB29A, labelled_gmd(NAMES, labels))])
    )
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m53n",
        "donor_cell": "51m52n",
        "cells_n": 2,
        "base_height": 10.0,
        "edge_blend": 0,
        "name": "New Hills",
    }
    report = new_land(assets, development, spec)
    after = report["name"]["area"]["after"]
    assert report["name"]["slot"] == 3 and after["position"] == pytest.approx([40000.0, 10.0, 15000.0])
    assert after["radius"] == pytest.approx(0.55 * 20000.0)
    assert {a["target"] for a in report["archives"]} >= {
        "nativePC/rom/bbsrpg_core.arc",
        "nativePC/rom/stage/stage100/stage100.arc",
    }


def test_terrain_in_two_materials_splits_by_slope_without_a_crack():
    from test_mod_write import QUAD, TRIANGLES, donor_mod

    from ddda_mcp.mod_mesh import parse_mod
    from ddda_mcp.mod_write import (
        append_static_mesh,
        encode_vertex,
        static_mod_from_geometry,
        writable_format,
    )
    from ddda_mcp.terrain import terrain_model_layers

    donor = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    fmt = writable_format(donor, 0)
    records = [encode_vertex(p, (0.0, 1.0, 0.0), (0.0, 0.0), vertex_format=fmt) for p in QUAD]
    donor = append_static_mesh(donor, records, TRIANGLES, 0)  # a second writable mesh to use as the steep one
    heights = [[0.0, 0.0, 0.0, 0.0, 0.0] for _ in range(5)]
    heights[2][2] = 3000.0  # one steep spike in a 1000-unit grid
    model, stats = terrain_model_layers(donor, heights, 1000.0, 1000.0, (0.0, 0.0), 1.0, 0, 1, 0.6)
    assert parse_mod(model)["mesh_count"] == 2
    assert stats["steep_triangles"] == 6 and stats["gentle_triangles"] == 26  # the six around the spike
    vertices, triangles, _ = model_triangles(model)
    surface = surface_query(vertices, triangles)
    assert max(surface(500.0, 500.0)) == pytest.approx(3000.0, abs=1e-3)
    assert max(surface(100.0, 900.0)) == pytest.approx(0.0, abs=1e-3)
    flat, flat_stats = terrain_model_layers(
        donor, [[0.0] * 3] * 3, 1000.0, 1000.0, (0.0, 0.0), 1.0, 0, 1, 0.6
    )
    assert parse_mod(flat)["mesh_count"] == 1 and flat_stats["steep_triangles"] == 0
    with pytest.raises(ToolFailure):
        terrain_model_layers(donor, heights, 1000.0, 1000.0, (0.0, 0.0), 1.0, 0, 1, 0.0)


def test_auto_materials_fall_back_to_one_when_the_donor_has_no_grass_and_rock(development):
    from ddda_mcp.new_cells import new_world_cells

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    report = new_world_cells(
        assets, development, "51m53n", "51m52n", base_height=10.0, edge_blend=0, materials="auto"
    )
    assert "one material" in report["materials"]
    with pytest.raises(ToolFailure):
        new_world_cells(
            assets,
            development,
            "51m53n",
            "51m52n",
            base_height=10.0,
            edge_blend=0,
            materials={"gentle": 9, "steep": 0},
        )


def test_positions_are_found_in_both_fields_and_the_direct_writer_is_allowlisted():
    from test_stage_layout import light_record, lot

    from ddda_mcp.game_parameters import parse
    from ddda_mcp.new_cells import patch_positions, record_positions

    values = {"$/0/mPosition/0": 1.0, "$/0/mPosition/1": 2.0, "$/0/mPosition/2": 3.0}
    values.update({"$/1/target/mPos/0": 4.0, "$/1/target/mPos/1": 5.0, "$/1/target/mPos/2": 6.0})
    assert record_positions(values, 0) == [("mPosition", [1.0, 2.0, 3.0])]
    assert record_positions(values, 1) == [("target/mPos", [4.0, 5.0, 6.0])]
    raw = lot([light_record(0)])
    moved = patch_positions(raw, [{"path": "$/0/mPosition/0", "expected": 0.0, "value": 250.0}])
    assert {f.path: f.value for f in parse(moved)[1]}["$/0/mPosition/0"] == 250.0
    with pytest.raises(ToolFailure):  # no such target field in this layout
        patch_positions(raw, [{"path": "$/0/target/mPos/0", "expected": 0.0, "value": 1.0}])


def test_new_land_refuses_more_archives_than_one_candidate_holds(development):
    from ddda_mcp.new_cells import MAX_TRIAL_ARCHIVES, new_land

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "60m40n",
        "donor_cell": "51m52n",
        "cells_m": 4,
        "cells_n": 4,
        "base_height": 0.0,
        "edge_blend": 0,
    }
    props = [{"cell": f"{m}m{n}n", "donor": "50m50n"} for m in range(60, 64) for n in range(40, 44)]
    with pytest.raises(ToolFailure) as caught:
        new_land(assets, development, {**spec, "props": props, "name": "x"})
    assert "at most 32" in str(caught.value) and MAX_TRIAL_ARCHIVES == 32


def test_a_second_name_continues_from_the_first_and_languages_are_checked(development):
    from test_place_areas import NAMES, spn
    from test_stage_check import archive
    from test_workbench import labelled_gmd

    from ddda_mcp.place_areas import SPN_TYPE, name_place

    donor_world(development)
    rom = development.game / "nativePC/rom"
    master = rom / "stage/stage100/stage100.arc"
    raw = master.read_bytes()
    master.write_bytes(
        archive(
            [(r["name"], r["type_hash"], unpack_entry(raw, r)) for r in arc_table(raw)]
            + [("scr/st100/etc/st100", SPN_TYPE, spn())]
        )
    )
    names = NAMES + ["  "]
    labels = [(n, f"map_list_area{n}") for n in range(len(names))]
    (rom / "bbsrpg_core.arc").write_bytes(
        archive([("id/DDN/message/common/map_placelist_eng", 0x242BB29A, labelled_gmd(names, labels))])
    )
    assets = Assets(development, Artifacts(development))
    first = name_place(assets, development, 100, "First Hills", [0.0, 0.0, 0.0], 1000.0)
    bases = [(a["target"], a["repacked_archive_id"]) for a in first["archives"]]
    second = name_place(
        assets, development, 100, "Second Hills", [5000.0, 0.0, 0.0], 1000.0, base_archives=bases
    )
    assert (first["slot"], second["slot"]) == (3, 5)
    assert second["area"]["record"] == first["area"]["record"] + 1  # the place-area file has both
    with pytest.raises(ToolFailure):
        name_place(assets, development, 100, "Third", [0.0, 0.0, 0.0], 1000.0, texts={"french": "Troisième"})


def test_default_reach_stays_within_its_limit_for_wide_spacing(development):
    from ddda_mcp.new_cells import link_waypoint_tiles, new_cell_waypoints

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    ids = [c["repacked_archive_id"] for c in new_world_cells_for(assets, development)]
    tiles = [
        new_cell_waypoints(assets, development, c, ids, spacing=1900.0, minimap=False)["repacked_archive_id"]
        for c in ("51m54n", "51m55n")
    ]
    report = link_waypoint_tiles(assets, development, tiles, ground_archive_ids=ids, spacing=1900.0)
    assert report["archives"]


def test_shape_from_copies_another_cells_terrain_shifted_to_the_base_height(development):
    from test_mod_write import donor_mod
    from test_stage_check import archive

    from ddda_mcp.new_cells import block_heights, cell_target
    from ddda_mcp.terrain import terrain_model

    donor_world(development)
    slope = [[100.0 + 20.0 * c for c in range(9)] for _r in range(9)]  # rises eastwards, 100 to 260
    model, _ = terrain_model(donor_mod(), slope, 10000.0, 10000.0, (0.0, 0.0), 1.0)
    path = development.game / cell_target(52, 52)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(archive([("scr/st100/model/m50/st100_52m52n", MOD, model)]))
    grid, stats = block_heights(development, 52, 54, base_height=1000.0, edge_blend=0, shape_from="52m52n")
    assert stats["shape"]["from"] == "52m52n" and stats["shape"]["points_without_ground"] == 0
    assert grid[10][-1] - grid[10][0] == pytest.approx(160.0, abs=1e-3)  # the same rise across the cell
    assert sorted(v for row in grid for v in row)[len(grid) * len(grid[0]) // 2] == pytest.approx(
        1000.0, abs=3.0
    )
    with pytest.raises(ToolFailure):
        block_heights(
            development, 52, 54, base_height=1000.0, edge_blend=0, shape_from="60m60n"
        )  # no land there


def test_two_material_terrain_fits_its_box_and_group_spheres_to_the_new_ground():
    import math
    import struct

    from test_mod_write import QUAD, TRIANGLES, donor_mod

    from ddda_mcp.mod_mesh import mesh_positions, parse_mod
    from ddda_mcp.mod_write import (
        append_static_mesh,
        encode_vertex,
        static_mod_from_geometry,
        writable_format,
    )
    from ddda_mcp.terrain import terrain_model_layers

    donor = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    fmt = writable_format(donor, 0)
    donor = append_static_mesh(
        donor, [encode_vertex(p, (0.0, 1.0, 0.0), (0.0, 0.0), vertex_format=fmt) for p in QUAD], TRIANGLES, 0
    )
    heights = [[50000.0] * 5 for _ in range(5)]
    heights[2][2] = 53000.0  # far above the donor's box
    model, _ = terrain_model_layers(donor, heights, 1000.0, 1000.0, (0.0, 0.0), 1.0, 0, 1, 0.6)
    parsed = parse_mod(model)
    points = [p for mesh in parsed["meshes"] for p in mesh_positions(model, parsed, mesh).values()]
    lo = struct.unpack_from("<3f", model, 0x50)
    hi = struct.unpack_from("<3f", model, 0x60)
    for k in range(3):
        assert lo[k] == pytest.approx(min(p[k] for p in points), abs=1e-2)
        assert hi[k] == pytest.approx(max(p[k] for p in points), abs=1e-2)
    groups_off, materials_off = struct.unpack_from("<2I", model, 0x28)
    used = {mesh["group"] for mesh in parsed["meshes"]}
    for index in range((materials_off - groups_off) // 32):
        group = struct.unpack_from("<I", model, groups_off + 32 * index)[0]
        if group in used:
            *centre, radius = struct.unpack_from("<4f", model, groups_off + 32 * index + 16)
            assert all(math.dist(centre, p) <= radius + 1e-2 for p in points)


def test_one_new_land_run_never_gives_two_entries_the_same_set_number(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.new_cells import new_land

    donor_world(development)
    (development.game / "nativePC/rom/stage/stage100/lot/m50/st100_50m50n_lot.arc").write_bytes(
        archive([("scr/st100/etc/st100_50m50n_e145", 0x15302EF4, lot([light_record(0)]))])
    )
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "50m51n", "donor_cell": "51m52n", "cells_n": 2, "base_height": 10.0, "edge_blend": 0}
    report = new_land(
        assets,
        development,
        {**spec, "layouts": [{"cell": "50m51n", "donor": "50m50n"}, {"cell": "50m52n", "donor": "50m50n"}]},
    )
    entries = [e["entry"].rsplit("_", 1)[-1] for item in report["layouts"] for e in item["entries"]]
    assert entries == ["e146", "e147"]


def test_new_land_draws_its_cells_on_the_world_map(development):
    from test_png_import import gradient, tex
    from test_stage_check import archive

    from ddda_mcp.map_tiles import KNOWN_CALIBRATIONS
    from ddda_mcp.new_cells import new_land
    from ddda_mcp.textures import decode, from_image

    scale, x0, z0 = KNOWN_CALIBRATIONS[100]
    assert scale == pytest.approx(117.1875) and (x0, z0) == (-320000.0, -140000.0)
    donor_world(development)
    # Cell 51m53n spans x 30000-40000, z 10000-20000: tile column (30000 + 320000) // 60000 = 5, row 2.
    folder = development.game / "nativePC/rom/map/st100"
    folder.mkdir(parents=True)
    texture = from_image(tex(512, 512, 1), 512, 512, gradient(512, 512))
    (folder / "map100_0205_ID.arc").write_bytes(
        archive([("id/map/st100/map100_0205_ID", 0x241F5DEB, texture)])
    )
    (folder / "map100_0201_ID.arc").write_bytes(
        archive([("id/map/st100/map100_0201_ID", 0x241F5DEB, texture)])
    )
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m53n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "map": True,
        "hills": [{"x": 35000.0, "z": 15000.0, "height": 2000.0, "radius": 3000.0}],
    }
    report = new_land(assets, development, spec)
    assert [t["tile"] for t in report["map_tiles"]] == [[2, 5]]  # the far tile is left alone
    _, raw = assets.read(report["map_tiles"][0]["repacked_archive_id"], "asset_archive")
    _w, _h, after = decode(unpack_entry(raw, arc_table(raw)[0]))
    _w, _h, before = decode(texture)
    # The hill's centre: map pixel ((35000 - x0) / scale - 5 * 512, (15000 - z0) / scale - 2 * 512).
    px, py = int((35000 - x0) / scale) - 5 * 512, int((15000 - z0) / scale) - 2 * 512
    i = 4 * (py * 512 + px)
    assert after[i : i + 3] != before[i : i + 3]
    assert report["map_tiles"][0]["verdict"] == "clean"


def test_the_scene_cache_rereads_an_archive_that_changed(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.game_parameters import patch
    from ddda_mcp.stage_scene import build_scene

    open_world(development)
    first = build_scene(development, 100)
    assert (development.cache / "scene" / "stage100.json").is_file()
    again = build_scene(development, 100)
    assert again["placements"] == first["placements"]
    moved, _ = patch(lot([light_record(0)]), [{"path": "$/0/mPosition/0", "expected": 0.0, "value": 1234.0}])
    path = development.game / "nativePC/rom/stage/stage100/lot/m50/st100_50m50n_lot.arc"
    path.write_bytes(
        archive(
            [
                ("scr/st100/etc/st100_50m50n_e145", 0x15302EF4, moved),
                ("scr/st100/etc/pad", 0x15302EF4, lot([light_record(1)])),
            ]
        )
    )
    changed = build_scene(development, 100)
    assert any(p["position"][0] == 1234.0 for p in changed["placements"])


def test_repack_keeps_streams_contiguous_in_table_order(development):
    import hashlib

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets

    config = development
    assets = Assets(config, Artifacts(config))
    raw = build_archive([("a", MOD, b"x" * 100, 0), ("c", SBC, b"y" * 50, 2), ("e", SBC, b"z" * 10, 0)])
    stored = assets.blob(
        raw,
        {"game_path": "nativePC/rom/test.arc", "sha256": hashlib.sha256(raw).hexdigest()},
        "asset_archive",
    )
    blob = assets.blob(b"w" * 5000, {"format": "test"})
    out = assets.repack(
        stored["artifact_id"],
        [
            {
                "index": 0,
                "artifact_id": blob["artifact_id"],
                "expected_sha256": hashlib.sha256(b"x" * 100).hexdigest(),
            }
        ],
    )
    _, packed = assets.read(out["artifact_id"], "asset_archive")
    rows = arc_table(packed)
    assert unpack_entry(packed, rows[0]) == b"w" * 5000 and unpack_entry(packed, rows[2]) == b"z" * 10
    assert rows[0]["offset"] == arc_table(raw)[0]["offset"]
    assert all(b["offset"] == a["offset"] + a["packed_size"] for a, b in zip(rows, rows[1:], strict=False))
    assert len(packed) == rows[-1]["offset"] + rows[-1]["packed_size"]


def test_a_new_cells_collision_is_hosted_by_the_nearest_shipped_cell_with_collision(development):
    from ddda_mcp.new_cells import new_world_cell
    from ddda_mcp.sbc import collision_vertices, parse_sbc

    config = development
    open_world(development)  # terrain archives at 51m52n (with collision) and 58m58n (without)
    assets = Assets(config, Artifacts(config))
    report = new_world_cell(assets, config, "50m52n", "51m52n", base_height=10.0, edge_blend=0)
    (host,) = report["collision_hosts"]
    assert host["cell"] == "51m52n" and host["hosts"] == ["50m52n"] and host["cells_away"] == 1
    installed = (config.game / host["target"]).read_bytes()
    _, raw = assets.read(host["repacked_archive_id"], "asset_archive")
    assert host["ground_meshes"] == [{"cell": "50m52n", "mesh": 1, "triangles": 8192}]
    for before, after in zip(arc_table(installed), arc_table(raw), strict=True):
        if before["type_hash"] == 0x58A15856 and before["name"].endswith("st100_51m52n"):
            # the new cell's ground is one more mesh of the host's model, one cell south of it
            from ddda_mcp.mod_mesh import mesh_positions, parse_mod

            was, model = parse_mod(unpack_entry(installed, before)), parse_mod(unpack_entry(raw, after))
            assert model["mesh_count"] == was["mesh_count"] + 1
            points = list(mesh_positions(unpack_entry(raw, after), model, model["meshes"][-1]).values())
            assert min(p[2] for p in points) == -10000.0 and max(p[2] for p in points) == 0.0
            assert model["box_min"][2] == -10000.0
            continue
        if before["type_hash"] != SBC:
            assert unpack_entry(installed, before) == unpack_entry(raw, after)
            continue
        old, new = parse_sbc(unpack_entry(installed, before)), parse_sbc(unpack_entry(raw, after))
        assert new["part_count"] == old["part_count"] + 1
        added = collision_vertices(unpack_entry(raw, after), new)[old["vertex_count"] :]
        # the new cell lies one cell south of its host: z from -10000 to 0 in the host's coordinates
        assert min(v[2] for v in added) == -10000.0 and max(v[2] for v in added) == 0.0
        assert min(v[0] for v in added) == 0.0 and max(v[0] for v in added) == 10000.0


def test_gpl_layout_ids_can_be_added_to_a_group():
    import struct

    from ddda_mcp.gpl import SCALARS_A, SCALARS_B, add_layout_ids, group_fields

    sizes = {"i": 4, "I": 4, "f": 4, "B": 1, "b": 1, "h": 2, "H": 2}
    group = struct.pack("<iI", 0, 104)  # class, bits: group number 104
    group += struct.pack("<i", 0)  # no unit kinds
    group += struct.pack("<i4i", 1, 100, 104, 49, 50)  # one layout id
    group += b"".join(bytes(sizes[storage]) for _name, storage in SCALARS_A)
    group += struct.pack("<i", 0) + bytes(4 * len(SCALARS_B)) + struct.pack("<i", 0)
    group += struct.pack("<ii", 0, 0) + struct.pack("<BiBi", 0, 0, 0, 0)
    raw = b"gpl\0" + struct.pack("<ii", 158, 0) + struct.pack("<i", 0) + struct.pack("<ii", 0, 1) + group
    group_fields(raw)
    out, done = add_layout_ids(raw, [(104, 100, 60, 51), (104, 100, 49, 50)])
    assert [d["added"] for d in done] == [True, False] and len(out) == len(raw) + 16
    values = {f.path: f.value for f in group_fields(out)[1]}
    assert [
        values[f"$/groups/0/mLayoutIDArray/1/{k}"] for k in ("mLayoutID", "mGroup", "mSplitX", "mSplitZ")
    ] == [
        100,
        104,
        60,
        51,
    ]
    with pytest.raises(ToolFailure):
        add_layout_ids(raw, [(7, 100, 60, 51)])


def test_new_land_hosts_objects_in_a_shipped_neighbours_detail_archive(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.game_parameters import patch
    from ddda_mcp.new_cells import cell_sub_target, new_land
    from ddda_mcp.stage_layout import record_table

    donor_world(development)
    layout, _ = patch(
        lot([light_record(0)]),
        [
            {"path": f"$/0/mPosition/{a}", "expected": 0.0, "value": v}
            for a, v in ((0, 2500.0), (1, 40.0), (2, 4000.0))
        ],
    )
    sub = development.game / cell_sub_target(50, 50)
    sub.parent.mkdir(parents=True, exist_ok=True)
    sub.write_bytes(
        archive(
            [
                ("scr/st100/etc/st100_50m50n_s00", 0x15302EF4, layout),
                ("scr/st100/etc/st100_50m50n_p07", 0x15302EF4, layout),
                ("rom/om/f01/om0511", 0x73850D05, b"ARCS" + bytes(52)),
            ]
        )
    )
    assets = Assets(development, Artifacts(development))
    land = new_land(
        assets,
        development,
        {
            "cell": "50m51n",
            "donor_cell": "51m52n",
            "base_height": 10.0,
            "edge_blend": 0,
            "props": [{"cell": "50m51n", "donor": "50m50n"}],
        },
    )
    (host,) = land["object_hosts"]
    assert host["target"] == cell_sub_target(50, 50) and host["hosts"] == "50m51n"
    # the layouts keep their digits as written (s00 stays s00) and are merged into the host's own
    assert sorted((row["entry"], row["merged"]) for row in host["layouts"]) == [
        ("st100_50m50n_p07", True),
        ("st100_50m50n_s00", True),
    ]
    _, raw = assets.read(host["repacked_archive_id"], "asset_archive")
    for row in arc_table(raw):
        if row["type_hash"] == 0x15302EF4:
            _meta, _fields, records = record_table(unpack_entry(raw, row))
            assert (
                len(records) == 2 and len({r["index"] for r in records}) == 2
            )  # host's record and the new cell's
    # the new cell's own detail archive is not deployed: the game never reads it
    assert cell_sub_target(50, 51) not in [a["target"] for a in land["archives"]]


def test_gpl_group_can_be_cloned_to_a_free_number_with_its_areas_moved():
    import struct

    from ddda_mcp.gpl import SCALARS_A, SCALARS_B, clone_group, group_fields

    sizes = {"i": 4, "I": 4, "f": 4, "B": 1, "b": 1, "h": 2, "H": 2}
    shape = (
        b"\0" + struct.pack("<3f", 0, 0, 0) + b"\0\0" + struct.pack("<i", 2) + struct.pack("<f", 1.0) + b"\0"
    )
    shape += struct.pack("<4f", 100.0, 200.0, 300.0, 50.0)  # type 2: one vector whose w is a radius
    group = struct.pack("<iI", 0, 104 | (5 << 9)) + struct.pack("<i", 0)
    group += struct.pack("<i4i", 1, 100, 104, 49, 50)
    group += b"".join(bytes(sizes[storage]) for _name, storage in SCALARS_A)
    group += struct.pack("<i", 0) + bytes(4 * len(SCALARS_B))
    group += struct.pack("<ii", 1, 1) + shape  # one life area with one shape
    group += struct.pack("<ii", 0, 0) + struct.pack("<BiBi", 0, 0, 0, 0)
    slots = [0] * 295
    slots[104] = 0x80000000
    raw = b"gpl\0" + struct.pack("<ii", 158, 295) + struct.pack("<295I", *slots)
    raw += struct.pack("<i", 0) + struct.pack("<ii", 0, 1) + group
    group_fields(raw)
    out, summary = clone_group(raw, 104, 292, [(100, 60, 50)], (1000.0, 10.0, -5.0))
    meta, fields = group_fields(out)
    values = {f.path: f.value for f in fields}
    assert meta["groups"] == 2 and summary["shape_values_moved"] == 3
    assert values["$/mGroupList/292"] == 0x80000000 and values["$/groups/1/bits"] == 292 | (5 << 9)
    assert [
        values[f"$/groups/1/mLayoutIDArray/0/{k}"] for k in ("mLayoutID", "mGroup", "mSplitX", "mSplitZ")
    ] == [
        100,
        292,
        60,
        50,
    ]
    moved = [values[f"$/groups/1/mLifeAreaArray/0/0/mVertex/{axis}"] for axis in range(4)]
    assert moved == [1100.0, 210.0, 295.0, 50.0]  # the radius in w stays
    assert out[: len(raw) - len(group)].replace(struct.pack("<ii", 0, 2), b"") is not None
    with pytest.raises(ToolFailure):
        clone_group(raw, 104, 104, [(100, 60, 50)])


def _one_group_gpl(number=104, hours=(20, 4)):
    """A layout-group file with one group: one layout id, a time-of-day condition, one life area."""
    import struct

    from ddda_mcp.gpl import SCALARS_A, SCALARS_B

    fmt = {"i": "<i", "I": "<I", "f": "<f", "B": "<B", "b": "<b", "h": "<h", "H": "<H"}
    preset = {
        "mSetCondition.mTime": 1,
        "mDataSetHour.mSetHourBgn": hours[0],
        "mDataSetHour.mSetHourEnd": hours[1],
    }
    shape = (
        b"\0" + struct.pack("<3f", 0, 0, 0) + b"\0\0" + struct.pack("<i", 2) + struct.pack("<f", 1.0) + b"\0"
    )
    shape += struct.pack("<4f", 100.0, 200.0, 300.0, 50.0)
    group = struct.pack("<iI", 0, number | (5 << 9)) + struct.pack("<i", 0)
    group += struct.pack("<i4i", 1, 100, number, 49, 50)
    group += b"".join(struct.pack(fmt[storage], preset.get(name, 0)) for name, storage in SCALARS_A)
    group += struct.pack("<i", 0) + bytes(4 * len(SCALARS_B))
    group += struct.pack("<ii", 1, 1) + shape
    group += struct.pack("<ii", 0, 0) + struct.pack("<BiBi", 0, 0, 0, 0)
    slots = [0] * 295
    slots[number] = 0x80000000
    raw = b"gpl\0" + struct.pack("<ii", 158, 295) + struct.pack("<295I", *slots)
    return raw + struct.pack("<i", 0) + struct.pack("<ii", 0, 1) + group


def test_enemy_sets_copied_to_new_land_get_a_cloned_group_and_the_hosts_layout_archives(development):
    from test_stage_check import archive
    from test_stage_layout import light_record, lot

    from ddda_mcp.game_parameters import patch
    from ddda_mcp.gpl import group_fields
    from ddda_mcp.new_cells import (
        FAR_TERRAIN_ARCHIVE,
        GPL_TYPE,
        cell_lot_target,
        cell_sub_target,
        cell_target,
        new_land,
        tail_of,
    )

    donor_world(development)
    layout, _ = patch(
        lot([light_record(0)]),
        [
            {"path": f"$/0/mPosition/{a}", "expected": 0.0, "value": v}
            for a, v in ((0, 2500.0), (1, 40.0), (2, 4000.0))
        ],
    )
    enemy = ("scr/st100/etc/st100_50m50n_e104", 0x15302EF4, layout)
    sub = development.game / cell_sub_target(50, 50)
    sub.parent.mkdir(parents=True, exist_ok=True)
    sub.write_bytes(archive([("scr/st100/etc/st100_50m50n_s00", 0x15302EF4, layout), enemy]))
    lots = development.game / cell_lot_target(50, 50)
    lots.parent.mkdir(parents=True, exist_ok=True)
    lots.write_bytes(archive([enemy]))
    stage = development.game / FAR_TERRAIN_ARCHIVE
    stage.parent.mkdir(parents=True, exist_ok=True)
    stage.write_bytes(archive([("scr/st100/etc/st100_e", GPL_TYPE, _one_group_gpl())]))
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "50m51n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "props": [
            {"cell": "50m51n", "donor": "50m50n", "letters": ["e"], "entries": ["e104"], "any_hour": True}
        ],
    }
    land = new_land(assets, development, spec)
    by_target = {a["target"]: a for a in land["archives"]}
    # the set takes the lowest number neither a shipped layout nor a group uses: 104 is taken
    # (this host has no terrain archive, which would get a third copy)
    for target in (cell_lot_target(50, 50), cell_sub_target(50, 50)):
        _, raw = assets.read(by_target[target]["repacked_archive_id"], "asset_archive")
        assert "st100_50m50n_e0" in [tail_of(r["name"]) for r in arc_table(raw)], target
    assert cell_target(50, 50) not in by_target
    _, raw = assets.read(by_target[FAR_TERRAIN_ARCHIVE]["repacked_archive_id"], "asset_archive")
    gpl = next(unpack_entry(raw, r) for r in arc_table(raw) if r["type_hash"] == GPL_TYPE)
    meta, fields = group_fields(gpl)
    values = {f.path: f.value for f in fields}
    assert meta["groups"] == 2 and values["$/groups/1/bits"] & 0x1FF == 0
    assert [values[f"$/groups/1/mLayoutIDArray/0/{k}"] for k in ("mGroup", "mSplitX", "mSplitZ")] == [
        0,
        50,
        50,
    ]
    # any hour: the condition is cleared and the hours cover the day
    assert [
        values[f"$/groups/1/{k}"]
        for k in ("mSetCondition.mTime", "mDataSetHour.mSetHourBgn", "mDataSetHour.mSetHourEnd")
    ] == [0, 0, 23]
    # the life area moved one cell east with the set
    assert values["$/groups/1/mLifeAreaArray/0/0/mVertex/0"] == 10100.0
    assert values["$/groups/0/mLifeAreaArray/0/0/mVertex/0"] == 100.0


def test_hosted_ground_can_take_the_donors_material_into_the_hosts_model_and_material_file(development):
    from ddda_mcp.mrl import material_summary
    from ddda_mcp.new_cells import new_world_cells

    config = development
    texture = donor_world(development)
    assets = Assets(config, Artifacts(config))
    report = new_world_cells(
        assets, config, "50m52n", "51m52n", base_height=10.0, edge_blend=0, ground="donor"
    )
    (host,) = report["collision_hosts"]
    _, raw = assets.read(host["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    model = model_summary(
        unpack_entry(
            raw, next(r for r in rows if r["type_hash"] == MOD and r["name"].endswith("st100_51m52n"))
        )
    )
    mrl = unpack_entry(raw, next(r for r in rows if r["type_hash"] == MRL))
    (ground,) = host["ground_meshes"]
    # here the donor is also the host, so the brought material gets a new name beside the original
    assert ground["material"].endswith("_n") and ground["from"] == "51m52n"
    assert model["materials"][-1] == ground["material"]
    assert model["meshes"][ground["mesh"]]["material"] == ground["material"]
    bound = {
        m["name"]: [t["path"] for t in m["textures"]]
        for m in material_summary(mrl, model["materials"])["materials"]
    }
    assert bound[ground["material"]] == [texture]
    assert sum(1 for r in rows if r["type_hash"] == TEX and r["name"] == texture) == 1  # not duplicated


def test_new_land_gets_a_door_in_and_a_door_back(development):
    from test_stage_check import archive
    from xfs_fixture import door_file, door_record, entry_file

    from ddda_mcp.assets import arc_table, unpack_entry
    from ddda_mcp.game_parameters import parse
    from ddda_mcp.new_cells import new_land

    donor_world(development)
    rom = development.game / "nativePC/rom"
    master = rom / "stage/stage100/stage100.arc"
    raw = master.read_bytes()
    kept = [(r["name"], r["type_hash"], unpack_entry(raw, r)) for r in arc_table(raw)]
    square = [(0.0, 400.0), (400.0, 400.0), (400.0, 0.0), (0.0, 0.0)]
    doors = door_file([door_record(200, 0, square, 0.0, 300.0)])
    master.write_bytes(archive(kept + [("scr/st100/etc/st100_door", 0x65B275E5, doors)]))
    (rom / "game_main.arc").write_bytes(
        archive([("scr/st100/etc/st100", 0x671F21DA, entry_file([(20001.0, 0.5, 10001.0, 0.0, 50.0)]))])
    )
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "50m51n", "donor_cell": "51m52n", "base_height": 10.0, "edge_blend": 0}
    with pytest.raises(ToolFailure) as bare:  # no cell around the arrival ships a detail archive
        new_land(
            assets,
            development,
            {**spec, "entrance": {"door": {"center": [20001.0, 0.0, 10600.0]}, "arrive": [13000.0, 4000.0]}},
        )
    assert "detail archive" in str(bare.value)
    detail_archive(development, "51m52n")
    entrance = {
        "door": {"center": [20001.0, 0.0, 10600.0]},
        "arrive": [13000.0, 4000.0],
        "back": {"at": [15000.0, 4000.0], "to_entry": 0},
    }
    report = new_land(assets, development, {**spec, "entrance": entrance})
    made = report["entrance"]
    assert made["arrival"]["record"] == 1 and made["arrival"]["position"] == [13000.0, 15.0, 4000.0]
    assert made["door"]["to_entry"] == 1 and made["back"]["door"]["to_entry"] == 0
    by_target = {a["target"]: a["repacked_archive_id"] for a in report["archives"]}
    assert len(by_target) == len(report["archives"])
    _, stage = assets.read(by_target["nativePC/rom/stage/stage100/stage100.arc"], "asset_archive")
    row = next(r for r in arc_table(stage) if r["name"].endswith("st100_door"))
    fields = {f.path: f.value for f in parse(unpack_entry(stage, row))[1]}
    assert [fields[f"$/1:mArray/1:mpArray/{i}/2:Arg/1:mPosNo"] for i in range(3)] == [0, 1, 0]
    # the far terrain and any other step's changes to the stage archive are still there
    assert {r["name"] for r in arc_table(stage)} >= {name for name, _kind, _payload in kept}
    assert "nativePC/rom/game_main.arc" in by_target
    for bad in (
        {**entrance, "arrive": [90000.0, 90000.0]},
        {**entrance, "back": {"at": [13100.0, 4000.0], "to_entry": 0}},
        {"arrive": [13000.0, 4000.0]},
    ):
        with pytest.raises(ToolFailure):
            new_land(assets, development, {**spec, "entrance": bad})


def test_an_entrance_does_not_arrive_on_a_deep_cell(development):
    from test_stage_check import archive
    from xfs_fixture import door_file, door_record, entry_file

    from ddda_mcp.assets import arc_table, unpack_entry
    from ddda_mcp.new_cells import new_land

    donor_world(development)
    rom = development.game / "nativePC/rom"
    master = rom / "stage/stage100/stage100.arc"
    raw = master.read_bytes()
    kept = [(r["name"], r["type_hash"], unpack_entry(raw, r)) for r in arc_table(raw)]
    square = [(0.0, 400.0), (400.0, 400.0), (400.0, 0.0), (0.0, 0.0)]
    master.write_bytes(
        archive(
            kept
            + [("scr/st100/etc/st100_door", 0x65B275E5, door_file([door_record(200, 0, square, 0.0, 300.0)]))]
        )
    )
    (rom / "game_main.arc").write_bytes(
        archive([("scr/st100/etc/st100", 0x671F21DA, entry_file([(20001.0, 0.5, 10001.0, 0.0, 50.0)]))])
    )
    assets = Assets(development, Artifacts(development))
    detail_archive(development, "51m52n")
    spec = {"cell": "50m51n", "donor_cell": "51m52n", "cells_m": 4, "base_height": 10.0, "edge_blend": 0}
    door = {"center": [20001.0, 0.0, 10600.0]}
    report = new_land(assets, development, {**spec, "entrance": {"door": door, "arrive": [15000.0, 5000.0]}})
    assert report["deep_cells"] == ["53m51n"] and "does not load" in report["warnings"][0]
    assert report["entrance"]["arrival"]["record"] == 1
    with pytest.raises(ToolFailure) as deep:
        new_land(assets, development, {**spec, "entrance": {"door": door, "arrive": [15000.0, 35000.0]}})
    assert "53m51n" in str(deep.value)


def test_new_land_can_be_planted_with_grass_in_a_neighbours_grass_file(development):
    from test_grass import seed_grass

    from ddda_mcp.grass import parse_grass, tuft_positions
    from ddda_mcp.new_cells import GRASS_TYPE, cell_sub_target, new_land

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {"cell": "50m51n", "donor_cell": "51m52n", "base_height": 10.0, "edge_blend": 0}
    bare = new_land(assets, development, {**spec, "grass": True})
    assert bare["grass"][0]["host"] is None and "No grass on 50m51n" in bare["warnings"][-1]
    sub = development.game / cell_sub_target(51, 51)  # the cell south of the new one
    sub.parent.mkdir(parents=True, exist_ok=True)
    sub.write_bytes(archive([("scr/st100/model/grass/grass/st100_51m51n", GRASS_TYPE, seed_grass())]))
    report = new_land(assets, development, {**spec, "grass": {"density": 0.00003}})
    (row,) = report["grass"]
    assert row["host"] == "51m51n" and row["blocks"] == 9 and 2500 < row["tufts"] <= 3000
    hosted = next(a for a in report["archives"] if a["target"] == cell_sub_target(51, 51))
    raw = assets.read(hosted["repacked_archive_id"], "asset_archive")[1]
    grass = parse_grass(unpack_entry(raw, next(r for r in arc_table(raw) if r["type_hash"] == GRASS_TYPE)))
    for block in grass["blocks"][1:]:
        for _kind, x, y, z in tuft_positions(block):  # in 51m51n's coordinates: the new cell is one north
            assert 0 <= x <= 10000 and -10000 <= z <= 0 and y == pytest.approx(10.0, abs=1.5)
    with pytest.raises(ToolFailure):
        new_land(assets, development, {**spec, "grass": {"colour": "green"}})


def test_new_land_takes_a_forest_and_a_tower_held_where_the_land_is_held(development):
    from test_forest import wooded_cell

    from ddda_mcp.new_cells import cell_sub_target, cell_target, new_land, parse_cell

    donor_world(development)
    wooded_cell(development, 51, 51)  # the cell south of the new one holds objects
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "50m51n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "forest": {"like": "51m51n", "trees": 30},
        "towers": [{"at": [15000.0, 5000.0], "height": 2000.0}],
    }
    report = new_land(assets, development, spec)
    (forest,) = report["forest"]
    assert forest["trees"] == 30 and forest["host"] == cell_sub_target(51, 51)
    (tower,) = report["towers"]
    (host,) = report["collision_hosts"]
    assert (
        tower["cell"] == "50m51n"
        and tower["host"] == host["cell"]
        and tower["foot"] == pytest.approx(10.0, abs=1.0)
    )
    held = next(a for a in report["archives"] if a["target"] == cell_target(*parse_cell(host["cell"])))
    assert held["repacked_archive_id"] == host["repacked_archive_id"] and held["hosts"] == ["50m51n"]
    raw = assets.read(held["repacked_archive_id"], "asset_archive")[1]
    model = model_summary(
        unpack_entry(
            raw, next(r for r in arc_table(raw) if r["type_hash"] == MOD and r["name"].endswith(host["cell"]))
        )
    )
    assert model["box_max"][1] == pytest.approx(10.0 + 2000.0 + 242.0, abs=2.0)
    with pytest.raises(ToolFailure):  # off the new land
        new_land(assets, development, {**spec, "towers": [{"at": [25000.0, 5000.0]}]})


def test_new_land_levels_its_ground_under_a_tower(development):
    from ddda_mcp.new_cells import new_land

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "50m51n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "hills": [{"x": 14200.0, "z": 5000.0, "height": 900.0, "radius": 1500.0}],  # a steep hill's side
        "towers": [{"at": [15000.0, 5000.0], "height": 2000.0}],
        "far_view": True,
    }
    report = new_land(assets, development, spec)
    assert report["far_view"] == []  # asked for; no far model of this synthetic world spans the cell
    assert not any("differs" in w for w in report.get("warnings") or [])
    assert report["towers"][0]["foot"] > 100.0  # the height under the tower's middle, on the hillside
    with pytest.raises(ToolFailure, match="whole foot"):  # at the land's border
        new_land(assets, development, {**spec, "towers": [{"at": [19500.0, 5000.0], "height": 2000.0}]})


def test_new_land_takes_a_generated_continent_and_a_tower_on_its_summit(development):
    from ddda_mcp.new_cells import new_land

    donor_world(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "50m51n",
        "donor_cell": "51m52n",
        "base_height": 10.0,
        "edge_blend": 0,
        "landform": {"kind": "continent", "seed": 2, "shore": 400.0, "peak": 1500.0, "peaks": 3},
        "towers": [{"at": "summit", "height": 2000.0, "radius": 300.0, "ramp_width": 150.0}],
    }
    report = new_land(assets, development, spec)
    form = report["landform"]
    assert form["kind"] == "continent" and form["hills"] > 20
    assert report["towers"][0]["at"] == pytest.approx(form["summit"])
    assert report["towers"][0]["foot"] > 10.0 + 800.0  # on the mountain
    assert report["heights"]["max"] > 10.0 + 800.0
    with pytest.raises(ToolFailure, match="landform"):
        new_land(assets, development, {**spec, "landform": None})
    with pytest.raises(ToolFailure):
        new_land(assets, development, {**spec, "landform": {"kind": "moon"}})
