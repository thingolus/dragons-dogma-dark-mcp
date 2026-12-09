import math
import struct

import pytest
from test_mod_mesh import build_mod
from test_mod_write import QUAD, TRIANGLES, donor_mod
from test_sbc import grid
from test_stage_check import archive
from test_stage_layout import light_record, lot, target_record
from test_way import NODES
from test_way import build_way as way_fixture

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.encounters import encounter_fields
from ddda_mcp.mod_mesh import mesh_positions, parse_mod
from ddda_mcp.mod_write import deform_heights, static_mod_from_geometry
from ddda_mcp.sbc import (
    build_sbc,
    bvh_leaves,
    collision_triangles,
    collision_vertices,
    deform_collision,
    parse_sbc,
    refit_collision,
)
from ddda_mcp.stage_check import named_candidate, preflight
from ddda_mcp.terrain import brush_delta, sculpt_stage
from ddda_mcp.way import parse_way, shift_waypoints

MOD, SBC, LOT, WAY = 0x58A15856, 0x51FC779F, 0x15302EF4, 0x5F36B659


def test_brush_delta_shape_limits_and_validation():
    delta = brush_delta([{"x": 100.0, "z": 50.0, "radius": 20.0, "height": 8.0}])
    assert delta(100.0, 0.0, 50.0) == 8.0
    assert delta(110.0, 0.0, 50.0) == pytest.approx(4.0)
    assert delta(120.0, 0.0, 50.0) == 0.0 and delta(500.0, 0.0, 50.0) == 0.0
    plateau = brush_delta([{"x": 0.0, "z": 0.0, "radius": 10.0, "height": -6.0, "inner_radius": 4.0, "min_y": 0.0, "max_y": 5.0}])
    assert plateau(3.0, 1.0, 0.0) == -6.0 and plateau(7.0, 1.0, 0.0) == pytest.approx(-3.0)
    assert plateau(3.0, 9.0, 0.0) == 0.0 and plateau(3.0, -1.0, 0.0) == 0.0
    both = brush_delta([{"x": 0.0, "z": 0.0, "radius": 10.0, "height": 2.0}] * 2)
    assert both(0.0, 0.0, 0.0) == 4.0
    for bad in (
        [],
        [{"x": 0.0, "z": 0.0, "radius": 0.0, "height": 1.0}],
        [{"x": 0.0, "z": 0.0, "radius": 5.0, "height": 0.0}],
        [{"x": 0.0, "z": 0.0, "radius": 5.0, "height": 1.0, "inner_radius": 5.0}],
        [{"x": 0.0, "z": 0.0, "radius": 5.0, "height": 1.0, "min_y": 3.0, "max_y": 1.0}],
        [{"x": 0.0, "radius": 5.0, "height": 1.0}],
        [{"x": math.nan, "z": 0.0, "radius": 5.0, "height": 1.0}],
    ):
        with pytest.raises(ToolFailure):
            brush_delta(bad)


def test_refit_collision_is_identity_without_a_move_and_refits_after_one():
    vertices, triangles = grid(6)
    raw = build_sbc(vertices, triangles, group_flags=[1, 0x2050], triangle_groups=[i % 2 for i in range(72)])
    assert refit_collision(raw)[0] == raw
    rewritten, stats = refit_collision(raw, rewrite_all=True)
    assert rewritten == raw
    # 72 faces in the part tree plus the one part in the tree over parts
    assert stats["leaf_slots"] == stats["leaf_slots_as_stored"] == 73
    assert stats["node_slots"] == stats["node_slots_as_stored"]
    target = vertices.index((3.0, 5.0, 3.0))
    moved, stats = refit_collision(raw, {target: (3.0, 40.0, 3.0)})
    model = parse_sbc(moved)
    assert stats["moved_vertices"] == 1 and model["box_max"][1] == 40.0
    assert model["parts"][0]["box_max"][1] == 40.0
    assert collision_vertices(moved, model)[target] == (3.0, 40.0, 3.0)
    assert bvh_leaves(moved, model) == bvh_leaves(raw, parse_sbc(raw))
    before, after = collision_triangles(raw, parse_sbc(raw)), collision_triangles(moved, model)
    assert [t["indices"] for t in before] == [t["indices"] for t in after]
    assert [t["attributes"] for t in before] == [t["attributes"] for t in after]
    changed = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a["normal"] != b["normal"]]
    assert changed and all(target in before[i]["indices"] for i in changed)
    for tri in after:
        length = math.sqrt(sum(c * c for c in tri["normal"]))
        assert length == pytest.approx(1.0, abs=1e-5)
    # every leaf box of the refitted tree still encloses its triangle
    chunk = model["chunks"][0]
    for node in range(chunk["nodes"]):
        at = chunk["offset"] + 0x40 + 112 * node
        mask = moved[at]
        children = struct.unpack_from("<4H", moved, at + 4)
        for slot in range(4):
            if mask & (0x10 << slot):
                hi_y = struct.unpack_from("<f", moved, at + 64 + 16 + 4 * slot)[0]
                points = [collision_vertices(moved, model)[i] for i in after[children[slot]]["indices"]]
                assert hi_y >= max(p[1] for p in points)


def test_refit_collision_refuses_collapse_and_bad_input():
    vertices, triangles = grid(3)
    raw = build_sbc(vertices, triangles)
    with pytest.raises(ToolFailure):
        refit_collision(raw, {0: vertices[1]})
    with pytest.raises(ToolFailure):
        refit_collision(raw, {999: (0.0, 0.0, 0.0)})
    with pytest.raises(ToolFailure):
        refit_collision(raw, {0: (0.0, math.inf, 0.0)})
    with pytest.raises(ToolFailure):
        deform_collision(raw, lambda x, y, z: math.nan)


def test_deform_collision_moves_only_what_the_brush_reaches():
    vertices, triangles = grid(6)
    raw = build_sbc(vertices, triangles)
    delta = brush_delta([{"x": 0.0, "z": 0.0, "radius": 2.5, "height": 10.0}])
    moved, stats = deform_collision(raw, delta)
    after = collision_vertices(moved, parse_sbc(moved))
    assert stats["moved"] == sum(1 for x, _y, z in vertices if math.hypot(x, z) < 2.5)
    for old, new in zip(vertices, after, strict=True):
        assert (new[0], new[2]) == (old[0], old[2])
        assert new[1] == pytest.approx(old[1] + delta(*old), abs=1e-4)
    assert deform_collision(raw, lambda x, y, z: 0.0)[0] == raw


def test_deform_heights_moves_vertices_shears_normals_and_refits_bounds():
    raw = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    assert deform_heights(raw, lambda x, y, z: 0.0)[0] == raw
    delta = brush_delta([{"x": 10.0, "z": 10.0, "radius": 8.0, "height": 6.0}])
    moved, stats = deform_heights(raw, delta)
    assert (stats["vertices"], stats["moved"], stats["meshes_changed"]) == (4, 1, 1)
    assert stats["largest_raise"] == 6.0 and stats["normals_sheared"] == 1
    before, after = parse_mod(raw), parse_mod(moved)
    old = mesh_positions(raw, before, before["meshes"][0])
    new = mesh_positions(moved, after, after["meshes"][0])
    assert [new[i] for i in range(3)] == [old[i] for i in range(3)] and new[3] == (10.0, 8.0, 10.0)
    assert after["box_max"][1] == 8.0 and after["box_min"] == before["box_min"]
    mesh_off = struct.unpack_from("<I", moved, 0x30)[0]
    envelope = mesh_off + 48
    assert struct.unpack_from("<3f", moved, envelope + 48)[1] == 8.0
    centre_and_radius = struct.unpack_from("<4f", moved, envelope + 16)
    assert all(math.dist(centre_and_radius[:3], p) <= centre_and_radius[3] + 1e-3 for p in new.values())
    vbuf = struct.unpack_from("<I", moved, 0x34)[0]
    assert moved[vbuf : vbuf + 3 * 28] == raw[vbuf : vbuf + 3 * 28]
    # a slope rising toward +x tilts an up-facing normal toward -x
    slope, _ = deform_heights(raw, lambda x, y, z: 0.5 * x)
    assert slope[vbuf + 28 + 12] < raw[vbuf + 28 + 12] and slope[vbuf + 28 + 13] <= raw[vbuf + 28 + 13]


def test_deform_heights_refuses_models_outside_the_static_layout():
    other = build_mod([(0x5E7F202C, 28, [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0)], [0, 1, 2, 3])])
    with pytest.raises(ToolFailure) as failure:
        deform_heights(other, lambda x, y, z: 1.0)
    assert failure.value.code == "model_unsupported"


def test_shift_waypoints_moves_nodes_and_recomputes_costs():
    raw = way_fixture(NODES)
    assert shift_waypoints(raw, lambda x, y, z: 0.0)[0] == raw
    moved, stats = shift_waypoints(raw, brush_delta([{"x": 10.0, "z": 10.0, "radius": 5.0, "height": 30.0}]))
    assert stats == {"nodes": 3, "moved": 1, "largest_shift": 30.0}
    before, after = parse_way(raw), parse_way(moved)
    assert after["nodes"][0]["position"] == (10.0, 30.0, 10.0)
    assert [n["position"] for n in after["nodes"][1:]] == [n["position"] for n in before["nodes"][1:]]
    assert [[e["target"] for e in n["edges"]] for n in after["nodes"]] == [[e["target"] for e in n["edges"]] for n in before["nodes"]]
    assert after["nodes"][0]["edges"][0]["cost"] == after["nodes"][1]["edges"][0]["cost"] != 0.5
    assert after["nodes"][2]["refs"] == before["nodes"][2]["refs"]
    with pytest.raises(ToolFailure):
        shift_waypoints(raw, lambda x, y, z: -50.0)


def open_world(config):
    """Synthetic stage 100: one cell archive, a layout, a waypoint tile and a master backdrop."""
    model = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    vertices, triangles = grid(6)
    collision = build_sbc(vertices, triangles)
    files = {
        "stage/stage100/split/m50/n50/st100_51m52n.arc": archive(
            [
                ("scr\\st100\\model\\m50\\st100_51m52n", MOD, model),
                ("scr\\st100\\collision\\m50\\marge\\st100h_51m52n_mrg00", SBC, collision),
                ("scr\\st100\\model\\water\\st100_w00_river", MOD, model),
                ("model\\om\\om0530\\model\\om0531", MOD, model),
            ]
        ),
        "stage/stage100/lot/m50/st100_50m50n_lot.arc": archive(
            [("scr\\st100\\etc\\st100_50m50n_e145", LOT, lot([light_record(0), target_record(1)]))]
        ),
        "stage/stage100/split_way/m50/n50/st100_50m50n_way.arc": archive(
            [("scr\\st100\\etc\\st100h_50m50n_mrg00", WAY, way_fixture(NODES))]
        ),
        "stage/stage100/stage100.arc": archive([("scr\\st100\\model\\st100_all00", MOD, model)]),
        "stage/stage100/split/m50/n50/st100_58m58n.arc": archive(
            [("scr\\st100\\model\\m50\\st100_58m58n", MOD, model)]
        ),
    }
    for path, raw in files.items():
        target = config.game / "nativePC" / "rom" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return files


BRUSHES = [
    {"x": 0.0, "z": 0.0, "radius": 30.0, "height": 40.0},
    {"x": 20006.0, "z": 10006.0, "radius": 9.0, "height": 3.0},
]


def test_sculpt_stage_edits_cell_geometry_layouts_and_waypoints_in_world_space(development):
    files = open_world(development)
    assets = Assets(development, Artifacts(development))
    result = sculpt_stage(assets, development, 100, BRUSHES)
    assert result["archives_considered"] == 4
    assert result["changed_entries"] == {"mod": 1, "sbc": 1, "way": 1, "lot": 1}
    assert result["geometry_in_unknown_coordinates"] == 1 and result["not_editable"] == []
    by_layer = {a["layer"]: a for a in result["archives"]}
    assert set(by_layer) == {"split", "lot", "split_way"}
    delta = brush_delta(BRUSHES)

    _, cell = assets.read(by_layer["split"]["repacked_archive_id"], "asset_archive")
    original = files["stage/stage100/split/m50/n50/st100_51m52n.arc"]
    rows, base_rows = arc_table(cell), arc_table(original)
    model = unpack_entry(cell, rows[0])
    parsed = parse_mod(model)
    positions = mesh_positions(model, parsed, parsed["meshes"][0])
    for index, (x, y, z) in enumerate(QUAD):
        assert positions[index][1] == pytest.approx(y + delta(x + 20000.0, y, z + 10000.0), abs=1e-4)
    assert positions[3][1] > 2.5
    collision = unpack_entry(cell, rows[1])
    assert max(v[1] for v in collision_vertices(collision, parse_sbc(collision))) > 5.0
    for untouched in (2, 3):
        assert unpack_entry(cell, rows[untouched]) == unpack_entry(original, base_rows[untouched])

    _, layout_archive = assets.read(by_layer["lot"]["repacked_archive_id"], "asset_archive")
    values = {f.path: f.value for f in encounter_fields(unpack_entry(layout_archive, arc_table(layout_archive)[0]))[1]}
    assert (values["$/0/mPosition/0"], values["$/0/mPosition/1"], values["$/0/mPosition/2"]) == (0.0, 40.0, 0.0)

    _, way_archive = assets.read(by_layer["split_way"]["repacked_archive_id"], "asset_archive")
    nodes = parse_way(unpack_entry(way_archive, arc_table(way_archive)[0]))["nodes"]
    assert nodes[0]["position"][1] == pytest.approx(delta(10.0, 0.0, 10.0), abs=1e-4)
    assert nodes[1]["position"][1] == 0.0

    for path, raw in files.items():
        assert (development.game / "nativePC" / "rom" / path).read_bytes() == raw
    pairs = [(a["target"], a["repacked_archive_id"]) for a in result["archives"]]
    ok, reports = preflight(development, assets, pairs)
    assert ok and all(r["verdict"] == "clean" for r in reports)


def test_sculpt_stage_treats_an_interior_master_as_world_space_and_reports_nothing_to_do(development):
    model = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    target = development.game / "nativePC" / "rom" / "stage" / "stage900" / "stage900.arc"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(archive([("scr\\st900\\model\\st900_md00", MOD, model), ("model\\om\\om1\\model\\om1", MOD, model)]))
    assets = Assets(development, Artifacts(development))
    result = sculpt_stage(assets, development, 900, [{"x": 10.0, "z": 10.0, "radius": 4.0, "height": 5.0}])
    (changed,) = result["archives"]
    assert changed["layer"] == "master" and [e["name"] for e in changed["changed"]] == ["scr\\st900\\model\\st900_md00"]
    assert changed["changed"][0]["moved"] == 1
    with pytest.raises(ToolFailure):
        sculpt_stage(assets, development, 900, [{"x": 5000.0, "z": 5000.0, "radius": 4.0, "height": 5.0}])
    with pytest.raises(ToolFailure):
        sculpt_stage(assets, development, 901, [{"x": 10.0, "z": 10.0, "radius": 4.0, "height": 5.0}])


def test_sculpt_terrain_tool_checks_each_archive_and_warns_about_sparse_ground(development):
    import asyncio

    from mcp import Client

    from ddda_mcp.server import create_server

    open_world(development)

    async def run():
        server, _app = create_server(development)
        async with Client(server) as client:
            result = await client.call_tool("sculpt_terrain", {"stage": 100, "brushes": BRUSHES})
            assert not result.is_error
            data = result.structured_content["data"]
            assert data["changed_entries"] == {"mod": 1, "sbc": 1, "way": 1, "lot": 1}
            assert [a["verdict"] for a in data["archives"]] == ["clean"] * 3
            assert all(a["new_findings"] == [] for a in data["archives"])
            assert len(data["warnings"]) == 2 and data["native_acceptance"] == "unverified"
            far = [{"x": 900000.0, "z": 900000.0, "radius": 10.0, "height": 5.0}]
            assert (await client.call_tool("sculpt_terrain", {"stage": 100, "brushes": far})).is_error
            bad = [{"x": 0.0, "z": 0.0, "radius": -1.0, "height": 5.0}]
            assert (await client.call_tool("sculpt_terrain", {"stage": 100, "brushes": bad})).is_error

    asyncio.run(run())


def test_named_candidate_reads_a_sculpt_record(tmp_path):
    (tmp_path / "sculpt_S.json").write_text(
        '{"archives": [{"target": "nativePC/rom/a.arc", "asset": "1"}, {"target": "nativePC/rom/b.arc", "asset": "2"}]}',
        encoding="utf-8",
    )
    assert named_candidate(tmp_path, "S") == [("nativePC/rom/a.arc", "1"), ("nativePC/rom/b.arc", "2")]
    with pytest.raises(ToolFailure):
        named_candidate(tmp_path, "Q")


def test_ground_heights_reads_cell_collision_in_world_coordinates(development):
    from ddda_mcp.stage_scene import ground_heights

    open_world(development)
    cache = {}
    on_ridge = ground_heights(development, 100, 20001.0, 10003.0, cache)
    assert on_ridge["heights"] == [5.0] and on_ridge["collision_files"] == 1
    assert ground_heights(development, 100, 20000.5, 10000.5, cache)["heights"] == [0.0]
    assert ground_heights(development, 100, 20900.0, 10900.0, cache)["heights"] == []
    assert ground_heights(development, 100, -400000.0, 0.0, cache)["collision_files"] == 0
    assert ("rows", 100) in cache


def test_sculpt_record_round_trips_through_named_candidate(development, tmp_path):
    from ddda_mcp.terrain import save_sculpt_record, sculpt_record_path, sculpt_report

    open_world(development)
    assets = Assets(development, Artifacts(development))
    report = sculpt_report(assets, development, 100, BRUSHES)
    assert [a["verdict"] for a in report["archives"]] == ["clean"] * 3 and len(report["warnings"]) == 2
    folder = tmp_path / "records"
    path = save_sculpt_record(folder, "hill_1", report, BRUSHES)
    assert path.name == "sculpt_hill_1.json"
    pairs = named_candidate(folder, "hill_1")
    assert pairs == [(a["target"], a["repacked_archive_id"]) for a in report["archives"]]
    for bad in ("hill_1", "T", "d2", "", "1st", "a b", "x" * 25, None, "../up"):
        with pytest.raises(ToolFailure):
            sculpt_record_path(folder, bad)
