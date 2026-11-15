"""Regression tests for envelope, job receipt and lookup hardening. Synthetic fixtures only."""

import asyncio
import json
import typing

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.jobs import Jobs
from ddda_mcp.knowledge import Knowledge, _rva
from ddda_mcp.memory import KINDS, STATES
from ddda_mcp.server import NoteKind, NoteStatus, create_server
from ddda_mcp.source import Source


@pytest.mark.parametrize("value", [float("nan"), {"nested": float("inf")}, b"raw"])
def test_unencodable_job_result_does_not_leave_a_running_receipt(config, value):
    async def run():
        jobs = Jobs(config)

        async def operation():
            return {"value": value}

        job_id = jobs.submit("encoding_fixture", operation)["job_id"]
        await asyncio.gather(jobs.tasks[job_id], return_exceptions=True)
        receipt = jobs.status(job_id)
        assert receipt["state"] == "failed"
        assert receipt["error"]["code"] == "result_encoding_failed"
        assert "result" not in receipt and "finished_at" in receipt
        on_disk = json.loads(jobs.path(job_id).read_text(encoding="utf-8"))
        assert on_disk["state"] == "failed"

    asyncio.run(run())


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0x1000", 0x1000), ("0x00001000", 0x1000), ("1000", 0x1000), ("0x0", 0), ("abc", None), ("0x", None)],
)
def test_rva_parsing_is_numeric_and_conservative(value, expected):
    assert _rva(value) == expected


@pytest.mark.parametrize("query", ["0x1000", "0X00001000", "00001000", " 0x1000 "])
def test_lookup_matches_rva_spellings(config, query):
    result = Knowledge(Source(config)).lookup(query)
    assert [symbol["name"] for symbol in result["symbols"]] == ["pawn_movement_consume"]
    assert result["suggestions"] == []


def test_lookup_suggests_close_names_without_matching_them(config):
    result = Knowledge(Source(config)).lookup("pawn_movment_consum")
    assert result["symbols"] == [] and result["total_matches"] == 0
    assert result["suggestions"] == ["pawn_movement_consume"]


def test_read_source_reports_close_paths_in_the_error_envelope(config):
    async def run():
        _, app = create_server(config)
        result = await app.invoke("read_source", app.source.read_lines, "src/exmple.cpp", 1, 10)
        assert result.is_error
        error = result.structured_content["error"]
        assert error["code"] == "source_not_found"
        assert error["suggestions"] == ["src/example.cpp"]
        by_name = await app.invoke("read_source", app.source.read_lines, "example.cpp", 1, 10)
        assert by_name.structured_content["error"]["suggestions"] == ["src/example.cpp"]

    asyncio.run(run())


def test_note_schema_literals_match_memory_catalog():
    assert set(typing.get_args(NoteKind)) == KINDS
    assert set(typing.get_args(NoteStatus)) == STATES


def test_note_tool_schema_advertises_bounds(config):
    server, _ = create_server(config)
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    record = tools["record_investigation_note"].input_schema["properties"]
    assert record["title"]["maxLength"] == 160 and record["body"]["maxLength"] == 4000
    search = tools["search_investigations"].input_schema
    assert search["properties"]["query"]["maxLength"] == 200
    assert "open_question" in json.dumps(search)


def test_text_diff_reports_changed_indexes_and_refuses_unlike_tables(development):
    from test_workbench import gmd

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets
    from ddda_mcp.common import ToolFailure

    assets = Assets(development, Artifacts(development))
    base = assets.blob(gmd(["Apple", "Sword", "Shield"]))["artifact_id"]
    edited = assets.edit_text(
        base,
        [
            {"index": 1, "expected": "Sword", "text": "Sword [test]"},
            {"index": 2, "expected": "Shield", "text": "S" * 700},
        ],
    )["artifact_id"]
    diff = assets.text_diff(base, edited)
    assert diff["total"] == 2 and diff["string_count"] == 3 and diff["next_offset"] is None
    first, second = diff["changes"]
    assert first == {
        "index": 1,
        "before": {"text": "Sword", "truncated": False, "utf8_bytes": 5},
        "after": {"text": "Sword [test]", "truncated": False, "utf8_bytes": 12},
    }
    assert second["after"]["truncated"] and len(second["after"]["text"]) == 500
    assert second["after"]["utf8_bytes"] == 700
    page = assets.text_diff(base, edited, offset=1, limit=1)
    assert [change["index"] for change in page["changes"]] == [2]
    assert assets.text_diff(base, base)["total"] == 0
    for other in (gmd(["Apple", "Sword"]), gmd(["Apple", "Sword", "Shield"]).replace(b"TextWeb", b"TextWeX")):
        with pytest.raises(ToolFailure, match="differ in header"):
            assets.text_diff(base, assets.blob(other)["artifact_id"])
    with pytest.raises(ToolFailure):
        assets.text_diff(base, edited, limit=51)


def test_knowledge_search_any_mode_finds_partial_matches(config):
    knowledge = Knowledge(Source(config))
    assert knowledge.search("ownership zzznotaword")["results"] == []
    partial = knowledge.search("ownership zzznotaword", match="any")
    assert partial["results"] and partial["match"] == "any"
    scoped = knowledge.search("ownership zzznotaword", topic="docs/BACKLOG", match="any")
    assert {row["source"]["path"] for row in scoped["results"]} == {"docs/BACKLOG.md"}
    with pytest.raises(ToolFailure):
        knowledge.search("ownership", match="some")


def test_knowledge_search_fallback_engine_respects_topic_with_any(config, monkeypatch):
    knowledge = Knowledge(Source(config))
    knowledge.ensure()
    monkeypatch.setattr(knowledge, "fts", False)
    with knowledge._open() as db:
        db.execute("DROP TABLE passages")
        db.execute("CREATE TABLE passages(path TEXT,line INTEGER,topic TEXT,body TEXT)")
        db.execute("INSERT INTO passages VALUES ('docs/STATUS.md',1,'docs/STATUS.md','menu ownership')")
        db.execute("INSERT INTO passages VALUES ('docs/BACKLOG.md',1,'docs/BACKLOG.md','menu only')")
    try:
        rows = knowledge.search("ownership menu", topic="docs/STATUS", match="any")["results"]
        assert [row["excerpt"] for row in rows] == ["menu ownership"]
    finally:
        with knowledge._open() as db:
            db.execute("DELETE FROM metadata")


def test_text_query_filters_strings_but_keeps_original_indexes(development):
    from test_workbench import gmd

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets

    assets = Assets(development, Artifacts(development))
    entry = assets.blob(gmd(["Apple", "Iron Sword", "Shield", "Steel SWORD"]))["artifact_id"]
    everything = assets.text(entry)
    assert everything["total"] == everything["string_count"] == 4
    found = assets.text(entry, query="sword")
    assert [row["index"] for row in found["entries"]] == [1, 3] and found["string_count"] == 4
    page = assets.text(entry, query="sword", offset=0, limit=1)
    assert page["entries"] == [{"index": 1, "text": "Iron Sword"}] and page["next_offset"] == 1
    assert assets.text(entry, query="missing")["entries"] == []
    with pytest.raises(ToolFailure):
        assets.text(entry, query="x" * 121)


def test_artifact_scan_skips_other_kinds_by_header_and_parses_unclassified(development, monkeypatch):
    from ddda_mcp import artifacts as module
    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.common import atomic_json

    store = Artifacts(development)
    wanted = store.put("gameplay_fixture", {"summary": {"label": "inn"}}, {})["artifact_id"]
    store.put("build", {"summary": {}, "kind": "gameplay_fixture"}, {})
    odd = "f" * 32
    # Same document with reordered keys: the header cannot classify it, so it is parsed fully.
    atomic_json(
        development.artifacts / f"{odd}.json",
        {"kind": "gameplay_fixture", "id": odd, "schema_version": 1, "data": {"summary": {"label": "odd"}}},
    )
    parsed = []
    original = module.read_json
    monkeypatch.setattr(module, "read_json", lambda path, *a: parsed.append(path.stem) or original(path, *a))
    found = sorted(doc["id"] for doc in store.scan("gameplay_fixture"))
    assert found == sorted([wanted, odd])
    assert sorted(parsed) == sorted([wanted, odd])


@pytest.mark.parametrize("query", ["", "   ", "\t"])
def test_lookup_refuses_blank_queries_instead_of_matching_everything(config, query):
    with pytest.raises(ToolFailure):
        Knowledge(Source(config)).lookup(query)


def test_archive_entries_report_next_offset(development):
    from test_workbench import arc

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets

    assets = Assets(development, Artifacts(development))
    archive = assets.blob(arc([b"a", b"b", b"c"]), {"game_path": "nativePC/x.arc"}, "asset_archive")
    first = assets.entries(archive["artifact_id"], limit=2)
    assert [row["index"] for row in first["entries"]] == [0, 1] and first["next_offset"] == 2
    assert assets.entries(archive["artifact_id"], offset=2, limit=2)["next_offset"] is None


def test_job_status_without_id_lists_recent_receipts(config):
    async def run():
        server, app = create_server(config)

        async def operation():
            return {"large": "x" * 5000}

        job_id = app.jobs.submit("listing_fixture", operation)["job_id"]
        await asyncio.gather(app.jobs.tasks[job_id], return_exceptions=True)
        result = await app.invoke("job_status", app.jobs.recent)
        listed = {row["job_id"]: row for row in result.structured_content["data"]["jobs"]}
        assert listed[job_id]["state"] == "completed" and listed[job_id]["kind"] == "listing_fixture"
        assert "result" not in listed[job_id]
        (app.jobs.root / ("e" * 32 + ".json")).write_text("{broken", encoding="utf-8")
        again = await app.invoke("job_status", app.jobs.recent)
        assert not again.is_error and job_id in {
            row["job_id"] for row in again.structured_content["data"]["jobs"]
        }

    asyncio.run(run())
