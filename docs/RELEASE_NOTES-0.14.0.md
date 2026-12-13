# Dragons Dogma Dark MCP 0.14.0 — Experimental

Created by **Thingolus**. A local development toolkit for Dragon's Dogma: Dark Arisen with **177 typed MCP tools**.

This release adds **teleports** and two more built-in models, and corrects what the guide said about walking across new land.

## New

- **Teleports:** `add_teleport` joins two places of the open world. Each end gets a walk-in door area, by default between the pillars of a stone archway; walking in loads the world with the party in front of the other end. `two_way: false` makes it one way, `marker: null` leaves the door unseen. Seen in game both ways between Gran Soren's west bridge and a place seven cells south.
- **More built-in scenery:** `archway` (a stone gateway) and `bridge` (a plank bridge 4 m wide and 20 m long whose deck top is its foot) beside the cottage. Both were seen in game; the party walked along the bridge.

Read [teleports](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.14.0/docs/MAP_EDITOR.md#teleports) in the map editor guide.

## A correction

Earlier versions of the guide said new land more than one cell out can be walked onto. That came from debug position writes. Walked with real key presses on two eight-cell strips, the party was held 535 units inside the border of the new cell it arrived on, with the ground beyond in view. So with `build_new_land`:

- each new cell beside shipped land is walked on when it has its own entry point;
- the party cannot walk from one new cell into the next, and cells further out are scenery to look at;
- `build_new_land` now warns about this for every block of more than one cell.

For a large land walked from end to end, rebuild scenery cells with `build_scenery_area` (up to eight cells).

## What does not work yet

- A teleport shows the game's loading screen and no prompt. An end on new land or on a scenery area was not tried with this tool.
- The limits of 0.13 and 0.12 remain: creatures from a cell's own enemy set did not appear, strength ratios were not confirmed, the minimap stays blank on new areas, and enemies and the place-name banner do not appear on land built over empty cells.

## Downloads

- **Nexus/manual Windows setup:** `Dragons-Dogma-Dark-MCP-0.14.0-Experimental.zip`. Extract into a separate writable folder and follow `START_HERE.txt`. This ZIP contains plain source files and no nested archives.
- **Python installation:** `dragons_dogma_dark_mcp-0.14.0-py3-none-any.whl`.
- **Source distribution:** `dragons_dogma_dark_mcp-0.14.0.tar.gz`.
- `SHA256SUMS` verifies all release assets. `NEXUS_LISTING.md` contains the prepared Nexus upload fields and description.

Use Python 3.13 and uv for the tested setup. An MCP client with local stdio support is required. The editors need your own copy of the game and the development profile; the default profile is read-only.

## Validation and limits

906 Windows Python tests pass with Ruff lint and format checks. The new tests are synthetic; in-game observations are recorded separately in [validation](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.14.0/docs/VALIDATION.md) and the [trials list](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.14.0/docs/MAP_EDITOR_TRIALS.md).

This is an experimental developer release. Back up your files before editing assets or applying a build. No game assets, saves, native binaries or private traces are included.

MIT licensed. Preserve Thingolus's copyright and all included third-party notices.
