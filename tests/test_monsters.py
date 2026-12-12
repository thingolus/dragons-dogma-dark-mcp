"""Monster creator: the pack layout and the saved definitions (synthetic records, no game files)."""

import asyncio
import math
import struct

import pytest
from mcp import Client

from ddda_mcp import monsters
from ddda_mcp.common import ToolFailure
from ddda_mcp.encounters import SCHEMAS
from ddda_mcp.game_parameters import parse
from ddda_mcp.server import create_server


def record(index, kind, name, position, scale=1.0):
    """One enemy record: zeros except the name, the place and the scale. Synthetic bytes."""
    out = struct.pack("<ii", index, kind)
    for token in SCHEMAS[kind].split():
        code, _, field = token.partition(":")
        if code == "s":
            out += (name if field == "mName" else "fsm").encode() + b"\0"
        elif code == "v":
            vector = {"mPosition": position, "mScale": (scale,) * 3}.get(field, (0.0, 0.0, 0.0))
            out += struct.pack("<3f", *vector)
        else:
            out += struct.pack("<" + {"i": "i", "h": "h", "b": "B", "f": "f"}[code], 0)
    return out


def layout(records):
    return b"lot\0\x10\0\0\0" + struct.pack("<I", len(records)) + b"".join(records)


SET = layout(
    [
        record(0, 5, "em0101", (100.0, 5.0, 200.0)),
        record(1, 4, "em0100", (400.0, 5.0, 200.0)),
        record(7, 5, "em0101", (100.0, 5.0, 900.0), scale=2.0),
    ]
)


def test_enemy_records_are_listed_with_their_creature_and_scale():
    rows = monsters._enemy_records(SET)
    assert [(r["record"], r["type"], r["name"]) for r in rows] == [
        (0, 5, "em0101"),
        (1, 4, "em0100"),
        (2, 5, "em0101"),
    ]
    assert rows[2]["scale"] == [2.0, 2.0, 2.0] and "hp" not in rows[0]


def test_pack_keeps_one_record_repeats_it_and_writes_the_changes():
    changes = {"scale": 2.5, "hp": 3.0, "attack": 1.5, "experience": 5000, "sense": 2.0}
    packed = monsters.pack_layout(SET, 2, changes, 4, 300.0)
    meta, fields = parse(packed)
    values = {f.path: f.value for f in fields}
    assert meta["records"] == 4
    assert sorted(values[f"$/{i}/index"] for i in range(4)) == [7, 8, 9, 10]
    reach = 300.0 / (2 * math.sin(math.pi / 4))
    for i in range(4):
        assert values[f"$/{i}/mName"] == "em0101" and values[f"$/{i}/type"] == 5
        assert values[f"$/{i}/mScale/1"] == pytest.approx(5.0)  # 2.0 of the base times 2.5
        assert values[f"$/{i}/mIsSetHp"] == 1 and values[f"$/{i}/mHpRatio"] == pytest.approx(3.0)
        assert values[f"$/{i}/mIsSetAtkPow"] == 1 and values[f"$/{i}/mAtkPowRatio"] == pytest.approx(1.5)
        assert values[f"$/{i}/mIsSetDefence"] == 0
        assert values[f"$/{i}/mExperienceOW"] == 5000
        assert values[f"$/{i}/sensorRadiusEnabled"] == 1
        assert values[f"$/{i}/sensorRadiusRatio"] == pytest.approx(2.0)
        x, z = values[f"$/{i}/mPosition/0"], values[f"$/{i}/mPosition/2"]
        assert math.hypot(x - 100.0, z - 200.0) == pytest.approx(reach, abs=0.01)
    one = monsters.pack_layout(SET, 0, {"scale": 1.0}, 1, 300.0)
    solo = {f.path: f.value for f in parse(one)[1]}
    assert (
        parse(one)[0]["records"] == 1
        and solo["$/0/mPosition/0"] == 100.0
        and solo["$/0/mPosition/2"] == 200.0
    )
    with pytest.raises(ToolFailure):
        monsters.pack_layout(SET, 9, {}, 1, 300.0)


def test_definitions_are_saved_listed_and_checked(development, monkeypatch):
    monkeypatch.setattr(monsters, "_source_payload", lambda config, assets, source, cell: SET)
    made = monsters.create(development, None, "giant-goblin", 25, record=2, scale=2.5, hp=3.0)
    assert made["base"] == {"set": 25, "cell": None, "record": 2, "type": 5, "name": "em0101"}
    assert made["changes"] == {"scale": 2.5, "hp": 3.0}
    assert monsters.load(development, "giant-goblin")["changes"]["hp"] == 3.0
    assert monsters.listing(development)["monsters"][0]["monster"] == "giant-goblin"
    first = monsters.create(development, None, "first", 25)
    assert first["base"]["record"] == 0 and first["changes"] == {"scale": 1.0}
    for bad in (
        {"name": "Bad Name"},
        {"record": 5},
        {"scale": 40.0},
        {"hp": 0.0},
        {"experience": -1},
        {"wings": 2},
    ):
        arguments = {"name": "x", "source": 25, **bad}
        with pytest.raises(ToolFailure):
            monsters.create(development, None, arguments.pop("name"), arguments.pop("source"), **arguments)
    with pytest.raises(ToolFailure):
        monsters.load(development, "nobody")
    with pytest.raises(ToolFailure):
        monsters.spawn(None, development, "giant-goblin", [0.0, 0.0], count=13)


def test_tools_are_registered_and_listing_is_read_only(development):
    async def run():
        server, _app = create_server(development)
        async with Client(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert {"list_monster_bases", "create_monster", "list_monsters", "spawn_monster"} <= set(tools)
            assert tools["list_monsters"].annotations.read_only_hint is True
            assert tools["spawn_monster"].annotations.read_only_hint is False
            listed = await client.call_tool("list_monsters", {})
            assert listed.structured_content["data"]["total"] == 0

    asyncio.run(run())
