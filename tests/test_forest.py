"""A scattered forest on rebuilt ground (synthetic data only)."""

import random
import struct

import pytest
from test_mod_write import donor_mod
from test_sculpt import open_world
from test_stage_check import archive as plain_archive
from test_stage_layout import lot, pack_schema

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.encounters import SCHEMAS
from ddda_mcp.forest import forest_archive, scatter, tree_kinds
from ddda_mcp.game_parameters import parse
from ddda_mcp.mod_write import static_mod_from_geometry
from ddda_mcp.new_cells import cell_sub_target
from ddda_mcp.scenery_area import scenery_area

LOT = 0x15302EF4


def shaped(width, height):
    half = width / 2
    points = [(-half, 0.0, -half), (half, 0.0, -half), (-half, 0.0, half), (half, height, half)]
    return static_mod_from_geometry(donor_mod(), points, [(0, 2, 1), (1, 2, 3)])


def placed(index, name):
    return struct.pack("<ii", index, 46) + pack_schema(SCHEMAS[46], (name,))


def wooded_cell(config, m=50, n=52):
    """A detail archive with a tree, a bush and a boulder among its large objects."""
    cell = f"{m}m{n}n"
    layout = lot(
        [placed(0, f"om0524_{cell}_U100"), placed(1, f"om0531_{cell}_U101"), placed(2, f"om1529_{cell}_U102")]
    )
    path = config.game / cell_sub_target(m, n)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        plain_archive(
            [
                (f"scr/st100/etc/st100_{cell}_s00", LOT, layout),
                ("model/om/om0520/model/om0524", 0x58A15856, shaped(1000.0, 3000.0)),
                ("model/om/om0530/model/om0531", 0x58A15856, shaped(550.0, 420.0)),
                ("model/om/om1525/model/om1529", 0x58A15856, shaped(1800.0, 2000.0)),
            ]
        )
    )
    return path


def test_trees_are_the_tall_plant_models(development):
    assert tree_kinds(wooded_cell(development).read_bytes()) == {"om0524": (1000, 3000)}


def test_scatter_keeps_trees_apart_off_steep_ground_and_out_of_clearings():
    def ground(x, z):
        return 2.0 * x if x > 6000 else 100.0  # a steep bank east of 6,000

    places = scatter(
        (0, 0, 10000, 10000), ground, 150, random.Random(3), spacing=400.0, clear=[(2000, 2000, 1500)]
    )
    assert len(places) > 100
    for i, (x, y, z) in enumerate(places):
        assert y == 100.0 and x < 6000 and (x - 2000) ** 2 + (z - 2000) ** 2 >= 1500**2
        assert all((x - a) ** 2 + (z - b) ** 2 >= 400.0**2 for a, _y, b in places[:i])
    assert scatter((0, 0, 10000, 10000), lambda x, z: None, 10, random.Random(1)) == []


def test_a_forest_archive_holds_copies_of_the_donors_trees_at_new_places(development):
    wooded_cell(development)
    assets = Assets(development, Artifacts(development))
    built = forest_archive(assets, development, "51m52n", "50m52n", lambda x, z: 250.0, trees=40, seed=2)
    assert built["trees"] == 40 and built["kinds"] == {"om0524": 40}
    raw = assets.read(built["repacked_archive_id"], "asset_archive")[1]
    (row,) = [r for r in arc_table(raw) if r["type_hash"] == LOT]
    assert row["name"].replace("\\", "/").endswith("st100_51m52n_s00")
    values = {f.path: f.value for f in parse(unpack_entry(raw, row))[1]}
    assert sorted(values[f"$/{i}/index"] for i in range(40)) == list(range(40))
    turns = set()
    for i in range(40):
        assert values[f"$/{i}/mName"].startswith("om0524_")
        x, y, z = (values[f"$/{i}/mPosition/{a}"] for a in range(3))
        assert 20000 < x < 30000 and 10000 < z < 20000 and y == 250.0
        size = values[f"$/{i}/mScale/0"]
        assert 0.8 <= size <= 1.25 and size == values[f"$/{i}/mScale/1"] == values[f"$/{i}/mScale/2"]
        turns.add(values[f"$/{i}/mAngle/1"])
    assert len(turns) == 40
    with pytest.raises(ToolFailure):
        forest_archive(assets, development, "51m52n", "50m52n", lambda x, z: 250.0, kinds=["om0999"])
    with pytest.raises(ToolFailure):
        forest_archive(assets, development, "51m52n", "50m52n", lambda x, z: None)


def test_a_forest_on_a_scenery_area_is_hosted_beside_it_and_keeps_clear_of_a_tower(development):
    open_world(development)
    wooded_cell(development)
    assets = Assets(development, Artifacts(development))
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "towers": [{"at": [25000.0, 15000.0], "height": 2000.0}],
        "forest": {"like": "50m52n", "trees": 60},
    }
    report = scenery_area(assets, development, spec)
    (row,) = report["forest"]
    assert row["trees"] == 60 and row["host"] == cell_sub_target(50, 52)
    hosted = next(a for a in report["archives"] if a["target"] == cell_sub_target(50, 52))
    raw = assets.read(hosted["repacked_archive_id"], "asset_archive")[1]
    (layout,) = [r for r in arc_table(raw) if r["type_hash"] == LOT]
    values = {f.path: f.value for f in parse(unpack_entry(raw, layout))[1]}
    trees = [i for i in range(63) if values[f"$/{i}/mPosition/2"] >= 10000.0]
    assert len(trees) == 60  # after the host's own three records
    for i in trees:
        x, y, z = (values[f"$/{i}/mPosition/{a}"] for a in range(3))
        assert (x - 25000.0) ** 2 + (z - 15000.0) ** 2 >= 1750.0**2 and y == pytest.approx(250.0, abs=1.0)
    with pytest.raises(ToolFailure):
        scenery_area(assets, development, {**spec, "forest": {"trees": 60}})  # no donor named
