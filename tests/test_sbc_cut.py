"""Collision part removal and triangle cutting. Synthetic files only."""

import asyncio
import struct

import pytest
from test_sbc import grid
from test_stage_check import SBC, archive

from ddda_mcp.common import ToolFailure
from ddda_mcp.sbc import (
    append_collision_part,
    build_sbc,
    bvh_leaves,
    collision_summary,
    cut_collision,
    parse_sbc,
    remove_collision_part,
)

WALL = [(0.0, 0.0, 0.0), (0.0, 50.0, 0.0), (4.0, 0.0, 0.0), (4.0, 50.0, 0.0)]
WALL_TRIANGLES = [(0, 1, 2), (2, 1, 3)]


def three_parts():
    """A floor grid (groups 0x1 and 0x2050 alternating), a wall part and a far floor part."""
    vertices, triangles = grid(4)
    raw = build_sbc(
        vertices, triangles, group_flags=[1, 0x2050], triangle_groups=[i % 2 for i in range(len(triangles))]
    )
    raw = append_collision_part(raw, WALL, WALL_TRIANGLES, group_index=1, part_group_id=7)
    far = [(x + 100.0, y, z) for x, y, z in vertices]
    return append_collision_part(raw, far, triangles, group_index=0, part_group_id=9)


def soup(raw):
    """Triangles as (positions, flag word, part group id), independent of part order."""
    from ddda_mcp.sbc import _part_positions

    model = parse_sbc(raw)
    words = [
        struct.unpack_from("<I", raw, model["groups_off"] + 32 * g)[0] for g in range(model["group_count"])
    ]
    rows = []
    for part, items in _part_positions(raw, model).items():
        rows += [(positions, words[group], model["parts"][part]["group"]) for positions, group in items]
    return sorted(rows)


@pytest.mark.parametrize("gone", [0, 1, 2])
def test_removing_a_part_keeps_the_others_byte_for_byte(gone):
    raw = three_parts()
    model = parse_sbc(raw)
    out = remove_collision_part(raw, gone)
    after = parse_sbc(out)
    assert after["part_count"] == 2 and after["group_count"] == model["group_count"]
    kept = [p for p in model["parts"] if p["part"] != gone]
    for old, new in zip(kept, after["parts"], strict=True):
        assert (old["group"], old["triangle_count"], old["box_min"], old["box_max"]) == (
            new["group"],
            new["triangle_count"],
            new["box_min"],
            new["box_max"],
        )
        for start, size, off in (
            ("triangle_start", 32, "triangles_off"),
            ("vertex_start", 16, "vertices_off"),
            ("face_start", 10, "faces_off"),
        ):
            count = old[start.replace("start", "count")]
            assert (
                out[after[off] + size * new[start] : after[off] + size * (new[start] + count)]
                == (raw[model[off] + size * old[start] : model[off] + size * (old[start] + count)])
            )
    assert sorted(bvh_leaves(out, after)[-1]) == [0, 1]
    assert soup(out) == [row for row in soup(raw) if row[2] != (0, 7, 9)[gone]]
    assert out[after["groups_off"] : after["faces_off"]] == raw[model["groups_off"] : model["faces_off"]]
    assert after["box_min"] == tuple(min(p["box_min"][k] for p in after["parts"]) for k in range(3))


def test_append_then_remove_gives_back_the_parts_and_sections():
    raw = three_parts()
    grown = append_collision_part(raw, WALL, WALL_TRIANGLES)
    back = remove_collision_part(grown, 3)
    a, b = parse_sbc(raw), parse_sbc(back)
    assert back[0x54 : b["chunks"][-1]["offset"]] == raw[0x54 : a["chunks"][-1]["offset"]]
    assert back[b["triangles_off"] :] == raw[a["triangles_off"] :]


def test_part_removal_refusals():
    single = build_sbc(*grid(3))
    with pytest.raises(ToolFailure):
        remove_collision_part(single, 0)
    raw = three_parts()
    for bad in (3, -1, 1.0):
        with pytest.raises(ToolFailure):
            remove_collision_part(raw, bad)
    shuffled = bytearray(raw)
    struct.pack_into("<I", shuffled, 0x54 + 80 + 0x2C + 8, 5)  # second part no longer follows the first
    with pytest.raises(ToolFailure):
        remove_collision_part(bytes(shuffled), 0)


def test_cut_rebuilds_only_the_parts_that_lose_triangles():
    raw = three_parts()
    before = soup(raw)

    def left_half(part, word, positions):
        return part == 0 and all(p[0] <= 2.0 for p in positions)

    out, stats = cut_collision(raw, left_half)
    expected = [row for row in before if not (row[2] == 0 and all(p[0] <= 2.0 for p in row[0]))]
    assert soup(out) == expected and stats["removed_triangles"] == len(before) - len(expected) > 0
    assert stats["rebuilt_parts"] == [0] and stats["removed_parts"] == [] and stats["parts"] == [3, 3]
    after = parse_sbc(out)
    assert [p["group"] for p in after["parts"]] == [7, 9, 0]  # untouched parts first, the rebuilt one last
    model = parse_sbc(raw)
    wall = model["parts"][1]
    assert (
        out[after["triangles_off"] : after["triangles_off"] + 32 * wall["triangle_count"]]
        == (
            raw[
                model["triangles_off"] + 32 * wall["triangle_start"] : model["triangles_off"]
                + 32 * (wall["triangle_start"] + wall["triangle_count"])
            ]
        )
    )
    groups = {g["flags"]: g["triangles"] for g in collision_summary(out)["groups"]}
    assert groups["0x1"] + groups["0x2050"] == len(expected)


def test_cut_by_flag_word_can_empty_a_part_and_refuses_to_empty_the_file():
    raw = three_parts()

    def walls(part, word, positions):
        return part == 1

    out, stats = cut_collision(raw, walls)
    assert stats["removed_parts"] == [1] and stats["parts"] == [3, 2] and stats["removed_triangles"] == 2
    with pytest.raises(ToolFailure):
        cut_collision(raw, lambda part, word, positions: True)
    with pytest.raises(ToolFailure) as nothing:
        cut_collision(raw, lambda part, word, positions: False)
    assert nothing.value.code == "collision_unsupported"
    by_flag, flag_stats = cut_collision(raw, lambda part, word, positions: word == 0x2050)
    assert all(row[1] == 1 for row in soup(by_flag)) and flag_stats["removed_parts"] == [1]


def test_appended_parts_can_carry_a_group_per_triangle():
    raw = build_sbc(*grid(3), group_flags=[1, 0x2000])
    out = append_collision_part(raw, WALL, WALL_TRIANGLES, triangle_groups=[0, 1])
    wall = {tuple(v) for v in WALL}
    assert sorted(row[1] for row in soup(out) if all(p in wall for p in row[0])) == [1, 0x2000]
    for bad in ([0], [0, 2], [0, -1], [0, "1"]):
        with pytest.raises(ToolFailure):
            append_collision_part(raw, WALL, WALL_TRIANGLES, triangle_groups=bad)


def test_remove_collision_triangles_tool(development):
    from mcp import Client

    from ddda_mcp.server import create_server

    target = development.game / "nativePC/rom/stage/stage900/stage900.arc"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(archive([("scr\\st900\\collision\\st900h_mrg00", SBC, three_parts())]))

    async def run():
        server, app = create_server(development)
        async with Client(server) as client:
            opened = await client.call_tool(
                "open_asset_archive", {"relative_path": "nativePC/rom/stage/stage900/stage900.arc"}
            )
            entry = await client.call_tool(
                "inspect_asset",
                {
                    "artifact_id": opened.structured_content["data"]["artifact_id"],
                    "operation": "extract",
                    "index": 0,
                },
            )
            entry_id = entry.structured_content["data"]["artifact_id"]
            far = await client.call_tool(
                "remove_collision_triangles",
                {"collision_entry_id": entry_id, "regions": [{"x": 102.0, "z": 2.0, "radius": 50.0}]},
            )
            assert not far.is_error
            data = far.structured_content["data"]
            assert data["stats"]["removed_parts"] == [2] and data["parts"] == 2
            _, built = app.assets.read(data["artifact_id"], "asset_blob")
            assert soup(built) == [row for row in soup(three_parts()) if row[2] != 9]
            walls = await client.call_tool(
                "remove_collision_triangles",
                {
                    "collision_entry_id": entry_id,
                    "regions": [{"x": 2.0, "z": 0.0, "radius": 500.0, "min_y": -1.0, "max_y": 60.0}],
                    "group_flags": [0x2050],
                    "parts": [1],
                },
            )
            assert walls.structured_content["data"]["stats"]["removed_triangles"] == 2
            edge = {"collision_entry_id": entry_id, "regions": [{"x": 0.0, "z": 0.0, "radius": 0.5}]}
            assert (await client.call_tool("remove_collision_triangles", edge)).is_error
            touching = await client.call_tool("remove_collision_triangles", {**edge, "touching": True})
            assert touching.structured_content["data"]["stats"]["removed_triangles"] >= 1
            for bad in (
                {"regions": []},
                {"regions": [{"x": 0.0, "z": 0.0, "radius": 0.0}]},
                {"regions": [{"x": 0.0, "z": 0.0, "radius": 5.0}], "parts": []},
            ):
                assert (
                    await client.call_tool(
                        "remove_collision_triangles", {"collision_entry_id": entry_id, **bad}
                    )
                ).is_error

    asyncio.run(run())
