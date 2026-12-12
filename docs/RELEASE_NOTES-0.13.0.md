# Dragons Dogma Dark MCP 0.13.0 — Experimental

Created by **Thingolus**. A local development toolkit for Dragon's Dogma: Dark Arisen with **176 typed MCP tools**.

This release adds a **monster creator**, a **creature importer** and **scenery of your own** to the map editor of 0.12.

## New: monsters

- **Monster creator:** `create_monster` makes a named variant of a shipped creature with its size, strength ratios, experience and sensing changed; `spawn_monster` places a pack of one to twelve on shipped ground. The editor page has a **Monsters** tab that does both. Seen in game: goblins at 2.5 times their size fight at that size and pay the set experience.
- **Creature importer:** `export_creature_files` and `import_creature` write a creature's model, material, texture and motion files to a private folder and read the edited files back into a private repack. A creature with its own skeleton, motions, hit volumes and lock-on points takes a shipped creature's place when the skeleton keeps that creature's joint numbers.
- **Model builder:** `build_creature_model` turns weighted triangles in a JSON file into a creature model on a shipped skeleton, so the shipped motions move a shape made outside the game. Its example, a tin robot, walks, fights and dies as the goblin.

Read the [monster guide](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.13.0/docs/MONSTERS.md).

## New: scenery of your own

- `add_scenery` places a model from a JSON or glTF file (or the built-in cottage) on any cell the game ships with terrain; `build_scenery_area` and `build_new_land` take the same pieces as `scenery`, and the editor page's New land tab has a Scenery card.
- The model is drawn in the cell's rock, a borrowed stone, or its own PNG picture, which becomes a new texture and material. It is solid: walls stop the party, and level parts are stood on.
- Seen in game: a cottage beside Gran Soren's west bridge, on an island area and on new land over an empty cell; the party walked in through its doorway.

Read [scenery of your own](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.13.0/docs/MAP_EDITOR.md#scenery-of-your-own) in the map editor guide.

## What does not work yet

- Creatures taken from a cell's own enemy set (a cyclops, wolves) did not appear in four trials; the goblins of the stage-wide set did.
- Strength ratios are written to the record but showed no clear effect in two trials.
- The game's list of creature kinds is not extended: a creature name the game does not ship places nothing, so an import takes a shipped creature's place.
- Scenery models and pictures read from files, and glTF input, pass the synthetic tests but were not tried in game; only the built-in cottage was.
- Scenery is part of the ground: it does not move or break, does not show on the minimap and is not in the far view.
- The limits of 0.12 remain: the minimap stays blank on new areas, and enemies and the place-name banner do not appear on land built over empty cells.

## Downloads

- **Nexus/manual Windows setup:** `Dragons-Dogma-Dark-MCP-0.13.0-Experimental.zip`. Extract into a separate writable folder and follow `START_HERE.txt`. This ZIP contains plain source files and no nested archives.
- **Python installation:** `dragons_dogma_dark_mcp-0.13.0-py3-none-any.whl`.
- **Source distribution:** `dragons_dogma_dark_mcp-0.13.0.tar.gz`.
- `SHA256SUMS` verifies all release assets. `NEXUS_LISTING.md` contains the prepared Nexus upload fields and description.

Use Python 3.13 and uv for the tested setup. An MCP client with local stdio support is required. The editors need your own copy of the game and the development profile; the default profile is read-only. Native features additionally require Windows, the exact supported Steam game build and the prerequisites in [operations](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.13.0/docs/OPERATIONS.md).

## Validation and limits

903 Windows Python tests pass with Ruff lint and format checks. The new tests are synthetic; in-game observations are recorded separately in [validation](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.13.0/docs/VALIDATION.md), the monster guide and the trials list.

This is an experimental developer release. Back up your files before editing assets or applying a build. No game assets, saves, native binaries or private traces are included.

MIT licensed. Preserve Thingolus's copyright and all included third-party notices.
