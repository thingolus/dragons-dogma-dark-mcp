"""LOT v16 record-level structural operations: clone and remove placements.

Copyright (c) 2026 Thingolus. MIT. Milestone M2 of MAP_EDITOR_PLAN.md.

Shipped layouts keep `index` as a per-record identity, not a position: real
files contain gaps (observed locally in st100 n-set layouts), so operations
never renumber other records. Cloning copies one reviewed record verbatim and
rewrites only its identity; field values are then changed with the existing
named-parameter editor. A successful structural round trip is synthetic
evidence only; engine behavior stays unverified until a native trial.
"""

import struct

from .encounters import encounter_fields
from .game_parameters import invalid

STRUCTURE_FORMAT = "ddda_layout_structure_v1"
GROUPS = {46: "light", 47: "npc", 54: "target_only"}
GROUPS.update({kind: "placeable" for kind in (48, 49, 50, 51, 52, 53)})


def group_name(kind):
    return GROUPS.get(kind, "enemy")


def record_table(raw):
    """Parse and return per-record (start, end, index, type) spans."""
    meta, fields = encounter_fields(raw)
    count = meta["records"]
    starts, indexes, kinds = {}, {}, {}
    for f in fields:
        parts = f.path.split("/")
        record = int(parts[1])
        if record not in starts:
            starts[record] = f.offset
        if len(parts) == 3 and parts[2] == "index":
            indexes[record] = (f.value, f.offset)
        if len(parts) == 3 and parts[2] == "type":
            kinds[record] = f.value
    if count and (starts.get(0) != 12 or sorted(starts) != list(range(count))):
        invalid("Layout record spans are inconsistent.")
    rows = []
    for i in range(count):
        end = starts[i + 1] if i + 1 in starts else len(raw)
        rows.append(
            {
                "record": i,
                "start": starts[i],
                "end": end,
                "index": indexes[i][0],
                "index_offset": indexes[i][1],
                "type": kinds[i],
            }
        )
    return meta, fields, rows


def overview(raw, offset=0, limit=50):
    meta, fields, rows = record_table(raw)
    values = {f.path: f.value for f in fields}
    out = []
    for row in rows[offset : offset + limit]:
        i = row["record"]
        out.append(
            {
                "record": i,
                "index": row["index"],
                "type": row["type"],
                "group": group_name(row["type"]),
                "name": values.get(f"$/{i}/mName"),
                "position": [values.get(f"$/{i}/mPosition/{c}") for c in range(3)],
                "bytes": row["end"] - row["start"],
            }
        )
    duplicate_indexes = sorted(
        {row["index"] for row in rows if sum(r["index"] == row["index"] for r in rows) > 1}
    )
    return {
        **meta,
        "placements": out,
        "total": len(rows),
        "next_offset": offset + limit if offset + limit < len(rows) else None,
        "duplicate_indexes": duplicate_indexes[:20],
        "limitations": "Record identities and engine selection semantics are unverified; "
        "positions are serialized values, not world-validated coordinates.",
    }


def apply_operation(raw, op):
    meta, fields, rows = record_table(raw)
    kind = op.get("op")
    record = op.get("record")
    if type(record) is not int or not 0 <= record < len(rows):
        invalid("Operation names a record outside the layout.")
    row = rows[record]
    if kind == "clone_record":
        new_index = op.get("new_index")
        if type(new_index) is not int or not 0 <= new_index <= 2147483647:
            invalid("clone_record requires a non-negative 32-bit new_index.")
        if any(r["index"] == new_index for r in rows):
            invalid("new_index collides with an existing record identity.")
        body = bytearray(raw[row["start"] : row["end"]])
        struct.pack_into("<i", body, row["index_offset"] - row["start"], new_index)
        result = bytearray(raw)
        struct.pack_into("<I", result, 8, len(rows) + 1)
        result += body
    elif kind == "remove_record":
        if len(rows) == 1:
            invalid("Refusing to produce an empty layout; engine behavior is unknown.")
        result = bytearray(raw)
        del result[row["start"] : row["end"]]
        struct.pack_into("<I", result, 8, len(rows) - 1)
    else:
        invalid("Supported operations: clone_record, remove_record.")
    verified_meta, verified_fields, verified_rows = record_table(bytes(result))
    expected = len(rows) + (1 if kind == "clone_record" else -1)
    if verified_meta["records"] != expected:
        invalid("Structural result does not reparse to the expected record count.")
    if kind == "clone_record":
        source = {
            f.path.split("/", 2)[2]: f.value
            for f in fields
            if f.path.startswith(f"$/{record}/") and not f.path.endswith("/index")
        }
        clone = {
            f.path.split("/", 2)[2]: f.value
            for f in verified_fields
            if f.path.startswith(f"$/{len(rows)}/") and not f.path.endswith("/index")
        }
        if source != clone:
            invalid("Cloned record fields differ from their source.")
    return bytes(result)


def apply_operations(raw, operations):
    if not 1 <= len(operations) <= 20:
        invalid("Apply 1-20 structural operations.")
    for op in operations:
        raw = apply_operation(raw, op)
    return raw


class StageLayouts:
    def __init__(self, assets):
        self.assets = assets

    def inspect(self, entry_id, offset=0, limit=50):
        data, raw = self.assets.read(entry_id, "asset_blob")
        return {"sha256": data["sha256"], **overview(raw, offset, limit)}

    def edit(self, entry_id, operations):
        self.assets.config.require_development()
        data, raw = self.assets.read(entry_id, "asset_blob")
        base_id, base_sha, ops = entry_id, data["sha256"], list(operations)
        if data.get("format") == STRUCTURE_FORMAT:
            base_id, base_sha = data["base_id"], data["base_sha256"]
            base, original = self.assets.read(base_id, "asset_blob")
            if base["sha256"] != base_sha or apply_operations(original, data["operations"]) != raw:
                invalid("Stored structural provenance does not reproduce the asset.")
            ops = [*data["operations"], *operations]
            raw = original
        changed = apply_operations(raw, ops)
        return {
            **self.assets.blob(
                changed,
                {
                    "format": STRUCTURE_FORMAT,
                    "base_id": base_id,
                    "base_sha256": base_sha,
                    "operations": ops,
                    "entry": data.get("entry"),
                    "game_path": data.get("game_path"),
                },
            ),
            "records": record_table(changed)[0]["records"],
            "operations": ops,
            "native_acceptance": "unverified",
            "next_step": "Edit the clone's fields with edit_game_parameters, then repack.",
        }
