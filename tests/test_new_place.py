"""replace_stage_ground on a synthetic stage. No game assets."""

import asyncio
import hashlib
import json
import math
import struct

import pytest
from test_mod_remove import three_meshes
from test_sbc import grid
from test_stage_check import LOT, MOD, NAV, SBC, archive
from test_stage_layout import light_record, lot

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import mesh_positions, parse_mod
from ddda_mcp.nav import build_nav, navigation_summary
from ddda_mcp.new_place import replace_stage_ground
from ddda_mcp.sbc import _part_positions, build_sbc, parse_sbc

MASTER = "nativePC/rom/stage/stage900/stage900.arc"
NAV_TARGET = "nativePC/rom/stage/stage900/stage900_nav.arc"
HEIGHTS = [[0.0, 0.0, 0.0, 0.0], [0.0, 30.0, 30.0, 0.0], [0.0, 30.0, 30.0, 0.0], [0.0, 0.0, 0.0, 0.0]]


def floor_collision():
    """A 6 by 6 unit floor (flag 0x1) and a wall (flag 0x2000) on its x = 0 edge."""
    vertices, triangles = grid(6)
    base = len(vertices)
    vertices = vertices + [(0.0, -1.0, 0.0), (0.0, 9.0, 0.0), (0.0, -1.0, 6.0), (0.0, 9.0, 6.0)]
    triangles = triangles + [(base, base + 1, base + 2), (base + 2, base + 1, base + 3)]
    groups = [0] * (len(triangles) - 2) + [1, 1]
    return build_sbc(vertices, triangles, group_flags=[1, 0x2000], triangle_groups=groups)


@pytest.fixture
def stage(development):
    rom = development.game / "nativePC" / "rom" / "stage" / "stage900"
    rom.mkdir(parents=True)
    master = archive(
        [
            ("scr\\st900\\model\\st900_md00", MOD, three_meshes()),
            ("scr\\st900\\collision\\st900h_mrg00", SBC, floor_collision()),
            ("scr\\st900\\collision\\st900e_mrg00", SBC, floor_collision()),
        ]
    )
    (rom / "stage900.arc").write_bytes(master)
    vertices, triangles = grid(6)
    (rom / "stage900_nav.arc").write_bytes(
        archive([("scr\\st900\\nav\\st900", NAV, build_nav(vertices, triangles))])
    )
    return development, Assets(development, Artifacts(development)), master


def spec(**changes):
    return {
        "model": "st900_md00",
        "heights": HEIGHTS,
        "size_x": 6.0,
        "size_z": 6.0,
        "origin": [0.0, 0.0],
        "template_mesh": 0,
        "remove_meshes": [1],
        "collision": ["st900h_mrg00"],
        "cut_regions": [{"x": 3.0, "z": 3.0, "radius": 1.6}],
        **changes,
    }


def test_replaces_ground_in_model_collision_and_navmesh(stage):
    config, assets, master = stage
    report = replace_stage_ground(assets, config, 900, spec(navigation=True, wall_inset=0.5))
    assert report["native_acceptance"] == "unverified"
    assert report["model"]["meshes"] == [3, 3] and report["model"]["new_mesh"] == 2
    assert [a["target"] for a in report["archives"]] == [MASTER, NAV_TARGET]
    assert all(a["verdict"] == "clean" and a["new_findings"] == [] for a in report["archives"])
    _, raw = assets.read(report["archives"][0]["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    model = unpack_entry(raw, rows[0])
    parsed, original = parse_mod(model), parse_mod(three_meshes())
    kept = [mesh_positions(three_meshes(), original, original["meshes"][k]) for k in (0, 2)]
    assert [mesh_positions(model, parsed, parsed["meshes"][k]) for k in (0, 1)] == kept
    assert len(mesh_positions(model, parsed, parsed["meshes"][2])) == 16
    physics = unpack_entry(raw, rows[1])
    (cut,) = report["collision"]
    assert cut["cut"]["removed_triangles"] > 0 and cut["entry"] == "st900h_mrg00"
    parts = _part_positions(physics, parse_sbc(physics))
    (ground,) = [part for part, rows_ in parts.items() if len(rows_) == 18]  # 4 by 4 heights: 3 by 3 quads
    old = [row for part in sorted(parts) if part != ground for row in parts[part]]
    inside = [pos for pos, _g in old if all(math.hypot(p[0] - 3.0, p[2] - 3.0) < 1.6 for p in pos)]
    assert inside == [] and len(old) == 72 + 2 - cut["cut"]["removed_triangles"]
    assert sum(1 for _pos, g in old if g == 1) == 2  # the wall is kept
    assert unpack_entry(raw, rows[2]) == unpack_entry(
        master, arc_table(master)[2]
    )  # second collision untouched
    _, nav_archive = assets.read(report["archives"][1]["repacked_archive_id"], "asset_archive")
    generated = navigation_summary(unpack_entry(nav_archive, arc_table(nav_archive)[0]))
    assert generated["nodes"] == report["navigation"]["generated"]["nodes"] > 0
    assert report["navigation"]["stats"]["wall_inset"]["moved_vertices"] > 0


def test_the_template_mesh_itself_can_be_replaced(stage):
    config, assets, _master = stage
    report = replace_stage_ground(assets, config, 900, spec(remove_meshes=[0, 1]))
    assert report["model"]["meshes"] == [3, 2] and report["model"]["new_mesh"] == 1
    _, raw = assets.read(report["archives"][0]["repacked_archive_id"], "asset_archive")
    model = unpack_entry(raw, arc_table(raw)[0])
    parsed, original = parse_mod(model), parse_mod(three_meshes())
    assert parsed["meshes"][1]["material"] == original["meshes"][0]["material"]
    assert mesh_positions(model, parsed, parsed["meshes"][0]) == mesh_positions(
        three_meshes(), original, original["meshes"][2]
    )


def test_placements_on_the_old_ground_follow_the_new_one(stage, monkeypatch):
    config, assets, master = stage
    placed = lot([light_record(0), light_record(1), light_record(2)])
    rows = arc_table(master)
    entries = [(r["name"], r["type_hash"], unpack_entry(master, r)) for r in rows]
    (config.game / MASTER).write_bytes(
        archive(entries + [("scr\\st900\\etc\\st900_00m00n_e06", LOT, placed)])
    )
    import ddda_mcp.terrain as terrain

    seen = []

    def fake_shift(payload, delta):
        # Placements on the old floor (y 0) inside, on it outside, and high above it inside.
        for position in ((2.0, 0.0, 2.0), (50.0, 0.0, 50.0), (2.0, 400.0, 2.0)):
            seen.append(delta(*position))
        return payload + b"moved", {"placements": 3, "moved": 1, "largest_shift": seen[0]}

    monkeypatch.setattr(terrain, "_shift_layout", fake_shift)
    report = replace_stage_ground(assets, config, 900, spec(reseat_placements=True))
    assert seen[0] == pytest.approx(30.0, abs=0.5) and seen[1] == 0.0 and seen[2] == 0.0
    assert report["placements"]["moved"] == 1 and report["placements"]["entries"][0]["entry"].endswith("e06")
    _, raw = assets.read(report["archives"][0]["repacked_archive_id"], "asset_archive")
    assert unpack_entry(raw, arc_table(raw)[3]) == placed + b"moved"
    assert replace_stage_ground(assets, config, 900, spec())["placements"] is None


def test_only_placements_on_removed_ground_follow(stage, monkeypatch):
    """A placement on kept geometry stays where it is, even inside the new ground's area."""
    config, assets, _master = stage
    import ddda_mcp.terrain as terrain

    seen = []

    def fake_shift(payload, delta):
        # On the cut floor (y 0 near the centre), and on a kept floor 400 up at the same spot.
        seen.extend([delta(3.2, 0.0, 3.4), delta(3.2, 400.0, 3.4), delta(0.2, 0.0, 5.8)])
        return payload, {"placements": 3, "moved": 0, "largest_shift": 0.0}

    rows = arc_table(_master)
    entries = [(r["name"], r["type_hash"], unpack_entry(_master, r)) for r in rows]
    placed = lot([light_record(0)])
    (config.game / MASTER).write_bytes(
        archive(entries + [("scr\\st900\\etc\\st900_00m00n_e06", LOT, placed)])
    )
    monkeypatch.setattr(terrain, "_shift_layout", fake_shift)
    replace_stage_ground(assets, config, 900, spec(remove_meshes=[], reseat_placements=True))
    assert seen[0] != 0.0  # stood on a cut triangle
    assert seen[1] == 0.0  # far above anything removed
    assert seen[2] == 0.0  # on floor outside the cut


def test_the_new_part_keeps_the_first_parts_group_id_after_a_cut(stage):
    from test_sbc_cut import three_parts

    config, assets, master = stage
    rows = arc_table(master)
    entries = [(r["name"], r["type_hash"], unpack_entry(master, r)) for r in rows]
    entries[1] = (entries[1][0], SBC, three_parts())  # part group ids 0, 7, 9
    (config.game / MASTER).write_bytes(archive(entries))
    report = replace_stage_ground(
        assets, config, 900, spec(remove_meshes=[], cut_regions=[{"x": 2.0, "z": 2.0, "radius": 1.5}])
    )
    assert report["collision"][0]["cut"]["rebuilt_parts"] == [0]
    assert report["collision"][0]["new_part"]["group"] == 0


def test_start_positions_over_the_new_ground_move_onto_it(stage, monkeypatch):
    from test_sculpt import _fake_start_file

    config, assets, master = stage
    table = {
        "$/0:mQuality": 2,
        "$/1:InfoList/1:mpArray/0/0:Pos/0": 3.0,
        "$/1:InfoList/1:mpArray/0/0:Pos/1": 5.0,
        "$/1:InfoList/1:mpArray/0/0:Pos/2": 3.0,
        "$/1:InfoList/1:mpArray/0/0:Pos/3": 0.0,
        "$/1:InfoList/1:mpArray/0/1:Ang": 0.5,
        "$/1:InfoList/1:mpArray/1/0:Pos/0": 50.0,
        "$/1:InfoList/1:mpArray/1/0:Pos/1": 0.0,
        "$/1:InfoList/1:mpArray/1/0:Pos/2": 50.0,
        "$/1:InfoList/1:mpArray/1/0:Pos/3": 0.0,
        "$/1:InfoList/1:mpArray/1/1:Ang": 0.0,
    }
    restart = _fake_start_file(monkeypatch, table)
    rows = arc_table(master)
    entries = [(r["name"], r["type_hash"], unpack_entry(master, r)) for r in rows]
    entries.append(("scr\\st900\\etc\\st900_HG_restart", 0x671F21DA, restart))
    (config.game / MASTER).write_bytes(archive(entries))
    report = replace_stage_ground(assets, config, 900, spec(snap_start_points=True))
    (moved,) = report["start_points_moved"]["points"]
    assert (moved["role"], moved["record"]) == ("restart", 0)
    assert moved["after"]["position"][1] == pytest.approx(30.0, abs=0.5)  # onto the plateau of HEIGHTS
    assert [a["target"] for a in report["archives"]] == [MASTER]
    assert report["archives"][0]["verdict"] == "clean"
    assert 30.0 in [round(h) for h in report["start_positions"][0]["ground"]]
    assert len(report["warnings"]) == 1 and "restart position 1" in report["warnings"][0]  # outside the stage
    assert replace_stage_ground(assets, config, 900, spec())["start_points_moved"] is None


def test_an_open_world_cell_keeps_its_walls_and_works_in_world_coordinates(development):
    from test_sculpt import open_world

    from ddda_mcp.preview import stage_triangles

    open_world(development)  # cell 51m52n: world x 20000.., z 10000..; floor grid 0..6 local
    assets = Assets(development, Artifacts(development))
    target = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
    report = replace_stage_ground(
        assets,
        development,
        100,
        spec(
            model="st100_51m52n",
            collision=["st100h_51m52n_mrg00"],
            origin=[20000.0, 10000.0],
            remove_meshes=[],
            cut_regions=[{"x": 20003.0, "z": 10003.0, "radius": 1.6}],
            cell="51m52n",
        ),
    )
    assert [a["target"] for a in report["archives"]] == [target] and report["archives"][0][
        "verdict"
    ] == "clean"
    assert report["collision"][0]["cut"]["removed_triangles"] > 0
    raw, _ = stage_triangles(
        development, assets, 100, "h", report["archives"][0]["repacked_archive_id"], cell="51m52n"
    )
    values = struct.unpack(f"<{len(raw) // 4}f", raw)
    xs, ys = values[0::3], values[1::3]
    assert min(xs) >= 20000.0 and max(xs) <= 20006.0 and max(ys) == pytest.approx(30.0)
    for bad in ({"navigation": True}, {"cell": None}, {"cell": "10m10n"}):
        with pytest.raises(ToolFailure):
            replace_stage_ground(
                assets,
                development,
                100,
                spec(
                    model="st100_51m52n",
                    collision=["st100h_51m52n_mrg00"],
                    origin=[20000.0, 10000.0],
                    remove_meshes=[],
                    **{"cell": "51m52n", **bad},
                ),
            )
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, development, 900, spec(cell="51m52n"))
    from ddda_mcp.new_place import ground_options

    options = ground_options(development, 100, "51m52n")
    assert options["cell"] == "51m52n" and [c["name"] for c in options["collision"]] == [
        "st100h_51m52n_mrg00"
    ]
    assert "st100_51m52n" in [m["name"] for m in options["models"]] and options["navigation_archive"] is False
    for cell in (None, "10m10n"):
        with pytest.raises(ToolFailure):
            ground_options(development, 100, cell)


def test_blend_edges_meets_the_old_surface_at_the_edge():
    from ddda_mcp.new_place import blend_edges

    flat = [[100.0] * 5 for _ in range(5)]
    out, stats = blend_edges(flat, 8.0, 8.0, (0.0, 0.0), 4.0, lambda x, z: [10.0] if x < 7.0 else [])
    assert out[0][0] == 10.0 and out[2][2] == 100.0  # edge on the old ground; centre untouched
    assert 10.0 < out[1][1] < 100.0  # halfway in: a smooth ramp
    assert out[2][4] == 100.0 and stats["no_old_surface"] == 5  # no old ground under the x = 8 column
    assert stats["blended_points"] == 24 - 5 and stats["largest_change"] == 90.0  # all but the centre point


def test_edge_blend_needs_removed_meshes_and_is_reported(stage):
    config, assets, _master = stage
    # Mesh 0 is the 10 by 10 quad under the whole area (y 0 to 2); its material is reused before it goes.
    report = replace_stage_ground(assets, config, 900, spec(remove_meshes=[0, 1], edge_blend=1.5))
    blend = report["model"]["edge_blend"]
    assert (
        blend["blended_points"] > 0 and blend["no_old_surface"] == 0 and 0 < blend["largest_change"] <= 2.0
    )  # the quad slopes 0..2
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, config, 900, spec(remove_meshes=[], edge_blend=1.5))
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, config, 900, spec(edge_blend=-1.0))


def test_open_world_waypoints_over_the_new_ground_are_draped(development):
    from test_sculpt import open_world
    from test_way import build_way

    from ddda_mcp.way import parse_way

    open_world(development)
    tile = "nativePC/rom/stage/stage100/split_way/m50/n50/st100_51m52n_way.arc"
    nodes = [
        ((20003.0, 0.0, 10003.0), [(1, 1.0)], []),  # on the plateau of the new ground
        ((20500.0, 0.0, 10500.0), [(0, 1.0)], []),  # beyond it
    ]
    path = development.game / tile
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(archive([("scr\\st100\\etc\\st100h_51m52n_mrg00", 0x5F36B659, build_way(nodes))]))
    assets = Assets(development, Artifacts(development))
    base = dict(
        model="st100_51m52n", collision=["st100h_51m52n_mrg00"], origin=[20000.0, 10000.0], remove_meshes=[]
    )
    report = replace_stage_ground(assets, development, 100, spec(**base, cell="51m52n", drape_waypoints=True))
    (moved,) = report["waypoints"]
    assert moved["archive"] == tile and moved["moved"] == 1 and moved["no_surface"] == 1
    draped = next(a for a in report["archives"] if a["target"] == tile)
    assert draped["verdict"] == "clean"
    _, raw = assets.read(draped["repacked_archive_id"], "asset_archive")
    positions = [node["position"] for node in parse_way(unpack_entry(raw, arc_table(raw)[0]))["nodes"]]
    assert positions[0][1] == pytest.approx(30.0) and positions[1] == (20500.0, 0.0, 10500.0)
    held = replace_stage_ground(
        assets, development, 100, spec(**base, cell="51m52n", drape_waypoints=True, waypoint_max_shift=10.0)
    )
    assert held["waypoints"] == []
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, development, 900, spec(drape_waypoints=True))


def test_open_world_placements_in_cell_layout_archives_follow(development, monkeypatch):
    from test_sculpt import open_world

    import ddda_mcp.terrain as terrain

    files = open_world(development)  # its layout archive (cell 50m50n) is two cells away: left alone
    own = development.game / "nativePC/rom/stage/stage100/lot/m50/st100_51m52n_lot.arc"
    own.write_bytes(files["stage/stage100/lot/m50/st100_50m50n_lot.arc"])
    calls = []

    def fake_shift(payload, delta):
        calls.append(delta(20003.0, 0.0, 10003.0))
        return payload, {
            "placements": 1,
            "moved": 1,
            "largest_shift": 1.0,
        }  # bytes kept: the check stays clean

    monkeypatch.setattr(terrain, "_shift_layout", fake_shift)
    assets = Assets(development, Artifacts(development))
    report = replace_stage_ground(
        assets,
        development,
        100,
        spec(
            model="st100_51m52n",
            collision=["st100h_51m52n_mrg00"],
            origin=[20000.0, 10000.0],
            remove_meshes=[],
            cut_regions=[{"x": 20003.0, "z": 10003.0, "radius": 1.6}],
            cell="51m52n",
            reseat_placements=True,
        ),
    )
    lot = "nativePC/rom/stage/stage100/lot/m50/st100_51m52n_lot.arc"
    far = "nativePC/rom/stage/stage100/lot/m50/st100_50m50n_lot.arc"
    assert lot in report["placements"]["archives"] and lot in [a["target"] for a in report["archives"]]
    assert far not in report["placements"]["archives"]
    assert all(a["verdict"] == "clean" for a in report["archives"])


def test_sculpt_names_cannot_shadow_saved_candidates(tmp_path):
    from ddda_mcp.terrain import sculpt_record_path

    (tmp_path / "candidate_arena1.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ToolFailure):
        sculpt_record_path(tmp_path, "arena1")


def test_a_world_region_rebuilds_neighbouring_cells_without_a_seam(development):
    from test_sculpt import open_world

    from ddda_mcp.new_place import replace_world_region
    from ddda_mcp.sbc import model_triangles
    from ddda_mcp.terrain import surface_query

    files = open_world(development)
    neighbour = development.game / "nativePC/rom/stage/stage100/split/m50/n50/st100_51m53n.arc"
    raw = files["stage/stage100/split/m50/n50/st100_51m52n.arc"]
    renamed = raw.replace(b"st100_51m52n", b"st100_51m53n").replace(b"st100h_51m52n", b"st100h_51m53n")
    neighbour.write_bytes(renamed)
    heights = [[100.0 + 5.0 * c + 3.0 * r for c in range(9)] for r in range(5)]
    assets = Assets(development, Artifacts(development))
    report = replace_world_region(
        assets, development, {"m_range": [51, 51], "n_range": [52, 53], "heights": heights}
    )
    assert [c["cell"] for c in report["cells"]] == ["51m52n", "51m53n"]
    assert all(c["archive"]["verdict"] == "clean" for c in report["cells"])

    def surface(target):
        archive_id = next(
            a["repacked_archive_id"] for a in report["archives"] if a["target"].endswith(target)
        )
        _, packed = assets.read(archive_id, "asset_archive")
        row = next(r for r in arc_table(packed) if r["name"].endswith(target[:-4]))
        vertices, triangles, _ = model_triangles(unpack_entry(packed, row))
        return surface_query(vertices, triangles)

    west, east = surface("st100_51m52n.arc"), surface("st100_51m53n.arc")
    for z in (1000.0, 5000.0, 9000.0):
        assert max(west(10000.0, z)) == pytest.approx(max(east(0.0, z)), abs=1e-2)
    for bad in (
        {"m_range": [51, 56], "n_range": [52, 52]},
        {"m_range": [52, 51], "n_range": [52, 52]},
        {"n_range": [1, 2]},
    ):
        with pytest.raises(ToolFailure):
            replace_world_region(
                assets, development, {"m_range": [51, 51], "n_range": [52, 52], "heights": heights, **bad}
            )


def test_region_heights_start_from_the_ground_and_add_hills(development):
    from test_sculpt import open_world

    from ddda_mcp.new_place import region_heights

    open_world(development)  # cell 51m52n: a 6 by 6 floor grid at y 0 (5 on its middle row) near its corner
    flat, stats = region_heights(development, [51, 51], [52, 52], side=5)
    assert len(flat) == 5 and len(flat[0]) == 5 and stats["points"] == 25
    hilly, _ = region_heights(
        development,
        [51, 51],
        [52, 52],
        [{"x": 25000.0, "z": 15000.0, "height": 100.0, "radius": 3000.0}],
        side=5,
    )
    assert hilly[2][2] == pytest.approx(flat[2][2] + 100.0) and hilly[0][0] == flat[0][0]
    for bad in ([{"x": 0.0, "z": 0.0, "height": 1.0, "radius": 0.0}], [{"x": "a"}]):
        with pytest.raises(ToolFailure):
            region_heights(development, [51, 51], [52, 52], bad, side=5)


def test_both_collision_files_and_continuing_from_a_candidate(stage):
    config, assets, _master = stage
    first = replace_stage_ground(assets, config, 900, spec(collision=["st900h_mrg00", "st900e_mrg00"]))
    assert [c["entry"] for c in first["collision"]] == ["st900h_mrg00", "st900e_mrg00"]
    target = first["archives"][0]
    again = replace_stage_ground(
        assets,
        config,
        900,
        spec(remove_meshes=[], cut_regions=[], origin=[10.0, 10.0]),
        [(MASTER, target["repacked_archive_id"])],
    )
    assert again["archives"][0]["continued_from"] == target["repacked_archive_id"]
    assert again["model"]["meshes"] == [3, 4] and again["collision"][0]["cut"] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"model": "st900_md99"},
        {"collision": ["st900x_mrg00"]},
        {"collision": []},
        {"collision": ["st900h_mrg00", "st900h_mrg00"]},
        {"remove_meshes": [7]},
        {"remove_meshes": [1, 1]},
        {"floor_flag": 0x4000},
    ],
)
def test_bad_requests_are_refused(stage, changes):
    config, assets, _master = stage
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, config, 900, spec(**changes))


def test_a_missing_navigation_archive_is_refused(stage):
    config, assets, _master = stage
    (config.game / NAV_TARGET).unlink()
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, config, 900, spec(navigation=True))


def test_replace_stage_ground_tool(stage):
    from mcp import Client

    from ddda_mcp.server import create_server

    config, _assets, _master = stage
    root = config.root / "heights"
    root.mkdir()
    data = json.dumps({"heights": HEIGHTS}).encode()
    (root / "arena.json").write_bytes(data)
    config.settings.mod_sources = {"art": str(root)}
    request = {
        "stage": 900,
        "model_name": "st900_md00",
        "template_mesh": 0,
        "collision_names": ["st900h_mrg00"],
        "source_name": "art",
        "relative_path": "arena.json",
        "expected_sha256": hashlib.sha256(data).hexdigest(),
        "size_x": 6.0,
        "size_z": 6.0,
        "origin_x": 0.0,
        "origin_z": 0.0,
        "remove_meshes": [1],
        "cut_regions": [{"x": 3.0, "z": 3.0, "radius": 1.6}],
    }

    async def run():
        server, _app = create_server(config)
        async with Client(server) as client:
            result = await client.call_tool("replace_stage_ground", request)
            assert not result.is_error
            data_ = result.structured_content["data"]
            assert (
                data_["archives"][0]["verdict"] == "clean"
                and data_["heightmap_sha256"] == request["expected_sha256"]
            )
            wrong = await client.call_tool("replace_stage_ground", {**request, "expected_sha256": "0" * 64})
            assert wrong.is_error
            outside = await client.call_tool(
                "replace_stage_ground", {**request, "relative_path": "../arena.json"}
            )
            assert outside.is_error

    asyncio.run(run())


def test_box_regions_cut_like_cylinders(stage):
    config, assets, _master = stage
    box = replace_stage_ground(
        assets, config, 900, spec(cut_regions=[{"x_min": 1.5, "x_max": 4.5, "z_min": 1.5, "z_max": 4.5}])
    )
    assert box["collision"][0]["cut"]["removed_triangles"] > 0
    for bad in (
        [{"x_min": 4.0, "x_max": 1.0, "z_min": 0.0, "z_max": 1.0}],
        [{"x_min": 0.0, "x_max": 1.0, "z_min": 0.0}],
        [{"x": 0.0, "z": 0.0, "radius": -1.0}],
        [{"x": 0.0, "z": float("nan"), "radius": 1.0}],
        "everywhere",
    ):
        with pytest.raises(ToolFailure):
            replace_stage_ground(assets, config, 900, spec(cut_regions=bad))


def test_ground_options_list_models_meshes_and_collision(stage):
    from ddda_mcp.new_place import ground_options

    config, _assets, _master = stage
    options = ground_options(config, 900)
    (model,) = options["models"]
    assert model["name"] == "st900_md00" and model["archive"] == MASTER
    assert [m["mesh"] for m in model["meshes"]] == [0, 1, 2] and all(m["writable"] for m in model["meshes"])
    assert [c["name"] for c in options["collision"]] == ["st900h_mrg00", "st900e_mrg00"]
    assert options["collision"][0]["groups"][0]["flags"] == "0x1"
    assert options["navigation_archive"] is True


def test_results_are_saved_as_named_candidates(stage, tmp_path):
    from ddda_mcp.new_place import save_candidate_record
    from ddda_mcp.stage_check import named_candidate

    config, assets, _master = stage
    report = replace_stage_ground(assets, config, 900, spec())
    path = save_candidate_record(tmp_path, "arena1", report, "test edit")
    assert path.name == "candidate_arena1.json"
    assert named_candidate(tmp_path, "arena1") == [(MASTER, report["archives"][0]["repacked_archive_id"])]
    for name in ("arena1", "R1", "1bad", "x" * 30):
        with pytest.raises(ToolFailure):
            save_candidate_record(tmp_path, name, report, "again")
    dirty = {**report, "archives": [{**report["archives"][0], "verdict": "findings"}]}
    with pytest.raises(ToolFailure):
        save_candidate_record(tmp_path, "arena2", dirty, "dirty")


def test_a_candidate_with_loose_files_is_saved(stage, tmp_path):
    from ddda_mcp.new_place import save_candidate_record
    from ddda_mcp.stage_check import named_candidate

    config, assets, _master = stage
    report = replace_stage_ground(assets, config, 900, spec())
    loose = {
        "target": "nativePC/scr/st100/model/textures/Highest/f00_rock00_BM.tex",
        "repacked_archive_id": "0" * 32,
        "loose": True,
    }
    path = save_candidate_record(
        tmp_path, "land1", {**report, "archives": report["archives"] + [loose]}, "with a loose file"
    )
    assert path.exists() and len(named_candidate(tmp_path, "land1")) == 2
    with pytest.raises(ToolFailure):
        save_candidate_record(
            tmp_path,
            "land2",
            {**report, "archives": [{**loose, "verdict": "findings"}]},
            "a loose file that failed a check",
        )


def test_blend_edges_border_points_take_the_old_surface_just_inside_when_the_border_has_none():
    from ddda_mcp.new_place import blend_edges

    flat = [[100.0] * 9 for _ in range(9)]
    # old ground everywhere inside, none on the far border itself (an empty cell lies beyond it)
    out, stats = blend_edges(
        flat, 8.0, 8.0, (0.0, 0.0), 4.0, lambda x, z: [10.0] if x < 8.0 and z < 8.0 else []
    )
    assert stats["no_old_surface"] == 0
    assert all(row[8] == pytest.approx(10.0) for row in out) and out[8] == pytest.approx([10.0] * 9)
    assert out[4][4] == pytest.approx(100.0)
