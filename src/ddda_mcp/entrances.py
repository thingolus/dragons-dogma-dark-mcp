"""Add an entrance: a door area in one stage that leads to an entry point of another (or the same).

Copyright (c) 2026 Thingolus. MIT.

A stage's doors are records of its `stNNN_door` scenario file in the master
archive: an area (here a four-cornered prism) and the stage and entry point
number it leads to. Entry points are the records of `stNNN` in the shared
game_main.arc. This module appends one door record, and one entry point
when the arrival is a new position, by copying an existing record of each
file and setting its fields. Nothing else in either file changes.
"""

import math
import re
import struct

from .common import ToolFailure

DOOR_TYPE = 0x65B275E5
START_TYPE = 0x671F21DA
DOOR_ARRAY = "$/1:mArray/1:mpArray"
ENTRY_ARRAY = "$/1:InfoList/1:mpArray"
MAX_RECORDS = 255
WALK = {"mTouchType": 33, "mBootType": 4, "mGsfNo": -1, "mStatus": 0, "mFlagNo": -1, "mFadeType": 0}
LIMITS = (
    "The door is an area the player walks into; no door model, prompt or camera is added. Its "
    "fields other than the area, the destination and the walk-in settings are those of the copied "
    "record. A new entry point copies the party offsets of the stage's record with the smallest ones."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _vector(value, size, what):
    if not (
        isinstance(value, list)
        and len(value) == size
        and all(isinstance(c, (int, float)) and math.isfinite(c) and abs(c) <= 1e7 for c in value)
    ):
        invalid(f"{what} is {size} finite numbers.")
    return [float(c) for c in value]


def _leaf(path):
    return re.sub(r"\d+:", "", path)


def _records(fields, array):
    """{record number: {leaf path: field}} of an object array."""
    records = {}
    prefix = array + "/"
    for field in fields:
        if field.path.startswith(prefix):
            number, _, rest = field.path[len(prefix) :].partition("/")
            records.setdefault(int(number), {})[_leaf(rest)] = field
    return records


def _find(raw, type_hash, tail):
    from .assets import arc_table

    rows = [
        row
        for row in arc_table(raw)
        if row["type_hash"] == type_hash
        and row["name"].replace("/", chr(92)).rsplit(chr(92), 1)[-1].lower() == tail
    ]
    if len(rows) != 1:
        return None
    return rows[0]


def master_target(config, stage):
    """Game path of the archive that holds a stage's door file."""
    from .stage_scene import stage_archive_rows

    wanted = f"stage{stage:03d}.arc"
    for path, row in stage_archive_rows(config, stage):
        if row["layer"] == "master" and path.name.lower() == wanted:
            return path.relative_to(config.game).as_posix()
    invalid(f"Stage {stage} has no master archive.")


def _set(record, values):
    edits = []
    for leaf, value in values.items():
        field = record.get(leaf)
        if field is None:
            invalid(f"The copied record has no field {leaf}.")
        if field.value != value:
            edits.append({"path": field.path, "expected": field.value, "value": value})
    return edits


def stage_doors(config, stage, overrides=None):
    """Door records of a stage: destination, walk-in settings and area bounds."""
    from .assets import unpack_entry
    from .game_parameters import parse

    target = master_target(config, stage)
    raw = (overrides or {}).get(target) or (config.game / target).read_bytes()
    row = _find(raw, DOOR_TYPE, f"st{stage:03d}_door")
    if row is None:
        return {"stage": stage, "archive": target, "doors": []}
    _meta, fields = parse(unpack_entry(raw, row))
    doors = []
    for number, record in sorted(_records(fields, DOOR_ARRAY).items()):
        box = [
            record[f"Shape/mZoneBoundingBox/{i}"].value
            for i in range(8)
            if f"Shape/mZoneBoundingBox/{i}" in record
        ]
        doors.append(
            {
                "record": number,
                "to_stage": record["Arg/mStageNo"].value if "Arg/mStageNo" in record else None,
                "to_entry": record["Arg/mPosNo"].value if "Arg/mPosNo" in record else None,
                "touch_type": record["Arg/mTouchType"].value if "Arg/mTouchType" in record else None,
                "name": record["Shape/Name"].value if "Shape/Name" in record else None,
                "corners": sum(1 for i in range(64) if f"Shape/mpZone/mVertex/{i}/0" in record),
                "bounds": [box[:3], box[4:7]] if len(box) == 8 else None,
            }
        )
    return {"stage": stage, "archive": target, "entry_name": row["name"], "doors": doors}


def add_entrance(assets, config, door_stage, area, to_stage, arrival, base_archives=(), base_limit=16):
    """Add a walk-in door area to door_stage that leads to an entry point of to_stage.

    area is {"center": [x, y, z], "size": [along x, along z], "height": h,
    "turn": radians}; y is the floor of the area. arrival is {"record": n}
    for an existing entry point or {"position": [x, y, z], "angle": a,
    "snap_to_ground": bool} for a new one, which gets the next record
    number. Returns private repacked archives; nothing is deployed.
    """
    from .assets import unpack_entry
    from .game_parameters import parse, patch
    from .stage_check import candidate_bases, validate
    from .stage_scene import ground_heights
    from .xfs_array import append_element

    for value in (door_stage, to_stage):
        if not isinstance(value, int) or not 0 <= value <= 999:
            invalid("Stages are numbers 0-999.")
    if not isinstance(area, dict) or not isinstance(arrival, dict):
        invalid("Give an area and an arrival.")
    cx, cy, cz = _vector(area.get("center"), 3, "The area centre")
    sx, sz = _vector(area.get("size", [400.0, 400.0]), 2, "The area size")
    height, turn = area.get("height", 400.0), area.get("turn", 0.0)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (height, turn)):
        invalid("Height and turn are numbers.")
    if not (50 <= sx <= 20000 and 50 <= sz <= 20000 and 50 <= height <= 20000):
        invalid("The area is 50-20000 units along each side and in height.")
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    plans, warnings = {}, []

    def source(target):
        installed = (config.game / target).read_bytes()
        if target in bases:
            return {"artifact_id": bases[target][0]}, bases[target][1], installed
        return assets.open(target), installed, installed

    # the arrival: an existing entry point or a new record
    shared = "nativePC/rom/game_main.arc"
    opened, base, _installed = source(shared)
    row = _find(base, START_TYPE, f"st{to_stage:03d}")
    if row is None:
        invalid(f"Stage {to_stage} has no entry point file.")
    payload = unpack_entry(base, row)
    entries = _records(parse(payload)[1], ENTRY_ARRAY)
    if "record" in arrival:
        number = arrival["record"]
        if not isinstance(number, int) or number not in entries:
            invalid(f"Stage {to_stage} has entry points 0-{len(entries) - 1}.")
        arrival_report = {
            "record": number,
            "new": False,
            "position": [entries[number][f"Pos/{axis}"].value for axis in range(3)],
        }
    else:
        x, y, z = _vector(arrival.get("position"), 3, "The arrival position")
        angle = arrival.get("angle", 0.0)
        if not isinstance(angle, (int, float)) or not math.isfinite(angle) or abs(angle) > math.pi + 1e-6:
            invalid("Angle is in radians between -pi and pi.")
        if len(entries) >= MAX_RECORDS:
            invalid("The stage has no room for another entry point.")
        try:
            heights = ground_heights(config, to_stage, x, z, {}, overrides)["heights"]
        except ToolFailure:
            heights = []
        if arrival.get("snap_to_ground"):
            if not heights:
                invalid("No collision surface under the arrival; nothing to snap to.")
            y = min(heights, key=lambda h: abs(h - y))
        gap = min((abs(h - y) for h in heights), default=None)
        if gap is None:
            warnings.append("No collision surface was found under the arrival.")
        elif gap > 50:
            warnings.append(f"The arrival is {gap:.0f} units from the nearest collision surface.")
        if to_stage == 100:
            from .new_cells import arrival_detail_cell
            from .stage_scene import GRID_BASE, GRID_SCALE

            cell = (int(z // GRID_SCALE) + GRID_BASE, int(x // GRID_SCALE) + GRID_BASE)
            if arrival_detail_cell(config, *cell) is None:
                warnings.append(
                    f"Neither cell {cell[0]}m{cell[1]}n nor any cell around it ships a detail archive; in game "
                    "an arrival in such a place never finished loading."
                )

        def spread(record):
            return max(abs(record[f"OfsPos/{i}/{axis}"].value) for i in range(3) for axis in range(3))

        usable = [n for n, record in entries.items() if all(f"OfsPos/{i}/0" in record for i in range(3))]
        if not usable:
            invalid(f"Stage {to_stage} has no entry point to copy.")
        template = min(usable, key=lambda n: (spread(entries[n]), n))
        payload, number = append_element(payload, ENTRY_ARRAY, template)
        record = _records(parse(payload)[1], ENTRY_ARRAY)[number]
        edits = _set(record, {"Pos/0": _f32(x), "Pos/1": _f32(y), "Pos/2": _f32(z), "Ang": _f32(angle)})
        if edits:
            payload, _applied = patch(payload, edits)
        plans.setdefault(shared, []).append((row, payload, "ddda_start_points_v1"))
        arrival_report = {
            "record": number,
            "new": True,
            "position": [_f32(x), _f32(y), _f32(z)],
            "angle": _f32(angle),
            "copied_record": template,
            "collision_heights_there": heights[:8],
        }

    # the door
    target = master_target(config, door_stage)
    opened, base, _installed = source(target)
    row = _find(base, DOOR_TYPE, f"st{door_stage:03d}_door")
    if row is None:
        invalid(f"Stage {door_stage} has no door file to add to.")
    payload = unpack_entry(base, row)
    doors = _records(parse(payload)[1], DOOR_ARRAY)
    if len(doors) >= MAX_RECORDS:
        invalid("The stage has no room for another door.")
    four = [
        n
        for n, record in sorted(doors.items())
        if "Shape/mpZone/mVertex/3/0" in record
        and "Shape/mpZone/mVertex/4/0" not in record
        and "Arg/mStageNo" in record
        and "Shape/mZoneBoundingBox/7" in record
    ]
    if not four:
        invalid(f"Stage {door_stage} has no door with a four-cornered area to copy.")
    template = next((n for n in four if doors[n]["Arg/mTouchType"].value == WALK["mTouchType"]), four[0])
    old = doors[template]
    # keep the template's winding
    px = [old[f"Shape/mpZone/mVertex/{i}/0"].value for i in range(4)]
    pz = [old[f"Shape/mpZone/mVertex/{i}/2"].value for i in range(4)]
    winding = sum(px[i] * pz[(i + 1) % 4] - px[(i + 1) % 4] * pz[i] for i in range(4))
    corners = [(-sx / 2, -sz / 2), (sx / 2, -sz / 2), (sx / 2, sz / 2), (-sx / 2, sz / 2)]
    if winding < 0:
        corners.reverse()
    c, s = math.cos(turn), math.sin(turn)
    corners = [(_f32(cx + u * c - v * s), _f32(cz + u * s + v * c)) for u, v in corners]
    payload, number = append_element(payload, DOOR_ARRAY, template)
    record = _records(parse(payload)[1], DOOR_ARRAY)[number]
    values = {"Arg/mStageNo": to_stage, "Arg/mPosNo": arrival_report["record"]}
    values.update(
        {
            f"Arg/{k}" if k in ("mTouchType", "mFlagNo", "mFadeType") else f"Param/{k}": v
            for k, v in WALK.items()
        }
    )
    for i, (x, z) in enumerate(corners):
        values.update(
            {
                f"Shape/mpZone/mVertex/{i}/0": x,
                f"Shape/mpZone/mVertex/{i}/1": _f32(cy),
                f"Shape/mpZone/mVertex/{i}/2": z,
            }
        )
    values.update({"Shape/mpZone/mBottom": _f32(cy), "Shape/mpZone/mHeight": _f32(height)})
    low = [min(x for x, _ in corners), _f32(cy), min(z for _, z in corners)]
    high = [max(x for x, _ in corners), _f32(cy + height), max(z for _, z in corners)]
    for axis in range(3):
        values[f"Shape/mZoneBoundingBox/{axis}"] = low[axis]
        values[f"Shape/mZoneBoundingBox/{axis + 4}"] = high[axis]
    for leaf, value in (
        ("Shape/AngleFlag", False),
        ("Shape/TowardFlag", False),
        ("Shape/mpZone/mFlgConvex", True),
    ):
        if leaf in record:
            values[leaf] = value
    for axis in range(3):
        if f"Shape/mpZone/mConcaveCrossPos/{axis}" in record:
            values[f"Shape/mpZone/mConcaveCrossPos/{axis}"] = 0.0
    edits = _set(record, values)
    if edits:
        payload, _applied = patch(payload, edits)
    plans.setdefault(target, []).append((row, payload, "ddda_door_v1"))

    archives = []
    for name in sorted(plans):
        opened, base, installed = source(name)
        replacements, changed = [], []
        for row, new, kind in plans[name]:
            extracted = assets.extract(opened["artifact_id"], row["index"])
            blob = assets.blob(new, {"format": kind, "source_entry": extracted["artifact_id"]})
            replacements.append(
                {
                    "index": row["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": extracted["content_sha256"],
                }
            )
            changed.append({"entry": row["index"], "name": row["name"], "bytes": len(new)})
        repacked = assets.repack(opened["artifact_id"], replacements)
        _, raw = assets.read(repacked["artifact_id"], "asset_archive")
        check = validate(raw, installed)
        archives.append(
            {
                "target": name,
                "repacked_archive_id": repacked["artifact_id"],
                "continued_from": bases[name][0] if name in bases else None,
                "changed": changed,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    if arrival_report["new"]:
        warnings.append(
            "The new entry point is in game_main.arc, which every stage shares, so a changed copy of "
            "that archive is part of this result."
        )
    return {
        "door": {
            "stage": door_stage,
            "record": number,
            "copied_record": template,
            "corners": [[x, _f32(cy), z] for x, z in corners],
            "height": _f32(height),
            "to_stage": to_stage,
            "to_entry": arrival_report["record"],
        },
        "arrival": arrival_report,
        "archives": archives,
        "warnings": warnings,
        "next_step": "Check with scripts/stage_profile.py check, giving every archive as a "
        "--target <target> --asset <repacked_archive_id> pair; apply them together.",
        "limitations": LIMITS,
        "native_acceptance": "unverified",
    }
