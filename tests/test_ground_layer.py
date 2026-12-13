"""add_ground_layer on a synthetic open world. No game assets."""

import pytest
from test_mod_write import QUAD, TRIANGLES, donor_mod
from test_sbc import grid
from test_sculpt import MOD, SBC, open_world
from test_stage_check import archive

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.ground_layer import add_ground_layer, layer_height, layer_options
from ddda_mcp.mod_write import static_mod_from_geometry
from ddda_mcp.sbc import build_sbc
from ddda_mcp.stage_scene import ground_heights

TARGET = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
WEST = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m51n.arc"


def layer(**changes):
    return {"origin": [20001.0, 10001.0], "size": [4.0, 4.0], "height": 500.0, **changes}


def west_cell(config):
    """A second synthetic cell with terrain, west of 51m52n."""
    model = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    raw = archive(
        [
            ("scr\\st100\\model\\m50\\st100_51m51n", MOD, model),
            ("scr\\st100\\collision\\m50\\marge\\st100h_51m51n_mrg00", SBC, build_sbc(*grid(6))),
        ]
    )
    path = config.game / "nativePC" / "rom" / "stage/stage100/split/m50/n50/st100_51m51n.arc"
    path.write_bytes(raw)


def test_a_layer_is_added_beside_the_ground_the_cell_has(development):
    open_world(development)  # cell 51m52n: a 6 by 6 floor grid at its corner, heights 0 to 5
    assets = Assets(development, Artifacts(development))
    before = ground_heights(development, 100, 20003.0, 10003.0)["heights"]
    report = add_ground_layer(assets, development, layer(rim=0.0, spacing=2.0))
    assert [a["target"] for a in report["archives"]] == [TARGET]
    assert report["archives"][0]["verdict"] == "clean"
    (piece,) = report["cells"]
    assert piece["cell"] == "51m52n" and piece["grid"] == [3, 3] and piece["highest"] == 500.0
    assert piece["collision"] == ["st100h_51m52n_mrg00"] and report["warnings"] == []
    assert piece["ground_there_now"]["highest"] == pytest.approx(max(before))
    _meta, raw = assets.read(report["archives"][0]["repacked_archive_id"], "asset_archive")
    after = ground_heights(development, 100, 20003.0, 10003.0, None, {TARGET: raw})["heights"]
    assert after == pytest.approx([*before, 500.0])  # the old floor is still there, uncut
    outside = ground_heights(development, 100, 20005.5, 10005.5, None, {TARGET: raw})["heights"]
    assert 500.0 not in [round(h, 3) for h in outside]

    # a second layer over the first, built on that candidate
    second = add_ground_layer(
        assets,
        development,
        layer(height=900.0, rim=0.0, spacing=2.0),
        [(TARGET, report["archives"][0]["repacked_archive_id"])],
    )
    _meta, raw = assets.read(second["archives"][0]["repacked_archive_id"], "asset_archive")
    stacked = ground_heights(development, 100, 20003.0, 10003.0, None, {TARGET: raw})["heights"]
    assert stacked == pytest.approx([*before, 500.0, 900.0])
    assert second["cells"][0]["ground_there_now"]["highest"] == pytest.approx(500.0)


def test_a_rectangle_over_two_cells_becomes_a_piece_in_each(development):
    open_world(development)
    west_cell(development)
    assets = Assets(development, Artifacts(development))
    spec = layer(
        origin=[19996.0, 10001.0],
        size=[8.0, 4.0],
        rim=0.0,
        spacing=1.0,
        hills=[{"x": 20000.0, "z": 10003.0, "radius": 3.0, "height": 40.0}],
    )
    report = add_ground_layer(assets, development, spec)
    assert sorted(a["target"] for a in report["archives"]) == [WEST, TARGET]
    west, east = report["cells"]
    assert (west["cell"], west["origin"], west["size"]) == ("51m51n", [19996.0, 10001.0], [4.0, 4.0])
    assert (east["cell"], east["origin"], east["size"]) == ("51m52n", [20000.0, 10001.0], [4.0, 4.0])
    assert west["grid"] == east["grid"] == [5, 5]  # the same points along the shared border
    assert report["layer"]["highest"] == 540.0 and report["layer"]["hills"] == 1
    raws = {
        a["target"]: assets.read(a["repacked_archive_id"], "asset_archive")[1] for a in report["archives"]
    }
    for x in (19999.9, 20000.1):  # the hill's top on the border, from either side
        heights = ground_heights(development, 100, x, 10003.0, None, raws)["heights"]
        assert max(heights) == pytest.approx(540.0, abs=2.0), x

    spec["origin"] = [29994.0, 10001.0]  # reaches into 51m53n, which ships nothing
    with pytest.raises(ToolFailure) as caught:
        add_ground_layer(assets, development, spec)
    assert "51m53n ships no terrain" in str(caught.value)


def test_height_from_rim_hills_and_relief():
    flat = layer_options(layer(origin=[0.0, 0.0], size=[100.0, 200.0], rim=18.0))
    assert layer_height(flat, 50.0, 100.0) == 500.0  # the rim is a wall rising 1.8 for each unit inward
    assert layer_height(flat, 0.0, 100.0) == 518.0 and layer_height(flat, 5.0, 100.0) == pytest.approx(509.0)
    assert layer_height(flat, 50.0, 200.0) == 518.0 and layer_height(flat, 50.0, 190.0) == 500.0
    assert layer_options(layer())["rim"] == 300.0
    shaped = layer_options(layer(origin=[0.0, 0.0], size=[10.0, 10.0], relief=[[0.0, 10.0], [20.0, 30.0]]))
    assert shaped["rim"] == 0.0
    assert layer_height(shaped, 0.0, 0.0) == 500.0 and layer_height(shaped, 10.0, 10.0) == 530.0
    assert layer_height(shaped, 5.0, 5.0) == pytest.approx(515.0)
    hilly = layer_options(
        layer(
            origin=[0.0, 0.0],
            size=[10.0, 10.0],
            rim=0.0,
            hills=[{"x": 5.0, "z": 5.0, "radius": 4.0, "height": -8.0}],
        )
    )
    assert layer_height(hilly, 5.0, 5.0) == 492.0 and layer_height(hilly, 5.0, 9.0) == pytest.approx(500.0)
    assert layer_height(hilly, 7.0, 5.0) == pytest.approx(496.0)


def test_warnings_for_a_layer_close_to_or_below_the_old_ground(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    close = add_ground_layer(assets, development, layer(height=100.0, rim=0.0, spacing=2.0))
    assert len(close["warnings"]) == 1 and "within" in close["warnings"][0]
    under = add_ground_layer(assets, development, layer(height=-800.0, rim=0.0, spacing=2.0))
    assert len(under["warnings"]) == 1 and "above the layer" in under["warnings"][0]


def test_refusals(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    for bad in (
        {"size": [0.0, 4.0]},
        {"size": [4.0]},
        {"size": [50000.0, 4.0]},
        {"height": None},
        {"rim": 5000.0},
        {"relief": [[0.0, 1.0]]},
        {"relief": [[0.0, 1.0], [0.0]]},
        {"hills": [{"x": 20002.0, "z": 10002.0, "radius": 0.0, "height": 5.0}]},
        {"hills": [{"x": 20002.0, "z": 10002.0, "radius": 3.0}]},
        {"spacing": 0.0},
        {"mesh": 7},
        {"cell": "51m52n"},
        {"turn": 1.0},
    ):
        with pytest.raises(ToolFailure) as caught:
            add_ground_layer(assets, development, layer(**bad))
        assert caught.value.code == "invalid_parameters", bad
    for origin in ([30001.0, 10001.0], [19990.0, 10001.0]):  # empty cells: nothing walks there
        with pytest.raises(ToolFailure) as caught:
            add_ground_layer(assets, development, layer(origin=origin))
        assert "no terrain" in str(caught.value) and caught.value.code == "invalid_parameters"
    with pytest.raises(ToolFailure) as caught:  # more cells than a layer takes
        add_ground_layer(assets, development, layer(origin=[0.0, 5.0], size=[40000.0, 40000.0]))
    assert "covers 20 cells" in str(caught.value)
    with pytest.raises(ToolFailure) as caught:  # terrain without a floor collision file
        add_ground_layer(assets, development, layer(origin=[80001.0, 80001.0]))
    assert caught.value.code == "asset_unsupported"


def test_the_rim_is_a_wall_whose_angle_follows_the_spacing(development):
    open_world(development)
    assets = Assets(development, Artifacts(development))
    steep = add_ground_layer(assets, development, layer(rim=0.9))  # default spacing 4 / 32, refined to fit
    assert steep["layer"]["rim_wall_degrees"] == 60.9 and steep["cells"][0]["highest"] == 500.9
    coarse = add_ground_layer(assets, development, layer(rim=0.9, spacing=2.0))
    assert coarse["layer"]["rim_wall_degrees"] == 24.2 and coarse["cells"][0]["grid"] == [3, 3]
    assert "24 degrees" in coarse["warnings"][0] and steep["warnings"] == []
    assert add_ground_layer(assets, development, layer(rim=0.0))["layer"]["rim_wall_degrees"] is None
