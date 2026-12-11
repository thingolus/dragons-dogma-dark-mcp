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
    from ddda_mcp.new_cells import cell_lot_target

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
