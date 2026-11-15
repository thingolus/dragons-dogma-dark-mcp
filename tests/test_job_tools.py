"""Regression tests for job-submitting tools, record lookups and private blob storage.

Synthetic fixtures only: no game process, deployment or save is touched.
"""

import asyncio
import struct

import pytest
from mcp import Client

from ddda_mcp import assets as assets_module
from ddda_mcp.artifacts import Artifacts
from ddda_mcp.asset_atlas import AssetAtlas
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure, atomic_bytes
from ddda_mcp.jobs import Jobs
from ddda_mcp.ownership import exclusive
from ddda_mcp.server import create_server
from ddda_mcp.textures import from_dds, to_dds

UNKNOWN = "0" * 32


def tex():
    """One 4x4 single-mip BC1 block in a TEX 0x99 container."""
    header = struct.pack(
        "<4s4I", b"TEX\0", 0x20000099, 1 + (4 << 6) + (4 << 19), 1 + (20 << 8) + (1 << 16), 20
    )
    return header + struct.pack("<HHI", 0xF800, 0x07E0, 0)


JOB_TOOLS = {
    "build_asset_index": ({}, "completed", None),
    "build_research_bridge": ({"bundle_id": UNKNOWN}, "failed", "artifact_not_found"),
    "advance_gameplay_suite": ({"suite_id": UNKNOWN, "action": "abort"}, "failed", "suite_not_found"),
    "advance_mod_isolation": (
        {"isolation_id": UNKNOWN, "action": "abort"},
        "failed",
        "isolation_not_found",
    ),
}


def test_job_tools_outside_the_core_server_start_their_jobs(development):
    """These tools once submitted from a worker thread: internal_error plus a stuck queued receipt."""
    (development.game / "nativePC").mkdir()

    async def run():
        server, app = create_server(development)
        async with Client(server) as client:
            for name, (arguments, state, code) in JOB_TOOLS.items():
                submitted = await client.call_tool(name, arguments)
                assert not submitted.is_error, (name, submitted.structured_content)
                job_id = submitted.structured_content["data"]["job_id"]
                await asyncio.gather(app.jobs.tasks[job_id], return_exceptions=True)
                receipt = (await client.call_tool("job_status", {"job_id": job_id})).structured_content
                assert receipt["data"]["state"] == state, (name, receipt)
                assert (receipt["data"].get("error") or {}).get("code") == code, (name, receipt)
        # An unknown ID must not leave a lock file behind.
        assert not list(development.artifacts.rglob("*.lock"))

    asyncio.run(run())


@pytest.mark.parametrize("name", sorted(JOB_TOOLS))
def test_job_tools_still_require_the_development_profile(config, name):
    async def run():
        server, app = create_server(config)
        async with Client(server) as client:
            refused = await client.call_tool(name, JOB_TOOLS[name][0])
            assert refused.structured_content["error"]["code"] == "profile_disabled"
        assert not app.jobs.tasks

    asyncio.run(run())


def test_submit_off_the_event_loop_writes_no_receipt(config):
    jobs = Jobs(config)

    async def operation():
        return {}

    with pytest.raises(ToolFailure) as refused:
        jobs.submit("fixture", operation)
    assert refused.value.code == "job_unavailable"
    assert not jobs.tasks and not jobs.receipts
    assert not jobs.root.exists() or not list(jobs.root.glob("*.json"))


@pytest.mark.parametrize(
    ("tool", "argument", "code"),
    [
        ("gameplay_suite_status", "suite_id", "suite_not_found"),
        ("mod_isolation_status", "isolation_id", "isolation_not_found"),
        ("regression_campaign_status", "campaign_id", "campaign_not_found"),
    ],
)
def test_unknown_record_ids_are_typed_refusals_without_paths(config, tool, argument, code):
    async def run():
        server, _ = create_server(config)
        async with Client(server) as client:
            result = await client.call_tool(tool, {argument: UNKNOWN})
            error = result.structured_content["error"]
            assert error["code"] == code
            assert str(config.root) not in error["message"]

    asyncio.run(run())


def test_unknown_campaign_advance_is_a_typed_refusal(development):
    _, app = create_server(development)
    with pytest.raises(ToolFailure) as refused:
        asyncio.run(app.regressions._advance(UNKNOWN, "abort"))
    assert refused.value.code == "campaign_not_found"
    assert not list(development.artifacts.rglob("*.lock"))


def test_record_lock_owned_elsewhere_is_a_typed_refusal(tmp_path):
    path = tmp_path / "record.lock"
    with exclusive(path, "suite_busy", "held"):
        with pytest.raises(ToolFailure) as refused:
            with exclusive(path, "suite_busy", "Another server owns this suite operation."):
                pass
        assert refused.value.code == "suite_busy"
    with exclusive(path, "suite_busy", "released"):
        pass


def test_interrupted_blob_write_leaves_no_file_under_the_hash_name(development, monkeypatch):
    assets = Assets(development, Artifacts(development))

    def interrupted(path, value):
        raise OSError("disk full")

    with monkeypatch.context() as scoped:
        scoped.setattr(assets_module, "atomic_bytes", interrupted)
        with pytest.raises(OSError):
            assets.blob(b"payload")
    assert not list(assets.root.glob("*.bin"))
    # The same content can be stored afterwards instead of failing as a changed blob.
    stored = assets.blob(b"payload")
    assert assets.read(stored["artifact_id"])[1] == b"payload"


def test_atomic_bytes_replaces_nothing_on_failure(tmp_path, monkeypatch):
    target = tmp_path / "blob.bin"
    monkeypatch.setattr("os.fsync", lambda fd: (_ for _ in ()).throw(OSError("no flush")))
    with pytest.raises(OSError):
        atomic_bytes(target, b"data")
    assert list(tmp_path.iterdir()) == []


def test_missing_private_blob_is_reported_without_a_path(development):
    assets = Assets(development, Artifacts(development))
    stored = assets.blob(b"payload")
    next(assets.root.glob("*.bin")).unlink()
    with pytest.raises(ToolFailure) as missing:
        assets.read(stored["artifact_id"])
    assert missing.value.code == "asset_missing"
    assert str(development.root) not in str(missing.value)


def test_archive_tools_report_a_game_without_nativepc(development):
    assets = Assets(development, Artifacts(development))
    with pytest.raises(ToolFailure) as listing:
        assets.catalog()
    assert listing.value.code == "game_missing"
    with pytest.raises(ToolFailure) as indexing:
        asyncio.run(AssetAtlas(assets).build())
    assert indexing.value.code == "game_missing"
    assert not (development.artifacts / "asset-indexes").exists()


def test_asset_index_build_keeps_the_event_loop_responsive(development):
    root = development.game / "nativePC"
    root.mkdir()
    header = b"ARC\0\x07\0" + struct.pack("<H", 1)
    row = struct.pack("<64sIIII", b"entry", 1, 1, 1, 88)
    for index in range(120):
        (root / f"{index:03}.arc").write_bytes(header + row + b"x")

    async def run():
        ticks = 0

        async def ticker():
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0)

        task = asyncio.create_task(ticker())
        result = await AssetAtlas(Assets(development, Artifacts(development))).build()
        task.cancel()
        assert result["summary"] == {"archives": 120, "assets": 120, "failed_archives": 0}
        # One header per worker-thread hop: the loop runs between archives, not every fifty.
        assert ticks >= 120

    asyncio.run(run())


@pytest.mark.parametrize(
    ("word", "value", "accepted"),
    [
        (5, 1, True),  # depth 1 without the volume flag: still one 2D surface
        (5, 2, False),
        (6, 0, True),  # absent mip count on a single-mip texture
        (6, 2, False),
        (27, 0x200, False),  # cubemap
    ],
)
def test_dds_import_accepts_equivalent_single_surface_headers(word, value, accepted):
    raw = tex()
    dds = bytearray(to_dds(raw))
    struct.pack_into("<I", dds, 4 + 4 * word, value)
    if accepted:
        assert from_dds(raw, dds) == raw
    else:
        with pytest.raises(ToolFailure):
            from_dds(raw, dds)


def test_dds_import_refuses_volume_flag():
    raw = tex()
    dds = bytearray(to_dds(raw))
    struct.pack_into("<I", dds, 8, struct.unpack_from("<I", dds, 8)[0] | 0x800000)
    with pytest.raises(ToolFailure):
        from_dds(raw, dds)
