"""Place-area (.spn) reads and edits on a synthetic stage. No game assets."""

import asyncio
import struct

import pytest
from test_stage_check import MOD, archive
from test_workbench import labelled_gmd

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_write import static_mod_from_geometry
from ddda_mcp.place_areas import (
    RECORD,
    SPN_TYPE,
    apply_operations,
    build_spn,
    describe,
    edit_place_areas,
    parse_spn,
)

TARGET = "nativePC/rom/stage/stage900/stage900.arc"
ROWS = [
    # position, radius, name, flag word, message word, angle, arc
    ((100.0, 5.0, -200.0), 450.0, 2, 0xFFFF, 2 + 681, -90.5, 360.0),
    ((-3000.0, 40.0, 800.0), 1200.0, 1, 680, 0xFFFF, 175.0, 180.0),
]


def spn(rows=ROWS):
    out = b"spn\0" + struct.pack("<II", 0x30, len(rows))
    for position, radius, name, flag, message, angle, arc in rows:
        out += RECORD.pack(*position, radius, name, flag, message, angle, arc)
    return out


NAMES = ["Exit", "Training Grounds", "Gran Soren", "  ", "Urban Quarter"]


@pytest.fixture
def stage(development):
    from test_mod_write import QUAD, TRIANGLES, donor_mod

    rom = development.game / "nativePC" / "rom"
    (rom / "stage" / "stage900").mkdir(parents=True)
    model = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    master = archive(
        [("scr\\st900\\model\\st900_md00", MOD, model), ("scr\\st900\\etc\\st900", SPN_TYPE, spn())]
    )
    (rom / "stage" / "stage900" / "stage900.arc").write_bytes(master)
    labels = [(n, f"map_list_area{n}") for n in range(len(NAMES))]
    names = archive(
        [("id\\DDN\\message\\common\\map_placelist_eng", 0x242BB29A, labelled_gmd(NAMES, labels))]
    )
    (rom / "bbsrpg_core.arc").write_bytes(names)
    return development, Assets(development, Artifacts(development)), master


def test_parse_and_build_round_trip():
    rows = parse_spn(spn())
    assert [r["name"] for r in rows] == [2, 1] and rows[1]["flag_word"] == 680
    assert rows[0]["position"] == [100.0, 5.0, -200.0] and rows[0]["angle"] == -90.5
    assert build_spn(rows) == spn()


@pytest.mark.parametrize(
    "bad",
    [
        b"spx\0" + spn()[4:],
        spn()[:4] + struct.pack("<I", 0x31) + spn()[8:],
        spn()[:-1],
        spn()[:8] + struct.pack("<I", 3) + spn()[12:],
        spn()[:12] + struct.pack("<f", float("nan")) + spn()[16:],
    ],
)
def test_other_layouts_are_refused(bad):
    with pytest.raises(ToolFailure):
        parse_spn(bad)


def test_operations_keep_unknown_words_and_the_message_pattern():
    rows = parse_spn(spn())
    out, changes = apply_operations(
        rows,
        [
            {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "name": 4, "radius": 600.0},
            {"op": "set", "record": 1, "expected_position": [-3000.0, 40.0, 800.0], "name": 2, "arc": 90.0},
            {
                "op": "add",
                "record": 0,
                "expected_position": [100.0, 5.0, -200.0],
                "position": [9.0, 9.0, 9.0],
                "name": 1,
            },
        ],
        NAMES,
    )
    assert out[0]["name"] == 4 and out[0]["message_word"] == 4 + 681 and out[0]["radius"] == 600.0
    assert out[1]["name"] == 2 and out[1]["message_word"] == 0xFFFF and out[1]["flag_word"] == 680
    assert out[2]["position"] == [9.0, 9.0, 9.0] and out[2]["name"] == 1 and out[2]["message_word"] == 1 + 681
    assert out[2]["flag_word"] == 0xFFFF and out[2]["angle"] == -90.5
    assert "name + 681" in changes[0]["notes"][0] and "did not follow" in changes[1]["notes"][0]
    assert rows[0]["name"] == 2  # the input is not changed
    removed, _ = apply_operations(
        out, [{"op": "remove", "record": 0, "expected_position": [100.0, 5.0, -200.0]}]
    )
    assert [r["name"] for r in removed] == [2, 1]


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "move", "record": 0, "expected_position": [100.0, 5.0, -200.0]},
        {"op": "set", "record": 2, "expected_position": [100.0, 5.0, -200.0], "radius": 5.0},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -201.0], "radius": 5.0},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0]},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "name": 3},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "name": 277},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "name": True},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "radius": 0.0},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "angle": 181.0},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "arc": 400.0},
        {"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "position": [1.0, 2.0]},
        {"op": "add", "record": 0, "expected_position": [100.0, 5.0, -200.0]},
    ],
)
def test_bad_operations_are_refused(operation):
    with pytest.raises(ToolFailure):
        apply_operations(parse_spn(spn()), [operation], NAMES)


def test_a_short_name_list_is_a_refusal_not_a_crash():
    with pytest.raises(ToolFailure):
        apply_operations(
            parse_spn(spn()),
            [{"op": "set", "record": 0, "expected_position": [100.0, 5.0, -200.0], "name": 200}],
            NAMES,
        )


def test_the_last_record_cannot_be_removed():
    one = parse_spn(spn(ROWS[:1]))
    with pytest.raises(ToolFailure):
        apply_operations(one, [{"op": "remove", "record": 0, "expected_position": [100.0, 5.0, -200.0]}])


def test_describe_names_each_area(stage):
    config, _assets, _master = stage
    report = describe(config, 900)
    assert report["files"] == 1 and report["native_acceptance"] == "unverified"
    first, second = report["areas"]
    assert first["name_text"] == "Gran Soren" and first["message_word_follows_name"]
    assert second["name_text"] == "Training Grounds" and not second["message_word_follows_name"]
    assert first["archive"] == TARGET and first["entry_name"] == "scr\\st900\\etc\\st900"


def test_edit_repacks_only_the_place_area_entry(stage):
    config, assets, master = stage
    report = edit_place_areas(
        assets,
        config,
        900,
        [
            {
                "op": "set",
                "record": 0,
                "expected_position": [100.0, 5.0, -200.0],
                "position": [150.0, 5.0, -250.0],
                "name": 4,
            }
        ],
    )
    (result,) = report["archives"]
    assert result["target"] == TARGET and result["verdict"] == "clean" and result["new_findings"] == []
    assert report["changes"][0]["after"]["name_text"] == "Urban Quarter" and report["records"] == [2, 2]
    _, raw = assets.read(result["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    assert unpack_entry(raw, rows[0]) == unpack_entry(master, arc_table(master)[0])
    edited = parse_spn(unpack_entry(raw, rows[1]))
    assert edited[0]["position"] == [150.0, 5.0, -250.0] and edited[0]["message_word"] == 4 + 681
    assert edited[1] == parse_spn(spn())[1]
    again = edit_place_areas(
        assets,
        config,
        900,
        [{"op": "remove", "record": 1, "expected_position": [-3000.0, 40.0, 800.0]}],
        [(TARGET, result["repacked_archive_id"])],
    )
    assert again["archives"][0]["continued_from"] == result["repacked_archive_id"]
    _, raw = assets.read(again["archives"][0]["repacked_archive_id"], "asset_archive")
    assert [r["name"] for r in parse_spn(unpack_entry(raw, arc_table(raw)[1]))] == [4]


def test_a_stage_without_place_areas_is_refused(stage):
    config, assets, _master = stage
    rom = config.game / "nativePC" / "rom" / "stage" / "stage901"
    rom.mkdir()
    (rom / "stage901.arc").write_bytes(archive([("scr\\st901\\model\\st901_md00", MOD, b"\0" * 16)]))
    with pytest.raises(ToolFailure) as missing:
        edit_place_areas(
            assets, config, 901, [{"op": "remove", "record": 0, "expected_position": [0.0, 0.0, 0.0]}]
        )
    assert missing.value.code == "place_areas_missing"


def test_place_area_tools(stage):
    from mcp import Client

    from ddda_mcp.server import create_server

    config, _assets, _master = stage

    async def run():
        server, _app = create_server(config)
        async with Client(server) as client:
            listed = await client.call_tool("inspect_place_areas", {"stage": 900})
            assert not listed.is_error
            assert [a["name_text"] for a in listed.structured_content["data"]["areas"]] == [
                "Gran Soren",
                "Training Grounds",
            ]
            edited = await client.call_tool(
                "edit_place_areas",
                {
                    "stage": 900,
                    "operations": [
                        {
                            "op": "set",
                            "record": 1,
                            "expected_position": [-3000.0, 40.0, 800.0],
                            "radius": 900.0,
                        }
                    ],
                },
            )
            assert not edited.is_error
            assert edited.structured_content["data"]["archives"][0]["verdict"] == "clean"
            for bad in ({"operations": []}, {"operations": [{"op": "set", "record": 0}]}):
                assert (await client.call_tool("edit_place_areas", {"stage": 900, **bad})).is_error

    asyncio.run(run())


def test_name_place_fills_a_blank_slot_and_adds_an_area(stage):
    from ddda_mcp.assets import gmd_layout
    from ddda_mcp.place_areas import blank_place_names, name_place
    from ddda_mcp.stage_check import preflight

    development, assets, _master = stage
    assert blank_place_names(development) == [3]
    report = name_place(assets, development, 900, "New Hills", [500.0, 10.0, 600.0], 2000.0)
    assert report["slot"] == 3 and report["text"] == {"eng": "New Hills"}
    after = report["area"]["after"]
    assert (
        after["name"] == 3 and after["message_word"] == 3 + 681 and after["radius"] == 2000.0
    )  # copied from record 0
    by_target = {a["target"]: a for a in report["archives"]}
    _, raw = assets.read(by_target["nativePC/rom/bbsrpg_core.arc"]["repacked_archive_id"], "asset_archive")
    assert gmd_layout(unpack_entry(raw, arc_table(raw)[0]))[1][3] == "New Hills"
    ok, _ = preflight(
        development, assets, [(a["target"], a["repacked_archive_id"]) for a in report["archives"]]
    )
    assert ok
    for args in (("", None), ("x" * 61, None), ("Fine", 2)):  # empty, too long, a slot that is not blank
        with pytest.raises(ToolFailure):
            name_place(assets, development, 900, args[0], [0.0, 0.0, 0.0], 100.0, slot=args[1])
