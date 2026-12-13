# Dragons Dogma Dark MCP 0.15.0 — Experimental

Created by **Thingolus**. A local development toolkit for Dragon's Dogma: Dark Arisen with **180 typed MCP tools**.

This release adds **chests and other placed objects**, **six more built-in models**, **scenery kits**, and teleports and scenery on new land.

## New

- **Chests and other objects:** `add_placed_objects` places a chest, a large chest, a pickup or any object the open world ships (`list_placeable_objects` names them), with an item-set table or one item number as contents. In game a chest on the west bridge opened and gave an item from its table; a chest, a large chest, a crate and a pickup stood on new land and the pickup was taken.
- **Six more built-in models:** `stairs`, `wall`, `fence`, `watchtower`, `ruin` and `dock`, placed with `add_scenery`. All were drawn in game; the stairs' landing and the wall's walk held the party. The stairs are drawn as steps and stood on as a ramp.
- **Scenery kits:** `add_scenery_kit` builds a `fort`, a `camp` or a `village` in one call with every piece at one height. The fort was seen in game on new land and entered through its gate.
- **Teleports and scenery on new land:** `add_teleport` and `add_scenery` take a place on new land when the land's shipped archives are given as `base_archives`. A teleport between new land and the west bridge worked both ways.
- **Map viewer:** door areas, teleports included, are drawn as boxes with a line to the entry point each leads to.

Read [chests and other shipped objects](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.15.0/docs/MAP_EDITOR.md#chests-and-other-shipped-objects) in the map editor guide.

## Fixes and speed

- `add_teleport` with an end turned past half a circle was refused after the archways were built; the entry angle is now brought into range.
- `add_teleport` takes 5.6 s the first time and 2.8 s after that in one session (9.1 s and 7.5 s before).

## What does not work yet

Tried for this release and not working:

- Enemies and NPCs on new land over empty cells: enemy and NPC records added to a layout that always loads did not appear. Enemies there are still limited to guards beside the land; shops and NPCs on new areas are not possible yet.
- Objects on new land only appear when written to the static layout of the cell right beside it. When such a chest refills is not known.

Not confirmed: the camp and village kits were built in game but the screenshots faced away from them. A teleport end on a rebuilt scenery area was not tried.

Still open from earlier versions, not worked on in this release: the minimap stays blank on new areas; the place-name banner is missing on land over empty cells; trees and grass on new land need a shipped neighbour; creatures from a cell's own enemy set do not appear and strength ratios are unconfirmed; models are opaque with one picture each; there is no music or time-of-day mood per area; a teleport shows the loading screen and no prompt; the party cannot walk from one new cell into the next.

## Downloads

- **Nexus/manual Windows setup:** `Dragons-Dogma-Dark-MCP-0.15.0-Experimental.zip`. Extract into a separate writable folder and follow `START_HERE.txt`. This ZIP contains plain source files and no nested archives.
- **Python installation:** `dragons_dogma_dark_mcp-0.15.0-py3-none-any.whl`.
- **Source distribution:** `dragons_dogma_dark_mcp-0.15.0.tar.gz`.
- `SHA256SUMS` verifies all release assets. `NEXUS_LISTING.md` contains the prepared Nexus upload fields and description.

Use Python 3.13 and uv for the tested setup. An MCP client with local stdio support is required. The editors need your own copy of the game and the development profile; the default profile is read-only.

## Validation and limits

914 Windows Python tests pass with Ruff lint and format checks. The new tests are synthetic; in-game observations are recorded separately in [validation](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.15.0/docs/VALIDATION.md) and the [trial table](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.15.0/docs/MAP_EDITOR_TRIALS.md).

This is an experimental developer release. Back up your files before editing assets or applying a build. No game assets, saves, native binaries or private traces are included.

MIT licensed. Preserve Thingolus's copyright and all included third-party notices.
