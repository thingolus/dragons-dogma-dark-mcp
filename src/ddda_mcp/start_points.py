"""Typed edits of a stage's start positions (rStartPos records).

Copyright (c) 2026 Thingolus. MIT.

A stage has entry points (file stNNN in the shared game_main.arc) and
autosave and restart points (stNNN_autosave, stNNN_HG_restart in its master
archive). Each record holds a position, a facing angle and three party
offsets. This module moves a record's position and angle through the
named-field patcher, so every other byte of the file is kept, and returns
private repacked archives with an offline check verdict. Which record the
game picks for a given door, load or rest is not established; nothing here
has been observed in the game.
"""

import math
import struct

from .common import ToolFailure

ROLES = ("entry", "autosave", "restart")
LIMITS = (
    "Only the position and facing angle of existing records change; party offsets, the number of "
    "records and what selects a record at run time are left as they are and are not established."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def edit_start_points(assets, config, stage, edits, base_archives=(), base_limit=16):
    """Move start positions of a stage. Returns private repacked archives; nothing is deployed.

    Each edit names a record by role and record number and must give the
    position it expects to find there. With snap_to_ground the new height is
    replaced by the collision height nearest to it at that x, z.
    base_archives is [(target, archive id)] of earlier candidates to
    continue from: start positions and collision are then read from them.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import patch
    from .stage_check import candidate_bases, validate
    from .stage_scene import ground_heights, stage_start_points

    if not isinstance(edits, list) or not 1 <= len(edits) <= 32:
        invalid("Give 1-32 start position edits.")
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    known = {}
    for point in stage_start_points(config, stage, overrides):
        known.setdefault((point["role"], point["record"]), []).append(point)
    ground, plans, results, warnings, seen = {}, {}, [], [], set()
    for edit in edits:
        role, record = edit.get("role"), edit.get("record")
        if role not in ROLES or not isinstance(record, int) or (role, record) in seen:
            invalid("Each edit needs a role (entry, autosave or restart) and a record number, once each.")
        seen.add((role, record))
        found = known.get((role, record), [])
        if len(found) != 1:
            invalid(f"Stage {stage} has no single {role} record {record}.")
        point = found[0]
        expected, position = edit.get("expected_position"), edit.get("position")
        if not all(
            isinstance(v, list) and len(v) == 3 and all(isinstance(c, (int, float)) for c in v)
            for v in (expected, position)
        ):
            invalid("expected_position and position are [x, y, z].")
        if [_f32(c) for c in expected] != point["position"]:
            raise ToolFailure(
                "parameter_conflict", f"The {role} record {record} is not at the expected position."
            )
        x, y, z = (float(c) for c in position)
        if not all(math.isfinite(c) and abs(c) <= 1e7 for c in (x, y, z)):
            invalid("Position is out of bounds.")
        try:
            heights = ground_heights(config, stage, x, z, ground, overrides)["heights"]
        except ToolFailure:
            heights = []
        if edit.get("snap_to_ground"):
            if not heights:
                invalid(f"No collision surface under the new {role} record {record}; nothing to snap to.")
            y = min(heights, key=lambda h: abs(h - y))
        gap = min((abs(h - y) for h in heights), default=None)
        if gap is None:
            warnings.append(f"No collision surface under the new {role} record {record}.")
        elif gap > 50:
            warnings.append(
                f"The new {role} record {record} is {gap:.0f} units from the nearest collision surface "
                "(shipped start positions are within a few units of one)."
            )
        target = [_f32(x), _f32(y), _f32(z)]
        changes = [
            {
                "path": f"{point['position_field']}/{axis}",
                "expected": point["position"][axis],
                "value": target[axis],
            }
            for axis in range(3)
            if target[axis] != point["position"][axis]
        ]
        angle = edit.get("angle")
        if angle is not None:
            if not isinstance(angle, (int, float)) or not math.isfinite(angle) or abs(angle) > math.pi + 1e-6:
                invalid("Angle is in radians between -pi and pi.")
            if point["angle_field"] is None:
                invalid(f"The {role} record {record} has no angle field.")
            if _f32(angle) != point["angle"]:
                changes.append(
                    {"path": point["angle_field"], "expected": point["angle"], "value": _f32(angle)}
                )
        if not changes:
            invalid(f"The {role} record {record} would not change.")
        plans.setdefault((point["archive"], point["entry"], point["entry_name"]), []).extend(changes)
        results.append(
            {
                "role": role,
                "record": record,
                "archive": point["archive"],
                "entry_name": point["entry_name"],
                "was_unused": not point["used"],
                "before": {"position": point["position"], "angle": point["angle"]},
                "after": {"position": target, "angle": point["angle"] if angle is None else _f32(angle)},
                "collision_heights_there": heights[:8],
            }
        )
    archives = []
    for target in sorted({key[0] for key in plans}):
        installed = (config.game / target).read_bytes()
        if target in bases:
            opened, base = {"artifact_id": bases[target][0]}, bases[target][1]
        else:
            opened, base = assets.open(target), installed
        rows = {row["index"]: row for row in arc_table(base)}
        replacements, changed = [], []
        for (archive, entry, name), changes in sorted(plans.items()):
            if archive != target:
                continue
            row = rows.get(entry)
            if row is None or row["name"] != name:
                invalid("The start position file moved inside its archive; read the stage again.")
            new, applied = patch(unpack_entry(base, row), changes)
            extracted = assets.extract(opened["artifact_id"], entry)
            blob = assets.blob(
                new, {"format": "ddda_start_points_v1", "source_entry": extracted["artifact_id"]}
            )
            replacements.append(
                {
                    "index": entry,
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": extracted["content_sha256"],
                }
            )
            changed.append({"entry": entry, "name": name, "fields_changed": len(applied)})
        repacked = assets.repack(opened["artifact_id"], replacements)
        _, raw = assets.read(repacked["artifact_id"], "asset_archive")
        check = validate(raw, installed)
        archives.append(
            {
                "target": target,
                "repacked_archive_id": repacked["artifact_id"],
                "continued_from": bases[target][0] if target in bases else None,
                "changed": changed,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    if any(row["role"] == "entry" for row in results):
        warnings.append(
            "Entry points live in game_main.arc, which every stage shares, so a changed copy of that "
            "archive is part of this result."
        )
    if any(row["was_unused"] for row in results):
        warnings.append(
            "A record that was at the origin (unused) now has a position; whether the game reads it is not known."
        )
    return {
        "stage": stage,
        "points": results,
        "archives": archives,
        "warnings": warnings,
        "next_step": "Check with scripts/stage_profile.py check, giving every archive as a "
        "--target <target> --asset <repacked_archive_id> pair; apply them together.",
        "limitations": LIMITS,
        "native_acceptance": "unverified",
    }
