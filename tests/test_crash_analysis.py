"""Crash report analysis against the synthetic symbol fixture; no game memory or process."""

import asyncio

import pytest
from mcp import Client

from ddda_mcp.common import ToolFailure, atomic_json
from ddda_mcp.crashes import NEAREST_ENTRY_LIMIT
from ddda_mcp.server import create_server

REPORT = "a" * 32
ENTRY = 0x1000  # pawn_movement_consume in the synthetic upstream fixture


def frame(rva, module="DDDA.exe"):
    return {"module": module, "rva": rva, "symbol": None}


def write_report(config, frames, location=None):
    atomic_json(
        config.artifacts / "crashes" / (REPORT + ".json"),
        {
            "kind": "observed_native_exception",
            "session": {"session_id": "fixture"},
            "exception": {
                "type": "access-violation",
                "location": location or frames[0],
                "stack": {"method": "accurate_unwind", "frames": frames},
            },
        },
    )


def test_exact_entries_are_known_and_interior_addresses_are_only_candidates(config):
    _, app = create_server(config)
    write_report(
        config,
        [
            frame(ENTRY + 0x30),
            frame(ENTRY),
            frame(ENTRY - 1),
            frame(ENTRY + NEAREST_ENTRY_LIMIT),
            frame(ENTRY + NEAREST_ENTRY_LIMIT + 1),
            frame(ENTRY + 0x30, "other.dll"),
            frame(None, None),
        ],
    )
    result = app.crashes.analyze(REPORT)
    interior, exact, before, edge, far, foreign, unknown = result["frames"]
    assert exact["known_symbol"] == "pawn_movement_consume" and "nearest_preceding_symbol" not in exact
    candidate = interior["nearest_preceding_symbol"]
    assert candidate["name"] == "pawn_movement_consume"
    assert (candidate["entry_rva"], candidate["offset"]) == ("0x1000", 0x30)
    assert candidate["evidence"].startswith("candidate")
    assert candidate["source_references"]
    # An interior address is never promoted to an exact symbol.
    assert "known_symbol" not in interior
    assert edge["nearest_preceding_symbol"]["offset"] == NEAREST_ENTRY_LIMIT
    for row in (before, far, foreign, unknown):
        assert "known_symbol" not in row and "nearest_preceding_symbol" not in row
    # The fault location gets the same treatment as the frames.
    assert result["location"]["nearest_preceding_symbol"]["offset"] == 0x30
    assert "candidate" in result["scope"]


def test_report_without_location_or_frames_is_still_readable(config):
    _, app = create_server(config)
    atomic_json(
        config.artifacts / "crashes" / (REPORT + ".json"),
        {"kind": "native_crash", "exception": {"type": "process_crash"}},
    )
    result = app.crashes.analyze(REPORT)
    assert result["location"] is None and result["frames"] == []


def test_unknown_report_is_a_typed_refusal_without_a_path(config):
    _, app = create_server(config)
    with pytest.raises(ToolFailure) as missing:
        app.crashes.analyze("b" * 32)
    assert missing.value.code == "report_not_found"

    async def run():
        server, _ = create_server(config)
        async with Client(server) as client:
            result = await client.call_tool("analyze_crash_report", {"report_id": "b" * 32})
            error = result.structured_content["error"]
            assert error["code"] == "report_not_found"
            assert str(config.root) not in error["message"]

    asyncio.run(run())
