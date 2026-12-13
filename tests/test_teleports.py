"""Teleports between two places of the open world (synthetic stage, no game assets)."""

import math

import pytest
from test_entrances import stage  # noqa: F401  (fixture)
from test_scenery import bind_material

from ddda_mcp import teleports
from ddda_mcp.assets import arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.entrances import ENTRY_ARRAY, _records, stage_doors
from ddda_mcp.game_parameters import parse
from ddda_mcp.mod_mesh import model_summary
from ddda_mcp.new_cells import MOD_TYPE, cell_sub_target
from ddda_mcp.scenery_area import scenery_area

CELL = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
SHARED, MASTER = "nativePC/rom/game_main.arc", "nativePC/rom/stage/stage100/stage100.arc"
A = {"at": [23000.0, 15000.0], "turn": 0.0}
B = {"at": [27000.0, 16000.0], "turn": math.pi / 2}


def flat(config, assets):
    """The cell rebuilt level at 250, so there is ground under both ends: [(target, archive id)]."""
    bind_material(config)
    detail = config.game / cell_sub_target(51, 52)  # the game arrives only beside a detail archive
    detail.parent.mkdir(parents=True, exist_ok=True)
    detail.write_bytes(b"")
    spec = {"cell": "51m52n", "base_height": 250.0, "edge_blend": 0, "allow_walked": True}
    return [(a["target"], a["repacked_archive_id"]) for a in scenery_area(assets, config, spec)["archives"]]


def entries(assets, report):
    raw = assets.read(next(a for a in report["archives"] if a["target"] == SHARED)["repacked_archive_id"])[1]
    row = next(r for r in arc_table(raw) if r["name"].endswith("st100"))
    records = _records(parse(unpack_entry(raw, row))[1], ENTRY_ARRAY)
    return {n: record["Ang"].value for n, record in records.items()}


def test_a_teleport_is_two_archways_with_a_door_each_that_leads_before_the_other(stage):  # noqa: F811
    config, assets, _originals = stage
    base = flat(config, assets)
    report = teleports.add_teleport(assets, config, A, B, base_archives=base)
    a, b = report["ends"]
    assert report["two_way"] and a["foot"] == b["foot"] == pytest.approx(250.0, abs=0.5)
    assert a["marker"]["model"] == b["marker"]["model"] == "archway" and a["marker"]["cell"] == "51m52n"
    assert a["marker"]["top"] == pytest.approx(250.0 + 415.0, abs=0.5)
    # a faces south and b faces east; each door leads 450 in front of the other end
    assert a["leads_to"][0] == pytest.approx(27450.0) and a["leads_to"][2] == pytest.approx(16000.0, abs=0.01)
    assert b["leads_to"][0] == pytest.approx(23000.0) and b["leads_to"][2] == pytest.approx(15450.0)
    assert a["leads_to"][1] == pytest.approx(255.0, abs=0.5)
    targets = {x["target"]: x["repacked_archive_id"] for x in report["archives"]}
    assert set(targets) == {CELL, SHARED, MASTER}
    doors = stage_doors(config, 100, {MASTER: assets.read(targets[MASTER], "asset_archive")[1]})["doors"]
    assert [(d["to_stage"], d["to_entry"]) for d in doors[2:]] == [(100, 2), (100, 3)]
    (low, high), (low_b, high_b) = doors[2]["bounds"], doors[3]["bounds"]
    # the door area lies between the pillars: 200 across the opening, 110 through it
    assert [round(high[k] - low[k]) for k in (0, 2)] == [200, 110]
    assert [round(high_b[k] - low_b[k]) for k in (0, 2)] == [110, 200]
    assert low[1] == pytest.approx(210.0, abs=0.5) and high[1] == pytest.approx(570.0, abs=0.5)
    fields = entries(assets, report)
    assert fields[2] == pytest.approx(math.pi / 2) and fields[3] == 0.0
    raw = assets.read(targets[CELL], "asset_archive")[1]
    rows = arc_table(raw)
    model = model_summary(unpack_entry(raw, next(r for r in rows if r["type_hash"] == MOD_TYPE)))
    assert model["meshes"][-1]["vertices"] == model["meshes"][-2]["vertices"]  # two archways, one picture
    assert sum(r["name"].split(chr(92))[-1].startswith("scn_") for r in rows) == 1


def test_a_one_way_teleport_and_a_bare_one(stage):  # noqa: F811
    config, assets, _originals = stage
    base = flat(config, assets)
    one = teleports.add_teleport(assets, config, A, B, two_way=False, base_archives=base)
    assert "door" in one["ends"][0] and "door" not in one["ends"][1]
    assert one["ends"][0]["marker"] and one["ends"][1]["marker"] is None
    bare = teleports.add_teleport(assets, config, A, B, marker=None, base_archives=base)
    assert [e["marker"] for e in bare["ends"]] == [None, None]
    cell = next(x for x in bare["archives"] if x["target"] == CELL)
    assert cell["repacked_archive_id"] == dict(base)[CELL]  # the ground is left as it was
    for a, b, more, match in (
        (A, {"at": [23500.0, 15000.0]}, {}, "apart"),
        (A, B, {"marker": "door"}, "marker"),
        ({**A, "colour": 1}, B, {}, "End a"),
        (A, {"at": [29900.0, 16000.0], "turn": math.pi / 2}, {}, "in front of end b"),
        (A, B, {"two_way": 1}, "two_way"),
    ):
        with pytest.raises(ToolFailure, match=match):
            teleports.add_teleport(assets, config, a, b, base_archives=base, **more)
    with pytest.raises(ToolFailure, match="give a height"):  # the shipped synthetic cell has no ground there
        teleports.add_teleport(assets, config, A, B)


def test_a_turn_past_half_a_circle_gives_the_same_entry_angle(stage):  # noqa: F811
    config, assets, _originals = stage
    base = flat(config, assets)
    # 1.5 pi faces west like -0.5 pi; the entry point's angle is kept within -pi to pi
    report = teleports.add_teleport(
        assets, config, A, {"at": [27000.0, 16000.0], "turn": 1.5 * math.pi}, base_archives=base
    )
    assert report["ends"][0]["leads_to"][0] == pytest.approx(26550.0)
    assert entries(assets, report)[2] == pytest.approx(-math.pi / 2)


def test_an_end_does_not_arrive_where_the_game_cannot_load(stage):  # noqa: F811
    config, assets, _originals = stage
    base = flat(config, assets)
    (config.game / cell_sub_target(51, 52)).unlink()
    with pytest.raises(ToolFailure) as refused:
        teleports.add_teleport(assets, config, A, B, base_archives=base)
    assert "detail archive" in str(refused.value)
