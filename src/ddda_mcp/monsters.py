"""Monster creator: a shipped creature reshaped into a named monster, and packs of it placed in the world.

Copyright (c) 2026 Thingolus. MIT.

A monster is one enemy record of a shipped enemy set (its creature, equipment and behaviour) with
its size and strength changed: scale, the five strength ratios, experience and how far it senses.
The definition is a private note (private/monsters/<name>.json). Spawning copies the source set
under a free group number (`stage_enemies.add_stage_enemy_set`), keeps only the chosen record,
repeats it for the pack, writes the monster's values and stands the pack in a ring on shipped ground.

Limits. The creature's model, textures, moves and name shown in the game are the base creature's:
a monster here is a variant, not a new kind. The game's list of creature kinds is not extended.
Only the reviewed writable fields of LOT version 16 are changed.
"""

import json
import math
import re

from .common import ToolFailure
from .stage_enemies import invalid

FORMAT = "ddda_monster_v1"
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
RATIOS = {
    "hp": ("mIsSetHp", "mHpRatio"),
    "attack": ("mIsSetAtkPow", "mAtkPowRatio"),
    "defence": ("mIsSetDefence", "mDefenceRatio"),
    "magic": ("mIsSetMagicPow", "mMagicPowRatio"),
    "magic_defence": ("mIsSetMagicDef", "mMagicDefRatio"),
}
VERIFIED = (
    "In game (12 December 2026, MON1): three goblins of set 25 at scale 2.5 stood west of Gran Soren at "
    "that size, fought the party and paid the set experience. The strength ratios are written as shipped "
    "records carry them (0.1 to 7) but two trials showed no clear effect (MON4, MON6); other creatures are "
    "made the same way but were not tried."
)


def folder(config):
    return config.root / "private" / "monsters"


def _number(value, low, high, what):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        invalid(f"{what} is a number from {low} to {high}.")
    return float(value)


def _source_payload(config, assets, source, cell):
    from .assets import unpack_entry
    from .stage_enemies import _cell_set, _master, _sets

    if type(source) is not int or not 0 <= source <= 511:
        invalid("source is an enemy set number (0-511).")
    if cell is not None:
        return _cell_set(config, cell, source)
    _target, _id, _meta, raw, _bases = _master(config, assets, (), 16)
    _rows, sets, _group = _sets(raw)
    if source not in sets:
        invalid(f"The open world has no stage-wide enemy set {source}; it has {sorted(sets)}.")
    return unpack_entry(raw, sets[source])


def _enemy_records(payload):
    """[{record, type, name, scale, ratios...}] for the enemy records of a layout."""
    from .game_parameters import parse
    from .stage_layout import group_name, record_table

    _meta, _fields, rows = record_table(payload)
    values = {f.path: f.value for f in parse(payload)[1]}
    out = []
    for row in rows:
        i = row["record"]
        if group_name(row["type"]) != "enemy" or f"$/{i}/mPosition/0" not in values:
            continue
        entry = {
            "record": i,
            "type": row["type"],
            "name": values.get(f"$/{i}/mName"),
            "scale": [round(values[f"$/{i}/mScale/{c}"], 3) for c in range(3)],
            "experience": values.get(f"$/{i}/mExperienceOW"),
        }
        for key, (flag, ratio) in RATIOS.items():
            if values.get(f"$/{i}/{flag}"):
                entry[key] = round(values[f"$/{i}/{ratio}"], 3)
        out.append(entry)
    return out


def bases(config, assets, cell=None):
    """The creatures a monster can be made from: every enemy record of the stage-wide sets, or of one cell."""
    from .stage_enemies import stage_enemy_sets

    if cell is not None:
        from .assets import arc_table
        from .new_cells import LOT_TYPE, cell_lot_target, parse_cell, tail_of

        m, n = parse_cell(cell)
        path = config.game / cell_lot_target(m, n)
        if not path.is_file():
            invalid(f"Cell {cell} has no layout archive, so no enemy sets.")
        numbers = sorted(
            int(match.group(1))
            for row in arc_table(path.read_bytes())
            if row["type_hash"] == LOT_TYPE
            and (match := re.fullmatch(rf"st100_{m}m{n}n_e(\d+)", tail_of(row["name"])))
        )
        listed = [{"set": number, "units": [], "conditions": {}} for number in numbers]
    else:
        listed = stage_enemy_sets(config, assets)["sets"]
    out = []
    for row in listed[:64]:
        try:
            records = _enemy_records(_source_payload(config, assets, row["set"], cell))
        except ToolFailure as exc:
            out.append({"set": row["set"], "unreadable": str(exc)[:120]})
            continue
        out.append(
            {
                "set": row["set"],
                "units": row["units"],
                "gated_by": sorted(row["conditions"]),
                "records": records[:12],
                "more_records": max(0, len(records) - 12),
            }
        )
    return {
        "cell": cell,
        "sets": out,
        "note": (
            "A monster takes one record: (source set, record). units are the creature archives the "
            "set's group loads (em#### names); type is the record's class. Sets listed under "
            "gated_by appear only while those conditions hold."
        ),
    }


def create(config, assets, name, source, record=None, cell=None, **changes):
    """Define a monster from one enemy record and save it under private/monsters/."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        invalid("name is 1-40 lowercase letters, digits, - or _.")
    records = _enemy_records(_source_payload(config, assets, source, cell))
    if not records:
        invalid(f"Set {source} has no enemy record.")
    if record is None:
        record = records[0]["record"]
    base = next((r for r in records if r["record"] == record), None)
    if base is None:
        invalid(f"Set {source} has no enemy record {record}; it has {[r['record'] for r in records]}.")
    spec = {"scale": 1.0}
    for key, value in changes.items():
        if value is None:
            continue
        if key == "scale":
            spec[key] = _number(value, 0.2, 6.0, "scale")
        elif key in RATIOS:
            spec[key] = _number(value, 0.05, 50.0, key)
        elif key == "experience":
            if type(value) is not int or not 0 <= value <= 1000000:
                invalid("experience is a whole number from 0 to 1000000.")
            spec[key] = value
        elif key == "sense":
            spec[key] = _number(value, 0.1, 10.0, "sense")
        else:
            invalid(f"Unknown monster property {key}.")
    note = {
        "format": FORMAT,
        "name": name,
        "base": {"set": source, "cell": cell, "record": record, "type": base["type"], "name": base["name"]},
        "changes": spec,
        "native_acceptance": "unverified",
    }
    folder(config).mkdir(parents=True, exist_ok=True)
    path = folder(config) / f"{name}.json"
    path.write_text(json.dumps(note, indent=1), encoding="utf-8")
    return {"monster": name, "saved": str(path.relative_to(config.root)), **note, "verified": VERIFIED}


def load(config, name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        invalid("name is 1-40 lowercase letters, digits, - or _.")
    path = folder(config) / f"{name}.json"
    if not path.is_file():
        invalid(f"No monster named {name}; create_monster makes one.")
    try:
        note = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ToolFailure("asset_invalid", f"Monster {name} is unreadable.") from exc
    if note.get("format") != FORMAT:
        raise ToolFailure("asset_invalid", f"Monster {name} has an unknown format.")
    return note


def listing(config):
    rows = []
    for path in sorted(folder(config).glob("*.json"))[:200]:
        try:
            note = json.loads(path.read_text(encoding="utf-8"))
            rows.append({"monster": note["name"], "base": note["base"], "changes": note["changes"]})
        except (ValueError, KeyError):
            rows.append({"monster": path.stem, "unreadable": True})
    return {"monsters": rows, "total": len(rows)}


def pack_layout(payload, record, changes, count, spacing):
    """Reduce an enemy layout to `count` copies of one record carrying the monster's values, in a ring."""
    import statistics

    from .game_parameters import parse, patch
    from .new_cells import record_positions
    from .stage_layout import apply_operation, record_table

    rows = record_table(payload)[2]
    before = {f.path: f.value for f in parse(payload)[1]}
    points = [p for row in rows for _stem, p in record_positions(before, row["record"])]
    # the pack stands around the middle of the whole source set, so the group's areas, which are
    # moved by the same offset as the records, come to lie over the pack as they lay over the set
    middle = [statistics.median(p[axis] for p in points) for axis in range(3)]
    keep = next((row for row in rows if row["record"] == record), None)
    if keep is None:
        invalid(f"The source set has no record {record}.")
    keep_index = keep["index"]
    for row in sorted(rows, key=lambda r: -r["record"]):
        if row["record"] != record:
            payload = apply_operation(payload, {"op": "remove_record", "record": row["record"]})
    for extra in range(1, count):
        payload = apply_operation(
            payload, {"op": "clone_record", "record": 0, "new_index": keep_index + extra}
        )
    values = {f.path: f.value for f in parse(payload)[1]}
    edits = []

    def put(path, value):
        if path not in values:
            invalid(f"The base record has no {path.rsplit('/', 1)[-1]}.")
        if values[path] != value:
            edits.append({"path": path, "expected": values[path], "value": value})

    for i in range(count):
        base = f"$/{i}/"
        for axis in range(3):
            put(f"{base}mScale/{axis}", values[f"{base}mScale/{axis}"] * changes.get("scale", 1.0))
        for key, (flag, ratio) in RATIOS.items():
            if key in changes:
                put(base + flag, 1)
                put(base + ratio, changes[key])
        if "experience" in changes:
            put(base + "mExperienceOW", changes["experience"])
        if "sense" in changes:
            put(base + "sensorRadiusEnabled", 1)
            put(base + "sensorRadiusRatio", changes["sense"])
        turn = 2 * math.pi * i / count
        reach = spacing / (2 * math.sin(math.pi / count)) if count > 1 else 0.0
        put(f"{base}mPosition/0", middle[0] + reach * math.cos(turn))
        put(f"{base}mPosition/2", middle[2] + reach * math.sin(turn))
    for start in range(0, len(edits), 100):
        payload, _applied = patch(payload, edits[start : start + 100])
    return payload


def spawn(assets, config, name, at, count=1, spacing=300.0, any_hour=True, base_archives=(), base_limit=16):
    """Place a pack of a saved monster at [x, z] on shipped ground, as a private master-archive candidate."""
    from .stage_enemies import add_stage_enemy_set

    note = load(config, name)
    if type(count) is not int or not 1 <= count <= 12:
        invalid("count is 1-12.")
    spacing = _number(spacing, 50.0, 2000.0, "spacing")
    base = note["base"]
    reach = spacing / (2 * math.sin(math.pi / count)) if count > 1 else 0.0
    report = add_stage_enemy_set(
        assets,
        config,
        base["set"],
        at,
        radius=max(50.0, min(5000.0, reach + 1.0)),
        any_hour=any_hour,
        base_archives=base_archives,
        base_limit=base_limit,
        cell=base.get("cell"),
        shape=lambda payload: pack_layout(payload, base["record"], note["changes"], count, spacing),
    )
    report.update(monster=name, count=count, changes=note["changes"], base=base, verified=VERIFIED, stage=100)
    report["warnings"] = [w for w in report["warnings"] if "drawn in" not in w]
    if base.get("cell"):
        report["warnings"].append(
            "The base is a cell's own enemy set. Packs made from two such sets (a cyclops of 47m53n, wolves "
            "of 50m43n) did not appear west of Gran Soren in three trials (MON7 to MON9); only the "
            "stage-wide set 25 has been seen working."
        )
    return report
