"""Scripted NPCs of the open world copied to another place (synthetic data only)."""

import struct

import pytest
from test_gpl import gpl, group
from test_sculpt import LOT, archive, open_world
from test_stage_layout import lot, pack_schema
from xfs_fixture import build

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.encounters import COMMON, NPC, WAIT
from ddda_mcp.game_parameters import parse, xfs_fields
from ddda_mcp.gpl import group_fields, group_numbers
from ddda_mcp.new_cells import FAR_TERRAIN_ARCHIVE, GPL_TYPE, patch_positions
from ddda_mcp.stage_npcs import FSM_TYPE, add_stage_npc, stage_npcs
from ddda_mcp.stage_scene import ground_heights

SCRIPT = "AI/FSM/Npc/st100/quest/q0019_southGate".replace("/", chr(92))
POST = [20040.0, 0.0, 10030.0]
FAR = [90000.0, 0.0, 90000.0]


def npc_record(index, script, npc, place):
    body = struct.pack("<ii", index, 47) + pack_schema(NPC, (script,)) + struct.pack("<i", 0)
    body += pack_schema(WAIT) + pack_schema(COMMON, ("MultiNpc",))
    raw = lot([body])
    fields = {f.path: f for f in parse(raw)[1]}
    out = bytearray(raw)
    struct.pack_into("<i", out, fields["$/0/mNpcId"].offset, npc)
    raw = patch_positions(
        bytes(out), [{"path": f"$/0/mPosition/{a}", "expected": 0.0, "value": place[a]} for a in range(3)]
    )
    return raw[12:]


def script(places):
    classes = [
        [("mQuality", "u32", False), ("Node", "object", False)],
        [("Vec", "vec", False), ("Dir", "vec", False), ("Far", "vec", False)],
    ]
    return build(classes, (0, [2, (1, [[*places[0], 0.0], [-0.7, 0.0, 0.71, 0.0], [*places[1], 0.0]])]))


def world(config, far=False):
    """The synthetic open world with stage-wide NPC set 30: a guard with a script, and one without."""
    open_world(config)
    path = config.game / FAR_TERRAIN_ARCHIVE
    rows = arc_table(path.read_bytes())
    kept = [(r["name"], r["type_hash"], unpack_entry(path.read_bytes(), r)) for r in rows]
    height = max(ground_heights(config, 100, 20002.0, 10002.0)["heights"])
    place = [20002.0, height, 10002.0]
    post = [POST[0], height, POST[2]]
    records = [npc_record(0, SCRIPT, 323, place), npc_record(1, "", 400, place)]
    groups = gpl([group(30, [("npc", 1)], [(100, 30, 0, 0)], hit=(3,))])
    path.write_bytes(
        archive(
            kept
            + [
                ("scr/st100/etc/st100_n", GPL_TYPE, groups),
                ("scr/st100/etc/st100_00m00n_n30", LOT, lot(records)),
                (SCRIPT, FSM_TYPE, script([post, FAR if far else [post[0] + 10.0, height, post[2]]])),
            ]
        )
    )
    return Assets(config, Artifacts(config)), place


def test_scripted_npcs_are_listed_with_the_places_their_script_names(development):
    assets, place = world(development, far=True)
    listed = stage_npcs(development, assets)
    assert listed["total"] == 1 and listed["without_script"] == 1
    row = listed["npcs"][0]
    assert (row["cell"], row["set"], row["record"], row["npc"]) == ("00m00n", 30, 0, 323)
    assert row["script"] == "q0019_southGate" and row["position"][0] == pytest.approx(place[0])
    assert (row["script_places_near"], row["script_places_far"]) == (1, 1)
    assert stage_npcs(development, assets, near=[0.0, 0.0], radius=500.0)["total"] == 0


def test_a_copy_stands_at_the_new_place_with_its_script_moved_along(development):
    assets, place = world(development)
    at = [20004.0, 10003.0]
    made = add_stage_npc(assets, development, "00m00n", 30, at, npc=324)
    height = max(ground_heights(development, 100, *at)["heights"])
    assert made["set"] == 0 and made["layout"].endswith("st100_00m00n_n00") and made["npc"] == 324
    assert made["position"] == pytest.approx([at[0], height + 2.0, at[1]], abs=0.1)
    assert made["archives"][0]["verdict"] == "clean" and made["script"]["places_left"] == 0
    copy = made["script"]["copy"]
    assert copy != SCRIPT and len(copy) == len(SCRIPT) and copy[:-2] == SCRIPT[:-2]
    _, raw = assets.read(made["archives"][0]["repacked_archive_id"], "asset_archive")
    rows = {r["name"]: r for r in arc_table(raw)}
    values = {f.path: f.value for f in parse(unpack_entry(raw, rows[made["layout"]]))[1]}
    assert values["$/0/mFSMPath"] == copy and values["$/0/mNpcId"] == 324
    assert [values[f"$/0/mPosition/{a}"] for a in (0, 2)] == pytest.approx(at)
    assert "$/1/mNpcId" not in values  # the chosen record alone
    moved = {f.path: f.value for f in xfs_fields(unpack_entry(raw, rows[copy]))[1]}
    post = [v for k, v in moved.items() if ":Vec/" in k or k.endswith(("Vec/0", "Vec/1", "Vec/2", "Vec/3"))]
    assert post[0] == pytest.approx(POST[0] + at[0] - place[0]) and post[2] == pytest.approx(
        POST[2] + at[1] - place[2]
    )
    assert [v for k, v in moved.items() if "Dir/" in k][:3] == pytest.approx([-0.7, 0.0, 0.71])
    # the source script and layout are untouched, and the group is a clone listing the stage-wide layout
    assert unpack_entry(raw, rows[SCRIPT]) == unpack_entry(
        (development.game / FAR_TERRAIN_ARCHIVE).read_bytes(),
        next(
            r for r in arc_table((development.game / FAR_TERRAIN_ARCHIVE).read_bytes()) if r["name"] == SCRIPT
        ),
    )
    groups = unpack_entry(raw, rows["scr/st100/etc/st100_n"])
    assert group_numbers(groups) == {0, 30}
    by_path = {f.path: f.value for f in group_fields(groups)[1]}
    assert [by_path[f"$/groups/1/mLayoutIDArray/0/{k}"] for k in ("mGroup", "mSplitX", "mSplitZ")] == [
        0,
        0,
        0,
    ]
    # a second copy continues from the first and takes the next number and script name
    again = add_stage_npc(
        assets,
        development,
        "00m00n",
        30,
        [20001.0, 10001.0],
        base_archives=[(FAR_TERRAIN_ARCHIVE, made["archives"][0]["repacked_archive_id"])],
    )
    assert again["set"] == 1 and again["script"]["copy"] not in (copy, SCRIPT)
    assert again["archives"][0]["continued_from"] == made["archives"][0]["repacked_archive_id"]


def test_far_places_stay_and_are_reported(development):
    assets, _place = world(development, far=True)
    made = add_stage_npc(assets, development, "00m00n", 30, [20004.0, 10003.0])
    assert made["script"]["places_left"] == 1 and len(made["script"]["places_moved"]) == 1
    assert any("walk off" in w for w in made["warnings"])


def test_a_copy_is_refused_without_a_script_off_shipped_ground_and_for_unknown_sets(development):
    assets, _place = world(development)
    with pytest.raises(ToolFailure, match="no script"):
        add_stage_npc(assets, development, "00m00n", 30, [20004.0, 10003.0], record=1)
    with pytest.raises(ToolFailure, match="not over shipped ground"):
        add_stage_npc(assets, development, "00m00n", 30, [200000.0, 200000.0])
    with pytest.raises(ToolFailure, match="no NPC set 7"):
        add_stage_npc(assets, development, "00m00n", 7, [20004.0, 10003.0])
    with pytest.raises(ToolFailure, match="no NPC record 5"):
        add_stage_npc(assets, development, "00m00n", 30, [20004.0, 10003.0], record=5)


def test_a_scenery_area_takes_npcs_on_its_rebuilt_ground(development):
    from ddda_mcp.scenery_area import scenery_area

    assets, _place = world(development)
    spec = {
        "cell": "51m52n",
        "base_height": 250.0,
        "edge_blend": 0,
        "npcs": [{"cell": "00m00n", "set": 30, "at": [25000.0, 15000.0], "npc": 324}],
    }
    report = scenery_area(assets, development, spec)
    made = report["npcs"][0]
    assert made["npc"] == 324 and made["position"] == pytest.approx([25000.0, 252.0, 15000.0], abs=0.5)
    master = next(a for a in report["archives"] if a["target"] == FAR_TERRAIN_ARCHIVE)
    assert master["verdict"] == "clean"
    raw = assets.read(master["repacked_archive_id"], "asset_archive")[1]
    assert made["layout"] in {r["name"] for r in arc_table(raw)}
    with pytest.raises(ToolFailure, match="An NPC is"):
        scenery_area(assets, development, {**spec, "npcs": [{"set": 30, "at": [25000.0, 15000.0]}]})
