"""Regression tests for typed refusals, out-of-bounds stored originals and apply cleanup.

Synthetic fixtures only: no game process, deployment or save is touched.
"""

import struct
import subprocess
import sys
import zlib

import pytest

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.deployment import Deployment
from ddda_mcp.game_parameters import GameParameters, parse, patch
from ddda_mcp.mods import Mods
from ddda_mcp.saves import Saves

UNKNOWN = "0" * 32


def loot(probability):
    """One IST record whose first probability may lie outside the reviewed 0-100 bounds."""
    return b"ist\0" + struct.pack("<II20h", 0, 1, 7, -1, 1, 1, *([43] + [-1] * 7), *([probability] + [0] * 7))


def test_stored_out_of_bounds_original_can_be_edited_into_bounds():
    raw = loot(150)
    path = "$/0/mItemGetProbability/0"
    changed, edits = patch(raw, [dict(path=path, expected=150, value=90)])
    assert edits == [{"path": path, "expected": 150, "value": 90}]
    assert {f.path: f.value for f in parse(changed)[1]}[path] == 90
    assert sum(a != b for a, b in zip(raw, changed, strict=True)) == 1


def test_bounds_still_apply_to_new_values_and_expected_must_match():
    raw = loot(150)
    path = "$/0/mItemGetProbability/0"
    with pytest.raises(ToolFailure):
        patch(raw, [dict(path=path, expected=150, value=101)])
    with pytest.raises(ToolFailure) as conflict:
        patch(raw, [dict(path=path, expected=100, value=90)])
    assert conflict.value.code == "parameter_conflict"
    # An expected value the storage type cannot hold is refused, not wrapped.
    with pytest.raises(ToolFailure):
        patch(raw, [dict(path=path, expected=70000, value=90)])


def test_cumulative_edits_keep_the_out_of_bounds_original_as_provenance(development):
    assets = Assets(development, Artifacts(development))
    params = GameParameters(assets)
    path = "$/0/mItemGetProbability/0"
    base = assets.blob(loot(150))["artifact_id"]
    first = params.edit(base, [dict(path=path, expected=150, value=90)])
    second = params.edit(first["artifact_id"], [dict(path=path, expected=90, value=80)])
    assert second["changes"] == [{"path": path, "expected": 150, "value": 80}]
    assert params.diff(base, second["artifact_id"])["unmodeled_changed_bytes"] == 0


def test_unknown_save_and_deployment_ids_are_typed_refusals(development, monkeypatch):
    monkeypatch.setattr("ddda_mcp.saves.require_closed", lambda: None)
    monkeypatch.setattr("ddda_mcp.deployment.require_closed", lambda: None)
    root = development.root / "saves"
    root.mkdir()
    (root / "game.sav").write_bytes(b"original")
    development.settings.save_roots = [str(root)]
    saves = Saves(development)
    for call, code in (
        (lambda: saves.restore(UNKNOWN), "backup_not_found"),
        (lambda: saves.recover(UNKNOWN), "receipt_not_found"),
        (lambda: Deployment(development).rollback(UNKNOWN), "receipt_not_found"),
        (lambda: Deployment(development).apply(UNKNOWN), "receipt_not_found"),
    ):
        with pytest.raises(ToolFailure) as refused:
            call()
        assert refused.value.code == code
        assert str(development.root) not in str(refused.value)
    assert (root / "game.sav").read_bytes() == b"original"
    assert not saves.status()["game_blocked"]


def test_profile_apply_failure_before_the_journal_leaves_no_private_copies(development, monkeypatch):
    monkeypatch.setattr("ddda_mcp.mods.require_closed", lambda: None)
    assets = Assets(development, Artifacts(development))
    target = development.game / "nativePC"
    target.mkdir()
    packed = zlib.compress(b"payload")
    row = struct.pack("<64sIIII", b"entry", 1, len(packed), 7, 88)
    original = b"ARC\0\x07\0" + struct.pack("<H", 1) + row + packed
    (target / "fixture.arc").write_bytes(original)
    (development.game / "test.ini").write_bytes(b"[old]\n")
    mods = Mods(development, assets.artifacts, assets)
    archive = assets.blob(original, {"game_path": "nativePC/fixture.arc"}, "asset_archive")
    settings = assets.blob(b"[new]\n")
    mod = mods.register(
        "fixture",
        [
            {"target": "nativePC/fixture.arc", "asset_id": archive["artifact_id"]},
            {"target": "test.ini", "asset_id": settings["artifact_id"]},
        ],
    )
    profile = mods.compose("fixture", [mod["artifact_id"]])["artifact_id"]
    # The second payload disappears after composition: apply fails after copying the first file.
    for blob in assets.root.glob("*.bin"):
        if blob.read_bytes() == b"[new]\n":
            blob.unlink()
    with pytest.raises(ToolFailure) as refused:
        mods.apply(profile)
    assert refused.value.code == "asset_missing"
    assert not mods.root.exists() or not list(mods.root.iterdir())
    assert mods.status() == {"state": "clear"}
    assert (target / "fixture.arc").read_bytes() == original
    assert (development.game / "test.ini").read_bytes() == b"[old]\n"


def test_cli_reports_a_missing_explicit_config_as_a_setup_error(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ddda_mcp",
            "--project",
            str(tmp_path),
            "--config",
            str(tmp_path / "absent.json"),
            "--check",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 2
    assert "DDDA MCP setup error" in result.stderr
    assert "Traceback" not in result.stderr


def test_read_source_hash_is_the_patch_expected_hash_for_exact_committed_bytes(development, tmp_path):
    import hashlib

    from ddda_mcp.patches import Patches
    from ddda_mcp.source import Source

    source = Source(development)
    source.tree()
    # A byte-order mark and CRLF must be hashed as committed, not as decoded text.
    committed = b"\xef\xbb\xbf// source test\r\nint answer() { return 42; }\r\n"
    source._blobs["src/example.cpp"] = committed
    page = source.read_lines("src/example.cpp", 1, 10)
    assert page["file_sha256"] == hashlib.sha256(committed).hexdigest()
    assert page["file_bytes"] == len(committed)
    assert page["lines"][0]["text"] == "// source test"
    patches = Patches(source, Artifacts(development))
    edit = {"path": "src/example.cpp", "expected_sha256": page["file_sha256"], "content": "int answer();\n"}
    receipt = patches.create("exact bytes", [edit])
    isolated = tmp_path / "isolated"
    (isolated / "src").mkdir(parents=True)
    (isolated / "src/example.cpp").write_bytes(committed)
    patches.apply(receipt["artifact_id"], isolated, source.commit)
    assert (isolated / "src/example.cpp").read_bytes() == b"int answer();\n"
    stripped = hashlib.sha256(committed.decode("utf-8-sig").encode()).hexdigest()
    with pytest.raises(ToolFailure) as conflict:
        patches.create("decoded text hash", [{**edit, "expected_sha256": stripped}])
    assert conflict.value.code == "patch_conflict"


def test_lot_draw_distance_keeps_the_shipped_minus_one_value_editable_and_restorable():
    # Type-3 enemy record in on-disk field order, with the draw distance most shipped records store.
    enemy = struct.pack("<iBiBBiiiBBBi", 0, 0, 0, 0, 0, 0, -1, 0, 0, 0, 0, 250) + b"synthetic.fsm\0"
    enemy += struct.pack("<Bfi", 0, 1.0, -1)
    enemy += struct.pack("<BfBfBfBfBf", 1, 2.0, 0, 1.0, 0, 1.0, 0, 1.0, 0, 1.0)
    enemy += struct.pack("<iiBBBi", 0, 0, 0, 0, 0, 42) + b"synthetic enemy\0"
    enemy += struct.pack("<i10fB", 0, -10, 20, 30, 0, 0, 0, 1, 1, 1, -1.0, 0)
    raw = struct.pack("<4s4I", b"lot\0", 16, 1, 7, 3) + enemy
    field = next(f for f in parse(raw)[1] if f.name == "mDrawDistance")
    assert field.value == -1.0 and field.public()["minimum"] == -1
    changed, _ = patch(raw, [{"path": field.path, "expected": -1.0, "value": 15000.0}])
    assert next(f for f in parse(changed)[1] if f.name == "mDrawDistance").value == 15000.0
    restored, _ = patch(changed, [{"path": field.path, "expected": 15000.0, "value": -1.0}])
    assert restored == raw
    with pytest.raises(ToolFailure):
        patch(raw, [{"path": field.path, "expected": -1.0, "value": -2.0}])


def test_gameplay_action_without_a_session_is_refused_not_an_internal_error(development):
    import asyncio

    from mcp import Client

    from ddda_mcp.server import create_server

    async def run():
        server, app = create_server(development)
        async with Client(server) as client:
            result = await client.call_tool("gameplay_action", {"action": "forward"})
            assert result.structured_content["error"]["code"] == "session_unavailable"
            plan = await client.call_tool("run_native_experiment", {"plan_id": UNKNOWN})
            assert plan.structured_content["error"]["code"] == "artifact_not_found"
        assert not list(development.artifacts.glob("*.json"))
        assert app.sessions.receipt is None and app.sessions.process is None

    asyncio.run(run())
