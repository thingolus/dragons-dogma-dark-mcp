"""Chests, pickups and other shipped objects placed in the open world. MIT, Thingolus.

The open world's objects are records in the `p` layouts of a cell's detail archive: an object
name (om####), a place, an angle, and either an item-set table (a chest's or gather spot's
random contents) or one item number. A new object is a copy of a shipped record of that
object with its place and contents changed, appended to a `p` layout that the game loads
without conditions; the object's model, collision, sound and effect entries are added to the
archive when it lacks them. Nothing new is modelled here: only objects the game ships.
"""

import hashlib
import math
import re
import struct

from .common import ToolFailure

KINDS = {"chest": "om7585", "large_chest": "om7590", "pickup": "om10745"}
MAX_PLACEABLES = 16
FORMAT = "ddda_placeables_v1"
DETAIL_ROOT = "nativePC/rom/stage/stage100/split_sub"
VERIFIED = (
    "In game (CH1, 13 December 2026): a chest (om7585, item-set table 1334) added on the west bridge of the "
    "capital stood there, opened and gave an item from that table. In game (CH4): a chest, a large chest, a "
    "crate and a pickup stood on new land 51m60n, written to the static layout of the cell beside it, and "
    "the pickup was taken. Not working (CH2, CH3): objects in a layout of a cell diagonal to the new land, "
    "and in a new placeable layout listed in a group, did not appear."
)
_DONORS: dict = {}  # (game folder, object) -> (archive path, entry name, record number)
_SHIPPED: dict = {}  # game folder -> {object: {"tables": set, "items": set, "count": n}}


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _number(value, low, high, what):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        invalid(f"{what} is a number from {low:g} to {high:g}.")
    return float(value)


def placeable_options(spec):
    """Check one object: {kind or object, at [x, z], turn, height, lift, table or item}.

    kind is "chest", "large_chest" or "pickup" (an item lying on the ground); object names any
    shipped open-world object instead ("om7585"). table is an item-set table number that a
    shipped object of that kind uses; item is one item number. Without either the copy keeps
    the contents of the shipped record it was made from.
    """
    allowed = {"kind", "object", "at", "turn", "height", "lift", "table", "item"}
    if not isinstance(spec, dict) or set(spec) - allowed:
        invalid("An object is {kind or object, at, turn, height, lift, table or item}.")
    if (spec.get("kind") is None) == (spec.get("object") is None):
        invalid(
            f"Give kind (one of {', '.join(KINDS)}) or object (a shipped object such as om7585), not both."
        )
    if spec.get("kind") is not None and spec["kind"] not in KINDS:
        invalid(f"The kinds are: {', '.join(KINDS)}.")
    name = KINDS[spec["kind"]] if spec.get("kind") else spec["object"]
    if not isinstance(name, str) or re.fullmatch(r"om\d{4,5}", name) is None:
        invalid("object is a shipped object's name: om and four or five digits.")
    at = spec.get("at")
    if not isinstance(at, (list, tuple)) or len(at) != 2:
        invalid("at is [x, z] in world units.")
    if spec.get("table") is not None and spec.get("item") is not None:
        invalid("Give table or item, not both.")
    for key in ("table", "item"):
        if spec.get(key) is not None and (type(spec[key]) is not int or not 0 <= spec[key] <= 32767):
            invalid(f"{key} is a whole number from 0 to 32,767.")
    return {
        "kind": spec.get("kind"),
        "object": name,
        "at": [_number(at[0], -1e6, 1e6, "x"), _number(at[1], -1e6, 1e6, "z")],
        "turn": _number(spec.get("turn", 0.0), -7.0, 7.0, "turn"),
        "height": None if spec.get("height") is None else _number(spec["height"], -1e6, 1e6, "height"),
        "lift": _number(spec.get("lift", 0.0), -5000.0, 60000.0, "lift"),
        "table": spec.get("table"),
        "item": spec.get("item"),
    }


def _detail_archives(config):
    root = config.game / DETAIL_ROOT
    return sorted(root.glob("m*/n*/st100_*_sub.arc")) if root.is_dir() else []


def _p_layouts(raw):
    """(row, set number) of each placeable layout entry of a detail archive."""
    from .assets import arc_table
    from .new_cells import LOT_TYPE

    out = []
    for row in arc_table(raw):
        match = (
            re.search(r"st100_\d{2}m\d{2}n_p(\d+)$", row["name"]) if row["type_hash"] == LOT_TYPE else None
        )
        if match:
            out.append((row, int(match.group(1))))
    return out


def shipped_objects(config):
    """Every object the open world's placeable layouts ship: {object: {count, tables, items}}."""
    from .assets import unpack_entry
    from .stage_layout import record_table

    key = str(config.game)
    if key in _SHIPPED:
        return _SHIPPED[key]
    found = {}
    for path in _detail_archives(config):
        raw = path.read_bytes()
        for row, _set in _p_layouts(raw):
            try:
                _meta, fields, rows = record_table(unpack_entry(raw, row))
            except ToolFailure:
                continue
            values = {f.path: f.value for f in fields}
            for record in rows:
                i = record["record"]
                name = values.get(f"$/{i}/mName")
                if record["type"] != 48 or not isinstance(name, str):
                    continue
                entry = found.setdefault(name, {"count": 0, "tables": set(), "items": set()})
                entry["count"] += 1
                _DONORS.setdefault((key, name), (path, row["name"], i))
                for field, kept in (("mSetTableID", "tables"), ("mSetItemNo", "items")):
                    value = values.get(f"$/{i}/{field}")
                    if isinstance(value, int) and value >= 0:
                        entry[kept].add(value)
    _SHIPPED[key] = found
    return found


def listing(config):
    """The objects that can be placed, most used first, with the contents shipped copies carry."""
    found = shipped_objects(config)
    rows = [
        {
            "object": name,
            "kind": next((k for k, v in KINDS.items() if v == name), None),
            "shipped": entry["count"],
            "tables": sorted(entry["tables"])[:64],
            "items": sorted(entry["items"])[:64],
        }
        for name, entry in sorted(found.items(), key=lambda kv: (-kv[1]["count"], kv[0]))
    ]
    return {
        "kinds": dict(KINDS),
        "objects": rows[:200],
        "total": len(rows),
        "note": "tables are item-set table numbers and items are item numbers that shipped copies of "
        "the object carry (the first 64 of each). An object with tables holds random contents from that "
        "table; one with items holds that one item.",
    }


def _unconditional_sets(stage_raw):
    """Placeable set numbers per cell whose group loads with no scenario, flag, time or area condition."""
    from .assets import arc_table, unpack_entry
    from .gpl import group_fields
    from .new_cells import GPL_TYPE, tail_of

    row = next(
        (r for r in arc_table(stage_raw) if r["type_hash"] == GPL_TYPE and tail_of(r["name"]) == "st100_p"),
        None,
    )
    if row is None:
        return set(), set()
    _meta, fields = group_fields(unpack_entry(stage_raw, row))
    groups = {}
    for field in fields:
        parts = field.path.split("/")
        if len(parts) >= 4 and parts[1] == "groups":
            groups.setdefault(parts[2], {})["/".join(parts[3:])] = field.value
    conditions = (
        "mLoadCondition.mScenario", "mLoadCondition.mLotFlag", "mLoadCondition.mLotFlag2",
        "mSetCondition.mTime", "mSetCondition.mTimeKA", "mSetCondition.mAreaHit", "mSetCondition.mFsm",
        "mSetCondition.mRequest", "mSetCondition.mChArea", "mSetCondition.mSimpleEv",
        "mDeleteCondition.mLotFlag", "mDeleteCondition.mScenario", "mDeleteCondition.mTime",
        "mAppearBgn", "mAppearEnd", "ownedItem",
    )  # fmt: skip
    free, numbers = set(), set()
    for values in groups.values():
        if any(values.get(name) for name in conditions) or any(
            key.startswith(("mAreaHitShapeList", "mLifeAreaArray", "mKillAreaList")) for key in values
        ):
            continue
        numbers.add(values["bits"] & 0x1FF)
        index = 0
        while f"mLayoutIDArray/{index}/mGroup" in values:
            if values.get(f"mLayoutIDArray/{index}/mLayoutID") == 100:
                free.add(
                    (
                        values[f"mLayoutIDArray/{index}/mGroup"],
                        values[f"mLayoutIDArray/{index}/mSplitZ"],
                        values[f"mLayoutIDArray/{index}/mSplitX"],
                    )
                )
            index += 1
    return free, numbers  # (set number, m, n) listed; numbers of the groups


def _donor(config, name):
    """(record bytes, {field: (offset in record, storage)}, donor archive bytes) of a shipped copy."""
    from .assets import arc_table, unpack_entry
    from .stage_layout import record_table

    found = shipped_objects(config)
    if name not in found:
        invalid(f"The open world ships no object {name}; list_placeable_objects names those it does.")
    path, entry, number = _DONORS[(str(config.game), name)]
    raw = path.read_bytes()
    row = next(r for r in arc_table(raw) if r["name"] == entry)
    payload = unpack_entry(raw, row)
    _meta, fields, rows = record_table(payload)
    record = rows[number]
    offsets = {}
    for field in fields:
        if field.path.startswith(f"$/{number}/"):
            storage = field.storage or {("float", 4): "f", ("int", 1): "b", ("int", 2): "h"}.get(
                ("float" if isinstance(field.value, float) else "int", field.size), "i"
            )
            offsets[field.path.split("/", 2)[2]] = (field.offset - record["start"], storage)
    needed = (
        "index",
        "mSetTableID",
        "mSetItemNo",
        "mSetID",
        "mPosition/0",
        "mPosition/1",
        "mPosition/2",
        "mAngle/1",
    )
    if any(key not in offsets for key in needed):
        raise ToolFailure("asset_unsupported", f"The shipped record of {name} lacks a field this tool sets.")
    return payload[record["start"] : record["end"]], offsets, raw, payload[: rows[0]["start"]]


def _resources(raw, name):
    """Archive entries that belong to an object: its folders, sound, effects and object file."""
    from .assets import arc_table

    tail = re.compile(rf"(^|[\\_]){name}($|[\\_])", re.IGNORECASE)
    return [row for row in arc_table(raw) if tail.search(row["name"])]


def add_placeables(assets, config, objects, base_archives=(), base_limit=16):
    """Place copies of shipped objects (chests, pickups, any om) in the open world; private archives only.

    objects is a list of placeable_options specs. Each record goes into the detail archive of the
    nearest cell that holds layouts (the cell it stands in, or one beside it for new land and
    scenery cells): into a placeable layout whose group loads without conditions, else into the
    cell's static layout. Without height the object stands on the highest ground at its place.
    """
    from .assets import arc_table, unpack_entry
    from .new_cells import (
        FAR_TERRAIN_ARCHIVE,
        LOT_TYPE,
        build_archive,
        cell_sub_target,
        packed_of,
        tail_of,
    )
    from .stage_check import candidate_bases, validate
    from .stage_layout import record_table
    from .stage_scene import ground_heights

    config.require_development()
    if not isinstance(objects, list) or not 1 <= len(objects) <= MAX_PLACEABLES:
        invalid(f"objects is a list of 1-{MAX_PLACEABLES} objects.")
    items = [placeable_options(spec) for spec in objects]
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    stage_raw = overrides.get(FAR_TERRAIN_ARCHIVE)
    if stage_raw is None:
        stage_raw = (config.game / FAR_TERRAIN_ARCHIVE).read_bytes()
    free, open_sets = _unconditional_sets(stage_raw)
    register = set()  # (set number, n, m) to list in the placeable groups
    shipped = shipped_objects(config)
    cache, warnings, rows = {}, [], []
    work = {}  # target -> {"raw", "base", "merged": {entry index: bytes}, "added": [entries]}
    for options in items:
        name, (x, z) = options["object"], options["at"]
        record, offsets, donor_raw, donor_head = _donor(config, name)
        known = shipped[name]
        if options["table"] is not None and options["table"] not in known["tables"]:
            invalid(
                f"No shipped {name} uses item-set table {options['table']}. "
                + (
                    f"Shipped copies use: {', '.join(str(t) for t in sorted(known['tables'])[:40])}."
                    if known["tables"]
                    else "Shipped copies hold one item each; give item."
                )
            )
        if options["item"] is not None and not known["items"]:
            warnings.append(
                f"No shipped {name} holds a single item, so whether it gives item {options['item']} "
                "is not known; a pickup does."
            )
        heights = ground_heights(config, 100, x, z, cache, overrides)["heights"]
        if options["height"] is None and not heights:
            invalid(f"No ground was found at {x:g}, {z:g}; give a height.")
        y = (options["height"] if options["height"] is not None else max(heights)) + options["lift"]
        m, n = 50 + math.floor(z / 10000.0), 50 + math.floor(x / 10000.0)
        around = sorted(
            ((m + a, n + b) for a in (-1, 0, 1) for b in (-1, 0, 1)),
            key=lambda c: (abs(c[0] - m) + abs(c[1] - n), c),
        )
        chosen = None
        for hm, hn in around:
            target = cell_sub_target(hm, hn)
            if not (config.game / target).is_file():
                continue
            if target not in work:
                if target in bases:
                    base_id, raw = bases[target]
                else:
                    base_id = assets.open(target)["artifact_id"]
                    raw = assets.read(base_id, "asset_archive")[1]
                work[target] = {
                    "raw": raw, "base": base_id, "merged": {}, "added": [], "cell": (hm, hn), "new": {},
                }  # fmt: skip
            state = work[target]
            lots = [r for r in arc_table(state["raw"]) if r["type_hash"] == LOT_TYPE]
            if not lots:
                continue  # a detail archive without layouts shows none that are added to it
            layouts = [(row, number) for row, number in _p_layouts(state["raw"]) if (number, hm, hn) in free]
            if layouts:
                # the fullest layout: a cell's everyday objects rather than a set made for one thing
                chosen = (target, max(layouts, key=lambda item: item[0]["size"]))
            elif statics := [r for r in lots if re.search(r"st100_\d{2}m\d{2}n_s\d+$", r["name"])]:
                # no open placeable set here: the cell's static layout, which has no group and
                # always loads
                chosen = (target, (statics[0], None))
            elif state["new"]:
                chosen = (target, (None, next(iter(state["new"]))))
            else:
                held = {number for _row, number in _p_layouts(state["raw"])}
                number = min(open_sets - held, default=None)
                if number is None:
                    continue
                folder = lots[0]["name"][: len(lots[0]["name"]) - len(tail_of(lots[0]["name"]))]
                state["new"][number] = [f"{folder}st100_{hm}m{hn}n_p{number}", None]
                state["quality"] = lots[0]["quality"]
                register.add((number, hn, hm))
                chosen = (target, (None, number))
            break  # the nearest cell that holds layouts: one further away may not be loaded there
        if chosen is None:
            invalid(
                f"Neither cell {m}m{n}n at {x:g}, {z:g} nor any cell beside it has a detail archive with "
                "layouts, so an object placed there would not appear."
            )
        target, (layout_row, set_number) = chosen
        state = work[target]
        if layout_row is None:
            layout_name, payload = state["new"][set_number]
            if payload is None:  # an empty layout with the donor layout's header
                payload = bytearray(donor_head)
                struct.pack_into("<I", payload, 8, 0)
                payload = bytes(payload)
        else:
            layout_name = layout_row["name"]
            payload = state["merged"].get(layout_row["index"]) or unpack_entry(state["raw"], layout_row)
        _meta, _fields, old_rows = record_table(payload) if payload[8:12] != bytes(4) else ({}, [], [])
        identity = max({r["index"] for r in old_rows} | {0}) + 1
        body = bytearray(record)

        def put(field, value, body=body, offsets=offsets):
            offset, storage = offsets[field]
            struct.pack_into("<" + storage, body, offset, value)

        put("index", identity)
        put("mPosition/0", x)
        put("mPosition/1", y)
        put("mPosition/2", z)
        for axis in ("mAngle/0", "mAngle/2"):
            if axis in offsets:
                put(axis, 0.0)
        put("mAngle/1", math.atan2(math.sin(options["turn"]), math.cos(options["turn"])))
        put("mSetID", -1)  # a shipped copy's own identity (a one-time chest's) is not carried over
        if options["table"] is not None:
            put("mSetTableID", options["table"])
            put("mSetItemNo", -1)
        elif options["item"] is not None:
            put("mSetItemNo", options["item"])
            put("mSetTableID", -1)
        for night, day in (("mSetTableIDNight", "mSetTableID"), ("mSetItemNoNight", "mSetItemNo")):
            if night in offsets and (options["table"] is not None or options["item"] is not None):
                put(night, struct.unpack_from("<" + offsets[day][1], body, offsets[day][0])[0])
        out = bytearray(payload) + body
        struct.pack_into("<I", out, 8, len(old_rows) + 1)
        if record_table(bytes(out))[0]["records"] != len(old_rows) + 1:
            raise ToolFailure("asset_invalid", "The layout did not read back as written.")
        if layout_row is None:
            state["new"][set_number][1] = bytes(out)
        else:
            state["merged"][layout_row["index"]] = bytes(out)
        held = {(r["name"].lower(), r["type_hash"]) for r in arc_table(state["raw"])} | {
            (e[0].lower(), e[1]) for e in state["added"]
        }
        brought = 0
        for row in _resources(donor_raw, name):
            if (row["name"].lower(), row["type_hash"]) not in held and row["type_hash"] != LOT_TYPE:
                state["added"].append(
                    (
                        row["name"],
                        row["type_hash"],
                        unpack_entry(donor_raw, row),
                        row["quality"],
                        packed_of(donor_raw, row),
                    )
                )
                brought += 1
        hm, hn = state["cell"]
        rows.append(
            {
                "object": name,
                "kind": options["kind"],
                "at": [x, z],
                "height": round(y, 1),
                "turn": options["turn"],
                "table": options["table"],
                "item": options["item"],
                "cell": f"{m}m{n}n",
                "host": f"{hm}m{hn}n",
                "layout": tail_of(layout_name),
                "new_layout": layout_row is None,
                "set": set_number,
                "record": identity,
                "resources_added": brought,
            }
        )
    changed = {t for t, state in work.items() if state["merged"] or state["new"]}
    if register:
        changed.add(FAR_TERRAIN_ARCHIVE)
    archives = [
        {"target": target, "repacked_archive_id": asset_id}
        for target, (asset_id, _raw) in bases.items()
        if target not in changed
    ]
    if register:
        from .gpl import add_layout_ids
        from .new_cells import GPL_TYPE

        if FAR_TERRAIN_ARCHIVE in bases:
            stage_id = bases[FAR_TERRAIN_ARCHIVE][0]
        else:
            stage_id = assets.open(FAR_TERRAIN_ARCHIVE)["artifact_id"]
        row = next(
            r for r in arc_table(stage_raw) if r["type_hash"] == GPL_TYPE and tail_of(r["name"]) == "st100_p"
        )
        old = unpack_entry(stage_raw, row)
        new, _done = add_layout_ids(old, [(number, 100, hn, hm) for number, hn, hm in sorted(register)])
        blob = assets.blob(new, {"format": "ddda_layout_groups_v1"})
        packed = assets.repack(
            stage_id,
            [
                {
                    "index": row["index"],
                    "artifact_id": blob["artifact_id"],
                    "expected_sha256": hashlib.sha256(old).hexdigest(),
                }
            ],
        )
        archives.append({"target": FAR_TERRAIN_ARCHIVE, "repacked_archive_id": packed["artifact_id"]})
    for target, state in work.items():
        if target not in changed:
            continue
        state["added"] = [
            (name, LOT_TYPE, payload, state["quality"]) for name, payload in state["new"].values()
        ] + state["added"]
        table = arc_table(state["raw"])
        entries = [
            (r["name"], r["type_hash"], state["merged"][r["index"]], r["quality"])
            if r["index"] in state["merged"]
            else (
                r["name"],
                r["type_hash"],
                unpack_entry(state["raw"], r),
                r["quality"],
                packed_of(state["raw"], r),
            )
            for r in table
        ] + state["added"]
        archive = build_archive(entries)
        check = validate(archive, (config.game / target).read_bytes(), cell_local=True)
        meta = assets.read(state["base"], "asset_archive")[0]
        stored = assets.blob(
            archive,
            {
                "format": FORMAT,
                "game_path": target,
                "entries": arc_table(archive),
                "base_id": state["base"],
                "base_sha256": meta["sha256"],
                "changes": [],
            },
            "asset_archive",
        )
        archives.append(
            {
                "target": target,
                "repacked_archive_id": stored["artifact_id"],
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    return {
        "stage": 100,
        "objects": rows,
        "archives": archives,
        "warnings": list(dict.fromkeys(warnings)),
        "verified": VERIFIED,
        "limitations": "A copy of a shipped object record: what the object does (opens, respawns, is "
        "gathered) is the game's. Its layout's group decides when it comes back; in a static layout that is not known. Contents are a shipped "
        "item-set table of that object, or one item number, which the tool does not check against the "
        "item list.",
    }
