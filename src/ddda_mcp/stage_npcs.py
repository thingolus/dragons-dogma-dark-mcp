"""NPCs of the open world that a script places: list them, and add a copy of one at another place.

An NPC record (layout class 47) names an NPC id and, for about half of the shipped records, a script
(`mFSMPath`, an XFS state machine in the stage master archive). A record with a script is created
where its record stands and then does what the script says; many scripts name fixed places in world
coordinates (a post to return to, a place to check), so a copy elsewhere walks back towards them
unless they move with it. A copy is a stage-wide layout (`st100_00m00n_n<group>`) under a clone of
the source group in `st100_n`, as copied enemy sets are, with a copy of the script under a name of
the same length whose near places are moved along.

Verified in game (13 December 2026, EL23-EL26); see VERIFIED.
"""

import math
import re
import struct

from .common import ToolFailure
from .stage_enemies import _master

FSM_TYPE = 0x66B45610
NPC_SET = re.compile(r"st100_(\d{2})m(\d{2})n_n(\d+)$")
NEAR = 5000.0  # a place in the script this close to the record belongs to the NPC's spot and moves with it
LOAD_CONDITIONS = ("mLoadCondition.mLotFlag", "mLoadCondition.mScenario", "mSetCondition.mFsm")
VERIFIED = (
    "In game (13 December 2026, EL23, EL25): gate guard 323 (set 66 of cell 55m52n) copied onto rebuilt scenery "
    "cell 60m52n with his script's places moved along walked up to the party and spoke, and the same record given "
    "NPC 324 stood at its post. With the script's places left at the gate he walked to the cell's edge and stood "
    "there (EL23). Not appearing: a record with no script (EL24), the record given NPC 900 (EL25), and any NPC "
    "over a cell the game did not ship with (EL26). build_scenery_area's npcs gave the same two guards (EL27). "
    "Other scripted NPCs are copied the same way but were not tried."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _records(payload):
    """The NPC records of a layout: [{record, index, fields}] with each record's own field values."""
    from .stage_layout import record_table

    _meta, fields, rows = record_table(payload)
    by = {}
    for field in fields:
        parts = field.path.split("/", 2)
        if len(parts) == 3:
            by.setdefault(parts[1], {})[parts[2]] = field
    found = []
    for row in rows:
        own = by.get(str(row["record"]), {})
        if "mNpcId" in own and "mPosition/0" in own:
            found.append({"record": row["record"], "index": row["index"], "fields": own})
    return found


def script_places(data):
    """World-space places a script names: [(path stem, [x, y, z], [offsets])] of its float triples."""
    from .game_parameters import xfs_fields

    triples = {}
    for field in xfs_fields(data)[1]:
        if field.size == 4 and isinstance(field.value, float) and field.path[-2:] in ("/0", "/1", "/2"):
            triples.setdefault(field.path[:-2], {})[int(field.path[-1])] = field
    return [
        (stem, [axes[a].value for a in range(3)], [axes[a].offset for a in range(3)])
        for stem, axes in triples.items()
        if len(axes) == 3
        and all(math.isfinite(axes[a].value) for a in range(3))
        and max(abs(axes[a].value) for a in range(3)) > 10.0  # a direction is not a place
    ]


def _npc_layouts(config, master_raw):
    """Every shipped NPC layout of the open world: (cell, set number, payload)."""
    from .assets import arc_table, unpack_entry
    from .new_cells import LOT_TYPE, tail_of

    root = config.game / "nativePC/rom/stage/stage100/lot"
    sources = [master_raw] + [p.read_bytes() for p in sorted(root.rglob("st100_*_lot.arc"))]
    for raw in sources:
        for row in arc_table(raw):
            match = NPC_SET.fullmatch(tail_of(row["name"]))
            if match and row["type_hash"] == LOT_TYPE:
                yield f"{match.group(1)}m{match.group(2)}n", int(match.group(3)), unpack_entry(raw, row)


def _scripts(master_raw):
    from .assets import arc_table

    return {row["name"].lower(): row for row in arc_table(master_raw) if row["type_hash"] == FSM_TYPE}


def stage_npcs(config, assets, near=None, radius=3000.0, offset=0, limit=60):
    """Shipped NPC records that have a script, which add_stage_npc can copy.

    near [x, z] with radius keeps the records that stand within it. Each row gives the cell ("00m00n"
    for a stage-wide set), set, record, NPC id, script name, the record's place, and how many of the
    script's places lie near the record (they move with a copy) or far from it (they do not, so a copy
    may walk off towards them).
    """
    from .assets import unpack_entry

    _target, _base_id, _meta, master_raw, _bases = _master(config, assets, (), 16)
    scripts = _scripts(master_raw)
    rows, without = [], 0
    for cell, number, payload in _npc_layouts(config, master_raw):
        for rec in _records(payload):
            f = rec["fields"]
            place = [f[f"mPosition/{a}"].value for a in range(3)]
            if near is not None and math.hypot(place[0] - near[0], place[2] - near[1]) > radius:
                continue
            path = f["mFSMPath"].value if "mFSMPath" in f else ""
            row = scripts.get(path.lower()) if path else None
            if row is None:
                without += 1
                continue
            places = script_places(unpack_entry(master_raw, row))
            close = sum(1 for _s, p, _o in places if math.hypot(p[0] - place[0], p[2] - place[2]) <= NEAR)
            far = sum(1 for _s, p, _o in places if math.hypot(p[0] - place[0], p[2] - place[2]) > NEAR)
            rows.append(
                {
                    "cell": cell,
                    "set": number,
                    "record": rec["record"],
                    "npc": f["mNpcId"].value,
                    "script": path.rsplit("\\", 1)[-1],
                    "position": [round(v, 1) for v in place],
                    "script_places_near": close,
                    "script_places_far": far,
                }
            )
    return {
        "npcs": rows[offset : offset + limit],
        "total": len(rows),
        "without_script": without,
        "note": (
            "Rows with script_places_far 0 stay where a copy puts them as far as the script's places go; the "
            "script may still wait for a quest or lead the NPC by other means. Records without a script follow "
            "the NPC's day schedule and are not listed: a copy of one did not appear in game (EL24)."
        ),
        "verified": VERIFIED,
    }


def _same_length_name(path, taken):
    """A script name of the same length as path that no entry has: its last two characters replaced."""
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    stem = path[:-2]
    if len(path.rsplit("\\", 1)[-1]) < 3:
        invalid("The source script's name is too short to derive a new one of the same length.")
    for a in digits:
        for b in digits:
            name = stem + a + b
            if name.lower() not in taken:
                return name
    raise ToolFailure("asset_conflict", "No free script name of this length is left.")


def add_stage_npc(
    assets,
    config,
    cell,
    number,
    at,
    record=0,
    npc=None,
    any_hour=True,
    always=True,
    base_archives=(),
    base_limit=16,
):
    """Copy one scripted NPC record of the open world to a place on shipped ground: at [x, z].

    cell and number name the source NPC set ("00m00n" for a stage-wide set) and record the record in
    it. The copy is a stage-wide layout of one record under a clone of the source group in the lowest
    free group number. The record stands on the ground at `at`; its script is copied under a new name
    of the same length with every place it names within 5,000 units of the record moved along, so
    that the NPC's post is at the new place. npc replaces the NPC id (who it is). any_hour (default
    on) lets the copy be out at all hours; always (default on) clears the copy's load flag, scenario
    window and script condition, so that it does not wait for story progress. The place must be over
    a cell the game shipped with (a rebuilt scenery cell counts; pass its archive in base_archives).
    Returns a private repacked master archive; nothing is deployed.
    """
    from .assets import arc_table, unpack_entry
    from .game_parameters import parse, xfs_fields
    from .gpl import clone_group, group_fields, group_numbers
    from .new_cells import (
        GPL_TYPE,
        LOT_TYPE,
        build_archive,
        packed_of,
        patch_positions,
        tail_of,
        taken_set_numbers,
    )
    from .stage_check import validate
    from .stage_layout import apply_operation
    from .stage_scene import ground_heights

    if not (isinstance(cell, str) and re.fullmatch(r"\d{2}m\d{2}n", cell)):
        invalid("cell is the source set's cell, such as 55m52n, or 00m00n for a stage-wide set.")
    if type(number) is not int or type(record) is not int or number < 0 or record < 0:
        invalid("set and record are whole numbers.")
    if not (
        isinstance(at, (list, tuple))
        and len(at) == 2
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in at)
    ):
        invalid("at is [x, z] in world units.")
    if npc is not None and (type(npc) is not int or not 1 <= npc <= 9999):
        invalid("npc is an NPC id (1-9999).")
    target, base_id, meta, raw, bases = _master(config, assets, base_archives, base_limit)
    overrides = {name: data for name, (_id, data) in bases.items() if name != target}
    rows = arc_table(raw)
    payload = next((p for c, n, p in _npc_layouts(config, raw) if c == cell and n == number), None)
    if payload is None:
        invalid(
            f"Cell {cell} has no NPC set {number} (inspect_stage_npcs lists the sets that can be copied)."
        )
    found = _records(payload)
    chosen = next((r for r in found if r["record"] == record), None)
    if chosen is None:
        invalid(f"Set {number} of {cell} has no NPC record {record}; it has {[r['record'] for r in found]}.")
    fields = chosen["fields"]
    path = fields["mFSMPath"].value if "mFSMPath" in fields else ""
    scripts = _scripts(raw)
    if not path or path.lower() not in scripts:
        invalid(
            "This record has no script in the master archive. Such an NPC follows its day schedule, and a copy "
            "of one did not appear in game (EL24); inspect_stage_npcs lists the records that can be copied."
        )
    old = [fields[f"mPosition/{a}"].value for a in range(3)]
    cache = {}

    def surface(x, z, near_height):
        try:
            heights = ground_heights(config, 100, x, z, cache, overrides)["heights"]
        except (ToolFailure, ValueError):
            heights = []
        if not heights:
            return None
        return max(heights) if near_height is None else min(heights, key=lambda h: abs(h - near_height))

    ground = surface(at[0], at[1], None)
    if ground is None:
        invalid(
            f"({at[0]:.0f}, {at[1]:.0f}) is not over shipped ground. The game creates an NPC only over a cell it "
            "shipped with (EL26); a rebuilt scenery cell counts."
        )
    new = [float(at[0]), ground + 2.0, float(at[1])]
    shift = [new[a] - old[a] for a in range(3)]
    # the layout: the chosen record alone, at the new place
    while True:
        others = [r for r in _records(payload) if r["index"] != chosen["index"]]
        if not others:
            break
        payload = apply_operation(payload, {"op": "remove_record", "record": others[0]["record"]})
    only = _records(payload)
    if len(only) != 1:
        raise ToolFailure("asset_invalid", "The source layout holds records of other kinds beside its NPCs.")
    rec = only[0]["record"]
    payload = patch_positions(
        payload,
        [{"path": f"$/{rec}/mPosition/{a}", "expected": old[a], "value": new[a]} for a in range(3)],
    )
    # the script: a copy under a new name of the same length, its near places moved along
    script_row = scripts[path.lower()]
    script = bytearray(unpack_entry(raw, script_row))
    moved, far = [], []
    for _stem, place, offsets in script_places(bytes(script)):
        distance = math.hypot(place[0] - old[0], place[2] - old[2])
        if distance <= NEAR and abs(place[1] - old[1]) <= 2000.0:
            x, z = place[0] + shift[0], place[2] + shift[2]
            height = surface(x, z, new[1])
            y = place[1] + shift[1] if height is None else height + (place[1] - old[1]) + 2.0
            for axis, value in enumerate((x, y, z)):
                struct.pack_into("<f", script, offsets[axis], value)
            moved.append({"was": [round(v, 1) for v in place], "now": [round(v, 1) for v in (x, y, z)]})
        elif distance > NEAR:
            far.append([round(v, 1) for v in place])
    xfs_fields(bytes(script))
    new_path = path
    if moved:
        new_path = _same_length_name(path, {row["name"].lower() for row in rows})
        out = bytearray(payload)
        field = next(f for f in parse(payload)[1] if f.path == f"$/{rec}/mFSMPath")
        start = payload.find(path.encode("ascii"), field.offset, field.offset + field.size + 8)
        if start < 0:
            raise ToolFailure("asset_invalid", "The record's script name is not stored where it was read.")
        out[start : start + len(path)] = new_path.encode("ascii")
        payload = bytes(out)
    out = bytearray(payload)
    by_path = {f.path: f for f in parse(payload)[1]}
    if npc is not None:
        field = by_path[f"$/{rec}/mNpcId"]
        if field.size != 4:
            raise ToolFailure("asset_invalid", "The NPC id is not a 32-bit value in this layout.")
        struct.pack_into("<i", out, field.offset, npc)
    payload = bytes(out)
    again = {f.path: f.value for f in parse(payload)[1]}
    if again[f"$/{rec}/mFSMPath"] != new_path or again[f"$/{rec}/mNpcId"] != (
        npc if npc is not None else fields["mNpcId"].value
    ):
        raise ToolFailure("asset_invalid", "The copied record did not read back as written.")
    # the group: a clone of the source group under a free number, listing the stage-wide layout
    group_row = next(
        (r for r in rows if r["type_hash"] == GPL_TYPE and tail_of(r["name"]) == "st100_n"), None
    )
    if group_row is None:
        raise ToolFailure("asset_invalid", "The master archive has no NPC group list.")
    gpl = unpack_entry(raw, group_row)
    numbers = group_numbers(gpl)
    if number not in numbers:
        raise ToolFailure("asset_invalid", f"NPC set {number} has no group.")
    _gmeta, gfields = group_fields(gpl)
    slots = sum(1 for f in gfields if f.name == "mGroupList")
    stage_sets = {
        int(m.group(3)): r
        for r in rows
        if r["type_hash"] == LOT_TYPE and (m := NPC_SET.fullmatch(tail_of(r["name"]))) and m.group(1) == "00"
    }
    taken = numbers | set(stage_sets) | taken_set_numbers(config)["n"]
    free = [n for n in range(min(slots, 512)) if n not in taken]
    if not free:
        raise ToolFailure("asset_conflict", "The NPC group list has no free slot left.")
    new_number = free[0]
    new_gpl, clone = clone_group(
        gpl, number, new_number, [(100, 0, 0)], tuple(shift), any_hour=bool(any_hour)
    )
    gmeta, gfields = group_fields(new_gpl)
    by_group = {f.path: f for f in gfields}
    last = gmeta["groups"] - 1
    conditions, cleared = {}, []
    out = bytearray(new_gpl)
    for key in LOAD_CONDITIONS:
        field = by_group.get(f"$/groups/{last}/{key}")
        if field is not None and field.value:
            if always:
                out[field.offset : field.offset + field.size] = bytes(field.size)
                cleared.append(key)
            else:
                conditions[key] = field.value
    new_gpl = bytes(out)
    group_fields(new_gpl)
    if not stage_sets:
        raise ToolFailure(
            "asset_invalid", "The master archive has no stage-wide NPC set to name the copy after."
        )
    anchor = max(stage_sets.values(), key=lambda row: row["index"])
    name = re.sub(r"_n\d+$", f"_n{new_number:02d}", anchor["name"])
    entries = []
    for row in rows:
        if row is group_row:
            entries.append((row["name"], row["type_hash"], new_gpl, row["quality"]))
        else:
            entries.append(
                (row["name"], row["type_hash"], unpack_entry(raw, row), row["quality"], packed_of(raw, row))
            )
        if row is anchor:
            entries.append((name, LOT_TYPE, payload, row["quality"]))
        if row["index"] == script_row["index"] and moved:
            entries.append((new_path, FSM_TYPE, bytes(script), row["quality"]))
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
    if far:
        warnings.append(
            f"The script also names {len(far)} place(s) more than {NEAR:.0f} units from the record, left where "
            f"they are (first {far[0]}); the NPC may walk off towards them."
        )
    if conditions:
        warnings.append(
            "The copy keeps the source group's conditions ("
            + ", ".join(f"{k} {v}" for k, v in conditions.items())
            + "); it appears only while they hold."
        )
    if npc is not None and npc != fields["mNpcId"].value:
        warnings.append(
            "Not every NPC id appears under another NPC's script: 324 did under guard 323's, 900 did not (EL25)."
        )
    return {
        "source": {"cell": cell, "set": number, "record": record, "npc": fields["mNpcId"].value},
        "npc": npc if npc is not None else fields["mNpcId"].value,
        "set": new_number,
        "layout": name,
        "position": [round(v, 1) for v in new],
        "script": {
            "source": path,
            "copy": new_path if moved else None,
            "places_moved": moved[:16],
            "places_left": len(far),
        },
        "conditions_cleared": cleared,
        "any_hour": bool(any_hour),
        "shape_values_moved": clone["shape_values_moved"],
        "free_numbers_left": len(free) - 1,
        "archives": [
            {
                "target": target,
                "repacked_archive_id": blob["artifact_id"],
                "continued_from": base_id if target in bases else None,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        ],
        "warnings": warnings,
        "verified": VERIFIED,
        "apply_with": "Record the archive as a trial candidate (--target <target> --asset <repacked_archive_id>).",
    }
