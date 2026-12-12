"""Read-only stage graph: enumerate and classify stage/map/quest archives.

Copyright (c) 2026 Thingolus. MIT.

Milestone M1 of MAP_EDITOR_PLAN.md. The graph is a private derived index over
ARC v7 headers; it records source paths and header hashes instead of copying
payloads, and it claims structure only — runtime loading behavior is not
inferred. Format names come from the registry below, which carries explicit
provenance per entry.
"""

import asyncio
import re
import sqlite3
import uuid
from contextlib import contextmanager

from .asset_atlas import archive_header
from .assets import native_root, relative_name
from .common import ToolFailure, contained, digest

MAX_GRAPH_ARCHIVES = 10000
CELL = re.compile(r"^st(\d{3})_(\d{1,3})m(\d{1,3})n(?:_([a-z][a-z0-9]{1,7}))?$")
STAGE_FILE = re.compile(r"^stage(\d{3})(?:_(nav|om|set))?$")
QUEST_FILE = re.compile(r"^q(\d{4})(?:_st(\d{3}))?.*$")

# Stage-relevant resource formats. Names marked name_source="gibbed_config" follow
# the pinned Gibbed.MT DDDA project tables; "observed" entries are classified only
# from entry paths seen in local archives and stay candidates until independently
# confirmed. write_path reflects this repository's shipped editors, nothing more.
# Evidence and references: MAP_EDITOR_PLAN.md section 2.3.
STAGE_FORMATS: tuple[dict, ...] = (
    {
        "type_hash": 0x15302EF4,
        "extension": "lot",
        "class_name": "rLayout",
        "role": "placement layout",
        "name_source": "gibbed_config",
        "write_path": "reviewed_fields_editable",
    },
    {
        "type_hash": 0x2A37242D,
        "extension": "gpl",
        "class_name": "rLayoutGroupParamList",
        "role": "layout group residency",
        "name_source": "gibbed_config",
        "write_path": "named_fields_and_unit_edit",
    },
    {
        "type_hash": 0x58A15856,
        "extension": "mod",
        "class_name": "rModel",
        "role": "geometry",
        "name_source": "gibbed_config",
        "write_path": "static_mesh_writer_three_vertex_formats",
    },
    {
        "type_hash": 0x2749C8A8,
        "extension": "mrl",
        "class_name": "rMaterial",
        "role": "materials",
        "name_source": "gibbed_config",
        "write_path": "none_texture_bindings_readable",
    },
    {
        "type_hash": 0x241F5DEB,
        "extension": "tex",
        "class_name": "rTexture",
        "role": "textures and minimap tiles",
        "name_source": "gibbed_config",
        "write_path": "tex99_dds_round_trip",
    },
    {
        "type_hash": 0x51FC779F,
        "extension": "sbc",
        "class_name": "rCollision",
        "role": "stage collision",
        "name_source": "gibbed_config",
        "write_path": "generate_and_append_part",
    },
    {
        "type_hash": 0x4EF19843,
        "extension": "nav",
        "class_name": "rNavigationMesh",
        "role": "interior navmesh",
        "name_source": "gibbed_config",
        "write_path": "generate_from_collision",
    },
    {
        "type_hash": 0x5F36B659,
        "extension": "way",
        "class_name": "rAIWayPoint",
        "role": "open-world waypoint graph",
        "name_source": "gibbed_config",
        "write_path": "in_tile_node_and_link_edit",
    },
    {
        "type_hash": 0x4C0DB839,
        "extension": "sdl",
        "class_name": "rScheduler",
        "role": "time-of-day scheduling",
        "name_source": "gibbed_config",
        "write_path": "none",
    },
    {
        "type_hash": 0x66B45610,
        "extension": "fsm",
        "class_name": "rAIFSM",
        "role": "stage/quest state machines",
        "name_source": "gibbed_config",
        "write_path": "xfs_named_fields",
    },
    {
        "type_hash": 0x1B520B68,
        "extension": "zon",
        "class_name": "rZone",
        "role": "zones",
        "name_source": "gibbed_config",
        "write_path": "none_embedded_xfs_unreviewed_types",
    },
    {
        "type_hash": 0x671F21DA,
        "extension": "stp",
        "class_name": "rStartPos",
        "role": "entry/restart points",
        "name_source": "gibbed_config",
        "write_path": "xfs_named_fields",
    },
    {
        "type_hash": 0x65B275E5,
        "extension": "sce",
        "class_name": "rScenario",
        "role": "flag/door logic",
        "name_source": "gibbed_config",
        "write_path": "xfs_named_fields",
    },
    {
        "type_hash": 0x089BEF2C,
        "extension": "sap",
        "class_name": "rAIStageActionParameter",
        "role": "AI stage actions",
        "name_source": "gibbed_config",
        "write_path": "reference_converter_exists",
    },
    {
        "type_hash": 0x0525AEE2,
        "extension": "wfp",
        "class_name": "rWeatherFogParam",
        "role": "fog",
        "name_source": "gibbed_config",
        "write_path": "xfs_candidate_untested",
    },
    {
        "type_hash": 0x5EA7A3E9,
        "extension": "sky",
        "class_name": "rSky",
        "role": "sky",
        "name_source": "gibbed_config",
        "write_path": "none",
    },
    {
        "type_hash": 0x6D5AE854,
        "extension": "efl",
        "class_name": "rEffectList",
        "role": "placed effects/lights",
        "name_source": "gibbed_config",
        "write_path": "none",
    },
    {
        "type_hash": 0x12191BA1,
        "extension": "epv",
        "class_name": "rEffectProvider",
        "role": "effect providers",
        "name_source": "gibbed_config",
        "write_path": "none",
    },
    {
        "type_hash": 0x628DFB41,
        "extension": "gr2s",
        "class_name": "rGrass2Setting",
        "role": "grass settings",
        "name_source": "gibbed_config",
        "write_path": "none",
    },
    {
        "type_hash": 0x11C35522,
        "extension": "gr2",
        "class_name": "rGrass2",
        "role": "grass placement",
        "name_source": "gibbed_config",
        "write_path": "none",
    },
    {
        "type_hash": 0x242BB29A,
        "extension": "gmd",
        "class_name": "rGUIMessage",
        "role": "localized text",
        "name_source": "gibbed_config",
        "write_path": "bounded_gmd_editor",
    },
    {
        "type_hash": 0x1823137D,
        "extension": "mlm",
        "class_name": "rMapLndMarkPos",
        "role": "landmark positions (candidate)",
        "name_source": "observed",
        "write_path": "xfs_named_fields",
    },
    {
        "type_hash": 0x02373BA7,
        "extension": "spn",
        "class_name": "rStagePlaceName",
        "role": "place areas: position, radius, place-name index",
        "name_source": "observed",
        "write_path": "typed_record_edit",
    },
    {
        "type_hash": 0x272B80EA,
        "extension": "prp",
        "class_name": "rPropParam",
        "role": "props/adjacency (candidate)",
        "name_source": "observed",
        "write_path": "xfs_candidate_untested",
    },
    {
        "type_hash": 0x3BBA4E33,
        "extension": "qct",
        "class_name": "rQuestCtrl (candidate)",
        "role": "quest control",
        "name_source": "observed",
        "write_path": "none",
    },
    {
        "type_hash": 0x199C56C0,
        "extension": "ocl",
        "class_name": "rObjCollision",
        "role": "object collision",
        "name_source": "gibbed_config",
        "write_path": "none_not_reverse_engineered",
    },
)

LAYER_DIRS = {
    "area": "area",
    "fm": "fm",
    "lot": "lot",
    "split": "split",
    "split_sub": "split_sub",
    "split_way": "split_way",
    "splitfmfore": "splitfmfore",
}


def classify(relative: str) -> dict | None:
    """Classify one .arc path under nativePC into domain/stage/layer/cell fields.

    Returns None for archives outside the stage/map/quest domains; unrecognized
    names inside those domains classify as layer "other" instead of guessing.
    """
    parts = relative.replace("\\", "/").split("/")
    stem = parts[-1][:-4] if parts[-1].endswith(".arc") else parts[-1]
    if parts[0] != "rom" or len(parts) < 3:
        return None
    body = parts[1:]
    domain = "stage"
    if body[0] == "dl1":
        domain, body = "dl1", body[1:]
        if not body:
            return None
    row = {"domain": domain, "stage": None, "layer": "other", "cell_m": None, "cell_n": None, "quest": None}
    if body[0] == "stage" and len(body) >= 2:
        folder = STAGE_FILE.match(body[1])
        if folder is None:
            return None
        row["stage"] = int(folder.group(1))
        named = STAGE_FILE.match(stem)
        cell = CELL.match(stem)
        if len(body) == 3 and named is not None:
            row["layer"] = named.group(2) or "master"
            row["stage"] = int(named.group(1))
        elif len(body) >= 4 and body[2] in LAYER_DIRS:
            row["layer"] = LAYER_DIRS[body[2]]
            if cell is not None:
                row["stage"] = int(cell.group(1))
                row["cell_m"] = int(cell.group(2))
                row["cell_n"] = int(cell.group(3))
            elif body[2] in {"area", "fm"}:
                row["layer"] = body[2]
        return row
    if body[0] == "map" and len(body) >= 2 and body[1].startswith("st"):
        try:
            row.update(domain="map", stage=int(body[1][2:]), layer="map_tile")
        except ValueError:
            return None
        return row
    if body[0] == "quest" and len(body) >= 3:
        quest = QUEST_FILE.match(stem)
        if quest is None:
            return {**row, "domain": "quest", "layer": "quest_other"}
        return {
            **row,
            "domain": "quest",
            "layer": "quest_stage" if quest.group(2) else "quest",
            "stage": int(quest.group(2)) if quest.group(2) else None,
            "quest": quest.group(1),
        }
    return None


class StageGraphs:
    """Build and query private stage-graph indexes (header metadata only)."""

    def __init__(self, assets):
        self.assets, self.config = assets, assets.config
        self.root = self.config.artifacts / "stage-graphs"

    async def build(self):
        self.config.require_development()
        root = native_root(self.config)
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / (uuid.uuid4().hex + ".sqlite3")
        connection = sqlite3.connect(path)
        failures, skipped, count, entries = [], 0, 0, 0
        complete = False
        try:
            connection.executescript(
                """
                CREATE TABLE archives(
                  id INTEGER PRIMARY KEY, path TEXT UNIQUE, header_sha256 TEXT, bytes INTEGER,
                  domain TEXT, stage INTEGER, layer TEXT, cell_m INTEGER, cell_n INTEGER,
                  quest TEXT, entry_count INTEGER);
                CREATE TABLE entries(
                  archive INTEGER, entry INTEGER, name TEXT, normalized TEXT,
                  type_hash INTEGER, bytes INTEGER);
                CREATE INDEX archive_stage ON archives(domain, stage, layer, cell_m, cell_n);
                CREATE INDEX entry_type ON entries(type_hash);
                CREATE INDEX entry_archive ON entries(archive);
                """
            )
            paths = await asyncio.to_thread(
                lambda: sorted(
                    p
                    for pattern in (
                        "rom/stage/**/*.arc",
                        "rom/dl1/**/*.arc",
                        "rom/map/**/*.arc",
                        "rom/quest/**/*.arc",
                    )
                    for p in root.glob(pattern)
                )
            )
            if len(paths) > MAX_GRAPH_ARCHIVES:
                raise ToolFailure("index_limit", "Stage graph covers at most 10,000 archives.")
            for p in paths:
                p = contained(root, p)
                name = p.relative_to(self.config.game).as_posix()
                row = classify(p.relative_to(root).as_posix())
                if row is None:
                    skipped += 1
                    continue
                try:
                    sha, size, rows = await asyncio.to_thread(archive_header, p)
                except (OSError, ToolFailure) as exc:
                    failures.append({"archive": name, "error": str(exc)[:200]})
                    continue
                count += 1
                connection.execute(
                    "INSERT INTO archives VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        count,
                        name,
                        sha,
                        size,
                        row["domain"],
                        row["stage"],
                        row["layer"],
                        row["cell_m"],
                        row["cell_n"],
                        row["quest"],
                        len(rows),
                    ),
                )
                connection.executemany("INSERT INTO entries VALUES(?,?,?,?,?,?)", [(count, *r) for r in rows])
                entries += len(rows)
                if entries > 500000:
                    raise ToolFailure("index_limit", "Stage graph exceeded 500,000 entries.")
                if count % 100 == 0:
                    connection.commit()
            connection.commit()
            complete = True
        finally:
            connection.close()
            if not complete:
                path.unlink(missing_ok=True)
        sha = await asyncio.to_thread(digest, path)
        summary = {
            "archives": count,
            "entries": entries,
            "skipped_unclassified": skipped,
            "failed_archives": len(failures),
        }
        return {
            **self.assets.artifacts.put(
                "stage_graph",
                {"file": path.name, "sha256": sha, "summary": summary, "failures": failures[:50]},
                {
                    "evidence_class": "archive_header_index",
                    "private": True,
                    "limitations": "Header metadata and name-derived classification only; "
                    "runtime loading, payload equality and engine semantics are not inferred.",
                },
            ),
            "summary": summary,
        }

    @contextmanager
    def connect(self, graph_id):
        doc = self.assets.artifacts.get(graph_id)
        if doc["kind"] != "stage_graph":
            raise ToolFailure("graph_invalid", "Select a stage graph artifact.")
        path = contained(self.root, self.root / relative_name(doc["data"]["file"]))
        if path.stat().st_size > 512 * 1024 * 1024 or digest(path) != doc["data"]["sha256"]:
            raise ToolFailure("graph_changed", "Stage graph file hash changed; rebuild it.")
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def summary(self, graph_id):
        with self.connect(graph_id) as db:
            domains = [
                dict(r)
                for r in db.execute(
                    "SELECT domain, COUNT(*) AS archives, SUM(entry_count) AS entries,"
                    " SUM(bytes) AS bytes FROM archives GROUP BY domain ORDER BY domain"
                )
            ]
            stages = [
                dict(r)
                for r in db.execute(
                    "SELECT stage, COUNT(*) AS archives,"
                    " SUM(layer='nav') AS nav_archives, SUM(layer='om') AS om_archives,"
                    " SUM(layer='set') AS set_archives, SUM(cell_m IS NOT NULL) AS cell_archives"
                    " FROM archives WHERE stage IS NOT NULL AND domain IN ('stage','dl1')"
                    " GROUP BY stage ORDER BY stage"
                )
            ]
        return {
            "domains": domains,
            "stages": stages,
            "limitations": "Name-derived classification over ARC headers; presence of an archive "
            "does not establish that the engine loads it.",
        }

    def inspect(self, graph_id, stage, type_limit=30):
        if not 0 <= stage <= 999:
            raise ToolFailure("invalid_parameters", "Stage numbers are 0-999.")
        registry = {f["type_hash"]: f for f in STAGE_FORMATS}
        with self.connect(graph_id) as db:
            layers = [
                dict(r)
                for r in db.execute(
                    "SELECT domain, layer, COUNT(*) AS archives, SUM(entry_count) AS entries,"
                    " SUM(bytes) AS bytes, MIN(cell_m) AS m_min, MAX(cell_m) AS m_max,"
                    " MIN(cell_n) AS n_min, MAX(cell_n) AS n_max"
                    " FROM archives WHERE stage=? GROUP BY domain, layer ORDER BY domain, layer",
                    (stage,),
                )
            ]
            if not layers:
                raise ToolFailure("stage_not_found", "No archives classify to this stage in the graph.")
            types = [
                dict(r)
                for r in db.execute(
                    "SELECT e.type_hash, COUNT(*) AS entries, SUM(e.bytes) AS bytes"
                    " FROM entries e JOIN archives a ON e.archive=a.id WHERE a.stage=?"
                    " GROUP BY e.type_hash ORDER BY entries DESC LIMIT ?",
                    (stage, type_limit),
                )
            ]
        for row in types:
            known = registry.get(row["type_hash"])
            row["type_hash"] = f"{row['type_hash']:08x}"
            row["format"] = (
                {k: known[k] for k in ("extension", "class_name", "role", "name_source", "write_path")}
                if known
                else None
            )
        return {
            "stage": stage,
            "layers": layers,
            "entry_types": types,
            "limitations": "Unlisted formats are unclassified, not absent; format names keep the "
            "registry's per-entry provenance and candidates stay candidates.",
        }

    def cells(self, graph_id, stage, layer="split", offset=0, limit=50):
        if layer not in {*LAYER_DIRS, "map_tile"}:
            raise ToolFailure("invalid_parameters", "Unknown cell layer.")
        with self.connect(graph_id) as db:
            total = db.execute(
                "SELECT COUNT(*) FROM archives WHERE stage=? AND layer=? AND cell_m IS NOT NULL",
                (stage, layer),
            ).fetchone()[0]
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT cell_m, cell_n, path, header_sha256, bytes, entry_count FROM archives"
                    " WHERE stage=? AND layer=? AND cell_m IS NOT NULL"
                    " ORDER BY cell_m, cell_n LIMIT ? OFFSET ?",
                    (stage, layer, limit, offset),
                )
            ]
        return {
            "stage": stage,
            "layer": layer,
            "cells": rows,
            "total": total,
            "next_offset": offset + limit if offset + limit < total else None,
        }

    def archives(self, graph_id, stage, layer=None, offset=0, limit=50):
        with self.connect(graph_id) as db:
            where, params = "stage=?", [stage]
            if layer is not None:
                where += " AND layer=?"
                params.append(layer)
            total = db.execute(f"SELECT COUNT(*) FROM archives WHERE {where}", params).fetchone()[0]
            rows = [
                dict(r)
                for r in db.execute(
                    f"SELECT id, path, domain, layer, cell_m, cell_n, quest, header_sha256, bytes,"
                    f" entry_count FROM archives WHERE {where} ORDER BY path LIMIT ? OFFSET ?",
                    [*params, limit, offset],
                )
            ]
        return {
            "archives": rows,
            "total": total,
            "next_offset": offset + limit if offset + limit < total else None,
        }


def format_registry(query=""):
    """Static stage-format registry with provenance; independent of any graph."""
    normalized = query.casefold()
    rows = [
        {**f, "type_hash": f"{f['type_hash']:08x}"}
        for f in STAGE_FORMATS
        if normalized in f["extension"] or normalized in f["class_name"].casefold() or normalized in f["role"]
    ]
    return {
        "formats": rows,
        "total": len(rows),
        "provenance": "Pinned Gibbed.MT DDDA project tables and locally observed entry paths; "
        "see MAP_EDITOR_PLAN.md section 2.3. Candidates are unconfirmed.",
    }
