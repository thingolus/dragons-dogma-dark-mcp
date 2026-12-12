"""Creature importer: a model, materials, textures and motions put into a shipped creature's archive.

Copyright (c) 2026 Thingolus. MIT.

A creature is one archive, nativePC/rom/enemy/em####.arc, holding its model (MOD), materials (MRL),
textures (TEX) and motion lists (LMT) beside collision, parameters, effects and sounds. The game
places creatures by a fixed list of names: a layout record naming a creature the game does not ship
places nothing (in game, 12 December 2026, NEW1), so a new creature takes the place of a shipped one.

export_files writes a creature's model, material, texture and motion files to a private work folder
for editing in outside tools; import_files reads that folder back and builds a private repack of the
installed archive with every changed file replaced. Files are checked for their format and against
the shipped file they replace; what the game does with them is unverified until a native trial.
Which motion plays when, hit timing and the creature's shown name stay the shipped creature's.
"""

import re
import struct

from .assets import MAX_ENTRY, arc_table, unpack_entry
from .common import ToolFailure, contained

CREATURE = re.compile(r"^em\d{4}[A-Za-z0-9_]{0,3}$")
WORK = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
FOLDER = "nativePC/rom/enemy/"
ENTRY = re.compile(r"^(model|motion|effect)(\\[A-Za-z0-9_]{1,40}){1,6}$")
MOD, MRL, TEX, LMT = 0x58A15856, 0x2749C8A8, 0x241F5DEB, 0x76820D81
ROLES = {MOD: ("model", ".mod"), MRL: ("material", ".mrl"), TEX: ("texture", ".tex"), LMT: ("motion", ".lmt")}
KINDS = {ext: kind for kind, (_role, ext) in ROLES.items()} | {".png": TEX, ".dds": TEX}
VERIFIED = (
    "In game (12 December 2026): a layout record naming a creature the game does not ship places nothing "
    "(NEW1), so an import replaces a shipped creature wherever the game places it. Replaced textures show "
    "on the creature (NEW2) and files added to the archive do no harm (NEW5). A model with another "
    "creature's skeleton, with or without that creature's motions, closed the game on load (NEW3, NEW4). "
    "A new model on the shipped skeleton and changed motion lists have not been tried."
)


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def target_of(config, creature):
    if not isinstance(creature, str) or not CREATURE.fullmatch(creature):
        invalid("A creature is an archive name of nativePC/rom/enemy, such as em0100.")
    target = f"{FOLDER}{creature}.arc"
    if not contained(config.game, config.game / target).is_file():
        invalid(f"No installed creature archive {target}.")
    return target


def work_folder(config, work):
    if not isinstance(work, str) or not WORK.fullmatch(work):
        invalid("A work folder name is 1-40 lowercase letters, digits, - or _.")
    return config.root / "private" / "creature-import" / work


def motion_slots(raw):
    """(version, filled slot numbers) of a motion list: 'LMT', version, count, then one u32 offset a slot."""
    if len(raw) < 8 or raw[:4] != b"LMT\0":
        raise ToolFailure("asset_invalid", "Not a motion list (LMT).")
    version, count = struct.unpack_from("<HH", raw, 4)
    if 8 + 4 * count > len(raw):
        raise ToolFailure("asset_invalid", "The motion list's slot table runs past its end.")
    offsets = struct.unpack_from(f"<{count}I", raw, 8)
    if any(o and not 8 + 4 * count <= o < len(raw) for o in offsets):
        raise ToolFailure("asset_invalid", "A motion slot points outside the file.")
    return version, count, {i for i, o in enumerate(offsets) if o}


def describe(kind, raw):
    """What an importable file holds, for the listing; raises ToolFailure when it does not parse."""
    if kind == MOD:
        from .mod_mesh import model_summary

        summary = model_summary(raw)
        return {
            "bones": struct.unpack_from("<H", raw, 6)[0],
            "meshes": len(summary["meshes"]),
            "vertices": summary["vertex_total"],
            "materials": summary["materials"][:40],
        }
    if kind == MRL:
        from .mrl import material_summary

        summary = material_summary(raw)
        return {"textures": [t["path"] for t in summary["textures"]][:60]}
    if kind == TEX:
        from .textures import texture

        if raw[:4] != b"TEX\0":
            raise ToolFailure("asset_invalid", "Not a texture (TEX).")
        try:
            spec = texture(raw)
        except ToolFailure:
            return {"image": False}  # cube maps and other kinds: replaced only by a .tex file
        return {"image": True, "width": spec["width"], "height": spec["height"], "format": spec["fourcc"]}
    version, count, filled = motion_slots(raw)
    return {"version": version, "slots": count, "motions": len(filled)}


def _importable(raw):
    return [row for row in arc_table(raw) if row["type_hash"] in ROLES]


def _file_name(row):
    return row["name"].replace("\\", "/") + ROLES[row["type_hash"]][1]


def files(config, creature, query="", offset=0, limit=40):
    """The model, material, texture and motion entries of an installed creature archive."""
    target = target_of(config, creature)
    raw = (config.game / target).read_bytes()
    rows = [r for r in _importable(raw) if query.lower() in r["name"].lower()]
    page = []
    for row in rows[offset : offset + limit]:
        item = {"file": _file_name(row), "role": ROLES[row["type_hash"]][0], "bytes": row["size"]}
        try:
            item.update(describe(row["type_hash"], unpack_entry(raw, row)))
        except (ToolFailure, ValueError, KeyError, struct.error):
            item["unread"] = True
        page.append(item)
    return {"creature": creature, "target": target, "files": page, "total": len(rows), "offset": offset}


def export_files(config, creature, work, images=False):
    """Write a creature's importable files to private/creature-import/<work>/ for outside editing."""
    from .textures import decode, png

    target = target_of(config, creature)
    folder = work_folder(config, work)
    if folder.exists() and any(folder.iterdir()):
        invalid(f"The work folder {work} already holds files; pick a new name.")
    raw = (config.game / target).read_bytes()
    written, pictures = 0, 0
    for row in _importable(raw):
        data = unpack_entry(raw, row)
        path = contained(folder, folder / _file_name(row))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written += 1
        if images and row["type_hash"] == TEX:
            try:
                w, h, rgba = decode(data)
            except ToolFailure:
                continue
            path.with_suffix(".png").write_bytes(png(w, h, rgba))
            pictures += 1
    return {
        "creature": creature,
        "work": work,
        "folder": str(folder.relative_to(config.root)),
        "files": written,
        "pictures": pictures,
        "note": "Edit or replace files in place; import_creature takes every file that differs from the shipped "
        "one. A .png or .dds beside a texture replaces it at the same size. Delete the .png files you "
        "did not change: each one is encoded again on import.",
    }


def _check(kind, name, value, shipped, table):
    """Warnings for one replacement against the shipped file; raises when the file does not parse."""
    try:
        new = describe(kind, value)
    except (ValueError, KeyError, struct.error) as exc:
        raise ToolFailure("asset_invalid", f"{name} does not parse: {exc}"[:200]) from exc
    old = describe(kind, shipped)
    warnings = []
    if kind == MOD:
        if new["bones"] != old["bones"]:
            raise ToolFailure(
                "asset_invalid",
                f"{name} has {new['bones']} bones and the shipped model {old['bones']}. A model with another "
                "creature's skeleton closed the game when the creature loaded (NEW3, NEW4); rig the model "
                "to the shipped skeleton.",
            )
    elif kind == MRL:
        known = {r["name"] for r in table if r["type_hash"] == TEX} | set(old["textures"])
        missing = [t for t in new["textures"] if t not in known]
        if missing:
            warnings.append(
                f"{name}: names {len(missing)} textures this archive does not hold ({missing[0]}); an "
                "add them to the work folder under those paths."
            )
    elif kind == LMT:
        _v, count, filled = motion_slots(value)
        _v, _c, needed = motion_slots(shipped)
        if new["version"] != old["version"]:
            raise ToolFailure(
                "asset_invalid", f"{name} is motion list version {new['version']}, not {old['version']}."
            )
        lost = sorted(needed - filled)
        if lost:
            warnings.append(
                f"{name}: {len(lost)} motion slots the shipped list fills are empty (first {lost[0]}); the "
                "creature's actions call motions by slot number."
            )
    return warnings


def _append(assets, target, archive_id, added):
    """The archive with new entries after the shipped ones, stored as a continuation of archive_id."""
    import hashlib

    from .new_cells import build_archive, packed_of

    data, raw = assets.read(archive_id, "asset_archive")
    rows = arc_table(raw)
    # shipped entries keep their compressed streams and their order; new ones follow
    entries = [(r["name"], r["type_hash"], bytes(r["size"]), r["quality"], packed_of(raw, r)) for r in rows]
    quality = {r["type_hash"]: r["quality"] for r in rows}
    entries += [(name, kind, value, quality.get(kind, 2)) for name, kind, value, _relative in added]
    out = build_archive(entries)
    table = arc_table(out)
    for row, (_name, _kind, value, _relative) in zip(table[len(rows) :], added, strict=True):
        if unpack_entry(out, row) != value:
            raise ToolFailure("asset_invalid", "An added entry did not verify.")
    for before, after in zip(rows, table, strict=False):
        if unpack_entry(out, after) != unpack_entry(raw, before):
            raise ToolFailure("asset_invalid", "A shipped entry changed while adding files.")
    return assets.blob(
        out,
        {
            "game_path": target,
            "entries": table,
            "base_id": archive_id,
            "base_sha256": data["sha256"],
            "changes": [
                {"name": name, "type_hash": kind, "added": hashlib.sha256(value).hexdigest()}
                for name, kind, value, _relative in added
            ],
        },
        "asset_archive",
    )


def import_files(assets, config, creature, work):
    """A private repack of an installed creature archive with the work folder's changed files."""
    from .textures import from_dds, from_image, read_png

    target = target_of(config, creature)
    folder = work_folder(config, work)
    if not folder.is_dir():
        invalid(f"No work folder {work}; export_creature_files makes one.")
    raw = (config.game / target).read_bytes()
    table = arc_table(raw)
    by_file = {_file_name(row).lower(): row for row in table if row["type_hash"] in ROLES}
    chosen, unknown = {}, []
    paths = sorted(p for p in folder.rglob("*") if p.is_file())
    if len(paths) > 2000:
        invalid("The work folder holds more than 2000 files.")
    for path in paths:
        relative = path.relative_to(folder).as_posix()
        suffix = path.suffix.lower()
        if suffix not in KINDS:
            continue
        row = by_file.get((relative[: -len(suffix)] + ROLES[KINDS[suffix]][1]).lower())
        if row is None:
            if relative.lower()[: -len(suffix)] + ".tex" not in {u.lower() for u in unknown}:
                unknown.append(relative)
            continue
        if path.stat().st_size > MAX_ENTRY:
            invalid(f"{relative} is larger than an archive entry may be.")
        # an edited picture wins over the texture file it was made from
        rank = {".png": 2, ".dds": 2}.get(suffix, 1)
        if row["index"] not in chosen or rank > chosen[row["index"]][0]:
            chosen[row["index"]] = (rank, relative, suffix, path)
    added = []
    for relative in unknown:
        suffix = "." + relative.rsplit(".", 1)[-1].lower()
        name = relative[: -len(suffix)].replace("/", chr(92))
        if suffix in (".png", ".dds") or not ENTRY.fullmatch(name) or len(name) > 63:
            invalid(
                f"{relative} matches no entry of {creature}. A new file is a .mod, .mrl, .tex or .lmt under "
                "model/, motion/ or effect/ with a plain name; pictures only replace a shipped texture."
            )
        value = (folder / relative).read_bytes()
        try:
            describe(KINDS[suffix], value)
        except (ValueError, KeyError, struct.error) as exc:
            raise ToolFailure("asset_invalid", f"{relative} does not parse: {exc}"[:200]) from exc
        added.append((name, KINDS[suffix], value, relative))
    if len(added) > 200:
        invalid("At most 200 files are added in one import.")
    replacements, replaced, warnings = [], [], []
    for index, (_rank, relative, suffix, path) in sorted(chosen.items()):
        row = table[index]
        shipped = unpack_entry(raw, row)
        value = path.read_bytes()
        if suffix == ".png":
            from .textures import decode

            w, h, rgba = read_png(value)
            if (w, h, rgba) == decode(shipped):
                continue  # the picture is the shipped texture, as export_files wrote it
            value = from_image(shipped, w, h, rgba)
        elif suffix == ".dds":
            value = from_dds(shipped, value)
        if value == shipped:
            continue
        extra = [{"name": name, "type_hash": kind} for name, kind, _value, _relative in added]
        warnings += _check(row["type_hash"], relative, value, shipped, table + extra)
        import hashlib

        blob = assets.blob(value, {"game_path": target, "entry": row["name"]})
        replacements.append(
            {
                "index": index,
                "artifact_id": blob["artifact_id"],
                "expected_sha256": hashlib.sha256(shipped).hexdigest(),
            }
        )
        replaced.append({"file": relative, "role": ROLES[row["type_hash"]][0], "bytes": len(value)})
    if not replacements and not added:
        invalid("No file in the work folder differs from the shipped creature.")
    if len(replacements) > 100:
        invalid("At most 100 files are replaced in one import.")
    base = assets.open(target)
    packed = assets.repack(base["artifact_id"], replacements) if replacements else base
    if added:
        packed = _append(assets, target, packed["artifact_id"], added)
        replaced += [
            {"file": relative, "role": ROLES[kind][0], "bytes": len(value), "added": True}
            for _name, kind, value, relative in added
        ]
    roles = {r["role"] for r in replaced}
    if "model" in roles and "motion" not in roles:
        warnings.append("The model changed and no motion did: the shipped motions move the shipped skeleton.")
    warnings.append(
        f"Every {creature} the game places becomes this creature, and creatures sharing the archive share "
        "its files. Which motion plays when, hit timing and the shown name stay the shipped creature's."
    )
    return {
        "creature": creature,
        "work": work,
        "target": target,
        "repacked_archive_id": packed["artifact_id"],
        "replaced": replaced,
        "warnings": warnings,
        "verified": VERIFIED,
        "native_acceptance": "unverified",
    }
