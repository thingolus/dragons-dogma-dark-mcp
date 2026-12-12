"""Creature importer: export, changed and added files, and refusals (synthetic archive, no game files)."""

import struct

import pytest

from ddda_mcp import creatures
from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.new_cells import build_archive
from ddda_mcp.stage_check import preflight

BACK = chr(92)


def motions(slots, filled):
    """A motion list: header, slot table, then 16 bytes a filled slot. Synthetic bytes."""
    table = bytearray(4 * slots)
    body = b""
    for slot in filled:
        struct.pack_into("<I", table, 4 * slot, 8 + len(table) + len(body))
        body += bytes([slot]) * 16
    return b"LMT\0" + struct.pack("<HH", 66, slots) + bytes(table) + body


@pytest.fixture
def game(development):
    folder = development.game / "nativePC" / "rom" / "enemy"
    folder.mkdir(parents=True)
    entries = [
        (BACK.join(("motion", "em", "e99", "e9900_at", "e9900_at")), creatures.LMT, motions(6, [1, 2, 4]), 2),
        (BACK.join(("param", "e9900")), 0x12345678, b"param", 2),
        (BACK.join(("motion", "em", "e99", "e9900_co", "e9900_co")), creatures.LMT, motions(3, [0]), 2),
    ]
    (folder / "em9900.arc").write_bytes(build_archive(entries))
    return development, Assets(development, Artifacts(development))


def test_export_then_import_replaces_and_adds(game):
    config, assets = game
    listed = creatures.files(config, "em9900")
    assert [f["motions"] for f in listed["files"]] == [3, 1] and listed["total"] == 2
    assert creatures.export_files(config, "em9900", "work")["files"] == 2
    folder = creatures.work_folder(config, "work")
    with pytest.raises(ToolFailure, match="No file in the work folder differs"):
        creatures.import_files(assets, config, "em9900", "work")
    (folder / "motion/em/e99/e9900_at/e9900_at.lmt").write_bytes(motions(6, [1, 2, 3, 4]))
    (folder / "motion/em/e99/e9900_co/e9900_co.lmt").write_bytes(motions(3, [1]))
    (folder / "motion/em/e99/extra").mkdir()
    (folder / "motion/em/e99/extra/extra.lmt").write_bytes(motions(2, [0]))
    report = creatures.import_files(assets, config, "em9900", "work")
    assert [r.get("added", False) for r in report["replaced"]] == [False, False, True]
    assert any("1 motion slots the shipped list fills are empty" in w for w in report["warnings"])
    _data, raw = assets.read(report["repacked_archive_id"], "asset_archive")
    rows = arc_table(raw)
    assert [r["name"].rsplit(BACK, 1)[-1] for r in rows] == ["e9900_at", "e9900", "e9900_co", "extra"]
    assert unpack_entry(raw, rows[0]) == motions(6, [1, 2, 3, 4]) and unpack_entry(raw, rows[1]) == b"param"
    ok, reports = preflight(config, assets, [(report["target"], report["repacked_archive_id"])])
    assert ok, reports


def test_model_joints():
    model = bytearray(0x70 + 24 * 3)
    struct.pack_into("<H", model, 6, 3)
    struct.pack_into("<I", model, 0x24, 0x70)
    for i, joint in enumerate((0, 13, 145)):
        model[0x70 + 24 * i] = joint
    assert creatures.model_joints(bytes(model)) == [0, 13, 145]
    struct.pack_into("<I", model, 0x24, 0x400)
    with pytest.raises(ToolFailure, match="bone table"):
        creatures.model_joints(bytes(model))


def test_refusals(game):
    config, assets = game
    creatures.export_files(config, "em9900", "work")
    with pytest.raises(ToolFailure, match="already holds files"):
        creatures.export_files(config, "em9900", "work")
    with pytest.raises(ToolFailure, match="No installed creature archive"):
        creatures.files(config, "em9901")
    folder = creatures.work_folder(config, "work")
    (folder / "motion/em/e99/e9900_at/e9900_at.lmt").write_bytes(b"LMT\0" + struct.pack("<HH", 66, 900))
    with pytest.raises(ToolFailure, match="slot table runs past"):
        creatures.import_files(assets, config, "em9900", "work")
    (folder / "motion/em/e99/e9900_at/e9900_at.lmt").write_bytes(
        motions(6, [1, 2, 4]).replace(b"B\0", b"C\0", 1)
    )
    with pytest.raises(ToolFailure, match="version 67, not 66"):
        creatures.import_files(assets, config, "em9900", "work")
    (folder / "motion/em/e99/e9900_at/e9900_at.lmt").write_bytes(motions(6, [1, 2, 4]))
    (folder / "sound").mkdir()
    (folder / "sound/new.lmt").write_bytes(motions(1, [0]))
    with pytest.raises(ToolFailure, match="matches no entry"):
        creatures.import_files(assets, config, "em9900", "work")
