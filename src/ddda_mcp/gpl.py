"""DDDA layout group parameter list (GPL): named fields and unit editing.

Copyright (c) 2026 Thingolus. MIT. Independent implementation. Field order
was researched against Chris Purnell's dd-tools gpl2xml (read order only; no
code or tables are copied) and reconciled with local bytes; see
docs/MAP_EDITOR_RESEARCH.md. Several of that tool's labels are Japanese; the
English names used here for those fields are approximations and are marked
with a trailing underscore-free camelCase without the `m` prefix.

The format is byte-packed and strictly sequential: there are no offset
tables, so a file is accepted only when the walk ends exactly at its last
byte. Which enemy kinds a stage may spawn, their respawn rules and trigger
areas live here; what each value does in the engine is unverified.
"""

import struct

from .common import ToolFailure
from .game_parameters import Field, Reader, invalid

VERSION = 0x9E
SCALARS_A = (
    ("nextNormal", "i"),
    ("randomDivision", "i"),
    ("nextSpecial", "i"),
    ("lotteryMissHighPriority", "i"),
    ("ownedItem", "i"),
    ("randomPattern", "i"),
    ("excludeSpecialPatternEnabled", "i"),
    ("excludeSpecialPattern", "i"),
    ("waitNecromancerReset", "i"),
    ("noCorpseSet", "i"),
    ("forceCorpseEffectSet", "i"),
    ("noUnitWhenPriorityGroupSet", "i"),
    ("mLoadCondition.mScenario", "i"),
    ("mAppearBgn", "i"),
    ("mAppearEnd", "i"),
    ("mLoadCondition.mLotFlag", "i"),
    ("mLoadCondition.mLotFlag2", "i"),
    ("mDataLotFlag.mFlagNo", "h"),
    ("mDataLotFlag.mFlagNo2", "h"),
    ("mSetCondition.mTime", "i"),
    ("mDataSetHour.mSetHourBgn", "h"),
    ("mDataSetHour.mSetHourEnd", "h"),
    ("mSetCondition.mTimeKA", "i"),
    ("ownedItemNo", "i"),
    ("mSetCondition.mAreaHit", "i"),
)
SCALARS_B = (
    "mSetCondition.mFsm",
    "mSetCondition.mRequest",
    "mSetCondition.mChArea",
    "mSetCondition.mSimpleEv",
    "mSetCountMax",
    "mSetCondition.mIsEmGroupLink",
    "mSetCondition.mLinkEmGroup",
    "mDeleteCondition.mLotFlag",
    "mDeleteCondition.mScenario",
    "mDeleteCondition.mTime",
    "mRspnCondition.mRspnType",
    "mRspnCondition.mRspnDay",
    "mRspnCondition.mRspnProb",
    "mRspnCondition.mRspnProbAdd",
    "mRspnCondition.mRspnForceRspn",
)
# Reviewed tunables with the bounds applied to new values (stored values may differ).
EDITABLE = {
    "mAppearBgn": (0, 2147483647),
    "mAppearEnd": (0, 2147483647),
    "mDataSetHour.mSetHourBgn": (0, 23),
    "mDataSetHour.mSetHourEnd": (0, 23),
    "mSetCountMax": (-1, 2147483647),
    "mRspnCondition.mRspnDay": (0, 2147483647),
    "mRspnCondition.mRspnProb": (0, 100),
    "mRspnCondition.mRspnProbAdd": (0, 100),
    "isBelong": (0, 1),
}
TYPE = {"i": "s32", "h": "s16", "B": "u8", "f": "f32", "I": "u32"}


def _string(r, path, name):
    at = r.pos
    value = r.string(len(r.raw))
    if any(ord(c) < 0x20 for c in value):
        invalid("Unexpected control byte in a GPL string.")
    r.fields.append(Field(path, name, "string", at, r.pos - at, value))
    return value


def _number(r, path, name, storage, editable=False):
    bounds = EDITABLE.get(name) if editable else None
    r.scalar(
        path,
        name,
        TYPE[storage],
        storage,
        len(r.raw),
        editable,
        bounds[0] if bounds else None,
        bounds[1] if bounds else None,
    )
    return r.fields[-1].value


def _vector(r, path, name, editable=(True, True, True, False)):
    for component in range(4):
        r.scalar(f"{path}/{component}", name, "f32", "f", len(r.raw), editable[component])


def _shape(r, path):
    _string(r, f"{path}/mName", "mName")
    for name in ("mCheckAngle", "mCheckRange", "mCheckToward"):
        r.scalar(f"{path}/{name}", name, "f32", "f", len(r.raw), True)
    _number(r, f"{path}/mAngleFlag", "mAngleFlag", "B")
    _number(r, f"{path}/mTowardFlag", "mTowardFlag", "B")
    kind = _number(r, f"{path}/type", "type", "i")
    r.scalar(f"{path}/mDecay", "mDecay", "f32", "f", len(r.raw), True)
    _number(r, f"{path}/mIsNativeData", "mIsNativeData", "B")
    if kind == 1:
        r.scalar(f"{path}/mHeight", "mHeight", "f32", "f", len(r.raw), True)
        r.scalar(f"{path}/mBottom", "mBottom", "f32", "f", len(r.raw), True)
        for index in range(4):
            _vector(r, f"{path}/mVertex/{index}", "mVertex")
        _vector(r, f"{path}/mConcaveCrossPos", "mConcaveCrossPos")
        _number(r, f"{path}/mFlgConvex", "mFlgConvex", "B")
        _number(r, f"{path}/mConcaveStatus", "mConcaveStatus", "i")
    elif kind == 2:
        _vector(r, f"{path}/mVertex", "mVertex", (True, True, True, True))
    elif kind == 3:
        _vector(r, f"{path}/Position0", "Position0")
        _vector(r, f"{path}/Position1", "Position1")
        r.scalar(f"{path}/Radius", "Radius", "f32", "f", len(r.raw), True)
        for index in range(3):
            _number(r, f"{path}/pad/{index}", "pad", "I")
    else:
        invalid(f"Unreviewed GPL shape type {kind}.")


def _count(r, limit, what):
    value = r.number("i")
    if not 0 <= value <= limit:
        invalid(f"GPL {what} count is out of bounds.")
    return value


def group_fields(raw):
    r = Reader(raw)
    if raw[:4] != b"gpl\0":
        invalid("Expected a GPL resource.")
    r.pos = 4
    if r.number("i") != VERSION:
        raise ToolFailure("parameter_unsupported", "Only reviewed GPL version 158 is supported.")
    for index in range(_count(r, 1024, "group slot")):
        _number(r, f"$/mGroupList/{index}", "mGroupList", "I")
    for index in range(_count(r, 256, "set bit")):
        _number(r, f"$/mSetBit/{index}", "mSetBit", "I")
    _number(r, "$/mDLCNo", "mDLCNo", "i")
    groups = _count(r, 512, "group")
    try:
        for g in range(groups):
            base = f"$/groups/{g}"
            _number(r, f"{base}/mGroupClass", "mGroupClass", "i")
            _number(r, f"{base}/bits", "bits", "I")
            for u in range(_count(r, 64, "unit")):
                _string(r, f"{base}/mUnitKindList/{u}/name", "name")
                _number(r, f"{base}/mUnitKindList/{u}/isBelong", "isBelong", "B", True)
            for layout in range(_count(r, 512, "layout id")):
                for name in ("mLayoutID", "mGroup", "mSplitX", "mSplitZ"):
                    _number(r, f"{base}/mLayoutIDArray/{layout}/{name}", name, "i")
            for name, storage in SCALARS_A:
                _number(r, f"{base}/{name}", name, storage, name in EDITABLE)
            for s in range(_count(r, 256, "area-hit shape")):
                _shape(r, f"{base}/mAreaHitShapeList/{s}")
            for name in SCALARS_B:
                _number(r, f"{base}/{name}", name, "i", name in EDITABLE)
            for area in range(_count(r, 64, "life area")):
                for s in range(_count(r, 256, "life-area shape")):
                    _shape(r, f"{base}/mLifeAreaArray/{area}/{s}")
            _number(r, f"{base}/mKillAreaType", "mKillAreaType", "i")
            for s in range(_count(r, 256, "kill-area shape")):
                _shape(r, f"{base}/mKillAreaList/{s}")
            _number(r, f"{base}/shareAreaFlag", "shareAreaFlag", "B")
            _number(r, f"{base}/shareAreaGroup", "shareAreaGroup", "i")
            _number(r, f"{base}/shareKillAreaFlag", "shareKillAreaFlag", "B")
            _number(r, f"{base}/shareKillAreaGroup", "shareKillAreaGroup", "i")
    except struct.error as exc:
        raise ToolFailure("parameter_layout", "Truncated GPL group.") from exc
    if r.pos != len(raw):
        invalid("GPL groups do not account for the complete resource.")
    return {"format": "gpl_009e", "groups": groups}, r.fields


def group_overview(raw, offset=0, limit=50):
    meta, fields = group_fields(raw)
    values = {f.path: f.value for f in fields}
    rows = []
    for g in range(meta["groups"])[offset : offset + limit]:
        base = f"$/groups/{g}"
        bits = values[f"{base}/bits"]
        units, u = [], 0
        while f"{base}/mUnitKindList/{u}/name" in values:
            units.append(
                {
                    "name": values[f"{base}/mUnitKindList/{u}/name"],
                    "isBelong": values[f"{base}/mUnitKindList/{u}/isBelong"],
                }
            )
            u += 1
        layouts, index = [], 0
        while f"{base}/mLayoutIDArray/{index}/mLayoutID" in values and index < 8:
            layouts.append(
                {
                    name: values[f"{base}/mLayoutIDArray/{index}/{name}"]
                    for name in ("mLayoutID", "mGroup", "mSplitX", "mSplitZ")
                }
            )
            index += 1
        rows.append(
            {
                "index": g,
                "group": bits & 0x1FF,
                "priority": (bits >> 9) & 0x3FFFF,
                "units": units,
                "layouts": layouts,
                "mAppearBgn": values[f"{base}/mAppearBgn"],
                "mAppearEnd": values[f"{base}/mAppearEnd"],
                "mSetCountMax": values[f"{base}/mSetCountMax"],
                "mRspnType": values[f"{base}/mRspnCondition.mRspnType"],
                "mRspnDay": values[f"{base}/mRspnCondition.mRspnDay"],
            }
        )
    return {
        **meta,
        "entries": rows,
        "total": meta["groups"],
        "next_offset": offset + limit if offset + limit < meta["groups"] else None,
        "limitations": "Field order follows published format research and reconciles with every "
        "shipped file; the engine meaning of each value is unverified and some names are "
        "approximate translations.",
    }


def edit_units(raw, operations):
    """Set, add or remove unit kinds. The file is re-spliced and must reparse exactly.

    operations: [{op: set|add|remove, group_index, unit?, expected_name?, name?, is_belong?}]
    Unit names are two lowercase letters and four or five digits (e.g. em0101).
    """
    import re

    if not 1 <= len(operations) <= 50:
        invalid("Apply 1-50 unit operations.")
    pattern = re.compile(r"^[a-z]{2}[0-9]{4,5}$")
    changed = []
    for op in operations:
        meta, fields = group_fields(raw)
        g = op.get("group_index")
        if type(g) is not int or not 0 <= g < meta["groups"]:
            invalid("Operation names a group outside the file.")
        base = f"$/groups/{g}"
        by_path = {f.path: f for f in fields}
        units = []
        while f"{base}/mUnitKindList/{len(units)}/name" in by_path:
            index = len(units)
            units.append(
                (
                    by_path[f"{base}/mUnitKindList/{index}/name"],
                    by_path[f"{base}/mUnitKindList/{index}/isBelong"],
                )
            )
        bits = by_path[f"{base}/bits"]
        count_at = bits.offset + 4
        kind = op.get("op")
        name = op.get("name")
        flag = op.get("is_belong", 1)
        if kind in ("set", "add") and (not isinstance(name, str) or not pattern.match(name)):
            invalid("Unit kind names look like em0101.")
        if type(flag) is not int or flag not in (0, 1):
            invalid("is_belong must be 0 or 1.")
        result = bytearray(raw)
        if kind in ("set", "remove"):
            u = op.get("unit")
            if type(u) is not int or not 0 <= u < len(units):
                invalid("Operation names a unit outside the group.")
            name_field, flag_field = units[u]
            if name_field.value != op.get("expected_name"):
                raise ToolFailure("parameter_conflict", "Expected unit name differs.")
            start, end = name_field.offset, flag_field.offset + 1
            if kind == "set":
                result[start:end] = name.encode("ascii") + b"\0" + bytes([flag])
            else:
                del result[start:end]
                struct.pack_into("<i", result, count_at, len(units) - 1)
        elif kind == "add":
            if len(units) >= 16:
                invalid("Refusing more than 16 unit kinds in one group.")
            if any(n.value == name for n, _ in units):
                invalid("Unit kind is already listed in this group.")
            at = units[-1][1].offset + 1 if units else count_at + 4
            result[at:at] = name.encode("ascii") + b"\0" + bytes([flag])
            struct.pack_into("<i", result, count_at, len(units) + 1)
        else:
            invalid("Supported operations: set, add, remove.")
        raw = bytes(result)
        group_fields(raw)
        changed.append({k: v for k, v in op.items()})
    return raw, changed


def group_numbers(raw):
    """The group numbers a GPL file holds."""
    meta, fields = group_fields(raw)
    by_path = {f.path: f for f in fields}
    return {by_path[f"$/groups/{g}/bits"].value & 0x1FF for g in range(meta["groups"])}


def add_layout_ids(raw, additions):
    """List more layouts in existing groups: additions is [(set number, stage, split x, split z)].

    A group loads the LOT set files of the layout ids it lists: {stage, set number, split x,
    split z}, where split x and z are an open-world cell's n and m (group 104 of st100_e lists
    100/104/49/50 for st100_50m49n_e104). A set file for a cell the group does not list is never
    loaded (in game, 11 December 2026: objects and enemies copied to a new cell did not appear).
    Each addition is appended to the layout id array of the group with that number; an id the
    group already lists is left alone. The file is re-spliced and must reparse exactly. Returns
    (bytes, [{group, stage, split_x, split_z, added}]).
    """
    if not 1 <= len(additions) <= 256:
        invalid("Add 1-256 layout ids.")
    done = []
    for number, stage, split_x, split_z in additions:
        if not all(type(v) is int for v in (number, stage, split_x, split_z)) or not (
            0 <= number < 512 and 0 <= stage < 1000 and 0 <= split_x < 100 and 0 <= split_z < 100
        ):
            invalid("A layout id is a group number, a stage id and two cell numbers.")
        meta, fields = group_fields(raw)
        by_path = {f.path: f for f in fields}
        group = next(
            (g for g in range(meta["groups"]) if by_path[f"$/groups/{g}/bits"].value & 0x1FF == number), None
        )
        if group is None:
            invalid(f"The file has no group {number}.")
        base = f"$/groups/{group}/mLayoutIDArray"
        listed = []
        while f"{base}/{len(listed)}/mLayoutID" in by_path:
            i = len(listed)
            listed.append(
                tuple(by_path[f"{base}/{i}/{k}"].value for k in ("mLayoutID", "mGroup", "mSplitX", "mSplitZ"))
            )
        row = {"group": number, "stage": stage, "split_x": split_x, "split_z": split_z}
        if (stage, number, split_x, split_z) in listed:
            done.append({**row, "added": False})
            continue
        if len(listed) >= 64:
            invalid(f"Group {number} already lists 64 layouts.")
        # the count sits right before the first id, or after the unit list when there is none
        if listed:
            first = by_path[f"{base}/0/mLayoutID"].offset
            count_at, at = first - 4, first + 16 * len(listed)
        else:
            count_at = by_path[f"$/groups/{group}/{SCALARS_A[0][0]}"].offset - 4
            at = count_at + 4
        if struct.unpack_from("<i", raw, count_at)[0] != len(listed):
            invalid("Layout id count is not where the format puts it.")
        result = bytearray(raw)
        result[at:at] = struct.pack("<4i", stage, number, split_x, split_z)
        struct.pack_into("<i", result, count_at, len(listed) + 1)
        raw = bytes(result)
        group_fields(raw)
        done.append({**row, "added": True})
    return raw, done


def clone_group(raw, source, number, layout_ids, offset=(0.0, 0.0, 0.0), any_hour=False):
    """Append a copy of group `source` as group `number`, with its areas moved by `offset`.

    A group's set condition, appear window, respawn rule, unit kinds and areas all come along.
    Its area shapes (area-hit, life and kill areas) are world-space, so a copy meant for another
    place gets every shape vector moved by offset (x, y, z) and type 1 bottoms by y. layout_ids
    replaces the layout id array: [(stage, split x, split z)], each stored with the new number.
    `number` must be a free slot of mGroupList. any_hour clears the time-of-day set condition and
    sets the hours to 0-23, as the 77 shipped groups that are out at all hours have them (the hours
    still apply through mTimeKA when only the condition is cleared).
    The file is re-spliced and must reparse exactly; whether the engine accepts a group in a slot
    the game shipped empty is unverified until a native trial. Returns (bytes, summary).
    """
    meta, fields = group_fields(raw)
    by_path = {f.path: f for f in fields}
    slots = sum(1 for f in fields if f.name == "mGroupList")
    if type(number) is not int or not 0 <= number < min(slots, 512):
        invalid(
            f"The new group number must be a slot of mGroupList (0-{slots - 1}); {number} is past the last one, "
            "so the list has no free slot left."
        )
    numbers = {by_path[f"$/groups/{g}/bits"].value & 0x1FF: g for g in range(meta["groups"])}
    if number in numbers or by_path[f"$/mGroupList/{number}"].value:
        invalid(f"Group {number} already exists.")
    if source not in numbers:
        invalid(f"The file has no group {source}.")
    if not 1 <= len(layout_ids) <= 64 or not all(
        len(row) == 3 and all(type(v) is int and 0 <= v < 1000 for v in row) for row in layout_ids
    ):
        invalid("layout_ids is 1-64 rows of (stage, split x, split z).")
    if len(offset) != 3 or not all(isinstance(v, (int, float)) and abs(v) < 1e7 for v in offset):
        invalid("offset is (x, y, z).")
    g = numbers[source]
    start = by_path[f"$/groups/{g}/mGroupClass"].offset
    end = by_path[f"$/groups/{g + 1}/mGroupClass"].offset if g + 1 < meta["groups"] else len(raw)
    body = bytearray(raw[start:end])
    base = f"$/groups/{g}/"
    moved = 0
    for f in fields:
        if not f.path.startswith(base):
            continue
        tail = f.path[len(base) :]
        at = f.offset - start
        parts = tail.split("/")
        if (
            parts[-2:-1]
            and parts[-2] in ("Position0", "Position1", "mConcaveCrossPos")
            or "mVertex" in parts[:-1]
        ):
            axis = int(parts[-1])
            if axis < 3 and offset[axis]:
                struct.pack_into("<f", body, at, f.value + offset[axis])
                moved += 1
        elif parts[-1] == "mBottom" and offset[1]:
            struct.pack_into("<f", body, at, f.value + offset[1])
            moved += 1
        elif tail == "bits":
            struct.pack_into("<I", body, at, (f.value & ~0x1FF) | number)
        elif any_hour and tail in ("mSetCondition.mTime", "mDataSetHour.mSetHourBgn"):
            body[at : at + f.size] = bytes(f.size)
        elif any_hour and tail == "mDataSetHour.mSetHourEnd":
            body[at : at + f.size] = (23).to_bytes(f.size, "little")
    # replace the layout id array (count + 16 bytes each), found through the first scalar after it
    after = by_path[f"{base}{SCALARS_A[0][0]}"].offset - start
    listed = 0
    while f"{base}mLayoutIDArray/{listed}/mLayoutID" in by_path:
        listed += 1
    count_at = after - 16 * listed - 4
    if struct.unpack_from("<i", body, count_at)[0] != listed:
        invalid("Layout id count is not where the format puts it.")
    ids = b"".join(struct.pack("<4i", stage, number, x, z) for stage, x, z in layout_ids)
    body[count_at:after] = struct.pack("<i", len(layout_ids)) + ids
    result = bytearray(raw) + body
    struct.pack_into(
        "<I", result, by_path[f"$/mGroupList/{number}"].offset, by_path[f"$/mGroupList/{source}"].value
    )
    count_offset = by_path["$/mDLCNo"].offset + 4
    if struct.unpack_from("<i", result, count_offset)[0] != meta["groups"]:
        invalid("Group count is not where the format puts it.")
    struct.pack_into("<i", result, count_offset, meta["groups"] + 1)
    out = bytes(result)
    check, _fields = group_fields(out)
    if check["groups"] != meta["groups"] + 1:
        invalid("The cloned group did not reparse.")
    return out, {
        "source": source,
        "group": number,
        "layout_ids": len(layout_ids),
        "shape_values_moved": moved,
    }
