"""The packed message file and place names in it (synthetic data only)."""

import pytest
from test_place_areas import NAMES, stage  # noqa: F401 (fixture)
from test_workbench import labelled_gmd

from ddda_mcp.assets import gmd_layout
from ddda_mcp.common import ToolFailure
from ddda_mcp.message_pack import MESSAGE_PACK, build_pack, check_pack, parse_pack, place_name_tables
from ddda_mcp.place_areas import name_place
from ddda_mcp.stage_check import preflight


def pack(development, older=True):
    """A message pack with the place list, an older list one name shorter, and another table."""
    labels = [(n, f"map_list_area{n}") for n in range(len(NAMES))]
    entries = [(0x10, labelled_gmd(["Yes", "No"], [(0, "sys_yes"), (1, "sys_no")]))]
    if older:
        entries.append((0x20, labelled_gmd(NAMES[:-1], labels[:-1])))
    entries.append((0x30, labelled_gmd(NAMES, [*labels[:-1], (len(NAMES) - 1, "map_list_colon")])))
    raw = build_pack(entries)
    path = development.game / MESSAGE_PACK
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


def test_a_pack_round_trips_and_bad_layouts_are_refused(stage):  # noqa: F811
    development, _assets, _master = stage
    raw = pack(development)
    entries = parse_pack(raw)
    assert [key for key, _ in entries] == [0x10, 0x20, 0x30] and build_pack(entries) == raw
    assert [(index, len(strings)) for index, _code, strings in place_name_tables(entries)] == [
        (1, len(NAMES) - 1),
        (2, len(NAMES)),
    ]
    for bad in (raw[:-1], raw + b"\0", b"ARC\0" + raw[4:], raw[:8] + raw[20:32] + raw[8:20] + raw[32:]):
        with pytest.raises(ToolFailure):
            parse_pack(bad)


def test_a_new_place_name_also_goes_into_the_message_pack(stage):  # noqa: F811
    development, assets, _master = stage
    installed = pack(development)
    report = name_place(assets, development, 900, "New Hills", [500.0, 10.0, 600.0], 2000.0)
    row = next(a for a in report["archives"] if a["target"] == MESSAGE_PACK)
    assert row["tables_changed"] == 2
    _meta, raw = assets.read(row["repacked_archive_id"], "asset_archive")
    entries = parse_pack(raw)
    assert entries[0] == parse_pack(installed)[0]  # other tables are untouched
    assert [gmd_layout(blob)[1][3] for _key, blob in entries[1:]] == ["New Hills", "New Hills"]
    assert check_pack(raw, installed) == ([], [1, 2])
    ok, reports = preflight(
        development, assets, [(a["target"], a["repacked_archive_id"]) for a in report["archives"]]
    )
    assert ok and next(r for r in reports if r["target"] == MESSAGE_PACK)["changed_entries"] == [1, 2]


def test_the_check_refuses_a_pack_that_changed_in_more_than_text(stage):  # noqa: F811
    development, assets, _master = stage
    installed = pack(development)
    entries = parse_pack(installed)
    shorter = build_pack([entries[0], (0x20, entries[0][1]), entries[2]])
    problems, changed = check_pack(shorter, installed)
    assert changed == [1] and problems == ["entry 1 changed in more than its text"]
    assert check_pack(build_pack(entries[:2]), installed)[0] == [
        "the entry keys differ from the installed pack's"
    ]
    stored = assets.blob(installed, {"game_path": MESSAGE_PACK, "format": "something_else"}, "asset_archive")
    ok, reports = preflight(development, assets, [(MESSAGE_PACK, stored["artifact_id"])])
    assert not ok and reports[0]["problems"] == ["not a message pack candidate built for this path"]


def test_a_shipped_name_is_renamed_in_the_archives_and_the_pack(stage):  # noqa: F811
    from ddda_mcp.assets import arc_table, unpack_entry
    from ddda_mcp.place_areas import rename_place

    development, assets, _master = stage
    installed = pack(development)
    report = rename_place(assets, development, 2, "Soren Test")
    assert report["before"] == {"eng": "Gran Soren"} and report["text"] == {"eng": "Soren Test"}
    by_target = {a["target"]: a["repacked_archive_id"] for a in report["archives"]}
    _, raw = assets.read(by_target["nativePC/rom/bbsrpg_core.arc"], "asset_archive")
    assert gmd_layout(unpack_entry(raw, arc_table(raw)[0]))[1][2] == "Soren Test"
    _, packed = assets.read(by_target[MESSAGE_PACK], "asset_archive")
    assert [gmd_layout(blob)[1][2] for _key, blob in parse_pack(packed)[1:]] == ["Soren Test", "Soren Test"]
    assert check_pack(packed, installed) == ([], [1, 2])
    ok, _ = preflight(development, assets, list(by_target.items()))
    assert ok
    # a second rename continues from the first one's candidates
    again = rename_place(assets, development, 1, "Yard", base_archives=list(by_target.items()))
    _, packed = assets.read(
        next(a["repacked_archive_id"] for a in again["archives"] if a["target"] == MESSAGE_PACK),
        "asset_archive",
    )
    assert gmd_layout(parse_pack(packed)[2][1])[1][1:3] == ["Yard", "Soren Test"]
    ok, _ = preflight(
        development, assets, [(a["target"], a["repacked_archive_id"]) for a in again["archives"]]
    )
    assert ok
    for slot, text in ((3, "Fine"), (99, "Fine"), (2, "")):  # blank slot, no such slot, empty text
        with pytest.raises(ToolFailure):
            rename_place(assets, development, slot, text)


def test_profiles_accept_the_message_pack_path_only():
    from ddda_mcp.mods import target_name

    assert target_name(MESSAGE_PACK) == MESSAGE_PACK
    with pytest.raises(ToolFailure):
        target_name("nativePC/rom/message/other.pck")
