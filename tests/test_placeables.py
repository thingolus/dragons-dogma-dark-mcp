"""Chests and other shipped objects placed in the open world (synthetic archives, no game assets)."""

import struct

import pytest
from test_stage_check import archive
from test_stage_layout import lot, pack_schema

from ddda_mcp import placeables
from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets, arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.encounters import SCHEMAS
from ddda_mcp.gpl import SCALARS_A, SCALARS_B
from ddda_mcp.new_cells import FAR_TERRAIN_ARCHIVE, GPL_TYPE, LOT_TYPE, cell_sub_target
from ddda_mcp.stage_layout import record_table


def groups(*numbers, conditional=()):
    """A placeable group file: one group per set number, each listing cell 50m49n."""
    fmt = {"i": "<i", "h": "<h"}
    slots, body = [0] * 295, b""
    for number in numbers:
        preset = {"mLoadCondition.mLotFlag": 1} if number in conditional else {}
        group = struct.pack("<iI", 0, number | (5 << 9)) + struct.pack("<i", 0)
        group += struct.pack("<i4i", 1, 100, number, 49, 50)
        group += b"".join(struct.pack(fmt[storage], preset.get(name, 0)) for name, storage in SCALARS_A)
        group += struct.pack("<i", 0) + bytes(4 * len(SCALARS_B))
        group += struct.pack("<i", 0) + struct.pack("<ii", 0, 0) + struct.pack("<BiBi", 0, 0, 0, 0)
        slots[number] = 0x80000000
        body += group
    raw = b"gpl\0" + struct.pack("<ii", 158, 295) + struct.pack("<295I", *slots)
    return raw + struct.pack("<i", 0) + struct.pack("<ii", 0, len(numbers)) + body


def chest(index, name="om7585", table=1334, item=-1):
    record = lot([struct.pack("<ii", index, 48) + pack_schema(SCHEMAS[48], (name,))])
    changed = bytearray(record)
    for field in record_table(record)[1]:
        value = {"mSetTableID": table, "mSetItemNo": item, "mSetID": 77}.get(field.path.split("/")[-1])
        if value is not None and field.path.count("/") == 2:
            struct.pack_into({2: "<h", 4: "<i"}[field.size], changed, field.offset, value)
    return changed[12:]


@pytest.fixture
def world(development):
    placeables._SHIPPED.clear()
    placeables._DONORS.clear()
    sub = development.game / cell_sub_target(50, 49)
    sub.parent.mkdir(parents=True, exist_ok=True)
    sub.write_bytes(
        archive(
            [
                ("scr/st100/etc/st100_50m49n_p3", LOT_TYPE, lot([chest(0), chest(4, table=1372)])),
                ("scr/st100/etc/st100_50m49n_p9", LOT_TYPE, lot([chest(0, "om10745", -1, 1660)])),
                ("model/om/om7585/model/om7585", 0x58A15856, b"model bytes"),
            ]
        )
    )
    stage = development.game / FAR_TERRAIN_ARCHIVE
    stage.parent.mkdir(parents=True, exist_ok=True)
    stage.write_bytes(archive([("scr/st100/etc/st100_p", GPL_TYPE, groups(3, 9, conditional=(9,)))]))
    return development, Assets(development, Artifacts(development))


def test_the_listing_names_shipped_objects_with_their_contents(world):
    config, _assets = world
    listing = placeables.listing(config)
    assert [(o["object"], o["kind"], o["shipped"]) for o in listing["objects"]] == [
        ("om7585", "chest", 2),
        ("om10745", "pickup", 1),
    ]
    assert listing["objects"][0]["tables"] == [1334, 1372] and listing["objects"][1]["items"] == [1660]


def test_a_chest_is_a_copy_of_a_shipped_record_in_an_unconditional_layout(world):
    config, assets = world
    spec = [
        {"kind": "chest", "at": [-4000.0, 6000.0], "height": 120.0, "turn": 1.0, "table": 1372},
        {"kind": "pickup", "at": [-4100.0, 6000.0], "height": 120.0, "lift": 5.0, "item": 49},
    ]
    report = placeables.add_placeables(assets, config, spec)
    first, second = report["objects"]
    # the pickup's own shipped layout (set 9) loads on a flag, so both go to set 3
    assert [o["layout"] for o in report["objects"]] == ["st100_50m49n_p3", "st100_50m49n_p3"]
    assert (first["record"], second["record"], second["height"]) == (5, 6, 125.0)
    (built,) = report["archives"]
    raw = assets.read(built["repacked_archive_id"], "asset_archive")[1]
    row = next(r for r in arc_table(raw) if r["name"].endswith("_p3"))
    _meta, fields, rows = record_table(unpack_entry(raw, row))
    values = {f.path: f.value for f in fields}
    assert len(rows) == 4
    assert [values[f"$/2/{k}"] for k in ("mName", "mSetTableID", "mSetItemNo", "mSetID")] == [
        "om7585", 1372, -1, -1,
    ]  # fmt: skip
    assert [values[f"$/2/mPosition/{k}"] for k in (0, 1, 2)] == [-4000.0, 120.0, 6000.0]
    assert values["$/2/mAngle/1"] == pytest.approx(1.0)
    assert [values[f"$/3/{k}"] for k in ("mName", "mSetTableID", "mSetItemNo")] == ["om10745", -1, 49]
    assert values["$/0/mSetID"] == 77  # shipped records are untouched


def test_contents_and_places_the_game_would_not_load_are_refused(world):
    config, assets = world
    with pytest.raises(ToolFailure, match="1334, 1372"):
        placeables.add_placeables(
            assets, config, [{"kind": "chest", "at": [-4000.0, 6000.0], "height": 1.0, "table": 5}]
        )
    with pytest.raises(ToolFailure, match="ships no object"):
        placeables.add_placeables(assets, config, [{"object": "om9999", "at": [0.0, 0.0], "height": 1.0}])
    with pytest.raises(ToolFailure, match="detail archive with layouts"):
        placeables.add_placeables(assets, config, [{"kind": "chest", "at": [44000.0, 6000.0], "height": 1.0}])
    for bad in (
        {"at": [0.0, 0.0]},
        {"kind": "chest", "object": "om7585", "at": [0.0, 0.0]},
        {"kind": "door", "at": [0, 0]},
    ):
        with pytest.raises(ToolFailure):
            placeables.placeable_options(bad)


def test_a_host_without_an_open_layout_gets_a_new_one_listed_in_its_group(world):
    config, assets = world
    sub = config.game / cell_sub_target(50, 49)
    sub.write_bytes(
        archive(
            [("scr/st100/etc/st100_50m49n_p9", LOT_TYPE, lot([chest(0)])), ("x/om7585", 0x58A15856, b"m")]
        )
    )
    placeables._SHIPPED.clear()
    placeables._DONORS.clear()
    # a place in the next cell north (49m49n), which has no detail archive of its own
    report = placeables.add_placeables(
        assets, config, [{"kind": "chest", "at": [-4000.0, -3000.0], "height": 9.0}] * 2
    )
    assert [(o["cell"], o["host"], o["layout"], o["new_layout"], o["record"]) for o in report["objects"]] == [
        ("49m49n", "50m49n", "st100_50m49n_p3", True, 1),
        ("49m49n", "50m49n", "st100_50m49n_p3", True, 2),
    ]
    by_target = {a["target"]: a["repacked_archive_id"] for a in report["archives"]}
    raw = assets.read(by_target[cell_sub_target(50, 49)], "asset_archive")[1]
    row = next(r for r in arc_table(raw) if r["name"].endswith("_p3"))
    assert record_table(unpack_entry(raw, row))[0]["records"] == 2
    stage = assets.read(by_target[FAR_TERRAIN_ARCHIVE], "asset_archive")[1]
    assert placeables._unconditional_sets(stage)[0] == {(3, 50, 49)}
