"""Start position edits on a synthetic stage. No game assets; the XFS reader is stood in for."""

import ast
import asyncio

import pytest
from test_sculpt import LOT, MOD, _fake_start_file, open_world
from test_stage_check import archive
from test_stage_layout import light_record, lot

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.start_points import edit_start_points

STP = 0x671F21DA
ENTRY = "$/1:InfoList/1:mpArray/{}/0:Pos/{}"


def start_table(points):
    table = {"$/0:mQuality": 2}
    for record, (x, y, z, angle) in enumerate(points):
        base = f"$/1:InfoList/1:mpArray/{record}"
        table |= {f"{base}/0:Pos/0": x, f"{base}/0:Pos/1": y, f"{base}/0:Pos/2": z, f"{base}/0:Pos/3": 0.0}
        table |= {f"{base}/1:Ang": angle, f"{base}/2:OfsPos/0/0": 55.0}
    return table


@pytest.fixture
def stage(development, monkeypatch):
    files = open_world(development)
    rom = development.game / "nativePC" / "rom"
    model = unpack_entry(
        files["stage/stage100/stage100.arc"], arc_table(files["stage/stage100/stage100.arc"])[0]
    )
    entry = _fake_start_file(monkeypatch, start_table([(20001.0, 0.5, 10001.0, 0.25), (0.0, 0.0, 0.0, 0.0)]))
    other = _fake_start_file(monkeypatch, start_table([(8.0, 8.0, 8.0, 0.0)]))
    restart = _fake_start_file(monkeypatch, start_table([(20003.0, 2.0, 10003.0, -1.0)]))
    master = archive(
        [("scr\\st100\\model\\st100_all00", MOD, model), ("scr\\st100\\etc\\st100_HG_restart", STP, restart)]
    )
    shared = archive(
        [
            ("scr\\st200\\etc\\st200", STP, other),
            ("scr\\st100\\etc\\st100", STP, entry),
            ("scr\\st100\\etc\\st100_00m00n_e06", LOT, lot([light_record(0)])),
        ]
    )
    (rom / "stage/stage100/stage100.arc").write_bytes(master)
    (rom / "game_main.arc").write_bytes(shared)
    return development, Assets(development, Artifacts(development)), {"master": master, "shared": shared}


def table_of(raw, index):
    return ast.literal_eval(unpack_entry(raw, arc_table(raw)[index]).decode())


def test_moves_position_and_angle_and_leaves_everything_else(stage):
    config, assets, originals = stage
    report = edit_start_points(
        assets,
        config,
        100,
        [
            {
                "role": "entry",
                "record": 0,
                "expected_position": [20001.0, 0.5, 10001.0],
                "position": [20002.0, 40.0, 10002.5],
                "angle": 1.5,
            },
            {
                "role": "restart",
                "record": 0,
                "expected_position": [20003.0, 2.0, 10003.0],
                "position": [20003.0, 2.0, 10004.0],
            },
        ],
    )
    assert report["native_acceptance"] == "unverified"
    by_target = {a["target"]: a for a in report["archives"]}
    assert set(by_target) == {"nativePC/rom/game_main.arc", "nativePC/rom/stage/stage100/stage100.arc"}
    assert all(a["verdict"] == "clean" and a["new_findings"] == [] for a in report["archives"])
    _, shared = assets.read(by_target["nativePC/rom/game_main.arc"]["repacked_archive_id"], "asset_archive")
    before, after = table_of(originals["shared"], 1), table_of(shared, 1)
    assert [after[ENTRY.format(0, axis)] for axis in range(3)] == [20002.0, 40.0, 10002.5]
    assert after["$/1:InfoList/1:mpArray/0/1:Ang"] == 1.5
    moved = {ENTRY.format(0, 0), ENTRY.format(0, 1), ENTRY.format(0, 2), "$/1:InfoList/1:mpArray/0/1:Ang"}
    assert {k: v for k, v in after.items() if k not in moved} == {
        k: v for k, v in before.items() if k not in moved
    }
    assert unpack_entry(shared, arc_table(shared)[0]) == unpack_entry(
        originals["shared"], arc_table(originals["shared"])[0]
    )
    assert unpack_entry(shared, arc_table(shared)[2]) == unpack_entry(
        originals["shared"], arc_table(originals["shared"])[2]
    )
    _, master = assets.read(
        by_target["nativePC/rom/stage/stage100/stage100.arc"]["repacked_archive_id"], "asset_archive"
    )
    assert table_of(master, 1)[ENTRY.format(0, 2)] == 10004.0
    assert unpack_entry(master, arc_table(master)[0]) == unpack_entry(
        originals["master"], arc_table(originals["master"])[0]
    )
    rom = config.game / "nativePC" / "rom"
    assert (rom / "game_main.arc").read_bytes() == originals["shared"]
    assert (rom / "stage/stage100/stage100.arc").read_bytes() == originals["master"]
    entry = report["points"][0]
    assert entry["before"] == {"position": [20001.0, 0.5, 10001.0], "angle": 0.25}
    assert entry["after"] == {"position": [20002.0, 40.0, 10002.5], "angle": 1.5}
    assert any("game_main.arc" in w for w in report["warnings"])


def test_snap_to_ground_uses_the_nearest_collision_height_and_far_points_are_flagged(stage):
    config, assets, _ = stage
    edit = {
        "role": "entry",
        "record": 0,
        "expected_position": [20001.0, 0.5, 10001.0],
        "position": [20002.0, 90.0, 10002.0],
    }
    loose = edit_start_points(assets, config, 100, [edit])
    heights = loose["points"][0]["collision_heights_there"]
    assert heights and loose["points"][0]["after"]["position"][1] == 90.0
    assert any("units from the nearest collision surface" in w for w in loose["warnings"])
    snapped = edit_start_points(assets, config, 100, [{**edit, "snap_to_ground": True}])
    assert snapped["points"][0]["after"]["position"][1] == pytest.approx(
        min(heights, key=lambda h: abs(h - 90.0))
    )
    assert not any("collision surface" in w for w in snapped["warnings"])
    with pytest.raises(ToolFailure):
        edit_start_points(
            assets, config, 100, [{**edit, "position": [90000.0, 0.0, 90000.0], "snap_to_ground": True}]
        )
    off = edit_start_points(assets, config, 100, [{**edit, "position": [90000.0, 0.0, 90000.0]}])
    assert any("No collision surface" in w for w in off["warnings"])


def test_unused_record_can_be_given_a_position_with_a_warning(stage):
    config, assets, _ = stage
    report = edit_start_points(
        assets,
        config,
        100,
        [
            {
                "role": "entry",
                "record": 1,
                "expected_position": [0.0, 0.0, 0.0],
                "position": [20002.0, 1.0, 10002.0],
            }
        ],
    )
    assert report["points"][0]["was_unused"] is True and any("unused" in w for w in report["warnings"])


@pytest.mark.parametrize(
    ("edits", "code"),
    [
        (
            [
                {
                    "role": "entry",
                    "record": 0,
                    "expected_position": [1.0, 2.0, 3.0],
                    "position": [5.0, 5.0, 5.0],
                }
            ],
            "parameter_conflict",
        ),
        (
            [
                {
                    "role": "entry",
                    "record": 7,
                    "expected_position": [0.0, 0.0, 0.0],
                    "position": [5.0, 5.0, 5.0],
                }
            ],
            "invalid_parameters",
        ),
        (
            [
                {
                    "role": "autosave",
                    "record": 0,
                    "expected_position": [0.0, 0.0, 0.0],
                    "position": [5.0, 5.0, 5.0],
                }
            ],
            "invalid_parameters",
        ),
        (
            [
                {
                    "role": "entry",
                    "record": 0,
                    "expected_position": [20001.0, 0.5, 10001.0],
                    "position": [20001.0, 0.5, 10001.0],
                }
            ],
            "invalid_parameters",
        ),
        (
            [
                {
                    "role": "entry",
                    "record": 0,
                    "expected_position": [20001.0, 0.5, 10001.0],
                    "position": [5.0, 5.0, 5.0],
                }
            ]
            * 2,
            "invalid_parameters",
        ),
        (
            [
                {
                    "role": "entry",
                    "record": 0,
                    "expected_position": [20001.0, 0.5, 10001.0],
                    "position": [5.0, float("nan"), 5.0],
                }
            ],
            "invalid_parameters",
        ),
        (
            [
                {
                    "role": "entry",
                    "record": 0,
                    "expected_position": [20001.0, 0.5, 10001.0],
                    "position": [5.0, 5.0, 5.0],
                    "angle": 9.0,
                }
            ],
            "invalid_parameters",
        ),
        (
            [
                {
                    "role": "door",
                    "record": 0,
                    "expected_position": [20001.0, 0.5, 10001.0],
                    "position": [5.0, 5.0, 5.0],
                }
            ],
            "invalid_parameters",
        ),
        ([], "invalid_parameters"),
    ],
)
def test_refusals(stage, edits, code):
    config, assets, _ = stage
    with pytest.raises(ToolFailure) as failure:
        edit_start_points(assets, config, 100, edits)
    assert failure.value.code == code


def test_tool_over_mcp_validates_shape_and_returns_archives(stage):
    from mcp import Client

    from ddda_mcp.server import create_server

    config, _, _ = stage

    async def run():
        server, _app = create_server(config)
        async with Client(server) as client:
            good = await client.call_tool(
                "edit_start_points",
                {
                    "stage": 100,
                    "edits": [
                        {
                            "role": "restart",
                            "record": 0,
                            "expected_position": [20003.0, 2.0, 10003.0],
                            "position": [20004.0, 2.0, 10003.0],
                        }
                    ],
                },
            )
            assert not good.is_error
            data = good.structured_content["data"]
            assert [a["target"] for a in data["archives"]] == ["nativePC/rom/stage/stage100/stage100.arc"]
            assert data["archives"][0]["verdict"] == "clean"
            bad = await client.call_tool(
                "edit_start_points",
                {
                    "stage": 100,
                    "edits": [
                        {
                            "role": "restart",
                            "record": 0,
                            "expected_position": [1.0, 2.0],
                            "position": [1.0, 2.0, 3.0],
                        }
                    ],
                },
            )
            assert bad.is_error

    asyncio.run(run())


MASTER = "nativePC/rom/stage/stage100/stage100.arc"
CELL = "nativePC/rom/stage/stage100/split/m50/n50/st100_51m52n.arc"
RESTART = {
    "role": "restart",
    "record": 0,
    "expected_position": [20003.0, 2.0, 10003.0],
    "position": [20004.0, 2.0, 10003.0],
}


def test_a_second_edit_continues_from_the_first_candidate_and_still_passes_the_offline_check(stage):
    from ddda_mcp.stage_check import preflight

    config, assets, originals = stage
    first = edit_start_points(assets, config, 100, [RESTART])["archives"][0]
    again = {
        "role": "restart",
        "record": 0,
        "expected_position": [20004.0, 2.0, 10003.0],
        "position": [20004.0, 2.0, 10003.0],
        "angle": 0.5,
    }
    # without the base the installed file is read, which still holds the old position
    with pytest.raises(ToolFailure):
        edit_start_points(assets, config, 100, [again])
    second = edit_start_points(assets, config, 100, [again], [(MASTER, first["repacked_archive_id"])])[
        "archives"
    ][0]
    assert second["continued_from"] == first["repacked_archive_id"] and second["verdict"] == "clean"
    _, raw = assets.read(second["repacked_archive_id"], "asset_archive")
    table = table_of(raw, 1)
    assert table[ENTRY.format(0, 0)] == 20004.0 and table["$/1:InfoList/1:mpArray/0/1:Ang"] == 0.5
    ok, reports = preflight(config, assets, [(MASTER, second["repacked_archive_id"])])
    assert ok and reports[0]["problems"] == []
    assert (config.game / MASTER).read_bytes() == originals["master"]


def test_base_archives_must_belong_to_the_target_and_to_the_installed_file(stage):
    config, assets, originals = stage
    first = edit_start_points(assets, config, 100, [RESTART])["archives"][0]
    with pytest.raises(ToolFailure) as wrong_target:
        edit_start_points(
            assets, config, 100, [RESTART], [("nativePC/rom/game_main.arc", first["repacked_archive_id"])]
        )
    assert wrong_target.value.code == "asset_conflict"
    with pytest.raises(ToolFailure):
        edit_start_points(assets, config, 100, [RESTART], [(MASTER, first["repacked_archive_id"])] * 2)
    # the installed archive changes after the candidate was built
    (config.game / MASTER).write_bytes(originals["master"] + bytes(16))
    with pytest.raises(ToolFailure) as stale:
        edit_start_points(assets, config, 100, [RESTART], [(MASTER, first["repacked_archive_id"])])
    assert stale.value.code == "asset_conflict"


def test_snapping_and_a_second_sculpt_read_the_ground_of_the_earlier_candidate(stage):
    from ddda_mcp.stage_check import preflight
    from ddda_mcp.terrain import sculpt_report

    config, assets, _ = stage
    brush = {"x": 20002.0, "z": 10002.0, "radius": 60.0, "inner_radius": 50.0, "height": 7.0}
    sculpted = {
        a["target"]: a["repacked_archive_id"] for a in sculpt_report(assets, config, 100, [brush])["archives"]
    }
    assert CELL in sculpted
    entry = {
        "role": "entry",
        "record": 0,
        "expected_position": [20001.0, 0.5, 10001.0],
        "position": [20002.0, 0.0, 10002.0],
        "snap_to_ground": True,
    }
    plain = edit_start_points(assets, config, 100, [entry])["points"][0]
    # the sculpt moved this entry point too, so the edit must expect its new position
    moved = {**entry, "expected_position": [20001.0, 7.5, 10001.0]}
    bases = list(sculpted.items())
    raised = edit_start_points(assets, config, 100, [moved], bases)
    point = raised["points"][0]
    assert point["after"]["position"][1] == pytest.approx(plain["after"]["position"][1] + 7.0, abs=0.11)
    shared = next(a for a in raised["archives"] if a["target"].endswith("game_main.arc"))
    assert shared["continued_from"] == sculpted["nativePC/rom/game_main.arc"]
    twice = sculpt_report(assets, config, 100, [brush], bases)
    cell = next(a for a in twice["archives"] if a["target"] == CELL)
    assert cell["continued_from"] == sculpted[CELL] and cell["verdict"] == "clean"
    heights = [e for e in cell["changed"] if e["format"] == "sbc"][0]
    assert heights["largest_raise"] == pytest.approx(7.0)
    from ddda_mcp.stage_scene import ground_heights

    _, raw = assets.read(cell["repacked_archive_id"], "asset_archive")
    after = ground_heights(config, 100, 20002.0, 10002.0, None, {CELL: raw})["heights"]
    before = ground_heights(config, 100, 20002.0, 10002.0)["heights"]
    assert after == [pytest.approx(h + 14.0, abs=0.11) for h in before]
    ok, _reports = preflight(
        config, assets, [(a["target"], a["repacked_archive_id"]) for a in twice["archives"]]
    )
    assert ok
