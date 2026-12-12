import struct
import zlib

from test_mod_write import QUAD, TRIANGLES, donor_mod
from test_sbc import grid
from test_stage_layout import light_record, lot, target_record

from ddda_mcp.mod_write import static_mod_from_geometry
from ddda_mcp.nav import build_nav
from ddda_mcp.sbc import build_sbc
from ddda_mcp.stage_check import scan_archive, validate
from ddda_mcp.stage_layout import apply_operations

MOD, SBC, NAV, LOT, OTHER = 0x58A15856, 0x51FC779F, 0x4EF19843, 0x15302EF4, 0x241F5DEB


def archive(entries):
    """ARC v7 from [(name, type_hash, payload)]."""
    table, body = bytearray(), bytearray()
    start = 8 + 80 * len(entries)
    start = (start + 15) & ~15
    for name, kind, payload in entries:
        packed = zlib.compress(payload)
        offset = start + len(body)
        table += struct.pack("<64sIIII", name.encode(), kind, len(packed), len(payload) | (2 << 29), offset)
        body += packed
        body += b"\0" * (-len(body) % 16)
    header = b"ARC\0\x07\0" + struct.pack("<H", len(entries))
    return bytes(header + table + b"\0" * (start - 8 - len(table)) + body)


VERTICES, FACES = grid(3)


def stage(layout=None, collision=None, extra=()):
    return archive(
        [
            ("scr\\st900\\model\\st900_md00", MOD, static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)),
            ("scr\\st900\\etc\\st900h_mrg00", SBC, collision or build_sbc(VERTICES, FACES)),
            ("scr\\st900\\etc\\st900", NAV, build_nav(VERTICES, FACES)),
            ("scr\\st900\\lot\\st900_00m00n_p00", LOT, layout or lot([light_record(0), target_record(1)])),
            ("scr\\st900\\tex\\st900_bm", OTHER, b"TEX\0" + b"\0" * 20),
            *extra,
        ]
    )


def test_clean_archive_reports_formats_bounds_and_no_findings():
    result = validate(stage())
    assert result["checked"] == {"lot": 1, "mod": 1, "nav": 1, "sbc": 1}
    assert result["unreviewed_entries"] == 1 and result["entry_count"] == 5
    assert result["verdict"] == "clean" and result["finding_totals"] == {}
    assert set(result["bounds"]) >= {"collision", "models", "navigation"}
    assert result["native_acceptance"] == "unverified" and "diff" not in result


def test_refused_entry_is_an_error_and_diff_names_the_change():
    base = stage()
    broken = stage(collision=build_sbc(VERTICES, FACES)[:-7])
    result = validate(broken, base)
    assert result["verdict"] == "errors" and result["finding_totals"] == {"error": 1}
    finding = result["findings"][0]
    assert (finding["code"], finding["format"], finding["pre_existing"]) == ("entry_refused", "sbc", False)
    assert [e["name"] for e in result["diff"]["content_changed"]["entries"]] == [
        "scr\\st900\\etc\\st900h_mrg00"
    ]
    assert result["diff"]["totals"]["changed_size_or_structure"] == 1


def test_base_comparison_marks_existing_findings_and_reports_structure_changes():
    duplicated = lot([light_record(5), target_record(5)])
    base = stage(layout=duplicated)
    alone = validate(base)
    assert alone["verdict"] == "warnings"
    assert alone["findings"][0]["code"] == "layout_duplicate_identity"
    grown = stage(layout=apply_operations(duplicated, [{"op": "clone_record", "record": 0, "new_index": 9}]))
    result = validate(grown, base)
    assert result["verdict"] == "clean" and result["pre_existing_findings"] == 1
    assert result["findings"][0]["pre_existing"] is True
    change = result["diff"]["changed_size_or_structure"][0]
    assert change["format"] == "lot" and [s["records"] for s in change["stats"]] == [2, 3]


def test_material_file_is_checked_and_joined_to_its_model():
    from test_mrl import build_mrl

    from ddda_mcp.mod_mesh import parse_mod

    model = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    names = parse_mod(model)["materials"]
    good = build_mrl(["scr\\st900\\tex\\a_BM"], [(name, [(3, 1, 0xCD06F347)]) for name in names])
    lacking = build_mrl(["scr\\st900\\tex\\a_BM"], [("some_other_material", [(3, 1, 0xCD06F347)])])
    mrl_entry = ("scr\\st900\\model\\st900_md00", 0x2749C8A8)
    clean = validate(stage(extra=[(*mrl_entry, good)]))
    assert clean["checked"]["mrl"] == 1 and clean["verdict"] == "clean"
    result = validate(stage(extra=[(*mrl_entry, lacking)]))
    assert result["verdict"] == "warnings"
    assert result["findings"][0]["code"] == "model_material_without_record"
    broken = validate(stage(extra=[(*mrl_entry, good[:40])]))
    assert broken["verdict"] == "errors" and broken["findings"][0]["format"] == "mrl"


def test_added_and_removed_entries_and_cross_bounds():
    base = stage()
    far = [(x + 90000.0, y, z) for x, y, z in VERTICES]
    moved = stage(collision=build_sbc(far, FACES), extra=[("scr\\st900\\etc\\extra", OTHER, b"data")])
    result = validate(moved, base)
    assert result["diff"]["totals"]["added"] == 1 and result["diff"]["added"][0]["name"].endswith("extra")
    codes = {f["code"] for f in result["findings"] if not f["pre_existing"]}
    assert "navigation_outside_collision" in codes and result["verdict"] == "warnings"
    assert validate(base, moved)["diff"]["totals"]["removed"] == 1
    cell = scan_archive(moved, cell_local=True)
    assert all(f["code"] != "placements_outside_collision" for f in cell["findings"])


def test_preflight_accepts_a_repack_and_refuses_mismatches(development):
    from test_stage_edit import LOT_ARCHIVE
    from test_stage_scene import synthetic_stage

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets
    from ddda_mcp.game_parameters import GameParameters
    from ddda_mcp.stage_check import preflight
    from ddda_mcp.stage_edit import build_move_candidate
    from ddda_mcp.stage_scene import build_scene

    synthetic_stage(development)
    assets = Assets(development, Artifacts(development))
    light = next(
        p
        for p in build_scene(development, 100)["placements"]
        if p["archive"] == LOT_ARCHIVE and p["group"] == "light"
    )
    move = {
        "archive": LOT_ARCHIVE,
        "entry": light["entry"],
        "record": light["record"],
        "expected": light["position"],
        "position": [125.0, 0.0, -40.5],
    }
    candidate = build_move_candidate(assets, GameParameters(assets), [move])["archives"][0][
        "repacked_archive_id"
    ]
    ok, reports = preflight(development, assets, [(LOT_ARCHIVE, candidate)])
    assert ok and reports[0]["problems"] == [] and len(reports[0]["changed_entries"]) == 1
    # the installed archive changes after the candidate was built
    path = development.game / LOT_ARCHIVE
    path.write_bytes(path.read_bytes() + b"\0" * 16)
    ok, reports = preflight(development, assets, [(LOT_ARCHIVE, candidate)])
    assert not ok and "not the one this candidate was built from" in reports[0]["problems"][0]
    other = LOT_ARCHIVE.replace("47m35n", "47m36n")
    (development.game / other).write_bytes(path.read_bytes())
    ok, reports = preflight(development, assets, [(other, candidate)])
    assert not ok and reports[0]["problems"][0].startswith("candidate was built for")
    import pytest

    from ddda_mcp.common import ToolFailure

    with pytest.raises(ToolFailure):
        preflight(development, assets, [])
    with pytest.raises(ToolFailure):
        preflight(development, assets, [(LOT_ARCHIVE, candidate), (LOT_ARCHIVE, candidate)])
