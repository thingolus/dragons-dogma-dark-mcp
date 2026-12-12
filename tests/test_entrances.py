"""Doors and entry points on a synthetic stage. No game assets."""

import asyncio
import struct

import pytest
from test_sculpt import MOD, open_world
from test_stage_check import archive
from xfs_fixture import door_file, door_record, entry_file

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.entrances import add_entrance, stage_doors
from ddda_mcp.game_parameters import parse
from ddda_mcp.xfs_array import append_element, object_arrays

STP, SCE = 0x671F21DA, 0x65B275E5
SQUARE = [(0.0, 400.0), (400.0, 400.0), (400.0, 0.0), (0.0, 0.0)]
SHARED, MASTER = "nativePC/rom/game_main.arc", "nativePC/rom/stage/stage100/stage100.arc"


def values(raw):
    return {f.path: f.value for f in parse(raw)[1]}


@pytest.fixture
def stage(development):
    files = open_world(development)
    rom = development.game / "nativePC" / "rom"
    model = unpack_entry(
        files["stage/stage100/stage100.arc"], arc_table(files["stage/stage100/stage100.arc"])[0]
    )
    entries = entry_file([(20001.0, 0.5, 10001.0, 0.25, 900.0), (20100.0, 0.5, 10100.0, 1.0, 60.0)])
    doors = door_file(
        [
            door_record(200, 3, SQUARE, 0.0, 300.0),
            door_record(300, 0, [(c[0] + 900.0, c[1]) for c in SQUARE], 5.0, 300.0, touch=33, name="walk"),
        ]
    )
    master = archive(
        [("scr\\st100\\model\\st100_all00", MOD, model), ("scr\\st100\\etc\\st100_door", SCE, doors)]
    )
    shared = archive(
        [
            ("scr\\st200\\etc\\st200", STP, entry_file([(8.0, 8.0, 8.0, 0.0, 10.0)])),
            ("scr\\st100\\etc\\st100", STP, entries),
        ]
    )
    (rom / "stage/stage100/stage100.arc").write_bytes(master)
    (rom / "game_main.arc").write_bytes(shared)
    return development, Assets(development, Artifacts(development)), {"entries": entries, "doors": doors}


def test_append_element_copies_a_record_and_keeps_the_rest():
    raw = entry_file([(1.0, 2.0, 3.0, 0.5, 10.0), (4.0, 5.0, 6.0, 0.25, 20.0)])
    array = "$/1:InfoList/1:mpArray"
    assert object_arrays(raw) == {array: 2}
    new, index = append_element(raw, array, 0)
    assert index == 2 and object_arrays(new) == {array: 3}
    before, after = values(raw), values(new)
    assert all(after[path] == value for path, value in before.items())
    assert all(
        after[path.replace("/0/", "/2/", 1)] == value
        for path, value in before.items()
        if path.startswith(array + "/0/")
    )
    assert struct.unpack_from("<I", new, 8)[0] == struct.unpack_from("<I", raw, 8)[0] + 1
    # the copied object is the last one and carries the next instance number
    assert struct.unpack_from("<H", new, len(raw) + 2)[0] == struct.unpack_from("<I", raw, 8)[0]
    with pytest.raises(ToolFailure):
        append_element(raw, array, 2)
    with pytest.raises(ToolFailure):
        append_element(raw, "$/0:mQuality", 0)


def test_append_element_renumbers_nested_objects():
    raw = door_file([door_record(200, 3, SQUARE, 0.0, 300.0)])
    new, index = append_element(raw, "$/1:mArray/1:mpArray", 0)
    count = struct.unpack_from("<I", raw, 8)[0]
    assert index == 1 and struct.unpack_from("<I", new, 8)[0] == count + 5
    assert values(new)["$/1:mArray/1:mpArray/1/2:Arg/0:mStageNo"] == 200


def test_door_to_a_new_entry_point(stage):
    config, assets, originals = stage
    assert [(d["to_stage"], d["to_entry"], d["corners"]) for d in stage_doors(config, 100)["doors"]] == [
        (200, 3, 4),
        (300, 0, 4),
    ]
    report = add_entrance(
        assets,
        config,
        100,
        {"center": [20500.0, 1.0, 10500.0], "size": [200.0, 100.0], "height": 250.0},
        100,
        {"position": [20050.0, 0.5, 10050.0], "angle": -0.5},
    )
    assert report["door"]["record"] == 2 and report["door"]["copied_record"] == 1
    assert report["door"]["to_entry"] == report["arrival"]["record"] == 2
    assert report["arrival"]["copied_record"] == 1  # the one with the smallest party offsets
    assert [a["verdict"] for a in report["archives"]] == ["clean", "clean"]
    by_target = {a["target"]: a["repacked_archive_id"] for a in report["archives"]}
    _, shared = assets.read(by_target[SHARED], "asset_archive")
    _, master = assets.read(by_target[MASTER], "asset_archive")
    rows = arc_table(shared)
    assert unpack_entry(shared, rows[0]) == entry_file([(8.0, 8.0, 8.0, 0.0, 10.0)])
    entries = values(unpack_entry(shared, rows[1]))
    old = values(originals["entries"])
    assert all(entries[path] == value for path, value in old.items())
    base = "$/1:InfoList/1:mpArray/2"
    assert [entries[f"{base}/0:Pos/{i}"] for i in range(3)] == [20050.0, 0.5, 10050.0]
    assert entries[f"{base}/1:Ang"] == -0.5 and entries[f"{base}/2:OfsPos/0/0"] == 60.0
    doors = values(unpack_entry(master, arc_table(master)[1]))
    assert all(doors[path] == value for path, value in values(originals["doors"]).items())
    base = "$/1:mArray/1:mpArray/2"
    assert (doors[f"{base}/2:Arg/0:mStageNo"], doors[f"{base}/2:Arg/1:mPosNo"]) == (100, 2)
    assert (
        doors[f"{base}/2:Arg/3:mTouchType"],
        doors[f"{base}/2:Arg/4:mFlagNo"],
        doors[f"{base}/2:Arg/2:mFadeType"],
    ) == (33, -1, 0)
    assert (
        doors[f"{base}/0:Param/1:mBootType"],
        doors[f"{base}/0:Param/2:mGsfNo"],
        doors[f"{base}/0:Param/3:mStatus"],
    ) == (4, -1, 0)
    assert doors[f"{base}/1:Shape/1:AngleFlag"] is False
    corners = {
        (doors[f"{base}/1:Shape/3:mpZone/0:mVertex/{i}/0"], doors[f"{base}/1:Shape/3:mpZone/0:mVertex/{i}/2"])
        for i in range(4)
    }
    assert corners == {(20400.0, 10450.0), (20600.0, 10450.0), (20600.0, 10550.0), (20400.0, 10550.0)}
    assert [doors[f"{base}/1:Shape/4:mZoneBoundingBox/{i}"] for i in range(8)] == [
        20400.0,
        1.0,
        10450.0,
        0.0,
        20600.0,
        251.0,
        10550.0,
        0.0,
    ]
    assert (doors[f"{base}/1:Shape/3:mpZone/1:mBottom"], doors[f"{base}/1:Shape/3:mpZone/2:mHeight"]) == (
        1.0,
        250.0,
    )

    # a way back continues from both candidates and adds only a door
    back = add_entrance(
        assets,
        config,
        100,
        {"center": [20050.0, 0.0, 10300.0]},
        100,
        {"record": 0},
        base_archives=list(by_target.items()),
    )
    assert back["door"]["record"] == 3 and back["arrival"] == {
        "record": 0,
        "new": False,
        "position": [20001.0, 0.5, 10001.0],
    }
    assert [a["target"] for a in back["archives"]] == [MASTER] and back["archives"][0][
        "continued_from"
    ] == by_target[MASTER]


def test_refusals(stage):
    config, assets, _originals = stage
    area = {"center": [20500.0, 1.0, 10500.0]}
    for arguments in (
        (100, area, 100, {"record": 9}),
        (100, area, 300, {"record": 0}),
        (100, {"center": [0.0, 0.0]}, 100, {"record": 0}),
        (100, {**area, "size": [10.0, 10.0]}, 100, {"record": 0}),
        (100, area, 100, {"position": [90000.0, 0.0, 90000.0], "snap_to_ground": True}),
    ):
        with pytest.raises(ToolFailure):
            add_entrance(assets, config, *arguments)
    off = add_entrance(assets, config, 100, area, 100, {"position": [90000.0, 0.0, 90000.0]})
    assert any("No collision surface" in w for w in off["warnings"])
    assert any("detail archive" in w for w in off["warnings"])  # the game never finishes loading there
    from ddda_mcp.new_cells import cell_sub_target

    detail = config.game / cell_sub_target(58, 60)  # a neighbour of the arrival's cell 59m59n
    detail.parent.mkdir(parents=True, exist_ok=True)
    detail.write_bytes(archive([]))
    near = add_entrance(assets, config, 100, area, 100, {"position": [90000.0, 0.0, 90000.0]})
    assert not any("detail archive" in w for w in near["warnings"])


def test_door_tools(stage):
    from mcp import Client

    from ddda_mcp.server import create_server

    config, _assets, _originals = stage

    async def run():
        server, _app = create_server(config)
        async with Client(server) as client:
            listed = await client.call_tool("inspect_doors", {"stage": 100})
            assert not listed.is_error and len(listed.structured_content["data"]["doors"]) == 2
            added = await client.call_tool(
                "add_entrance",
                {
                    "door_stage": 100,
                    "area": {"center": [20500.0, 1.0, 10500.0]},
                    "to_stage": 100,
                    "arrival": {"record": 1},
                },
            )
            assert not added.is_error and added.structured_content["data"]["door"]["to_entry"] == 1
            both = await client.call_tool(
                "add_entrance",
                {
                    "door_stage": 100,
                    "area": {"center": [20500.0, 1.0, 10500.0]},
                    "to_stage": 100,
                    "arrival": {},
                },
            )
            assert both.is_error

    asyncio.run(run())
