import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.game_parameters import parse, patch
from ddda_mcp.gpl import SCALARS_A, SCALARS_B, edit_units, group_fields, group_overview


def shape(kind, name=b""):
    out = name + b"\0" + struct.pack("<3f", 0.0, 0.0, 0.0) + b"\0\0"
    out += struct.pack("<if", kind, 1.0) + b"\0"
    if kind == 1:
        out += (
            struct.pack("<2f", 50.0, 0.0)
            + struct.pack("<20f", *([1.0] * 20))
            + b"\x01"
            + struct.pack("<i", 0)
        )
    elif kind == 2:
        out += struct.pack("<4f", 1.0, 2.0, 3.0, 40.0)
    else:
        out += struct.pack("<4f", 1.0, 2.0, 3.0, 0.0) + struct.pack("<4f", 1.0, 9.0, 3.0, 0.0)
        out += struct.pack("<f", 25.0) + b"\xcd" * 12
    return out


def group(group_id, units, layouts, hit=(), life=(), kill=(), count_max=-1):
    out = struct.pack("<iI", 1, group_id | (10 << 9))
    out += struct.pack("<i", len(units))
    for name, belong in units:
        out += name.encode() + b"\0" + bytes([belong])
    out += struct.pack("<i", len(layouts))
    for layout in layouts:
        out += struct.pack("<4i", *layout)
    values = {"mAppearBgn": 7200, "mAppearEnd": 7600, "mDataSetHour.mSetHourEnd": 23}
    for name, storage in SCALARS_A:
        out += struct.pack("<" + storage, values.get(name, 0))
    out += struct.pack("<i", len(hit)) + b"".join(shape(k) for k in hit)
    second = {"mSetCountMax": count_max, "mRspnCondition.mRspnDay": 7}
    for name in SCALARS_B:
        out += struct.pack("<i", second.get(name, 0))
    out += struct.pack("<i", len(life))
    for area in life:
        out += struct.pack("<i", len(area)) + b"".join(shape(k) for k in area)
    out += struct.pack("<i", 1 if kill else 0)
    out += struct.pack("<i", len(kill)) + b"".join(shape(k) for k in kill)
    return out + b"\0" + struct.pack("<i", 0) + b"\0" + struct.pack("<i", 0)


def gpl(groups):
    slots = [0] * 295
    for g in groups:
        slots[struct.unpack_from("<I", g, 4)[0] & 0x1FF] = 0x80000000
    out = b"gpl\0" + struct.pack("<i", 0x9E) + struct.pack("<i", 295) + struct.pack("<295I", *slots)
    out += struct.pack("<i", 16) + b"\0" * 64 + struct.pack("<i", 0) + struct.pack("<i", len(groups))
    return out + b"".join(groups)


SAMPLE = gpl(
    [
        group(0, [("em0101", 1), ("em0100", 0)], [(406, 0, 0, 0)], hit=(2,), life=((3, 3),), kill=(3,)),
        group(31, [], [(406, 31, 0, 0)], hit=(1,)),
    ]
)


def test_fields_cover_all_shape_kinds_and_end_exactly():
    meta, fields = group_fields(SAMPLE)
    assert meta == {"format": "gpl_009e", "groups": 2}
    values = {f.path: f.value for f in fields}
    assert values["$/groups/0/mUnitKindList/1/name"] == "em0100"
    assert values["$/groups/0/mAppearBgn"] == 7200
    assert values["$/groups/0/mSetCountMax"] == -1
    assert values["$/groups/0/mAreaHitShapeList/0/mVertex/3"] == 40.0
    assert values["$/groups/0/mLifeAreaArray/0/1/Radius"] == 25.0
    assert values["$/groups/1/mAreaHitShapeList/0/mHeight"] == 50.0
    assert values["$/groups/1/mLayoutIDArray/0/mGroup"] == 31
    assert parse(SAMPLE)[0]["format"] == "gpl_009e"
    with pytest.raises(ToolFailure):
        group_fields(SAMPLE + b"\0")
    with pytest.raises(ToolFailure):
        group_fields(SAMPLE[:-3])


def test_named_patch_edits_reviewed_scalars_only():
    changed, rows = patch(
        SAMPLE,
        [
            {"path": "$/groups/0/mSetCountMax", "expected": -1, "value": 3},
            {"path": "$/groups/0/mRspnCondition.mRspnDay", "expected": 7, "value": 2},
            {"path": "$/groups/0/mLifeAreaArray/0/0/Radius", "expected": 25.0, "value": 60.0},
        ],
    )
    values = {f.path: f.value for f in group_fields(changed)[1]}
    assert values["$/groups/0/mSetCountMax"] == 3 and values["$/groups/0/mRspnCondition.mRspnDay"] == 2
    assert values["$/groups/0/mLifeAreaArray/0/0/Radius"] == 60.0
    assert len(changed) == len(SAMPLE)
    with pytest.raises(ToolFailure):
        patch(SAMPLE, [{"path": "$/groups/0/bits", "expected": 0 | (10 << 9), "value": 5}])
    with pytest.raises(ToolFailure):
        patch(SAMPLE, [{"path": "$/groups/0/mDataSetHour.mSetHourEnd", "expected": 23, "value": 30}])


def test_overview_reports_units_and_conditions():
    view = group_overview(SAMPLE)
    first, second = view["entries"]
    assert (first["group"], first["priority"]) == (0, 10)
    assert first["units"] == [{"name": "em0101", "isBelong": 1}, {"name": "em0100", "isBelong": 0}]
    assert second["group"] == 31 and second["layouts"][0]["mGroup"] == 31
    assert first["mRspnDay"] == 7


def test_unit_operations_resplice_and_reparse():
    raw, _ = edit_units(
        SAMPLE,
        [
            {
                "op": "set",
                "group_index": 0,
                "unit": 0,
                "expected_name": "em0101",
                "name": "em5800",
                "is_belong": 1,
            },
            {"op": "add", "group_index": 1, "name": "em01020", "is_belong": 1},
            {"op": "remove", "group_index": 0, "unit": 1, "expected_name": "em0100"},
        ],
    )
    view = group_overview(raw)
    assert view["entries"][0]["units"] == [{"name": "em5800", "isBelong": 1}]
    assert view["entries"][1]["units"] == [{"name": "em01020", "isBelong": 1}]
    # Everything except the unit lists is unchanged.
    before = {f.path: f.value for f in group_fields(SAMPLE)[1] if "mUnitKindList" not in f.path}
    after = {f.path: f.value for f in group_fields(raw)[1] if "mUnitKindList" not in f.path}
    assert before == after


def test_unit_operations_refuse_conflicts_and_bad_names():
    with pytest.raises(ToolFailure) as failure:
        edit_units(
            SAMPLE, [{"op": "set", "group_index": 0, "unit": 0, "expected_name": "em9999", "name": "em5800"}]
        )
    assert failure.value.code == "parameter_conflict"
    with pytest.raises(ToolFailure):
        edit_units(SAMPLE, [{"op": "add", "group_index": 0, "name": "../x"}])
    with pytest.raises(ToolFailure):
        edit_units(SAMPLE, [{"op": "add", "group_index": 0, "name": "em0101"}])
    with pytest.raises(ToolFailure):
        edit_units(SAMPLE, [{"op": "remove", "group_index": 5, "unit": 0, "expected_name": "em0101"}])
