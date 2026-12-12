"""Stage-wide enemy sets of the open world: list them, and add a copy of one at another place.

The stage master archive holds enemy layouts that belong to no cell (`st100_00m00n_e<group>`), each
loaded by the group of the same number in `st100_e`, which lists layout id (100, 0, 0). A copy takes
a group slot the game shipped empty and a layout of that number beside the source.

Verified in game (11 December 2026, NC53, NC56): set 25 copied to slot 292 puts its goblins on
shipped ground, also in a cell with no layout archive and right at the border of new land. A cell's
own enemy set can be the source as well (NC62). A set
placed over a cell the game did not ship with is not set (NC52, NC54, NC55, NC57), so every place is
checked against the installed ground.
"""

import math
import re
import statistics

from .common import ToolFailure

STAGE_SET = re.compile(r"st100_00m00n_e(\d+)$")
CONDITIONS = (
    "mLoadCondition.mScenario",
    "mAppearBgn",
    "mAppearEnd",
    "mLoadCondition.mLotFlag",
    "mDataLotFlag.mFlagNo",
    "mDataLotFlag.mFlagNo2",
    "mSetCondition.mTime",
    "mDataSetHour.mSetHourBgn",
    "mDataSetHour.mSetHourEnd",
    "mSetCondition.mFsm",
    "mSetCondition.mRequest",
    "mSetCondition.mSimpleEv",
)


CELL_VERIFIED = (
    "In game (11 December 2026, NC62): set 147 of cell 50m61n copied as stage-wide set 292 was fought at "
    "the border of new land. Other cell sets are copied the same way but were not tried."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _master(config, assets, base_archives, base_limit):
    from .new_cells import FAR_TERRAIN_ARCHIVE
    from .stage_check import candidate_bases

    target = FAR_TERRAIN_ARCHIVE
    if not (config.game / target).is_file():
        raise ToolFailure("asset_missing", "The open world's master archive is not installed.")
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    if target in bases:
        base_id = bases[target][0]
    else:
        base_id = assets.open(target)["artifact_id"]
    meta, raw = assets.read(base_id, "asset_archive")
    return target, base_id, meta, raw, bases


def _sets(raw):
    """{set number: archive row} of the stage-wide enemy layouts, and the row of the group file."""
    from .assets import arc_table
    from .new_cells import GPL_TYPE, LOT_TYPE, tail_of

    rows = arc_table(raw)
    sets = {}
    group_row = None
    for row in rows:
        tail = tail_of(row["name"])
        match = STAGE_SET.fullmatch(tail)
        if match and row["type_hash"] == LOT_TYPE:
            sets[int(match.group(1))] = row
        if row["type_hash"] == GPL_TYPE and tail == "st100_e":
            group_row = row
    if group_row is None:
        raise ToolFailure("asset_invalid", "The master archive has no enemy group file.")
    return rows, sets, group_row


def _group_report(fields, number):
    by_path = {f.path: f for f in fields}
    groups = sum(1 for f in fields if f.name == "mGroupClass")
    for g in range(groups):
        if by_path[f"$/groups/{g}/bits"].value & 0x1FF != number:
            continue
        base = f"$/groups/{g}/"
        units = [
            f.value for f in fields if f.path.startswith(base + "mUnitKindList/") and f.path.endswith("/name")
        ]
        conditions = {
            name: by_path[base + name].value
            for name in CONDITIONS
            if base + name in by_path and by_path[base + name].value
        }
        return {"units": units, "conditions": conditions}
    return None


def stage_enemy_sets(config, assets, base_archives=(), base_limit=16):
    """The stage-wide enemy sets: number, records, first place, the group's units and set conditions."""
    from .assets import unpack_entry
    from .game_parameters import parse
    from .gpl import group_fields, group_numbers
    from .new_cells import record_positions
    from .stage_layout import record_table

    _target, _id, _meta, raw, _bases = _master(config, assets, base_archives, base_limit)
    _rows, sets, group_row = _sets(raw)
    gpl = unpack_entry(raw, group_row)
    _gmeta, fields = group_fields(gpl)
    slots = sum(1 for f in fields if f.name == "mGroupList")
    listed = []
    for number in sorted(sets):
        payload = unpack_entry(raw, sets[number])
        values = {f.path: f.value for f in parse(payload)[1]}
        count = len(record_table(payload)[2])
        first = next((p for i in range(count) for _stem, p in record_positions(values, i)), None)
        listed.append(
            {
                "set": number,
                "records": count,
                "first_position": first,
                **(_group_report(fields, number) or {"units": [], "conditions": {}, "group_missing": True}),
            }
        )
    free = _free_numbers(config, gpl, sets)
    return {
        "sets": listed,
        "group_slots": slots,
        "groups": len(group_numbers(gpl)),
        "free_numbers": free,
        "note": "A copy needs one free number; conditions are the source group's and come along with a copy.",
    }


def _free_numbers(config, gpl, sets):
    from .gpl import group_fields, group_numbers
    from .new_cells import taken_set_numbers

    _meta, fields = group_fields(gpl)
    slots = sum(1 for f in fields if f.name == "mGroupList")
    taken = group_numbers(gpl) | set(sets) | taken_set_numbers(config)["e"]
    return [n for n in range(min(slots, 512)) if n not in taken]


def _cell_set(config, cell, number):
    """The layout of enemy set `number` in an installed cell's layout archive."""
    from .assets import arc_table, unpack_entry
    from .new_cells import LOT_TYPE, cell_lot_target, parse_cell, tail_of

    m, n = parse_cell(cell)
    path = config.game / cell_lot_target(m, n)
    if not path.is_file():
        invalid(f"Cell {cell} has no layout archive, so no enemy sets.")
    raw = path.read_bytes()
    found = {}
    for row in arc_table(raw):
        match = re.fullmatch(rf"st100_{m}m{n}n_e(\d+)", tail_of(row["name"]))
        if match and row["type_hash"] == LOT_TYPE:
            found[int(match.group(1))] = row
    if number not in found:
        invalid(f"Cell {cell} has no enemy set {number}; it has {sorted(found)}.")
    return unpack_entry(raw, found[number])


def add_stage_enemy_set(
    assets,
    config,
    source,
    at,
    radius=600.0,
    any_hour=False,
    base_archives=(),
    base_limit=16,
    cell=None,
    shape=None,
):
    """Copy stage-wide enemy set `source` to a place on shipped ground: at [x, z].

    With cell (such as "50m61n") the source is that cell's enemy set `source` instead, read from the
    cell's layout archive; the copy is still a stage-wide layout under a new group.

    The copy's records keep their arrangement around the set's middle, drawn in to fit within radius
    of `at`, and stand on the installed ground there. The source group is cloned into the lowest free
    slot with its areas moved along; any_hour lets the copy be out at all hours. The group's other
    conditions (story progress, flags) come along and are reported. Every place must be over shipped
    ground: over new land the game does not set the enemy. base_archives continues the master archive
    from an earlier candidate; cell archives among them are read for the ground instead of the
    installed ones (ground replaced in the same build). Returns a private repacked master
    archive; nothing is deployed.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse
    from .gpl import clone_group, group_fields
    from .new_cells import LOT_TYPE, build_archive, packed_of, patch_positions, record_positions
    from .stage_check import validate
    from .stage_layout import record_table
    from .stage_scene import ground_heights

    if type(source) is not int:
        invalid("source is a stage-wide enemy set number.")
    if not (
        isinstance(at, (list, tuple))
        and len(at) == 2
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in at)
    ):
        invalid("at is [x, z] in world units.")
    if not (isinstance(radius, (int, float)) and 50 <= radius <= 5000):
        invalid("radius is 50-5000 units.")
    target, base_id, meta, raw, bases = _master(config, assets, base_archives, base_limit)
    continued = target in bases
    # ground that earlier candidates of the same build replaced counts as the ground there
    overrides = {name: data for name, (_id, data) in bases.items() if name != target}
    rows, sets, group_row = _sets(raw)
    if cell is not None:
        payload = _cell_set(config, cell, source)
    elif source not in sets:
        invalid(f"The open world has no stage-wide enemy set {source}; it has {sorted(sets)}.")
    else:
        payload = unpack_entry(raw, sets[source])
    if shape is not None:  # the monster creator reshapes the copied records before they are placed
        payload = shape(payload)
    gpl = unpack_entry(raw, group_row)
    report = _group_report(group_fields(gpl)[1], source)
    if report is None:
        raise ToolFailure("asset_invalid", f"Set {source} has no group.")
    free = _free_numbers(config, gpl, sets)
    if not free:
        raise ToolFailure("asset_conflict", "The enemy group list has no free slot left.")
    number = free[0]
    values = {f.path: f.value for f in parse(payload)[1]}
    count = len(record_table(payload)[2])
    found = {i: record_positions(values, i) for i in range(count)}
    points = [p for stems in found.values() for _stem, p in stems]
    if not points:
        raise ToolFailure("asset_invalid", f"Set {source} has no placed record.")
    cx, cy, cz = (statistics.median(p[axis] for p in points) for axis in range(3))
    reach = max(math.hypot(p[0] - cx, p[2] - cz) for p in points)
    scale = min(1.0, radius / reach) if reach > 0 else 1.0
    cache = {}
    edits, placed = [], []
    level = None
    if shape is not None:  # a pack stands on the surface nearest the one at its middle, not on roofs above it
        try:
            level = max(ground_heights(config, 100, at[0], at[1], cache, overrides)["heights"])
        except (ToolFailure, ValueError):
            level = None
    for i, stems in found.items():
        for stem, (x, y, z) in stems:
            nx, nz = at[0] + (x - cx) * scale, at[1] + (z - cz) * scale
            try:
                heights = ground_heights(config, 100, nx, nz, cache, overrides)["heights"]
            except ToolFailure:
                heights = []
            if not heights:
                invalid(
                    f"({nx:.0f}, {nz:.0f}) is not over shipped ground. The game sets an enemy only over a cell it "
                    "shipped with; put the set on shipped land, for example just across the border of new land."
                )
            surface = max(heights) if level is None else min(heights, key=lambda h: abs(h - level))
            new = [nx, surface + 5.0, nz]
            placed.append(new)
            edits += [
                {"path": f"$/{i}/{stem}/{axis}", "expected": (x, y, z)[axis], "value": new[axis]}
                for axis in range(3)
            ]
    moved = patch_positions(payload, edits)
    new_y = statistics.median(p[1] for p in placed)
    offset = (at[0] - cx, new_y - cy, at[1] - cz)
    new_gpl, clone = clone_group(gpl, source, number, [(100, 0, 0)], offset, any_hour=any_hour)
    if cell is None:
        source_row = sets[source]
    else:  # after the last stage-wide set, or after the group file when there is none
        source_row = max(sets.values(), key=lambda row: row["index"]) if sets else group_row
    if sets:
        name = re.sub(r"_e\d+$", f"_e{number:02d}", next(iter(sets.values()))["name"])
    else:
        name = re.sub(r"st100_e$", f"st100_00m00n_e{number:02d}", group_row["name"])
    entries = []
    for row in rows:
        if row is group_row:
            entries.append((row["name"], row["type_hash"], new_gpl, row["quality"]))
        else:
            entries.append(
                (row["name"], row["type_hash"], unpack_entry(raw, row), row["quality"], packed_of(raw, row))
            )
        if row is source_row:
            entries.append((name, LOT_TYPE, moved, row["quality"]))
    rebuilt = build_archive(entries)
    check = validate(rebuilt, (config.game / target).read_bytes())
    blob = assets.blob(
        rebuilt,
        {
            "game_path": target,
            "entries": arc_table(rebuilt),
            "base_id": base_id,
            "base_sha256": meta["sha256"],
            "changes": [],
        },
        "asset_archive",
    )
    warnings = []
    conditions = dict(report["conditions"])
    if any_hour:
        for key in ("mSetCondition.mTime", "mDataSetHour.mSetHourBgn", "mDataSetHour.mSetHourEnd"):
            conditions.pop(key, None)
    gated = [
        k
        for k in conditions
        if k
        in (
            "mLoadCondition.mScenario",
            "mLoadCondition.mLotFlag",
            "mSetCondition.mFsm",
            "mSetCondition.mRequest",
            "mSetCondition.mSimpleEv",
        )
    ]
    if gated:
        warnings.append(
            "The copy keeps the source group's conditions ("
            + ", ".join(f"{k} {conditions[k]}" for k in gated)
            + "); it appears only while they hold."
        )
    if scale < 1.0:
        warnings.append(f"The set spans {reach:.0f} units; it was drawn in to {radius:.0f}.")
    return {
        "source": source,
        "source_cell": cell,
        "set": number,
        "group": number,
        "layout": name,
        "records": count,
        "units": report["units"],
        "conditions": conditions,
        "positions": [[round(v, 1) for v in p] for p in placed[:32]],
        "shape_values_moved": clone["shape_values_moved"],
        "free_numbers_left": len(free) - 1,
        "archives": [
            {
                "target": target,
                "repacked_archive_id": blob["artifact_id"],
                "continued_from": base_id if continued else None,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        ],
        "warnings": warnings,
        "verified": (
            "In game (11 December 2026, NC53, NC56): set 25 copied to slot 292 put its goblins on shipped "
            "ground, also right at the border of new land. Other sets are copied the same way but were not tried."
            if cell is None
            else CELL_VERIFIED
        ),
        "apply_with": "Record the archive as a trial candidate (--target <target> --asset <repacked_archive_id>).",
    }
