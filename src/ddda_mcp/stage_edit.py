"""Build private candidate archives from queued placement moves and copies (map editor M9).

Copyright (c) 2026 Thingolus. MIT.

The stage viewer submits moves as {archive, entry, record, expected,
position} and copies in the same shape, where expected is the source
record's position. A move goes through the named-parameter editor
(expected old values, reviewed fields, exact reparse). A copy clones the
source record with a new identity through the structural layout editor
(which checks the clone's fields equal the source's) and then sets the
clone's position through the same named-parameter patcher. Nothing here
writes to the game: the result is a set of private repacked archives that
a journaled profile can apply later.
"""

from .common import ToolFailure

MAX_MOVES = 100
MAX_COPIES_PER_ENTRY = 20


def _rows(items, label):
    grouped, seen = {}, set()
    for item in items:
        try:
            archive, entry, record = item["archive"], item["entry"], item["record"]
            expected, position = list(item["expected"]), list(item["position"])
        except (KeyError, TypeError) as exc:
            raise ToolFailure(
                "invalid_parameters", f"{label} need archive, entry, record, expected and position."
            ) from exc
        if (
            not isinstance(archive, str)
            or type(entry) is not int
            or type(record) is not int
            or len(expected) != 3
            or len(position) != 3
            or not all(type(v) in (int, float) for v in (*expected, *position))
        ):
            raise ToolFailure("invalid_parameters", f"{label} fields have the wrong types.")
        key = (archive, entry, record)
        if label == "Moves":
            if key in seen:
                raise ToolFailure("invalid_parameters", "Duplicate move for one placement.")
            seen.add(key)
        grouped.setdefault(archive, {}).setdefault(entry, []).append((record, expected, position))
    return grouped


def _copy_into(raw, rows, moves):
    """Apply moves and copies to one layout's bytes; returns (bytes, operations, edits)."""
    from .game_parameters import parse, patch
    from .stage_layout import apply_operation, record_table

    if len(rows) > MAX_COPIES_PER_ENTRY:
        raise ToolFailure("invalid_parameters", f"Copy at most {MAX_COPIES_PER_ENTRY} placements per layout.")
    values = {f.path: f.value for f in parse(raw)[1]}
    _meta, _fields, table = record_table(raw)
    next_index = max((r["index"] for r in table), default=-1) + 1
    operations, edits, count = [], [], len(table)
    for record, expected, position in rows:
        current = [values.get(f"$/{record}/mPosition/{axis}") for axis in range(3)]
        if None in current:
            raise ToolFailure("invalid_parameters", f"Record {record} has no position to copy.")
        if [float(v) for v in expected] != current:
            raise ToolFailure("parameter_conflict", f"Record {record} is not at the expected position.")
        operation = {"op": "clone_record", "record": record, "new_index": next_index}
        raw = apply_operation(raw, operation)
        operations.append(operation)
        edits += [
            {"path": f"$/{count}/mPosition/{axis}", "expected": current[axis], "value": float(position[axis])}
            for axis in range(3)
            if float(position[axis]) != current[axis]
        ]
        next_index += 1
        count += 1
    edits += [
        {
            "path": f"$/{record}/mPosition/{axis}",
            "expected": float(expected[axis]),
            "value": float(position[axis]),
        }
        for record, expected, position in moves
        for axis in range(3)
        if float(expected[axis]) != float(position[axis])
    ]
    for start in range(0, len(edits), 100):
        raw, _applied = patch(raw, edits[start : start + 100])
    return raw, operations, edits


def build_move_candidate(assets, parameters, moves, copies=()):
    moves, copies = list(moves), list(copies)
    if not 1 <= len(moves) + len(copies) <= MAX_MOVES:
        raise ToolFailure("invalid_parameters", "Queue 1-100 placement moves and copies.")
    moved = _rows(moves, "Moves")
    copied = _rows(copies, "Copies")
    results = []
    for archive in sorted(set(moved) | set(copied)):
        opened = assets.open(archive)
        replacements, changed = [], []
        entries = set(moved.get(archive, {})) | set(copied.get(archive, {}))
        for entry in sorted(entries):
            rows, copy_rows = moved.get(archive, {}).get(entry, []), copied.get(archive, {}).get(entry, [])
            extracted = assets.extract(opened["artifact_id"], entry)
            if not copy_rows:
                edits = [
                    {
                        "path": f"$/{record}/mPosition/{axis}",
                        "expected": float(expected[axis]),
                        "value": float(position[axis]),
                    }
                    for record, expected, position in rows
                    for axis in range(3)
                    if float(expected[axis]) != float(position[axis])
                ]
                if not edits:
                    continue
                edited = parameters.edit(extracted["artifact_id"], edits)
                field_edits = len(edits)
            else:
                _, raw = assets.read(extracted["artifact_id"], "asset_blob")
                new, operations, edits = _copy_into(raw, copy_rows, rows)
                edited = assets.blob(
                    new,
                    {
                        "format": "ddda_layout_copies_v1",
                        "source_entry": extracted["artifact_id"],
                        "operations": operations,
                        "edits": edits,
                    },
                )
                field_edits = len(edits)
            replacements.append(
                {
                    "index": entry,
                    "artifact_id": edited["artifact_id"],
                    "expected_sha256": extracted["content_sha256"],
                }
            )
            changed.append(
                {
                    "entry": entry,
                    "placements": len(rows),
                    "copies": len(copy_rows),
                    "field_edits": field_edits,
                }
            )
        if not replacements:
            continue
        repacked = assets.repack(opened["artifact_id"], replacements)
        results.append(
            {"target": archive, "repacked_archive_id": repacked["artifact_id"], "entries": changed}
        )
    if not results:
        raise ToolFailure("invalid_parameters", "No move changes a position.")
    return {
        "archives": results,
        "native_acceptance": "unverified",
        "limitations": "A copy repeats every field of its source record (type, set, parameters) with "
        "a new identity and position; whether the game spawns it, and what a copied enemy record does "
        "to its group, is unverified.",
        "next_step": "Apply with scripts/stage_profile.py or scripts/native_stage_trial.py "
        "(--target <target> --asset <repacked_archive_id>); nothing has been deployed.",
    }
