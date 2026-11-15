"""Artifact listing from record headers. Synthetic private stores only."""

import asyncio
import json

import pytest
from mcp import Client

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.common import ToolFailure
from ddda_mcp.server import create_server


def test_listing_is_newest_first_filtered_and_counts_kinds(config, monkeypatch):
    artifacts = Artifacts(config)
    stamps = iter(f"2026-11-15T10:00:0{index}+00:00" for index in range(5))
    monkeypatch.setattr("ddda_mcp.artifacts.utc_now", lambda: next(stamps))
    ids = [
        artifacts.put(kind, {"summary": {"n": index}}, {"evidence_class": "static"})["artifact_id"]
        for index, kind in enumerate(["asset_index", "runtime_trace", "asset_index", "note", "asset_index"])
    ]
    everything = artifacts.catalog()
    assert [row["artifact_id"] for row in everything["artifacts"]] == ids[::-1]
    assert everything["kinds"] == {"asset_index": 3, "note": 1, "runtime_trace": 1}
    assert everything["total"] == 5 and everything["next_offset"] is None
    indexes = artifacts.catalog("asset_index", limit=2)
    assert [row["summary"] for row in indexes["artifacts"]] == [{"n": 4}, {"n": 2}]
    assert indexes["total"] == 3 and indexes["next_offset"] == 2
    rest = artifacts.catalog("asset_index", offset=2, limit=2)
    assert [row["artifact_id"] for row in rest["artifacts"]] == [ids[0]] and rest["next_offset"] is None
    assert artifacts.catalog("absent_kind")["artifacts"] == []
    assert all(row["bytes"] > 0 and row["kind"] and row["created_at"] for row in everything["artifacts"])


def test_listing_skips_foreign_files_and_bounds_summaries(config):
    artifacts = Artifacts(config)
    small = artifacts.put("fixture", {"summary": {"ok": True}}, {})["artifact_id"]
    wide = artifacts.put("fixture", {"summary": {"text": "x" * 1000}}, {})["artifact_id"]
    no_summary = artifacts.put("fixture", {"value": 1}, {})["artifact_id"]
    root = config.artifacts
    # Notes saved beside artifacts, a renamed copy and a truncated record are not artifacts.
    (root / "validation-note.json").write_text(json.dumps({"artifact_id": small}), encoding="utf-8")
    (root / ("f" * 32 + ".json")).write_bytes(artifacts.path(small).read_bytes())
    (root / ("e" * 32 + ".json")).write_text('{\n  "schema_version": 1,\n  "id": "', encoding="utf-8")
    listing = artifacts.catalog()
    rows = {row["artifact_id"]: row for row in listing["artifacts"]}
    assert set(rows) == {small, wide, no_summary}
    assert listing["unclassified_files"] == 3
    assert rows[small]["summary"] == {"ok": True}
    assert rows[wide]["summary"] == {"summary_omitted": "over 400 characters"}
    assert rows[no_summary]["summary"] == {}


def test_large_and_unreadable_records_are_listed_without_a_summary(config, monkeypatch):
    artifacts = Artifacts(config)
    large = artifacts.put("fixture", {"summary": {"ok": True}, "padding": "x" * 2048}, {})["artifact_id"]
    monkeypatch.setattr("ddda_mcp.artifacts._SUMMARY_FILE_LIMIT", 1024)
    assert artifacts.catalog()["artifacts"][0] | {"bytes": 0, "created_at": ""} == {
        "artifact_id": large,
        "kind": "fixture",
        "created_at": "",
        "bytes": 0,
        "summary": {"summary_omitted": "record over 1 MiB"},
    }
    monkeypatch.setattr("ddda_mcp.artifacts._SUMMARY_FILE_LIMIT", 1024 * 1024)
    # A record whose body no longer parses keeps its header row; nothing is raised.
    path = artifacts.path(large)
    path.write_bytes(path.read_bytes()[:400])
    assert artifacts.catalog()["artifacts"][0]["summary"] is None


@pytest.mark.parametrize("arguments", [("Bad Kind",), ("", -1), ("", 0, 21), ("x" * 41,)])
def test_listing_rejects_unbounded_requests(config, arguments):
    with pytest.raises(ToolFailure) as refused:
        Artifacts(config).catalog(*arguments)
    assert refused.value.code == "invalid_parameters"


def test_empty_store_lists_nothing(config):
    listing = Artifacts(config).catalog()
    assert listing["artifacts"] == [] and listing["total"] == 0 and listing["kinds"] == {}


def test_list_artifacts_tool_is_read_only_and_recovers_ids(config):
    async def run():
        server, app = create_server(config)
        stored = app.artifacts.put("asset_index", {"summary": {"archives": 2}}, {})["artifact_id"]
        async with Client(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert tools["list_artifacts"].annotations.read_only_hint is True
            result = await client.call_tool("list_artifacts", {"kind": "asset_index"})
            data = result.structured_content["data"]
            assert [row["artifact_id"] for row in data["artifacts"]] == [stored]
            assert data["artifacts"][0]["summary"] == {"archives": 2}
            page = await client.call_tool("read_artifact", {"artifact_id": stored})
            assert not page.is_error
            # Listing must not create records of its own.
            again = await client.call_tool("list_artifacts", {})
            assert again.structured_content["data"]["total"] == 1

    asyncio.run(run())


def test_fixture_listing_keeps_the_newest_hundred(config, monkeypatch):
    from types import SimpleNamespace

    from ddda_mcp.suites import Suites

    artifacts = Artifacts(config)
    stamps = iter(f"2026-11-15T10:{index // 60:02}:{index % 60:02}+00:00" for index in range(103))
    monkeypatch.setattr("ddda_mcp.artifacts.utc_now", lambda: next(stamps))
    ids = [
        artifacts.put("gameplay_fixture", {"summary": {"label": f"fixture {index}", "stage": 1}}, {})[
            "artifact_id"
        ]
        for index in range(103)
    ]
    listing = Suites(SimpleNamespace(config=config, artifacts=artifacts)).fixtures()
    assert listing["total"] == 103
    assert [row["artifact_id"] for row in listing["fixtures"]] == ids[3:]
    assert listing["fixtures"][-1]["label"] == "fixture 102" and listing["fixtures"][-1]["created_at"]
