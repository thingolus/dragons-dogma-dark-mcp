# Dragons Dogma Dark MCP 0.12.0 — Experimental

Created by **Thingolus**. A local development toolkit for Dragon's Dogma: Dark Arisen with **164 typed MCP tools**.

This release adds an experimental **map editor** for the open world, usable from a local browser page and from an MCP client.

## New: the map editor

- **New areas on scenery cells** (shipped cells nothing walks on): ground with hills or a generated landform, grass, forests, enemies, copied objects, a place name, the world-map drawing and a far view. Up to eight cells.
- **New land on empty cells**, up to 4 by 4, including generated continents with a mountain range.
- **Round stone towers** with a walkable ramp and battlements.
- **Editing existing places:** move or copy placements, sculpt terrain with brushes, lay new ground inside a stage, rename places, add doors and start positions.
- **A local editor page** (`scripts/stage_viewer.py`): the world map, tabs for each kind of edit, examples that fill the form, a preview of a generated land, and a tab that puts a saved build into the game directory and takes it out again.
- **The same through MCP:** `build_new_land`, `build_scenery_area`, `preview_land_shape`, `map_editor_examples`, and `save_`, `list_`, `check_`, `apply_` and `restore_map_candidate`.

Read the [map editor guide](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.12.0/docs/MAP_EDITOR.md); the [trials](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.12.0/docs/MAP_EDITOR_TRIALS.md) list what was seen in the game.

## What does not work yet

- The minimap stays blank on new areas.
- Enemies and the place-name banner do not appear on land built over empty cells; they do on scenery cells.
- Trees and grass grow only on cells beside a shipped cell that has a detail archive.
- Playing after `apply_map_candidate` with the game started normally has not been observed (trials used a private launcher), and nothing was tried with the co-op runtime loaded.

## Also in this release

Everything from 0.11.1, plus the fixes made on the main branch since (job-submitting tools, parameter bounds, `list_artifacts`, GMD text diff and search, recovery hardening). See the changelog.

## Downloads

- **Nexus/manual Windows setup:** `Dragons-Dogma-Dark-MCP-0.12.0-Experimental.zip`. Extract into a separate writable folder and follow `START_HERE.txt`. This ZIP contains plain source files and no nested archives.
- **Python installation:** `dragons_dogma_dark_mcp-0.12.0-py3-none-any.whl`.
- **Source distribution:** `dragons_dogma_dark_mcp-0.12.0.tar.gz`.
- `SHA256SUMS` verifies all release assets. `NEXUS_LISTING.md` contains the prepared Nexus upload fields and description.

Use Python 3.13 and uv for the tested setup. An MCP client with local stdio support is required. The map editor needs your own copy of the game and the development profile; the default profile is read-only. Native features additionally require Windows, the exact supported Steam game build and the prerequisites in [operations](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.12.0/docs/OPERATIONS.md).

## Validation and limits

887 Windows Python tests pass with Ruff lint and format checks. Map editor tests are synthetic; in-game observations are recorded separately in [validation](https://github.com/thingolus/dragons-dogma-dark-mcp/blob/v0.12.0/docs/VALIDATION.md) and the trials list.

This is an experimental developer release. Back up your files before editing assets or applying a build. No game assets, saves, native binaries or private traces are included.

MIT licensed. Preserve Thingolus's copyright and all included third-party notices.
