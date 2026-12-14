DRAGONS DOGMA DARK MCP 0.16.0 - EXPERIMENTAL
Created by Thingolus. MIT license; retain the included notices.

A local mod-development toolkit for Dragon's Dogma: Dark Arisen.
Connect an MCP-compatible AI client to 183 typed research, asset-editing,
map-editing, monster, SDK and diagnostic tools. New in 0.16: a second
layer of ground over the map that takes enemies and NPCs, copied NPCs,
and creature models on another creature's skeleton. Since 0.15: chests and
other shipped objects with chosen contents, six more built-in models,
a fort, camp or village in one call, and teleports and scenery on new
land. Since 0.14: teleports between two places of the open world. Since 0.13: a monster creator, a
creature importer and scenery of your own, on top of 0.12's map editor for the open world. This download is a Python source package.

MANUAL INSTALLATION

1. Install Python 3.13+ and uv. Use Python 3.13 for the tested setup.
   Python: https://www.python.org/downloads/
   uv: https://docs.astral.sh/uv/getting-started/installation/
2. Extract this folder somewhere writable, for example C:\ModTools\DDDA-MCP.
   Keep it separate from the game folder. Do not install it through Vortex.
3. Open PowerShell in the extracted folder and run:

   uv sync --locked --no-dev --python 3.13
   Copy-Item config/local.example.json config/local.json

4. Edit config/local.json. Set game_root to your DDDA installation using
   forward slashes in JSON, for example:

   "game_root": "C:/Program Files (x86)/Steam/steamapps/common/DDDA"

   Leave profile as "read_only" for the initial setup. Core tools use the
   bundled research when coop_source_root does not exist. The optional
   co-op integration requires a separate reviewed checkout.
5. Run:

   .venv/Scripts/python.exe -m ddda_mcp --check
   .venv/Scripts/python.exe -m ddda_mcp --print-client-config

6. Add the generated mcpServers entry to your client's MCP configuration,
   then reconnect the client. A client that supports local MCP over stdio
   is required. Codex users with its CLI installed can instead run:

   .venv/Scripts/python.exe scripts/connect_codex.py

7. Start with project_status, verify_upstream and lookup_symbol.

MAP EDITOR (EXPERIMENTAL)

Set profile to "development" (read docs/OPERATIONS.md first), then run:

   .venv/Scripts/python.exe scripts/stage_viewer.py --port 8787

and open http://127.0.0.1:8787/ in a browser. The New land tab has ready
examples; the Try tab puts a saved build into the game directory and takes
it out again (close the game first; saves are backed up). AI clients can
do the same with build_new_land, build_scenery_area, preview_land_shape,
map_editor_examples and the *_map_candidate tools. Read docs/MAP_EDITOR.md:
it says for each part what was seen in the game and what does not work
yet (the minimap on new areas; enemies and place-name banners on land
built over empty cells).

TELEPORTS (NEW IN 0.14, EXPERIMENTAL)

add_teleport joins two places of the open world: a walk-in door at each
end, marked by a stone archway, leads in front of the other end. The
built-in models are now cottage, archway and bridge. Note: the party
cannot walk from one new cell of build_new_land into the next; each new
cell is reached by its own entry point (docs/MAP_EDITOR.md).

MONSTERS AND SCENERY (SINCE 0.13, EXPERIMENTAL)

The editor page's Monsters tab makes a sized variant of a listed creature
and builds a pack at a place picked on the map (create_monster and
spawn_monster through MCP). import_creature and build_creature_model put
an outside model, textures and motions in a shipped creature's place.
add_scenery, and the Scenery card of the New land tab, place a model of
your own (JSON or glTF in private/scenery, or the built-in cottage) with
its own PNG picture. Read docs/MONSTERS.md and docs/MAP_EDITOR.md for
what was seen in the game: creatures from a cell's own enemy set did not
appear, and strength ratios were not confirmed.

DEVELOPMENT AND LIVE FEATURES

Read docs/OPERATIONS.md and docs/GENERAL_MODDING.md before changing profile
to "development". Enable the optional Frida dependency with:

   uv sync --locked --no-dev --extra live --python 3.13

Live tools require Windows, the exact supported Steam DDDA executable,
an offline owned session and the documented runtime/bridge prerequisites.
The standalone C++ SDK requires Visual Studio C++ build tools and CMake.
Full co-op control additionally requires its optional source checkout and
verified developer runtime. Standalone observation has no input provider.

The package contains code, documentation, licensed research and examples.
It contains no game assets, saves, compiled DLLs or decompiler databases.
Dependency installation requires an internet connection.

EXPERIMENTAL LIMITS

Supported formats and fields are deliberately bounded. Long-session native
stability, some combat/revival/loot outcomes and real crashing-mod isolation
remain unverified. Read docs/VALIDATION.md for evidence and exact limits.
Back up your own files before editing or enabling development operations.
Keep private traces, saves and dumps out of public reports.

UPDATING OR REMOVING

Stop the MCP client/server before updating. Keep your existing local
configuration and private evidence separate from a fresh extracted version.
If development tools applied profiles or deployments, restore those using
the documented recovery/rollback workflow before removing the toolkit.
For an unused read-only installation, remove its client entry and folder.

SOURCE AND SUPPORT

https://github.com/thingolus/dragons-dogma-dark-mcp
https://github.com/thingolus/dragons-dogma-dark-mcp/issues

Include version, Windows/Python versions, tool name, expected result and a
minimal reproduction. Do not upload game files, saves, dumps or credentials.
