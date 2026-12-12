"""Mesh removal and strip joining in the static model writer. Synthetic models only."""

import asyncio
import struct

import pytest
from test_mod_write import QUAD, TRIANGLES, donor_in, donor_mod
from test_stage_check import MOD, archive

from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import mesh_positions, mesh_strip, parse_mod, strip_triangles
from ddda_mcp.mod_write import (
    FORMAT,
    append_static_mesh,
    encode_vertex,
    remove_static_mesh,
    static_mod_from_geometry,
    stitched_strips,
)


def records(dx, vertex_format=FORMAT, points=QUAD):
    return [encode_vertex((x + dx, y, z), (0.0, 1.0, 0.0), vertex_format=vertex_format) for x, y, z in points]


def three_meshes():
    """Base mesh plus two appended ones, each in its own vertex block."""
    raw = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    raw = append_static_mesh(raw, records(100.0), TRIANGLES)
    return append_static_mesh(raw, records(200.0), [TRIANGLES[0]])


def shared_block():
    """Three meshes indexing into one vertex block, the way shipped models lay them out."""
    raw = bytearray(three_meshes())
    mesh_off, vbuf_off, ibuf_off = struct.unpack_from("<3I", raw, 0x30)
    first = 0
    for number, count in enumerate((4, 4, 4)):
        at = mesh_off + 48 * number
        position, length = struct.unpack_from("<2I", raw, at + 24)
        for slot in range(position, position + length):
            value = struct.unpack_from("<H", raw, ibuf_off + 2 * slot)[0]
            struct.pack_into("<H", raw, ibuf_off + 2 * slot, value + first)
        struct.pack_into("<2I", raw, at + 12, first, 0)
        struct.pack_into("<2H", raw, at + 40, first, first + count - 1)
        first += count
    return bytes(raw)


def geometry(raw):
    model = parse_mod(raw)
    return [
        (
            list(mesh_positions(raw, model, m).values()),
            strip_triangles([i - m["min_vertex"] for i in mesh_strip(raw, model, m)]),
        )
        for m in model["meshes"]
    ]


def test_strips_are_joined_like_shipped_models():
    packed, starts = stitched_strips([[0, 1, 2], [5, 6, 7, 8], [9, 10, 11]])
    assert struct.unpack(f"<{len(packed) // 2}H", packed) == (
        0,
        1,
        2,
        2,
        2,
        5,
        5,
        6,
        7,
        8,
        8,
        9,
        9,
        10,
        11,
        11,
        11,
        0,
    )
    assert starts == [0, 6, 12]
    raw = three_meshes()
    model = parse_mod(raw)
    assert all(m["face_position"] % 2 == 0 for m in model["meshes"])
    rebuilt, again = stitched_strips([list(mesh_strip(raw, model, m)) for m in model["meshes"]])
    assert rebuilt == raw[model["ibuf_off"] : model["end_off"]]
    assert again == [m["face_position"] for m in model["meshes"]]
    assert model["index_total"] % 2 == 0 and len(raw) == model["end_off"] + 4


@pytest.mark.parametrize("build", [three_meshes, shared_block])
@pytest.mark.parametrize("gone", [0, 1, 2])
def test_removal_keeps_every_other_mesh(build, gone):
    raw = build()
    before = geometry(raw)
    out = remove_static_mesh(raw, gone)
    model = parse_mod(out)
    assert model["mesh_count"] == 2 and struct.unpack_from("<I", out, 0x80)[0] == 2
    assert geometry(out) == before[:gone] + before[gone + 1 :]
    assert model["vertex_total"] == 8 and struct.unpack_from("<I", out, 0x18)[0] == 8 * 28
    assert model["edge_total"] == sum(len(tris) for _positions, tris in geometry(out))
    mesh_off = struct.unpack_from("<I", out, 0x30)[0]
    assert sorted(out[mesh_off + 48 * k + 38] for k in range(2)) == [1, 2]
    assert out[0x84:mesh_off] == raw[0x84 : struct.unpack_from("<I", raw, 0x30)[0]]
    assert out[0x40:0x70] == raw[0x40:0x70]
    spans = sorted(
        (m["vertex_start"] + m["min_vertex"] * 28, m["vertex_start"] + (m["max_vertex"] + 1) * 28)
        for m in model["meshes"]
    )
    assert spans == [(0, 112), (112, 224)]


def test_append_then_remove_restores_the_model_apart_from_its_bounds():
    raw = three_meshes()
    grown = append_static_mesh(raw, records(900.0), TRIANGLES)
    back = remove_static_mesh(grown, 3)
    assert back[:0x40] == raw[:0x40] and back[0x70:] == raw[0x70:]


def test_removal_works_in_other_vertex_formats():
    donor = donor_in(0xA7D7D036, 20)
    raw = static_mod_from_geometry(donor, QUAD, TRIANGLES)
    raw = append_static_mesh(raw, records(50.0, 0xA7D7D036), TRIANGLES)
    out = remove_static_mesh(raw, 0)
    mesh = parse_mod(out)["meshes"][0]
    assert (mesh["format"], mesh["stride"], mesh["vertex_offset"]) == (0xA7D7D036, 20, 0)
    assert geometry(out) == geometry(raw)[1:]


def test_removal_refusals():
    single = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    with pytest.raises(ToolFailure):
        remove_static_mesh(single, 0)
    raw = three_meshes()
    with pytest.raises(ToolFailure):
        remove_static_mesh(raw, 3)
    with pytest.raises(ToolFailure):
        remove_static_mesh(raw[:-4], 0)
    mesh_off = struct.unpack_from("<I", raw, 0x30)[0]
    overlapping = bytearray(raw)
    struct.pack_into("<I", overlapping, mesh_off + 48 + 16, 28)  # second mesh starts inside the first
    with pytest.raises(ToolFailure):
        remove_static_mesh(bytes(overlapping), 0)
    based = bytearray(raw)
    struct.pack_into("<I", based, mesh_off + 48 * 2 + 16, 4 * 28)
    struct.pack_into("<I", based, mesh_off + 48 * 2 + 32, 4)  # third mesh addressed through a vertex base
    with pytest.raises(ToolFailure):
        remove_static_mesh(bytes(based), 0)


def test_remove_model_meshes_tool(development):
    from mcp import Client

    from ddda_mcp.server import create_server

    target = development.game / "nativePC/rom/stage/stage900/stage900.arc"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(archive([("scr\\st900\\model\\st900_md00", MOD, three_meshes())]))

    async def run():
        server, app = create_server(development)
        async with Client(server) as client:
            opened = await client.call_tool(
                "open_asset_archive", {"relative_path": "nativePC/rom/stage/stage900/stage900.arc"}
            )
            archive_id = opened.structured_content["data"]["artifact_id"]
            entry = await client.call_tool(
                "inspect_asset", {"artifact_id": archive_id, "operation": "extract", "index": 0}
            )
            entry_id = entry.structured_content["data"]["artifact_id"]
            result = await client.call_tool(
                "remove_model_meshes", {"model_entry_id": entry_id, "meshes": [2, 0]}
            )
            assert not result.is_error
            data = result.structured_content["data"]
            assert data["meshes"] == 1 and [m["mesh"] for m in data["removed"]] == [0, 2]
            _, built = app.assets.read(data["artifact_id"], "asset_blob")
            assert geometry(built) == geometry(three_meshes())[1:2]
            for bad in ([0, 0], [1, 0, 2], [7], []):
                refused = await client.call_tool(
                    "remove_model_meshes", {"model_entry_id": entry_id, "meshes": bad}
                )
                assert refused.is_error

    asyncio.run(run())
