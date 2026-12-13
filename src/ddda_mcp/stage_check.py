"""Offline consistency checks and diffs for stage archives (map editor M2/M9).

Copyright (c) 2026 Thingolus. MIT.

A candidate archive is checked with the project's own readers before anyone
launches the game with it: every entry of a reviewed format must parse, the
internal references each format carries must hold, and the bounds of
models, collision, navigation and placements are compared. When the
original archive is supplied, findings it already has are marked
pre-existing, so only what an edit introduced stands out. Everything here
is structural evidence; it cannot show that the engine accepts a file.
"""

import copy
import hashlib
import math
from collections import Counter

from .assets import arc_table, unpack_entry
from .common import ToolFailure
from .game_parameters import parse as parse_parameters
from .gpl import group_overview
from .mod_mesh import (
    F32_POSITION_FORMATS,
    QUANTIZED_POSITION_FORMATS,
    mesh_positions,
    mesh_strip,
    parse_mod,
    strip_triangles,
)
from .mrl import name_hash, parse_mrl
from .nav import nav_vertices, parse_nav, parse_tree
from .sbc import bvh_leaves, collision_faces, collision_triangles, collision_vertices, parse_sbc
from .stage_layout import group_name, record_table
from .way import parse_way

FORMATS = {
    0x58A15856: "mod",
    0x51FC779F: "sbc",
    0x4EF19843: "nav",
    0x15302EF4: "lot",
    0x2A37242D: "gpl",
    0x5F36B659: "way",
    0x2749C8A8: "mrl",
    0x671F21DA: "stp",
    0x65B275E5: "sce",
    0x1823137D: "mlm",
    0x66B45610: "fsm",
}
MAX_ENTRIES = 4096
MAX_FINDINGS = 100
MARGIN = 500.0  # five metres at the inferred 100 units per metre


def _box(points):
    points = list(points)
    if not points:
        return None
    return (
        [min(p[k] for p in points) for k in range(3)],
        [max(p[k] for p in points) for k in range(3)],
    )


def _union(a, b):
    if a is None or b is None:
        return a or b
    return ([min(a[0][k], b[0][k]) for k in range(3)], [max(a[1][k], b[1][k]) for k in range(3)])


def _outside(inner, outer, axes=(0, 1, 2), margin=MARGIN):
    """Largest distance by which inner leaves outer on the given axes (0 when contained)."""
    worst = 0.0
    for k in axes:
        worst = max(worst, outer[0][k] - margin - inner[0][k], inner[1][k] - outer[1][k] - margin)
    return worst


def check_model(raw):
    model = parse_mod(raw)
    findings, triangles, reviewed, box = [], 0, 0, None
    for mesh in model["meshes"]:
        if mesh["format"] not in F32_POSITION_FORMATS and mesh["format"] not in QUANTIZED_POSITION_FORMATS:
            continue
        reviewed += 1
        triangles += len(strip_triangles(mesh_strip(raw, model, mesh)))
        if mesh["format"] in F32_POSITION_FORMATS:
            box = _union(box, _box(mesh_positions(raw, model, mesh).values()))
    declared = (list(model["box_min"]), list(model["box_max"]))
    if not all(math.isfinite(c) for c in (*declared[0], *declared[1])):
        findings.append(("error", "model_bounds_not_finite", "Model bounding box holds a non-finite value."))
    elif box is not None:
        excess = _outside(box, declared, margin=1.0)
        if excess > 0:
            findings.append(
                (
                    "warning",
                    "geometry_outside_model_bounds",
                    f"Float-position vertices leave the model box by {excess:.1f} units.",
                )
            )
    stats = {"meshes": len(model["meshes"]), "reviewed_meshes": reviewed, "triangles": triangles}
    return stats, findings, declared if all(math.isfinite(c) for c in (*declared[0], *declared[1])) else None


def check_collision(raw):
    model = parse_sbc(raw)
    vertices = collision_vertices(raw, model)
    triangles = collision_triangles(raw, model)
    faces = collision_faces(raw, model)
    leaves = bvh_leaves(raw, model)
    findings = []
    for part, part_leaves in zip(model["parts"], leaves, strict=False):
        if sorted(part_leaves) != list(range(part["face_count"])):
            findings.append(
                (
                    "error",
                    "collision_tree_incomplete",
                    f"Part {part['part']} tree does not cover each face exactly once.",
                )
            )
    if any(face["group"] >= model["group_count"] for face in faces):
        findings.append(
            ("error", "collision_group_missing", "A face names a surface group that does not exist.")
        )
    used = Counter(index for face in faces for index in [(face["part"], t) for t in face["triangles"]])
    if len(used) != len(triangles) or any(n != 1 for n in used.values()):
        findings.append(
            ("warning", "collision_triangle_coverage", "Faces do not use every triangle exactly once.")
        )
    flat = 0
    for triangle in triangles:
        a, b, c = (vertices[i] for i in triangle["indices"])
        u = [b[k] - a[k] for k in range(3)]
        v = [c[k] - a[k] for k in range(3)]
        cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        flat += math.sqrt(sum(x * x for x in cross)) < 1e-6
    if flat:
        findings.append(("info", "collision_degenerate_triangles", f"{flat} triangles have no area."))
    stats = {
        "parts": model["part_count"],
        "triangles": len(triangles),
        "vertices": len(vertices),
        "groups": model["group_count"],
    }
    return stats, findings, _box(vertices)


def check_navigation(raw):
    model = parse_nav(raw)
    vertices = nav_vertices(raw, model)
    tree = parse_tree(raw, model)
    findings = []
    links = {(node["node"], link["target"]) for node in model["nodes"] for link in node["links"]}
    one_way = sum(1 for a, b in links if (b, a) not in links)
    if one_way:
        findings.append(("info", "navigation_one_way_links", f"{one_way} links have no return link."))
    bucketed = {node for cell in tree["cells"] for node in cell}
    missing = model["node_count"] - len(bucketed)
    if missing:
        findings.append(
            ("warning", "navigation_nodes_not_in_tree", f"{missing} nodes are in no tree bucket.")
        )
    stats = {"nodes": model["node_count"], "vertices": model["vertex_count"], "links": len(links)}
    return stats, findings, _box(vertices)


def check_layout(raw):
    meta, fields, rows = record_table(raw)
    values = {f.path: f.value for f in fields}
    findings, points = [], []
    counts = Counter(row["index"] for row in rows)
    repeated = sorted(index for index, n in counts.items() if n > 1)
    if repeated:
        findings.append(
            (
                "warning",
                "layout_duplicate_identity",
                f"Record identities used more than once: {repeated[:8]}.",
            )
        )
    for row in rows:
        position = [values.get(f"$/{row['record']}/mPosition/{axis}") for axis in range(3)]
        if all(isinstance(c, (int, float)) and math.isfinite(c) for c in position):
            points.append(position)
    groups = Counter(group_name(row["type"]) for row in rows)
    return {"records": len(rows), "groups": dict(sorted(groups.items()))}, findings, _box(points)


def check_groups(raw):
    parse_parameters(raw)
    overview = group_overview(raw, 0, 1)
    return {"groups": overview["total"]}, [], None


def check_waypoints(raw):
    model = parse_way(raw)
    findings = []
    links = {(n["node"], e["target"]) for n in model["nodes"] for e in n["edges"]}
    one_way = sum(1 for a, b in links if (b, a) not in links)
    if one_way:
        findings.append(("warning", "waypoint_one_way_links", f"{one_way} links have no return link."))
    return {"nodes": len(model["nodes"]), "links": len(links), "refs": model["ref_count"]}, findings, None


def check_materials(raw):
    model = parse_mrl(raw)
    bound = sum(1 for m in model["materials"] for b in m["bindings"] if b["texture"])
    return (
        {"materials": len(model["materials"]), "textures": len(model["textures"]), "bound_textures": bound},
        [],
        None,
    )


def check_parameters(raw):
    meta, fields = parse_parameters(raw)
    return {"fields": len(fields)}, [], None


CHECKS = {
    "mod": check_model,
    "sbc": check_collision,
    "nav": check_navigation,
    "lot": check_layout,
    "gpl": check_groups,
    "way": check_waypoints,
    "mrl": check_materials,
    "stp": check_parameters,
    "sce": check_parameters,
    "mlm": check_parameters,
    "fsm": check_parameters,
}
BOX_ROLE = {"mod": "models", "sbc": "collision", "nav": "navigation", "lot": "placements"}


_ENTRY_CHECKS: dict = {}
MAX_ENTRY_CHECKS = 50000


def scan_archive(raw, cell_local=False):
    """Check every reviewed entry; returns per-entry stats, findings and role bounds.

    cell_local marks open-world cell archives, whose collision is stored
    relative to the cell while placements are in world coordinates, so the
    two cannot be compared.
    """
    rows = arc_table(raw)
    if len(rows) > MAX_ENTRIES:
        raise ToolFailure("stage_check_limit", "A stage check covers at most 4,096 entries.")
    entries, findings, boxes, checked, unreviewed = {}, [], {}, Counter(), 0
    model_materials, material_hashes = {}, {}
    for row in rows:
        fmt = FORMATS.get(row["type_hash"])
        key = f"{row['name']}|{row['type_hash']:08x}"
        record = {"index": row["index"], "name": row["name"], "format": fmt, "bytes": row["size"]}
        entries[key] = record
        if fmt is None:
            unreviewed += 1
            continue
        # A build re-checks the same archives step after step with a few entries changed; an
        # entry's result depends only on its bytes, so it is kept by the hash of its stored bytes.
        stored = raw[row["offset"] : row["offset"] + row["packed_size"]]
        memo = (fmt, row["size"], hashlib.blake2b(stored, digest_size=16).digest())
        try:
            cached = _ENTRY_CHECKS.get(memo)
            if cached is None:
                payload = unpack_entry(raw, row)
                stats, found, box = CHECKS[fmt](payload)
                extra = None
                if fmt == "mod":
                    extra = parse_mod(payload)["materials"]
                elif fmt == "mrl":
                    extra = {m["name_hash"] for m in parse_mrl(payload)["materials"]}
                if len(_ENTRY_CHECKS) >= MAX_ENTRY_CHECKS:
                    _ENTRY_CHECKS.clear()
                _ENTRY_CHECKS[memo] = (stats, found, box, extra)
            else:
                stats, found, box, extra = cached
            stats = copy.deepcopy(stats)
        except ToolFailure as exc:
            findings.append(
                {
                    "severity": "error",
                    "code": "entry_refused",
                    "entry": row["index"],
                    "name": row["name"],
                    "format": fmt,
                    "detail": f"{exc.code}: {exc}"[:200],
                }
            )
            record["refused"] = exc.code
            continue
        checked[fmt] += 1
        record["stats"] = stats
        if fmt == "mod":
            model_materials[row["name"]] = (row["index"], extra)
        elif fmt == "mrl":
            material_hashes[row["name"]] = extra
        if box is not None and fmt in BOX_ROLE:
            boxes[BOX_ROLE[fmt]] = _union(boxes.get(BOX_ROLE[fmt]), box)
        for severity, code, detail in found:
            findings.append(
                {
                    "severity": severity,
                    "code": code,
                    "entry": row["index"],
                    "name": row["name"],
                    "format": fmt,
                    "detail": detail,
                }
            )
    for name, (index, names) in model_materials.items():
        hashes = material_hashes.get(name)
        if hashes is None:
            continue
        missing = [material for material in names if name_hash(material) not in hashes]
        if missing:
            findings.append(
                {
                    "severity": "warning",
                    "code": "model_material_without_record",
                    "entry": index,
                    "name": name,
                    "format": "mod",
                    "detail": f"Materials with no record in the same-named material file: {missing[:6]}.",
                }
            )
    collision, placements, navigation = (
        boxes.get("collision"),
        boxes.get("placements"),
        boxes.get("navigation"),
    )
    if collision and placements and not cell_local:
        excess = _outside(placements, collision, axes=(0, 2))
        if excess > 0:
            findings.append(
                {
                    "severity": "info",
                    "code": "placements_outside_collision",
                    "detail": f"Placements leave the collision footprint by {excess:.0f} units.",
                }
            )
    if collision and navigation:
        excess = _outside(navigation, collision)
        if excess > 0:
            findings.append(
                {
                    "severity": "warning",
                    "code": "navigation_outside_collision",
                    "detail": f"Navigation leaves the collision bounds by {excess:.0f} units.",
                }
            )
    return {
        "entries": entries,
        "checked": dict(sorted(checked.items())),
        "unreviewed": unreviewed,
        "bounds": {role: {"min": box[0], "max": box[1]} for role, box in sorted(boxes.items())},
        "findings": findings,
    }


def _finding_key(finding):
    if "name" not in finding:  # archive-level comparison; its measured distance varies with any edit
        return (finding["code"],)
    return (finding["code"], finding["name"], finding.get("format"), finding.get("detail"))


def diff_scans(base, candidate):
    added, removed, changed = [], [], []
    for key, record in candidate["entries"].items():
        before = base["entries"].get(key)
        if before is None:
            added.append({"name": record["name"], "format": record["format"], "bytes": record["bytes"]})
        elif (before["bytes"], before.get("stats"), before.get("refused")) != (
            record["bytes"],
            record.get("stats"),
            record.get("refused"),
        ):
            changed.append(
                {
                    "name": record["name"],
                    "format": record["format"],
                    "bytes": [before["bytes"], record["bytes"]],
                    "stats": [before.get("stats"), record.get("stats")],
                }
            )
    for key, record in base["entries"].items():
        if key not in candidate["entries"]:
            removed.append({"name": record["name"], "format": record["format"], "bytes": record["bytes"]})
    return {
        "added": added[:50],
        "removed": removed[:50],
        "changed_size_or_structure": changed[:50],
        "totals": {"added": len(added), "removed": len(removed), "changed_size_or_structure": len(changed)},
        "note": "Entries whose bytes changed without a size or structure change are found by content hash below.",
    }


def validate(raw, base_raw=None, cell_local=False):
    scan = scan_archive(raw, cell_local)
    findings = scan["findings"]
    result = {
        "entry_count": len(scan["entries"]),
        "checked": scan["checked"],
        "unreviewed_entries": scan["unreviewed"],
        "bounds": scan["bounds"],
    }
    if base_raw is not None:
        base = scan_archive(base_raw, cell_local)
        known = Counter(_finding_key(f) for f in base["findings"])
        for finding in findings:
            key = _finding_key(finding)
            finding["pre_existing"] = known[key] > 0
            known[key] -= 1
        result["diff"] = diff_scans(base, scan)
        result["diff"]["content_changed"] = _content_changes(base_raw, raw)
        result["base_bounds"] = base["bounds"]
    order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: (f.get("pre_existing", False), order[f["severity"]], f.get("entry", -1)))
    new = [f for f in findings if not f.get("pre_existing")]
    result.update(
        {
            "findings": findings[:MAX_FINDINGS],
            "finding_totals": dict(Counter(f["severity"] for f in new)),
            "pre_existing_findings": len(findings) - len(new),
            "verdict": "errors"
            if any(f["severity"] == "error" for f in new)
            else ("warnings" if any(f["severity"] == "warning" for f in new) else "clean"),
            "native_acceptance": "unverified",
            "limitations": "Structural checks with this project's readers only. A clean result does not "
            "show that the engine loads, renders or collides with the archive; shipped archives "
            "themselves produce some findings, which is why a base comparison marks them pre-existing.",
        }
    )
    return result


def archive_root_sha256(assets, data):
    """Content hash of the archive a candidate was first repacked from.

    A candidate may be a repack of a repack (one edit continued from
    another); each link records its parent, and the chain is followed to
    the archive that was opened from the game directory.
    """
    if data.get("format") == "ddda_message_pack_v1":
        return data.get("installed_sha256")  # the message pack is rebuilt whole from the installed file
    for _ in range(32):
        parent = data.get("base_id")
        if parent is None or "changes" not in data:
            return data["sha256"]
        previous, _raw = assets.read(parent, "asset_archive")
        if previous["sha256"] != data.get("base_sha256") or previous.get("game_path") != data.get(
            "game_path"
        ):
            raise ToolFailure(
                "asset_conflict", "A candidate's recorded base does not match its parent archive."
            )
        data = previous
    raise ToolFailure(
        "asset_invalid", "Candidate was continued more than 32 times; rebuild it in fewer steps."
    )


def candidate_bases(config, assets, pairs, limit=16):
    """Resolve earlier candidates a tool should continue from: [(target, archive id)] -> {target: (id, bytes)}.

    Each must have been built, directly or through earlier candidates, from
    the archive installed at that path now.
    """
    import hashlib

    from .assets import relative_name
    from .common import contained

    if len(pairs) > limit or len({target for target, _ in pairs}) != len(pairs):
        raise ToolFailure("invalid_parameters", f"Give at most {limit} base archives with distinct targets.")
    bases = {}
    for target, asset_id in pairs:
        name = relative_name(target)
        data, raw = assets.read(asset_id, "asset_archive")
        installed = contained(config.game, config.game / name)
        if not installed.is_file() or data.get("game_path") != name:
            raise ToolFailure("asset_conflict", f"Base archive {asset_id} was not built for {name}.")
        if archive_root_sha256(assets, data) != hashlib.sha256(installed.read_bytes()).hexdigest():
            raise ToolFailure(
                "asset_conflict", f"Base archive {asset_id} was not built from the installed {name}."
            )
        bases[name] = (asset_id, raw)
    return bases


def preflight(config, assets, pairs):
    """Validate candidate archives against the installed files they would replace.

    pairs is [(target, archive artifact id)]. Each candidate must belong to
    its target path, be a repack of exactly the installed archive (directly
    or through earlier candidates), and produce no new error. Returns
    (ok, reports). Reads only.
    """
    import hashlib

    from .assets import relative_name
    from .common import contained
    from .stages import classify

    # 32: a new area joined to the world (cells, layout, new and extended waypoint tiles) needs more
    # than the 16 an edit of existing archives does; the journaled profile itself takes 128 files.
    loose = [pair for pair in pairs if str(pair[0]).lower().endswith(".tex")]
    archives = len(pairs) - len(loose)
    if not 1 <= archives <= 32 or len(loose) > 96 or len({target for target, _ in pairs}) != len(pairs):
        raise ToolFailure(
            "invalid_parameters", "Give 1-32 distinct target archives (and up to 96 loose textures)."
        )
    reports, ok = [], True
    for target, asset_id in pairs:
        name = relative_name(target)
        if name.lower().endswith(".tex"):
            # A loose copy of an area-pack texture (new_cells.area_texture_files): a new file whose
            # bytes must be the installed pack's entry of that name.
            from .assets import arc_table, unpack_entry
            from .new_cells import LOOSE_TEXTURE, LOOSE_TEXTURE_ROOT

            data, raw = assets.read(asset_id)
            problems = []
            if data.get("format") != LOOSE_TEXTURE or data.get("game_path") != name:
                problems.append("not a loose area texture built for this path")
            if not name.startswith(LOOSE_TEXTURE_ROOT) or ".." in name:
                problems.append("loose textures go under " + LOOSE_TEXTURE_ROOT)
            if contained(config.game, config.game / name).exists():
                problems.append("a file already exists at this path")
            pack = config.game / str(data.get("pack") or "")
            source = None
            if not problems and pack.is_file():
                packed = pack.read_bytes()
                row = next((r for r in arc_table(packed) if r["name"] == data.get("entry")), None)
                source = unpack_entry(packed, row) if row else None
            if not problems and source != raw:
                problems.append("the bytes are not the installed area pack's entry")
            ok = ok and not problems
            reports.append(
                {
                    "target": name,
                    "asset": asset_id,
                    "problems": problems,
                    "verdict": "clean",
                    "new_file": True,
                    "loose": True,
                }
            )
            continue
        data, raw = assets.read(asset_id, "asset_archive")
        path = contained(config.game, config.game / name)
        if data.get("format") == "ddda_message_pack_v1" or name == "nativePC/rom/message/message.pck":
            # The loose packed message file (message_pack.py): only text may differ from the installed one.
            from .message_pack import MESSAGE_PACK, PACK_FORMAT, check_pack

            problems, changed = [], []
            if name != MESSAGE_PACK or data.get("format") != PACK_FORMAT or data.get("game_path") != name:
                problems.append("not a message pack candidate built for this path")
            elif not path.is_file():
                problems.append("no installed message pack to replace")
            else:
                installed = path.read_bytes()
                if data.get("installed_sha256") != hashlib.sha256(installed).hexdigest():
                    problems.append("the installed message pack is not the one this candidate was built from")
                else:
                    problems, changed = check_pack(raw, installed)
            ok = ok and not problems
            reports.append(
                {
                    "target": name,
                    "asset": asset_id,
                    "problems": problems,
                    "verdict": "clean",
                    "changed_entries": changed,
                }
            )
            continue
        if data.get("format") == "ddda_new_archive_v1":
            # A new archive at a path the game registers but has no file for (new_cells.py).
            from .new_cells import cell_lot_target, cell_sub_target, cell_target, cell_way_target, parse_cell

            problems = []
            if data.get("game_path") != name:
                problems.append(f"candidate was built for {data.get('game_path')}, not {name}")
            cell = data.get("cell") or ""
            try:
                paths = (cell_target, cell_lot_target, cell_way_target, cell_sub_target)
                if name not in [path(*parse_cell(cell)) for path in paths]:
                    problems.append(
                        f"{name} is not a terrain, layout, waypoint or detail archive path of cell {cell}"
                    )
            except ToolFailure:
                problems.append("candidate names no open-world cell")
            if path.exists():
                problems.append(
                    "a file already exists at this path; a new archive may only fill an empty one"
                )
            result = validate(raw, None, True)
            if result["verdict"] == "errors":
                problems.append("validation found errors")
            ok = ok and not problems
            reports.append(
                {
                    "target": name,
                    "asset": asset_id,
                    "problems": problems,
                    "verdict": result["verdict"],
                    "new_findings": result["findings"][:20],
                    "new_file": True,
                    "entries": [e["name"] for e in data.get("entries", [])],
                }
            )
            continue
        if not path.is_file():
            ok = False
            reports.append(
                {
                    "target": name,
                    "asset": asset_id,
                    "problems": ["no installed archive at this path to replace"],
                    "verdict": None,
                }
            )
            continue
        installed = path.read_bytes()
        problems = []
        if data.get("game_path") != name:
            problems.append(f"candidate was built for {data.get('game_path')}, not {name}")
        try:
            root = archive_root_sha256(assets, data)
        except ToolFailure:
            root = None
        if root != hashlib.sha256(installed).hexdigest():
            problems.append("the installed archive is not the one this candidate was built from")
        row = classify(name.removeprefix("nativePC/"))
        result = validate(raw, installed, bool(row and row.get("cell_m") is not None))
        if result["verdict"] == "errors":
            problems.append("validation found new errors")
        ok = ok and not problems
        reports.append(
            {
                "target": name,
                "asset": asset_id,
                "problems": problems,
                "verdict": result["verdict"],
                "new_findings": [f for f in result["findings"] if not f.get("pre_existing")][:20],
                "changed_entries": [e["name"] for e in result["diff"]["content_changed"]["entries"]],
            }
        )
    return ok, reports


def named_candidate(folder, key):
    """Resolve a prepared trial candidate (A, D2, C2, T, S, R1 or a saved sculpt name) to [(target, archive id)].

    Reads the private notes the preparation scripts wrote: sculpt_<key>.json
    for sculpt results, candidate_<key>.json for other multi-archive
    candidates (both list "archives" as target and asset), candidates.json
    for the single-archive stage candidates, whose entries are named
    "<key>_<description>", and open_world_terrain_candidate.json for T.
    """
    import json
    import re

    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,23}", key):
        raise ToolFailure("invalid_parameters", "Candidate keys are short names such as A, D2 or T.")
    try:
        for note in (folder / f"sculpt_{key}.json", folder / f"candidate_{key}.json"):
            if note.is_file():
                data = json.loads(note.read_text(encoding="utf-8-sig"))
                return [(row["target"], row["asset"]) for row in data["archives"]]
        if key.upper() == "T":
            data = json.loads((folder / "open_world_terrain_candidate.json").read_text(encoding="utf-8-sig"))
            rows = [data["split"], *data["waypoints"]]
            return [(row["target"], row["asset"]) for row in rows]
        data = json.loads((folder / "candidates.json").read_text(encoding="utf-8-sig"))
        matches = [
            value
            for name, value in data.items()
            if name.split("_", 1)[0].upper() == key.upper() and isinstance(value, str)
        ]
        if len(matches) != 1:
            raise ToolFailure("invalid_parameters", f"No single prepared candidate is named {key}.")
        return [(data["target"], matches[0])]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ToolFailure(
            "invalid_parameters", "Prepared candidate notes are missing or unreadable."
        ) from exc


def _content_changes(base_raw, raw):
    import hashlib

    def stored(blob, row):
        return blob[row["offset"] : row["offset"] + row["packed_size"]]

    def content(blob, row):
        return hashlib.sha256(unpack_entry(blob, row)).digest()

    before = {f"{row['name']}|{row['type_hash']:08x}": row for row in arc_table(base_raw)}
    changed = []
    for row in arc_table(raw):
        old = before.get(f"{row['name']}|{row['type_hash']:08x}")
        # The same stored bytes unpack to the same content; only entries stored differently are unpacked.
        if old is None or (row["size"] == old["size"] and stored(raw, row) == stored(base_raw, old)):
            continue
        if row["size"] != old["size"] or content(raw, row) != content(base_raw, old):
            changed.append(
                {"index": row["index"], "name": row["name"], "format": FORMATS.get(row["type_hash"])}
            )
    return {"total": len(changed), "entries": changed[:50]}
