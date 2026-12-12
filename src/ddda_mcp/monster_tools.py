"""MCP tools of the monster creator: bases, definitions, and packs placed in the open world.

Copyright (c) 2026 Thingolus. MIT.
"""

from typing import Annotated

from pydantic import Field

from .map_tools import CandidateName, Cell
from .stage_tools import BaseArchive, Coordinate

MonsterName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")]
Ratio = Annotated[float, Field(ge=0.05, le=50)]


def register_tools(mcp, app):
    from . import map_candidates, monsters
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
