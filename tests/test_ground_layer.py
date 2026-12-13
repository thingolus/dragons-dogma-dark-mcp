"""add_ground_layer on a synthetic open world. No game assets."""

import pytest
from test_sculpt import open_world

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.ground_layer import add_ground_layer, layer_options
from ddda_mcp.stage_scene import ground_heights

TARGET = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"


def layer(**changes):
    return {"cell": "51m52n", "origin": [20001.0, 10001.0], "size": [4.0, 4.0], "height": 500.0, **changes}


def test_a_layer_is_added_beside_the_ground_the_cell_has(development):
    open_world(development)  # cell 51m52n: a 6 by 6 floor grid at its corner, heights 0 to 5
    assets = Assets(development, Artifacts(development))
    before = ground_heights(development, 100, 20003.0, 10003.0)["heights"]
    report = add_ground_layer(assets, development, layer(rim=0.0, points=3))
    assert [a["target"] for a in report["archives"]] == [TARGET]
    assert report["archives"][0]["verdict"] == "clean"
    assert report["layer"]["grid"] == [3, 3] and report["layer"]["highest"] == 500.0
    assert report["collision"] == ["st100h_51m52n_mrg00"] and report["warnings"] == []
    assert report["ground_there_now"]["highest"] == pytest.approx(max(before))
    _meta, raw = assets.read(report["archives"][0]["repacked_archive_id"], "asset_archive")
    after = ground_heights(development, 100, 20003.0, 10003.0, None, {TARGET: raw})["heights"]
    assert after == pytest.approx([*before, 500.0])  # the old floor is still there, uncut
    outside = ground_heights(development, 100, 20005.5, 10005.5, None, {TARGET: raw})["heights"]
    assert 500.0 not in [round(h, 3) for h in outside]

    # a second layer over the first, built on that candidate
    second = add_ground_layer(
        assets,
        development,
        layer(height=900.0, rim=0.0, points=3),
        [(TARGET, report["archives"][0]["repacked_archive_id"])],
    )
    _meta, raw = assets.read(second["archives"][0]["repacked_archive_id"], "asset_archive")
    stacked = ground_heights(development, 100, 20003.0, 10003.0, None, {TARGET: raw})["heights"]
    assert stacked == pytest.approx([*before, 500.0, 900.0])
    assert second["ground_there_now"]["highest"] == pytest.approx(500.0)


def test_the_rim_rises_over_the_outer_tenth_and_relief_is_added_to_the_height():
    grid = layer_options(layer(rim=100.0, points=21))["grid"]
    assert grid[10][10] == 500.0 and grid[0][0] == 600.0 and grid[10][0] == 600.0
    assert grid[10][1] == pytest.approx(550.0) and grid[10][2] == 500.0
    shaped = layer_options(layer(relief=[[0.0, 10.0], [20.0, 30.0]]))
    assert shaped["grid"] == [[500.0, 510.0], [520.0, 530.0]] and shaped["rim"] == 0.0
    assert layer_options(layer())["rim"] == 120.0


def test_warnings_for_a_layer_close_to_or_below_the_old_ground(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    close = add_ground_layer(assets, development, layer(height=100.0, rim=0.0, points=3))
    assert len(close["warnings"]) == 1 and "within" in close["warnings"][0]
    under = add_ground_layer(assets, development, layer(height=-800.0, rim=0.0, points=3))
    assert len(under["warnings"]) == 1 and "above the layer" in under["warnings"][0]


def test_refusals(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    for bad in (
        {"origin": [19999.0, 10001.0]},  # leaves the cell
        {"origin": [29998.0, 10001.0]},
        {"size": [0.0, 4.0]},
        {"size": [4.0]},
        {"height": None},
        {"rim": 100.0, "points": 5},
        {"rim": 5000.0},
        {"relief": [[0.0, 1.0]]},
        {"relief": [[0.0, 1.0], [0.0]]},
        {"relief": [[0.0, 1.0], [0.0, 1.0]], "rim": 0.0},
        {"points": 1},
        {"mesh": 7},
        {"cell": "5152"},
        {"turn": 1.0},
    ):
        with pytest.raises(ToolFailure) as caught:
            add_ground_layer(assets, development, layer(**bad))
        assert caught.value.code == "invalid_parameters", bad
    with pytest.raises(ToolFailure) as caught:  # an empty cell: no terrain, nothing walks there
        add_ground_layer(assets, development, layer(cell="51m53n", origin=[30001.0, 10001.0]))
    assert "ships no terrain" in str(caught.value)
    with pytest.raises(ToolFailure) as caught:  # terrain without a floor collision file
        add_ground_layer(assets, development, layer(cell="58m58n", origin=[80001.0, 80001.0]))
    assert caught.value.code == "asset_unsupported"
