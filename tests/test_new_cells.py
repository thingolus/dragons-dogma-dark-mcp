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
    assert unpack_entry(raw, rows[0]) == b"x" * 100 and all(r["offset"] % 16 == 0 for r in rows)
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
    )
    assert steep["links"] < report["links"]
    ok, reports = preflight(development, assets, [(report["target"], report["repacked_archive_id"])])
    assert ok and reports[0]["new_file"]
    for cell, ids in (("45m45n", []), ("39m53n", []), ("51m53n", [arc_table and "0" * 32])):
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
    }
    report = new_land(assets, development, spec)
    tiles = way_tiles_over(50, 51, 1, 1)
    assert (50, 51) in tiles and len(tiles) <= 4
    assert report["layout"]["verdict"] == "clean" and report["waypoints"]
    assert len(report["archives"]) == 1 + 1 + len(report["waypoints"]) <= 16
    assert {t["cell"] for t in report["waypoints"]} | {t["tile"] for t in report["left_out"]} == {
        f"{m}m{n}n" for m, n in tiles
    }
    ok, _ = preflight(
        development, assets, [(a["target"], a["repacked_archive_id"]) for a in report["archives"]]
    )
    assert ok
