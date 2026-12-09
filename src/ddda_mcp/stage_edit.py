"""Build private candidate archives from queued placement moves (map editor M9).

Copyright (c) 2026 Thingolus. MIT.

The stage viewer and MCP tools submit moves as {archive, entry, record,
expected, position}. Every move goes through the named-parameter editor
(expected old values, reviewed fields, exact reparse) and the archive
repacker, so nothing here writes to the game: the result is a set of
private repacked archives that a journaled profile can apply later.
"""

from .common import ToolFailure

MAX_MOVES = 100


def build_move_candidate(assets, parameters, moves):
    if not 1 <= len(moves) <= MAX_MOVES:
        raise ToolFailure("invalid_parameters", "Queue 1-100 placement moves.")
    grouped = {}
    seen = set()
    for move in moves:
        try:
            archive, entry, record = move["archive"], move["entry"], move["record"]
            expected, position = list(move["expected"]), list(move["position"])
        except (KeyError, TypeError) as exc:
            raise ToolFailure("invalid_parameters", "Moves need archive, entry, record, expected and position.") from exc
        if (
            not isinstance(archive, str)
            or type(entry) is not int
            or type(record) is not int
            or len(expected) != 3
            or len(position) != 3
            or not all(type(v) in (int, float) for v in (*expected, *position))
        ):
            raise ToolFailure("invalid_parameters", "Move fields have the wrong types.")
        key = (archive, entry, record)
        if key in seen:
            raise ToolFailure("invalid_parameters", "Duplicate move for one placement.")
        seen.add(key)
        grouped.setdefault(archive, {}).setdefault(entry, []).append((record, expected, position))
    results = []
    for archive, entries in sorted(grouped.items()):
        opened = assets.open(archive)
        replacements, changed = [], []
        for entry, rows in sorted(entries.items()):
            extracted = assets.extract(opened["artifact_id"], entry)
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
            replacements.append(
                {
                    "index": entry,
                    "artifact_id": edited["artifact_id"],
                    "expected_sha256": extracted["content_sha256"],
                }
            )
            changed.append({"entry": entry, "placements": len(rows), "field_edits": len(edits)})
        if not replacements:
            continue
        repacked = assets.repack(opened["artifact_id"], replacements)
        results.append({"target": archive, "repacked_archive_id": repacked["artifact_id"], "entries": changed})
    if not results:
        raise ToolFailure("invalid_parameters", "No move changes a position.")
    return {
        "archives": results,
        "native_acceptance": "unverified",
        "next_step": "Apply with scripts/stage_profile.py or scripts/native_stage_trial.py "
        "(--target <target> --asset <repacked_archive_id>); nothing has been deployed.",
    }
