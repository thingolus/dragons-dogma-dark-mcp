"""MCP tools of the monster creator: bases, definitions, and packs placed in the open world.

Copyright (c) 2026 Thingolus. MIT.
"""

from typing import Annotated

from pydantic import Field

from .map_tools import CandidateName, Cell
from .stage_tools import BaseArchive, Coordinate

Creature = Annotated[str, Field(pattern=r"^em\d{4}[A-Za-z0-9_]{0,3}$")]
WorkName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")]
MonsterName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")]
Ratio = Annotated[float, Field(ge=0.05, le=50)]


def register_tools(mcp, app):
    from . import creature_model, creatures, map_candidates, monsters
    from .server import Read, Result, Write

    @mcp.tool(annotations=Read)
    async def list_monster_bases(cell: Cell | None = None) -> Result:
        """List the creatures a monster can be made from: the enemy records of the open world's stage-wide enemy sets, or with cell (such as 50m61n) of that cell's enemy sets. Each record gives its set, record number, class (type), creature archive name (em####), scale and any strength ratios it already carries. Read-only."""

        return await app.invoke("list_monster_bases", lambda: monsters.bases(app.config, app.assets, cell))

    @mcp.tool(annotations=Write)
    async def create_monster(
        name: MonsterName,
        source: Annotated[int, Field(ge=0, le=511)],
        record: Annotated[int, Field(ge=0, le=9999)] | None = None,
        cell: Cell | None = None,
        scale: Annotated[float, Field(ge=0.2, le=6)] = 1.0,
        hp: Ratio | None = None,
        attack: Ratio | None = None,
        defence: Ratio | None = None,
        magic: Ratio | None = None,
        magic_defence: Ratio | None = None,
        experience: Annotated[int, Field(ge=0, le=1000000)] | None = None,
        sense: Annotated[float, Field(ge=0.1, le=10)] | None = None,
    ) -> Result:
        """Define a monster: one enemy record (list_monster_bases: source set, record, and cell for a cell's set) made larger or smaller (scale) and stronger or weaker (hp, attack, defence, magic, magic_defence as ratios of the creature's own values), with the experience it pays and how far it senses (sense, a ratio). Saved as a private note under private/monsters/; nothing in the game changes until spawn_monster. The creature's look, moves and shown name stay the base creature's: this makes variants, not new kinds. Seen in game (12 December 2026, MON1): goblins at scale 2.5 stood and fought at that size and paid the set experience; the strength ratios were written but not measured."""

        def run():
            app.config.require_development()
            return monsters.create(
                app.config,
                app.assets,
                name,
                source,
                record,
                cell,
                scale=scale,
                hp=hp,
                attack=attack,
                defence=defence,
                magic=magic,
                magic_defence=magic_defence,
                experience=experience,
                sense=sense,
            )

        return await app.invoke("create_monster", run)

    @mcp.tool(annotations=Read)
    async def list_creature_files(
        creature: Creature,
        query: Annotated[str, Field(max_length=80)] = "",
        offset: Annotated[int, Field(ge=0, le=5000)] = 0,
        limit: Annotated[int, Field(ge=1, le=60)] = 40,
    ) -> Result:
        """List the model, material, texture, motion, hit-volume and lock-on files of an installed creature archive (creature is its name under nativePC/rom/enemy, such as em0100): role, size, and bones and meshes, texture size and format, or motion slots. These are the files import_creature can replace. Read-only."""

        return await app.invoke(
            "list_creature_files", lambda: creatures.files(app.config, creature, query, offset, limit)
        )

    @mcp.tool(annotations=Read)
    async def list_creature_slots(refresh: bool = False) -> Result:
        """List every installed creature archive: its main model, bone count and joint numbers, and how many layout records of the shipped stages place it. An imported creature takes a shipped one's place everywhere, so a rarely placed creature costs least, and the imported model must keep the listed joint numbers. The first call reads every stage archive (a minute or two) and keeps the counts in a private file; refresh counts again."""

        return await app.invoke("list_creature_slots", lambda: creatures.slots(app.config, refresh))

    @mcp.tool(annotations=Write)
    async def export_creature_files(creature: Creature, work: WorkName, images: bool = False) -> Result:
        """Write a creature's model (.mod), material (.mrl), texture (.tex), motion (.lmt), hit-volume (.col) and lock-on (.lockon) files to the private work folder private/creature-import/<work>/ for editing in outside tools; images also writes a .png beside each texture that can be decoded. The folder must be new or empty. Game files stay private; nothing in the game directory changes."""

        def run():
            app.config.require_development()
            return creatures.export_files(app.config, creature, work, images)

        return await app.invoke("export_creature_files", run)

    @mcp.tool(annotations=Write)
    async def import_creature(
        creature: Creature, work: WorkName, save_as: CandidateName | None = None
    ) -> Result:
        """Import a monster into a shipped creature's place: build a private repack of the creature's archive from the work folder private/creature-import/<work>/. Every .mod, .mrl, .tex, .lmt, .col or .lockon there that differs from the shipped file replaces it (a .png or .dds beside a texture replaces it at the same size); files at new paths under model/, motion/, effect/ or collision/ are added, so a material can name new textures. Each file is checked for its format; a model may have its own skeleton but must keep every joint number of the shipped model (a model lacking some closed the game; hit volumes and lock-on files are checked by their first bytes only), and a motion list missing slots the shipped one fills is warned about. The game places creatures by a fixed list of names, so the import takes the place of the shipped creature wherever it appears; which motion plays when, hit timing and the shown name stay that creature's. save_as saves the archive as a candidate for apply_map_candidate. In game, a shipped creature's body with another skeleton, its own motion lists, hit volumes and lock-on points fought in the goblin's place; files made outside the game are untried."""

        def run():
            app.config.require_development()
            report = creatures.import_files(app.assets, app.config, creature, work)
            report["archives"] = [{"target": report["target"], "archive_id": report["repacked_archive_id"]}]
            if save_as is not None:
                report["candidate"] = map_candidates.save(
                    app.config,
                    app.assets,
                    save_as,
                    100,
                    report["archives"],
                    f"creature {creature} from {work}",
                )
            return report

        return await app.invoke("import_creature", run)

    @mcp.tool(annotations=Read)
    async def list_creature_bones(
        creature: Creature, model: Annotated[str, Field(max_length=120)] = ""
    ) -> Result:
        """List the bones of an installed creature's model (the one with the most bones, or model as list_creature_files names it): joint number, parent joint and bind position in model units (y up, facing +z), and the range positions may take. build_creature_model weights new geometry to these joints. Read-only."""

        return await app.invoke(
            "list_creature_bones", lambda: creature_model.list_bones(app.config, creature, model)
        )

    @mcp.tool(annotations=Write)
    async def build_creature_model(
        creature: Creature,
        work: WorkName,
        geometry: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}\.json$")] = "model.json",
        model: Annotated[str, Field(max_length=120)] = "",
        example: bool = False,
    ) -> Result:
        """Make a creature model from outside geometry on a shipped creature's bones. Reads private/creature-import/<work>/<geometry>, a JSON file {"vertices": [{"position": [x, y, z], "normal": [x, y, z], "uv": [u, v], "weights": [[joint, weight], ...]}], "triangles": [[a, b, c], ...]}: positions in the bind pose list_creature_bones gives, one to four joint weights a vertex, triangles counter-clockwise seen from outside, normals optional (smoothed when left out), at most 65,535 vertices. Writes the model file into the work folder in place of the creature's own (model, default the one with the most bones); import_creature then takes it. The shipped skeleton, materials and motions stay, so the creature's motions move the new shape; the new model is one mesh on the shipped model's first skinned material, without the shipped armour pieces, damage states and distance versions. example=true writes a ready geometry file and colour pictures first: a tin robot for a creature with the goblin's joints (em0100). Seen in game (12 December 2026, GEN1 to GEN6): that robot stood, walked, fought and died as the goblin. Shadows and other creatures are untried."""

        def run():
            app.config.require_development()
            return creature_model.build_model(app.config, creature, work, geometry, model, example)

        return await app.invoke("build_creature_model", run)

    @mcp.tool(annotations=Read)
    async def list_monsters() -> Result:
        """List the saved monsters (private/monsters/): name, base record and changes. Read-only."""

        return await app.invoke("list_monsters", lambda: monsters.listing(app.config))

    @mcp.tool(annotations=Write)
    async def spawn_monster(
        name: MonsterName,
        at: Annotated[list[Coordinate], Field(min_length=2, max_length=2)],
        count: Annotated[int, Field(ge=1, le=12)] = 1,
        spacing: Annotated[float, Field(ge=50, le=2000)] = 300.0,
        any_hour: bool = True,
        base_archives: Annotated[list[BaseArchive], Field(max_length=16)] | None = None,
        save_as: CandidateName | None = None,
    ) -> Result:
        """Place a pack of a saved monster in the open world at [x, z]: count copies in a ring (spacing apart) on shipped ground, as a new stage-wide enemy set under a free group number in a private copy of the master archive. The base set's story conditions come along and are reported; any_hour lets the pack be out at all hours. Every place must be over ground the game shipped with (not over new land on empty cells). base_archives continues an earlier candidate's master archive, so several packs or an area build can share one candidate; save_as stores the result as a named candidate for check_map_candidate and apply_map_candidate. Nothing is deployed."""

        def run():
            app.config.require_development()
            full = monsters.spawn(
                app.assets,
                app.config,
                name,
                list(at),
                count,
                spacing,
                any_hour,
                [(b.target, b.archive_id) for b in base_archives or []],
            )
            keys = ("monster", "count", "changes", "base", "set", "units", "positions", "conditions")
            report = {key: full[key] for key in keys}
            report["archives"] = [
                {"target": a["target"], "archive_id": a["repacked_archive_id"], "verdict": a["verdict"]}
                for a in full["archives"]
            ]
            report.update(
                warnings=full["warnings"], verified=full["verified"], native_acceptance="unverified"
            )
            if save_as is not None:
                pairs = [
                    {"target": a["target"], "archive_id": a["repacked_archive_id"]} for a in full["archives"]
                ]
                report["candidate"] = map_candidates.save(
                    app.config, app.assets, save_as, 100, pairs, f"{count} x monster {name} at {list(at)}"
                )
            return report

        return await app.invoke("spawn_monster", run)
