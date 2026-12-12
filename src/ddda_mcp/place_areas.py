"""Typed reads and edits of a stage's place areas (rStagePlaceName, .spn).

Copyright (c) 2026 Thingolus. MIT.

Twenty-three stages ship one file `scr\\stNNN\\etc\\stNNN` of this type in
their master archive. After a 12-byte header (`spn\\0`, version 0x30, record
count) each 30-byte record holds a position, a radius, an index into the
277 place names of `map_placelist_<language>`, two 16-bit words and two
angles in degrees. Read from local byte analysis of the shipped files:

- the name index is always inside the name list (208 of 208 records);
- the second word is 0xFFFF in 185 records and a small number otherwise
  (165 on the fifteen Chamber names of stage 601, 168 on the Portcrystal
  records); its meaning is not known;
- the third word is the name index plus 681 in 139 of 145 names that use
  one value, 0xFFFF in some records; its meaning is not known;
- the first angle lies in -180..180 and the second in 90..360, which looks
  like a facing and an arc, but neither is established.

Edits change position, radius, name and angles of existing records, copy a
record to a new position, or remove one. Unknown words are kept; when a
record's third word follows the name-plus-681 pattern, a name change keeps
that pattern and says so. What the game does with a record (show the name
on entering the area, mark the map) has not been observed.
"""

import math
import struct
import zlib

from .common import ToolFailure

SPN_TYPE = 0x02373BA7
MAGIC = b"spn\0"
VERSION = 0x30
RECORD = struct.Struct("<4f3H2f")
NAME_COUNT = 277
MESSAGE_OFFSET = 681
MAX_RECORDS = 512
LIMITS = (
    "Position, radius, name and the two angles are typed; the second and third 16-bit words are "
    "kept (their meaning is not known). The angles look like a facing and an arc but are not "
    "established. What the game does with a record has not been observed. Stages without a "
    "place-area file (the Rift among them) cannot get one from this tool."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def _f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def parse_spn(raw):
    """Records of a place-area file as dicts; refuses anything but the observed layout."""
    if len(raw) < 12 or raw[:4] != MAGIC:
        raise ToolFailure("place_areas_unsupported", "Expected an spn place-area file.")
    version, count = struct.unpack_from("<II", raw, 4)
    if version != VERSION or count > MAX_RECORDS or len(raw) != 12 + RECORD.size * count:
        raise ToolFailure(
            "place_areas_unsupported", "Place-area version, count or size is not the observed layout."
        )
    records = []
    for number in range(count):
        x, y, z, radius, name, flag, message, angle, arc = RECORD.unpack_from(raw, 12 + RECORD.size * number)
        if not all(math.isfinite(v) for v in (x, y, z, radius, angle, arc)):
            raise ToolFailure("place_areas_invalid", "A place-area record holds a nonfinite value.")
        records.append(
            {
                "record": number,
                "position": [x, y, z],
                "radius": radius,
                "name": name,
                "flag_word": flag,
                "message_word": message,
                "angle": angle,
                "arc": arc,
            }
        )
    return records


def build_spn(records):
    out = bytearray(MAGIC + struct.pack("<II", VERSION, len(records)))
    for row in records:
        out += RECORD.pack(
            *row["position"],
            row["radius"],
            row["name"],
            row["flag_word"],
            row["message_word"],
            row["angle"],
            row["arc"],
        )
    if parse_spn(bytes(out)) != [{**row, "record": n} for n, row in enumerate(records)]:
        raise ToolFailure("place_areas_invalid", "Place areas did not read back as written.")
    return bytes(out)


def place_names(config):
    """The English place-name list, or None when the shipped table cannot be read."""
    from .assets import gmd_layout
    from .stage_scene import iter_arc

    path = config.game / "nativePC" / "rom" / "bbsrpg_core.arc"
    if not path.is_file():
        return None
    raw = path.read_bytes()
    for _entry, name, kind, offset, packed, _size in iter_arc(raw):
        if kind == 0x242BB29A and name.endswith("map_placelist_eng"):
            try:
                return gmd_layout(zlib.decompress(raw[offset : offset + packed]))[1]
            except (ToolFailure, zlib.error):
                return None
    return None


def stage_place_areas(config, stage, overrides=None):
    """The place-area files of a stage's master archives: [(archive, entry, entry_name, records)]."""
    from .stage_scene import iter_arc, stage_archive_rows

    overrides = overrides or {}
    files = []
    for path, row in stage_archive_rows(config, stage):
        if row["layer"] != "master":
            continue
        relative = path.relative_to(config.game).as_posix()
        raw = overrides[relative] if relative in overrides else path.read_bytes()
        for entry, name, kind, offset, packed, size in iter_arc(raw):
            if kind != SPN_TYPE or size > 12 + RECORD.size * MAX_RECORDS:
                continue
            try:
                records = parse_spn(zlib.decompress(raw[offset : offset + packed]))
            except zlib.error as exc:
                raise ToolFailure("place_areas_invalid", "A place-area entry does not decompress.") from exc
            files.append((relative, entry, name, records))
    return files


def describe(config, stage, overrides=None):
    names = place_names(config)
    files = stage_place_areas(config, stage, overrides)
    out = []
    for archive, entry, entry_name, records in files:
        for row in records:
            out.append(
                {
                    "archive": archive,
                    "entry": entry,
                    "entry_name": entry_name,
                    **row,
                    "name_text": names[row["name"]] if names and row["name"] < len(names) else None,
                    "message_word_follows_name": row["message_word"] == row["name"] + MESSAGE_OFFSET,
                }
            )
    return {
        "stage": stage,
        "files": len(files),
        "areas": out,
        "names_source": "map_placelist_eng in bbsrpg_core.arc" if names else None,
        "limitations": LIMITS,
        "native_acceptance": "unverified",
    }


def _number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        invalid(f"{label} must be a finite number.")
    if not low <= value <= high:
        invalid(f"{label} must be between {low} and {high}.")
    return _f32(float(value))


def _position(value, label):
    if not (isinstance(value, list) and len(value) == 3):
        invalid(f"{label} is [x, y, z].")
    return [_number(c, -1e7, 1e7, label) for c in value]


def _rename(row, name, names, notes):
    if isinstance(name, bool) or not isinstance(name, int) or not 0 <= name < NAME_COUNT:
        invalid(f"name is an index into the {NAME_COUNT} place names.")
    if names is not None and (name >= len(names) or not names[name].strip()):
        invalid(f"Place name {name} is blank or missing in the shipped list.")
    if row["message_word"] == row["name"] + MESSAGE_OFFSET:
        row["message_word"] = name + MESSAGE_OFFSET
        notes.append("message_word kept at name + 681")
    elif row["name"] != name:
        notes.append("message_word kept as it was (it did not follow name + 681)")
    row["name"] = name


def apply_operations(records, operations, names=None):
    """Apply set / add / remove operations in order; returns (records, changes)."""
    rows = [dict(row) for row in records]
    changes = []
    for operation in operations:
        op = operation.get("op")
        if op not in {"set", "add", "remove"}:
            invalid("Each operation is set, add or remove.")
        number = operation.get("record")
        if isinstance(number, bool) or not isinstance(number, int) or not 0 <= number < len(rows):
            invalid(f"Record {number} does not exist (the file has {len(rows)} records at this point).")
        row = rows[number]
        expected = _position(operation.get("expected_position"), "expected_position")
        if expected != [_f32(c) for c in row["position"]]:
            raise ToolFailure("parameter_conflict", f"Place area {number} is not at the expected position.")
        notes = []
        if op == "remove":
            if len(rows) == 1:
                invalid("The last place area of a file cannot be removed.")
            del rows[number]
            changes.append({"op": "remove", "record": number, "before": row})
            continue
        new = dict(row) if op == "add" else row
        before = dict(row)
        if operation.get("position") is not None:
            new["position"] = _position(operation["position"], "position")
        elif op == "add":
            invalid("add needs a position for the new record.")
        if operation.get("radius") is not None:
            new["radius"] = _number(operation["radius"], 1.0, 1e6, "radius")
        if operation.get("angle") is not None:
            new["angle"] = _number(operation["angle"], -180.0, 180.0, "angle")
        if operation.get("arc") is not None:
            new["arc"] = _number(operation["arc"], 0.0, 360.0, "arc")
        if operation.get("name") is not None:
            _rename(new, operation["name"], names, notes)
        if op == "add":
            if len(rows) >= MAX_RECORDS:
                invalid(f"A place-area file holds at most {MAX_RECORDS} records here.")
            rows.append(new)
            changes.append(
                {
                    "op": "add",
                    "record": len(rows) - 1,
                    "copied_from": number,
                    "after": dict(new),
                    "notes": notes,
                }
            )
        else:
            if new == before:
                invalid(f"Place area {number} would not change.")
            changes.append(
                {"op": "set", "record": number, "before": before, "after": dict(new), "notes": notes}
            )
    return rows, changes


def edit_place_areas(assets, config, stage, operations, base_archives=(), names=None):
    """Edit the place areas of a stage. Returns a private repacked archive; nothing is deployed."""
    from .assets import arc_table
    from .stage_check import candidate_bases, validate

    if not isinstance(operations, list) or not 1 <= len(operations) <= 64:
        invalid("Give 1-64 place-area operations.")
    bases = candidate_bases(config, assets, list(base_archives))
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    files = stage_place_areas(config, stage, overrides)
    if not files:
        raise ToolFailure(
            "place_areas_missing", f"Stage {stage} has no place-area file in its master archives."
        )
    if len(files) > 1:
        raise ToolFailure("place_areas_unsupported", f"Stage {stage} has more than one place-area file.")
    target, entry, entry_name, records = files[0]
    names = place_names(config) if names is None else names  # name_place passes the edited list
    rows, changes = apply_operations(records, operations, names)
    payload = build_spn(rows)
    installed = (config.game / target).read_bytes()
    if target in bases:
        opened, base = {"artifact_id": bases[target][0]}, bases[target][1]
    else:
        opened, base = assets.open(target), installed
    row = {r["index"]: r for r in arc_table(base)}.get(entry)
    if row is None or row["name"] != entry_name:
        invalid("The place-area file moved inside its archive; read the stage again.")
    extracted = assets.extract(opened["artifact_id"], entry)
    blob = assets.blob(payload, {"format": "ddda_place_areas_v1", "source_entry": extracted["artifact_id"]})
    repacked = assets.repack(
        opened["artifact_id"],
        [
            {
                "index": entry,
                "artifact_id": blob["artifact_id"],
                "expected_sha256": extracted["content_sha256"],
            }
        ],
    )
    _, raw = assets.read(repacked["artifact_id"], "asset_archive")
    check = validate(raw, installed)
    for change in changes:
        for side in ("before", "after"):
            if side in change and names:
                number = change[side]["name"]
                change[side] = {**change[side], "name_text": names[number] if number < len(names) else None}
    return {
        "stage": stage,
        "entry_name": entry_name,
        "records": [len(records), len(rows)],
        "changes": changes,
        "archives": [
            {
                "target": target,
                "repacked_archive_id": repacked["artifact_id"],
                "continued_from": bases[target][0] if target in bases else None,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        ],
        "next_step": "Check with scripts/stage_profile.py check --target <target> --asset <repacked_archive_id>.",
        "limitations": LIMITS,
        "native_acceptance": "unverified",
    }


NAME_TABLES = ("nativePC/rom/bbs_rpg.arc", "nativePC/rom/bbsrpg_core.arc")
GMD_TYPE = 0x242BB29A


def blank_place_names(config):
    """Indexes of place names whose English text is blank: slots no place area can be using."""
    names = place_names(config) or []
    return [i for i, text in enumerate(names) if not text.strip()]


def _check_texts(text, texts):
    if not isinstance(text, str) or not text.strip() or len(text) > 60 or "\0" in text:
        invalid("Give a place name of 1-60 characters.")
    if texts is not None and (
        not isinstance(texts, dict)
        or not all(
            isinstance(k, str) and isinstance(v, str) and v.strip() and len(v) <= 60 and "\0" not in v
            for k, v in texts.items()
        )
    ):
        invalid("texts maps a language code (eng, fre, ger, ...) to its name.")


def _name_tables(assets, config, bases, texts):
    """{target: (archive id, bytes, [(row, language)])} of the archives' place-name tables."""
    from .assets import arc_table

    tables = {}  # target -> (archive id, raw, [(row, language, strings)])
    for target in NAME_TABLES:
        if target in bases:
            archive_id, raw = bases[target]
        elif (config.game / target).is_file():
            archive_id = assets.open(target)["artifact_id"]
            raw = assets.read(archive_id, "asset_archive")[1]
        else:
            continue
        rows = []
        for row in arc_table(raw):
            if row["type_hash"] == GMD_TYPE and "map_placelist_" in row["name"]:
                rows.append((row, row["name"].rsplit("_", 1)[-1]))
        if rows:
            tables[target] = (archive_id, raw, rows)
    if not tables:
        raise ToolFailure("place_names_missing", "No place-name table was found.")
    languages = {language for _id, _raw, rows in tables.values() for _row, language in rows}
    if texts and set(texts) - languages:
        invalid(
            f"texts has languages the tables do not: {sorted(set(texts) - languages)}; they have {sorted(languages)}."
        )
    return tables


def _write_names(assets, config, tables, bases, slot, text, texts):
    """Write a name into slot `slot` of every table, in the archives and the packed message file."""
    from .assets import gmd_layout
    from .stage_check import validate

    archives, written = [], {}
    for target, (archive_id, _raw, rows) in tables.items():
        replacements = []
        for row, language in rows:
            entry = assets.extract(archive_id, row["index"])
            _meta, data = assets.read(entry["artifact_id"], "asset_blob")
            strings = gmd_layout(data)[1]
            if slot >= len(strings):
                invalid(f"The {language} place-name table has no slot {slot}.")
            value = (texts or {}).get(language, text)
            changed = assets.edit_text(
                entry["artifact_id"], [{"index": slot, "expected": strings[slot], "text": value}]
            )
            replacements.append(
                {
                    "index": row["index"],
                    "artifact_id": changed["artifact_id"],
                    "expected_sha256": entry["content_sha256"],
                }
            )
            written[language] = value
        packed = assets.repack(archive_id, replacements)
        _meta, packed_raw = assets.read(packed["artifact_id"], "asset_archive")
        installed = (config.game / target).read_bytes()
        check = validate(packed_raw, installed)
        archives.append(
            {
                "target": target,
                "repacked_archive_id": packed["artifact_id"],
                "continued_from": archive_id if target in bases else None,
                "verdict": check["verdict"],
                "new_findings": [f for f in check["findings"] if not f.get("pre_existing")][:10],
            }
        )
    # The banner shown on entering the area takes its text from the packed message file.
    from .message_pack import MESSAGE_PACK, write_place_name

    before = {}
    for archive_id, _raw, rows in tables.values():
        for row, language in rows:
            entry = assets.extract(archive_id, row["index"])
            before.setdefault(language, gmd_layout(assets.read(entry["artifact_id"], "asset_blob")[1])[1])
    pack = write_place_name(assets, config, slot, texts or {}, text, before, bases.get(MESSAGE_PACK))
    if pack:
        archives.append(pack)
    return archives, written


def rename_place(assets, config, slot, text, texts=None, base_archives=()):
    """Change the text of a place name the game ships.

    The new text goes into slot `slot` of every language's table (texts sets single languages),
    in both archives and in the packed message file, which is where the banner reads it. Blank
    slots are refused: a new name needs a place area too (name_place). Returns the candidates.
    """
    from .assets import gmd_layout
    from .stage_check import candidate_bases

    _check_texts(text, texts)
    if isinstance(slot, bool) or not isinstance(slot, int) or slot < 0:
        invalid("slot is a place-name index.")
    bases = candidate_bases(config, assets, list(base_archives), 64)
    tables = _name_tables(assets, config, bases, texts)
    before = {}
    for archive_id, _raw, rows in tables.values():
        for row, language in rows:
            entry = assets.extract(archive_id, row["index"])
            strings = gmd_layout(assets.read(entry["artifact_id"], "asset_blob")[1])[1]
            if slot >= len(strings):
                invalid(f"The {language} place-name table has no slot {slot} (0-{len(strings) - 1}).")
            before.setdefault(language, strings[slot])
    if not before.get("eng", next(iter(before.values()))).strip():
        invalid(f"Place name {slot} is blank; name_world_place gives a blank slot a name and an area.")
    archives, written = _write_names(assets, config, tables, bases, slot, text, texts)
    return {
        "slot": slot,
        "before": before,
        "text": written,
        "archives": archives,
        "limitations": "Seen in game for one name (27, NC77): the banner on walking into its area reads the new "
        "text. The map and the save list have not been looked at.",
        "native_acceptance": "banner verified for one name on 11 December 2026",
    }


def name_place(
    assets, config, stage, text, position, radius, template=None, slot=None, texts=None, base_archives=()
):
    """A new place name and a place area that shows it: the name in a blank slot, the area copied from a region.

    The text goes into place-name slot `slot` (default: the first blank one) in every language's
    map_placelist table, in both archives that hold the tables (one text, or a {language: text}
    map for the languages the tables have; others get `text`). Then a place area is added to the
    stage, copied from record `template` (default: the stage's first record whose second word
    follows the name + 681 pattern, as region names do) at `position` with `radius`, pointing at
    the slot. base_archives continues from earlier candidates of the same archives (another name,
    text or place-area edits), so a second name takes the next blank slot. Returns the repacked
    archives: the two text archives and the stage's master archive.
    """
    from .assets import gmd_layout
    from .message_pack import MESSAGE_PACK
    from .stage_check import candidate_bases

    _check_texts(text, texts)
    bases = candidate_bases(config, assets, list(base_archives), 64)
    tables = _name_tables(assets, config, bases, texts)
    english_tables = []
    for archive_id, _raw, rows in tables.values():
        for row, language in rows:
            if language == "eng":
                entry = assets.extract(archive_id, row["index"])
                english_tables.append(gmd_layout(assets.read(entry["artifact_id"], "asset_blob")[1])[1])
    if not english_tables:
        raise ToolFailure("place_names_missing", "No English place-name table was found.")
    english = english_tables[0]
    overrides = {t: raw for t, (_id, raw) in bases.items() if t.endswith(".arc")}
    in_use = {r["name"] for _t, _e, _n, recs in stage_place_areas(config, stage, overrides) for r in recs}
    # A slot is free only if every English table has it blank and no place area of the stage uses it,
    # so a second name made from only some earlier candidates cannot take the first one's slot.
    blanks = [
        i
        for i, value in enumerate(english)
        if not value.strip()
        and i not in in_use
        and all(i < len(tb) and not tb[i].strip() for tb in english_tables)
    ]
    if slot is None:
        if not blanks:
            invalid("The place-name list has no blank slot left.")
        slot = blanks[0]
    if slot not in blanks:
        invalid(f"Place name {slot} is not blank; only blank slots are used for new names.")
    archives, written = _write_names(assets, config, tables, bases, slot, text, texts)
    names = list(english)
    names[slot] = text
    files = stage_place_areas(config, stage, overrides)
    if not files:
        raise ToolFailure(
            "place_areas_missing", f"Stage {stage} has no place-area file in its master archives."
        )
    records = files[0][3]
    if template is None:
        template = next(
            (i for i, r in enumerate(records) if r["message_word"] == r["name"] + MESSAGE_OFFSET), 0
        )
    if isinstance(template, bool) or not isinstance(template, int) or not 0 <= template < len(records):
        invalid(f"template is a place-area record of the stage (0-{len(records) - 1}).")
    operation = {
        "op": "add",
        "record": template,
        "expected_position": records[template]["position"],
        "position": position,
        "radius": radius,
        "name": slot,
    }
    stage_bases = [
        (t, archive_id)
        for t, (archive_id, _raw) in bases.items()
        if t not in NAME_TABLES and t != MESSAGE_PACK
    ]
    area = edit_place_areas(assets, config, stage, [operation], stage_bases[:16], names=names)
    return {
        "slot": slot,
        "text": written,
        "area": area["changes"][0],
        "archives": archives + area["archives"],
        "limitations": "The name goes into a slot the shipped list leaves blank, in the two archives' tables and in "
        "the packed message file, which is where the banner reads it from. Which of two overlapping areas the game "
        "shows is not known. The banner shows when the party walks into the area, not on arriving inside it; it showed on a "
        "rebuilt scenery cell and not on new land over an empty cell.",
        "native_acceptance": "unverified",
    }
