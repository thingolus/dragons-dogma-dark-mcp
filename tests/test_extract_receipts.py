"""Extract results must carry what a repack needs; the parameter prompt must match the tools.

Synthetic fixtures only: no game process, deployment or save is touched.
"""

import asyncio
import hashlib
import struct
import zlib

from mcp import Client

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.asset_atlas import AssetAtlas
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.server import create_server
from ddda_mcp.workflows import prompt_texts

PAYLOAD = b"hello parameters"


def write_archive(development):
    root = development.game / "nativePC"
    root.mkdir()
    packed = zlib.compress(PAYLOAD)
    row = struct.pack("<64sIIII", b"param\\entry", 7, len(packed), len(PAYLOAD), 88)
    (root / "one.arc").write_bytes(b"ARC\0\x07\0" + struct.pack("<H", 1) + row + packed)


def test_indexed_extract_result_is_enough_to_repack(development):
    write_archive(development)
    assets = Assets(development, Artifacts(development))
    atlas = AssetAtlas(assets)
    index = asyncio.run(atlas.build())["artifact_id"]
    found = atlas.search(index, "param")["assets"][0]
    entry = atlas.extract(index, found["id"])
    assert entry["content_sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    assert entry["bytes"] == len(PAYLOAD)
    assert (entry["entry_index"], entry["entry_name"], entry["type_hash"]) == (0, "param\\entry", 7)
    assert entry["game_path"] == "nativePC/one.arc"
    # The record hash and the content hash are different things and both stay available.
    assert entry["sha256"] != entry["content_sha256"]
    assert assets.read(entry["archive_id"], "asset_archive")[0]["game_path"] == "nativePC/one.arc"
    changed = assets.blob(b"changed parameters")
    assert changed["content_sha256"] == hashlib.sha256(b"changed parameters").hexdigest()
    packed = assets.repack(
        entry["archive_id"],
        [
            {
                "index": entry["entry_index"],
                "artifact_id": changed["artifact_id"],
                "expected_sha256": entry["content_sha256"],
            }
        ],
    )
    _, raw = assets.read(packed["artifact_id"], "asset_archive")
    assert unpack_entry(raw, arc_table(raw)[0]) == b"changed parameters"
    # The installed archive still holds the original entry.
    installed = (development.game / "nativePC/one.arc").read_bytes()
    assert unpack_entry(installed, arc_table(installed)[0]) == PAYLOAD


def test_extract_tools_return_repack_fields_through_mcp(development):
    write_archive(development)

    async def run():
        server, app = create_server(development)
        async with Client(server) as client:

            async def call(name, **arguments):
                result = await client.call_tool(name, arguments)
                assert not result.is_error, result.structured_content
                return result.structured_content["data"]

            archive = await call("open_asset_archive", relative_path="nativePC/one.arc")
            direct = await call("inspect_asset", artifact_id=archive["artifact_id"], operation="extract")
            job = await call("build_asset_index")
            await asyncio.gather(app.jobs.tasks[job["job_id"]], return_exceptions=True)
            index = (await call("job_status", job_id=job["job_id"]))["result"]["artifact_id"]
            found = (await call("search_assets", index_id=index, query="param"))["assets"][0]
            indexed = await call("extract_indexed_asset", index_id=index, asset_id=found["id"])
            for entry in (direct, indexed):
                assert entry["content_sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
                assert entry["entry_index"] == 0 and len(entry["archive_id"]) == 32

    asyncio.run(run())


def test_parameter_prompt_names_the_atlas_flow_in_order(config):
    _, app = create_server(config)
    text = prompt_texts(app)["edit_game_parameter"]("charparam/em")
    order = [
        "`build_asset_index`",
        "`search_assets`",
        "`extract_indexed_asset`",
        "`inspect_game_parameters`",
        "`edit_game_parameters`",
        "`diff_game_parameters`",
        "`repack_asset_archive`",
        "`mod_profile`",
    ]
    positions = [text.index(name) for name in order]
    assert positions == sorted(positions)
    assert "'charparam/em'" in text and "never infer other layouts" in text
    assert "do not prove in-game effects" in text
