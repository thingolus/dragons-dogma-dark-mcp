# Dragons Dogma Dark MCP 0.16.0 — Experimental

Created by **Thingolus**. A local development toolkit for Dragon's Dogma: Dark Arisen with **183 typed MCP tools**.

This release adds **a second layer of ground over the map**, **copied NPCs**, a **minimap and everything else on 43 more cells**, and **creature models on another creature's skeleton**.

## New

- **A second layer of ground:** `add_ground_layer` adds ground at another height over open-world cells that ship terrain, beside the ground they already have. The game decides by cell, not by height, whether an enemy or an NPC may exist, so a layer takes everything the empty cells refuse. One rectangle covers up to 16 cells, with hills or a relief, and a rim built as a wall of about 61 degrees. The height is free: a terrace that rises out of the old ground and is walked onto by a ramp, a plateau, or a platform 150 m up reached by a door. In game the party arrived by door, a copied guard walked up and talked, sixteen copied goblins attacked and were fought, the minimap worked, a new place name showed its banner, and the rim wall stopped walking and jumping.
- **NPCs:** `inspect_stage_npcs` lists the open world's NPC records that a script places, and `add_stage_npc` copies one to another place on shipped ground with its script's places moved along. `build_scenery_area` takes up to four as `npcs`. In game a gate guard copied onto an island walked up to the party and spoke.
- **Everything on one cell:** 43 cells ship terrain and a minimap tile and nothing that walks. `build_scenery_area` takes them as scenery cells and redraws the tile, so an area there has enemies, NPCs, the place-name banner and a minimap together. `list_world_cells` names them.
- **Minimap on new land:** `build_new_land` redraws the minimap tile on the 17 empty cells that ship one and reports the cells it cannot draw for.
- **Creature models on another skeleton:** `build_creature_model` builds onto any shipped creature's bones. A generated colossus of 1,816 vertices on the cyclops's 66 bones, put in the goblin's place with the cyclops's motions, walked, struck and was fought in game.

Read [a second layer](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.16.0/docs/MAP_EDITOR.md#a-second-layer-more-ground-over-the-same-map) in the map editor guide and [a model of your own](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.16.0/docs/MONSTERS.md#a-model-of-your-own-on-a-shipped-skeleton) in the monsters guide.

## Fixes

- `build_creature_model` on a creature other than the goblin copied its mesh record from a whole-body mesh that the game does not draw, so the new body was invisible while the enemy fought. It now skips such meshes. The goblin's result is unchanged.

## What does not work

Tried for this release, in game, and not working:

- **Enemies, NPCs and the place-name banner on new land over empty cells.** Records there are not created, a walker is held 535 units before the border, a script's position command removes an NPC it sends there, and a script's enemy-group command creates nothing. Which cells exist is the game's own record and is in no asset file. A layer over shipped cells or a scenery area is the way to more room; the map cannot grow sideways past the cells it ships.
- A layer with a gentle rim or none: the player walked off and died of the fall. Keep the default rim.
- A creature made from the hobgoblin record with only the goblin's motion lists replaced stood in the bind pose.

Limits of a layer: it is single-sided ground, not seen from below; each cell's piece takes that cell's ground material, so two unlike cells show a seam; the cell's waypoints stay on the old ground. A layer below the shipped ground was not tried.

Still open from earlier versions, not worked on in this release: a minimap on cells that ship no tile; trees and grass on new land need a shipped neighbour; creatures from a cell's own enemy set do not appear and strength ratios are unconfirmed; models are opaque with one picture each; there is no music or time-of-day mood per area; a teleport shows the loading screen and no prompt; the party cannot walk from one new cell into the next.

## Downloads

- **Nexus/manual Windows setup:** `Dragons-Dogma-Dark-MCP-0.16.0-Experimental.zip`. Extract into a separate writable folder and follow `START_HERE.txt`. This ZIP contains plain source files and no nested archives.
- **Python installation:** `dragons_dogma_dark_mcp-0.16.0-py3-none-any.whl`.
- **Source distribution:** `dragons_dogma_dark_mcp-0.16.0.tar.gz`.
- `SHA256SUMS` verifies all release assets. `NEXUS_LISTING.md` contains the prepared Nexus upload fields and description.

Use Python 3.13 and uv for the tested setup. An MCP client with local stdio support is required. The editors need your own copy of the game and the development profile; the default profile is read-only.

## Validation and limits

929 Windows Python tests pass with Ruff lint and format checks. The new tests are synthetic; in-game observations are recorded separately in [validation](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.16.0/docs/VALIDATION.md) and the [trial table](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.16.0/docs/MAP_EDITOR_TRIALS.md).

This is an experimental developer release. Back up your files before editing assets or applying a build. No game assets, saves, native binaries or private traces are included.

MIT licensed. Preserve Thingolus's copyright and all included third-party notices.
