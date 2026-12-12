"""Stage-wide enemy sets copied to another place (synthetic data only)."""

import pytest
from test_gpl import gpl, group
from test_sculpt import LOT, archive, open_world
from test_stage_layout import light_record, lot

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.game_parameters import parse
from ddda_mcp.gpl import group_fields, group_numbers
from ddda_mcp.new_cells import FAR_TERRAIN_ARCHIVE, GPL_TYPE, new_land
from ddda_mcp.stage_check import preflight
from ddda_mcp.stage_enemies import add_stage_enemy_set, stage_enemy_sets
from ddda_mcp.stage_scene import ground_heights


def world(config, fresh=True):
    """The synthetic open world with one stage-wide enemy set (25) and its group in the master archive."""
    if fresh:
        open_world(config)
    path = config.game / FAR_TERRAIN_ARCHIVE
    rows = arc_table(path.read_bytes())
    kept = [(r["name"], r["type_hash"], unpack_entry(path.read_bytes(), r)) for r in rows]
    groups = gpl([group(25, [("em0100", 1)], [(100, 25, 0, 0)], hit=(3,), life=((3,),))])
    path.write_bytes(
        archive(
            kept
            + [
                ("scr/st100/etc/st100_e", GPL_TYPE, groups),
                ("scr/st100/etc/st100_00m00n_e25", LOT, lot([light_record(0), light_record(1)])),
            ]
        )
    )
    return Assets(config, Artifacts(config))


def test_stage_wide_sets_are_listed_with_their_group_and_free_numbers(development):
    assets = world(development)
    listed = stage_enemy_sets(development, assets)
    assert [(s["set"], s["records"], s["units"]) for s in listed["sets"]] == [(25, 2, ["em0100"])]
    assert listed["sets"][0]["conditions"]["mAppearEnd"] == 7600
    assert listed["free_numbers"][:2] == [0, 1] and 25 not in listed["free_numbers"]
    assert 145 not in listed["free_numbers"]  # a cell's set number is taken too


def test_a_copy_takes_a_free_number_and_stands_on_shipped_ground(development):
    assets = world(development)
    made = add_stage_enemy_set(assets, development, 25, [20002.0, 10002.0], any_hour=True)
    assert made["set"] == 0 and made["layout"].endswith("st100_00m00n_e00") and made["records"] == 2
    assert made["archives"][0]["verdict"] == "clean" and made["archives"][0]["continued_from"] is None
    height = max(ground_heights(development, 100, 20002.0, 10002.0)["heights"])
    assert made["positions"][0] == pytest.approx([20002.0, height + 5.0, 10002.0], abs=0.1)
    _, raw = assets.read(made["archives"][0]["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    names = [r["name"] for r in rows]
    assert names.index(made["layout"]) == names.index("scr/st100/etc/st100_00m00n_e25") + 1
    values = {f.path: f.value for f in parse(unpack_entry(raw, rows[names.index(made["layout"])]))[1]}
    assert values["$/1/mPosition/0"] == pytest.approx(20002.0)
    groups = unpack_entry(raw, next(r for r in rows if r["type_hash"] == GPL_TYPE))
    assert group_numbers(groups) == {0, 25}
    by_path = {f.path: f.value for f in group_fields(groups)[1]}
    assert [
        by_path[f"$/groups/1/mLayoutIDArray/0/{k}"] for k in ("mLayoutID", "mGroup", "mSplitX", "mSplitZ")
    ] == [100, 0, 0, 0]
    pairs = [(a["target"], a["repacked_archive_id"]) for a in made["archives"]]
    assert preflight(development, assets, pairs)[0]
    again = add_stage_enemy_set(assets, development, 25, [20003.0, 10003.0], base_archives=pairs)
    assert again["set"] == 1 and again["archives"][0]["continued_from"] == pairs[0][1]
    assert again["free_numbers_left"] == made["free_numbers_left"] - 1


def test_a_copy_is_refused_off_shipped_ground_and_for_unknown_sets(development):
    assets = world(development)
    with pytest.raises(ToolFailure, match="not over shipped ground"):
        add_stage_enemy_set(assets, development, 25, [45000.0, 45000.0])
    with pytest.raises(ToolFailure, match="no stage-wide enemy set 7"):
        add_stage_enemy_set(assets, development, 7, [20002.0, 10002.0])
    with pytest.raises(ToolFailure):
        add_stage_enemy_set(assets, development, 25, [20002.0, 10002.0], radius=10)


def test_new_land_places_guards_beside_the_block_and_refuses_them_on_it(development):
    from test_new_cells import donor_world

    donor_world(development)
    assets = world(development, fresh=False)
    spec = {"cell": "50m51n", "donor_cell": "51m52n", "base_height": 10.0, "edge_blend": 0}
    land = new_land(assets, development, {**spec, "guards": [{"set": 25, "at": [20002.0, 10002.0]}]})
    assert land["guards"][0]["set"] == 0 and "archives" not in land["guards"][0]
    master = [a for a in land["archives"] if a["target"] == FAR_TERRAIN_ARCHIVE]
    assert len(master) == 1
    _, raw = assets.read(master[0]["repacked_archive_id"], "asset_archive")
    assert any(r["name"].endswith("st100_00m00n_e00") for r in arc_table(raw))
    with pytest.raises(ToolFailure, match="not over shipped ground"):
        new_land(assets, development, {**spec, "guards": [{"set": 25, "at": [15000.0, 5000.0]}]})
    with pytest.raises(ToolFailure):
        new_land(assets, development, {**spec, "guards": [{"set": 25}]})


def test_a_cells_own_enemy_set_can_be_the_source(development):
    assets = world(development)
    path = development.game / FAR_TERRAIN_ARCHIVE
    rows = arc_table(path.read_bytes())
    groups = gpl(
        [
            group(25, [("em0100", 1)], [(100, 25, 0, 0)], hit=(3,)),
            group(145, [("em8600", 1)], [(100, 145, 50, 50)], hit=(3,)),
        ]
    )
    path.write_bytes(
        archive(
            [
                (
                    r["name"],
                    r["type_hash"],
                    groups if r["type_hash"] == GPL_TYPE else unpack_entry(path.read_bytes(), r),
                )
                for r in rows
            ]
        )
    )
    made = add_stage_enemy_set(assets, development, 145, [20002.0, 10002.0], cell="50m50n")
    assert made["source_cell"] == "50m50n" and made["units"] == ["em8600"] and made["set"] == 0
    _, raw = assets.read(made["archives"][0]["repacked_archive_id"], "asset_archive")
    names = [r["name"] for r in arc_table(raw)]
    assert names.index(made["layout"]) == names.index("scr/st100/etc/st100_00m00n_e25") + 1
    by_path = {
        f.path: f.value
        for f in group_fields(unpack_entry(raw, arc_table(raw)[names.index("scr/st100/etc/st100_e")]))[1]
    }
    assert [by_path[f"$/groups/2/mLayoutIDArray/0/{k}"] for k in ("mGroup", "mSplitX", "mSplitZ")] == [
        0,
        0,
        0,
    ]
    with pytest.raises(ToolFailure, match="no enemy set 7"):
        add_stage_enemy_set(assets, development, 7, [20002.0, 10002.0], cell="50m50n")
    with pytest.raises(ToolFailure, match="no layout archive"):
        add_stage_enemy_set(assets, development, 145, [20002.0, 10002.0], cell="51m52n")


def test_guards_at_the_middle_of_a_tower_stand_on_its_top(development):
    from ddda_mcp.scenery_area import scenery_area

    assets = world(development)
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "towers": [{"at": [25000.0, 15000.0], "height": 3000.0, "radius": 600.0, "ramp_width": 300.0}],
        "guards": [{"set": 25, "at": [25000.0, 15000.0], "radius": 200.0}],
    }
    report = scenery_area(assets, development, spec)
    assert all(p[1] == pytest.approx(3250.0 + 5.0, abs=1.0) for p in report["guards"][0]["positions"])
