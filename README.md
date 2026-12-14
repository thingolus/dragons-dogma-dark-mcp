# Dragons Dogma Dark MCP

A local Model Context Protocol toolkit for developing mods for **Dragon's Dogma: Dark Arisen (DDDA / Dragon's Dogma 1)**.

Created by **Thingolus**. Version **0.16.0** implements 183 typed MCP tools, five resource routes and eight guided workflow prompts over stdio. It reuses the co-op project's pinned research, signatures, runtime ABI, build targets, and deployment conventions.

Download the [experimental releases](https://github.com/thingolus/dragons-dogma-dark-mcp/releases). For a manual Windows installation, choose `Dragons-Dogma-Dark-MCP-0.16.0-Experimental.zip` and follow its `START_HERE.txt`. This is a developer toolkit with manual setup; keep it in a separate writable folder.

## New in 0.16: a second layer of ground, NPCs, creature models on another skeleton

- **A second layer:** `add_ground_layer` adds ground at another height over open-world cells that ship terrain, beside the ground they have. The game creates enemies and NPCs by cell, not by height, so a layer takes everything the empty cells refuse. One rectangle covers up to 16 cells, with hills or a relief and a rim wall; the height is free, from a terrace joined to the old ground by a ramp to a platform 150 m up. Seen in game: arrival by door, a guard who talks, goblins that fight, the minimap and a place-name banner. See [a second layer](docs/MAP_EDITOR.md#a-second-layer-more-ground-over-the-same-map).
- **NPCs:** `inspect_stage_npcs` lists the open world's scripted NPCs and `add_stage_npc` copies one to another place on shipped ground; `build_scenery_area` takes up to four. A copied gate guard walked up to the party and spoke.
- **Everything on one cell:** 43 more cells take enemies, NPCs, the place-name banner and a minimap together when rebuilt as a scenery area; `build_new_land` redraws the minimap tile on the 17 empty cells that ship one.
- **Creature models on another skeleton:** a generated colossus on the cyclops's 66 bones, in the goblin's place with the cyclops's motions, walked, struck and was fought in game. A fault that left such a body undrawn is fixed. See [MONSTERS.md](docs/MONSTERS.md).
- **What stays closed:** no enemy, NPC or place-name banner on new land over an empty cell. Every asset-side route was tried in game and is recorded in the [trial table](docs/MAP_EDITOR_TRIALS.md); a layer over shipped cells or a scenery area is the way to more room.

## Since 0.15: chests, more models, kits

- **Chests and other objects:** `add_placed_objects` places a chest, a large chest, a pickup or any object the open world ships, with an item-set table or one item as contents. Seen in game on shipped ground and on new land.
- **Six more built-in models:** `stairs`, `wall`, `fence`, `watchtower`, `ruin` and `dock`, and `add_scenery_kit` for a fort, a camp or a village in one call. The fort was seen in game.
- **Teleports and scenery on new land:** `add_teleport` and `add_scenery` take a place on new land. A teleport between new land and the west bridge worked both ways.
- **The map viewer** draws door areas, teleports included, with a line to where each leads.

## Since 0.14: teleports

- **Teleports:** `add_teleport` joins two places of the open world by a walk-in door at each end, marked by a stone archway. Seen in game both ways.
- **More built-in models:** `archway` and `bridge` (a plank bridge 20 m long) beside the cottage, placed with `add_scenery`. Both seen in game.
- **A correction:** the party cannot walk from one new cell of `build_new_land` into the next; each new cell is reached by its own entry point. See [how far out](docs/MAP_EDITOR.md#how-far-out).

## New in 0.13: monsters and scenery of your own

- **Monster creator:** sized and strengthened variants of the game's creatures, placed in packs on shipped ground (`create_monster`, `spawn_monster`, and a Monsters tab in the editor page). Seen in game: goblins at two and a half times their size that fight and pay the set experience.
- **Creature importer and model builder:** an outside model, textures, skeleton and motions take a shipped creature's place (`import_creature`), and weighted triangles become a creature model on a shipped skeleton (`build_creature_model`). Seen in game: a generated robot that walks, fights and dies as the goblin.
- **Scenery of your own:** a model from a JSON or glTF file with its own PNG picture, drawn and solid in the open world (`add_scenery`, and `scenery` on areas and new land). Seen in game: a cottage on shipped ground, on an island and on new land, walked into through its doorway.
- **Limits:** creatures taken from a cell's own enemy set did not appear, strength ratios are written but were not confirmed in game, and the game's list of creature kinds is not extended. See the [monster guide](docs/MONSTERS.md) and [scenery](docs/MAP_EDITOR.md#scenery-of-your-own).

## New in 0.12: the map editor

Version 0.12 adds an experimental map editor for the open world.

- **For people:** `uv run python scripts/stage_viewer.py` opens a local page with the world map and tabs for moving objects, sculpting terrain, laying new ground, building new land and trying a build in the game. Examples fill the form, and a generated continent can be previewed before it is built.
- **For AI clients:** `build_new_land`, `build_scenery_area`, `preview_land_shape`, `map_editor_examples` and the candidate tools (`save_`, `list_`, `check_`, `apply_`, `restore_map_candidate`) do the same through MCP.
- **Seen working in the game:** new playable areas on unused scenery cells with ground, grass, forests, enemies, objects, a place name and the world-map drawing; new land and generated continents on empty cells; round stone towers with a walkable ramp.
- **Not working yet:** the minimap on new areas, and enemies or place-name banners on land built over empty cells (both work on scenery cells).

Start with the [map editor guide](docs/MAP_EDITOR.md); the [trials](docs/MAP_EDITOR_TRIALS.md) list what was seen in the game and what was only checked on files.

Version 0.11 adds named skill/enemy/encounter/loot parameter editing, a native experiment runner, a global asset atlas with TEX/DDS/PNG workflows, a standalone native event SDK, and crash diagnostics with mod-set isolation. See the [new workflows and limits](docs/GENERAL_MODDING.md) and [validation evidence](docs/VALIDATION.md).

Core research, asset authoring and standalone SDK generation/build use bundled, hash-verified MIT research and BSD MinHook sources. The optional co-op integration requires its own reviewed checkout/build. No game assets, saves or native binaries are distributed.

The gameplay development tools now include expiring controller ownership, callback-only world inspection, reusable scenarios, failure diagnosis and isolated patch verification. Native checks have verified assignment and movement for both players while a physical controller remained connected, input release, party resources/inventories and deployment/save restoration. Combat damage, learned dodge, enemy presence and quest-state coverage remain separate gates. See [gameplay workflows](docs/GAMEPLAY_DEVELOPMENT.md) and [validation](docs/VALIDATION.md).

The scenario follow-up adds full-stick running, camera directions, forward jumping, optional solo P1 control with native pawn AI, and retained observations for interrupted actions. Native checks passed healing and solo ownership/movement, including P1 control while the main pawn is down, and registered a reload-verified quarry approach fixture. The health observer recorded real ogre HP subtraction; its strict scenario result remains inconclusive after a generation change. Damage, revival and loot outcome acceptance remain open; see the [scenario evidence and retry procedure](docs/NATIVE_SCENARIOS.md).

Version 0.9 adds behavior comparisons with analyzed Ghidra references, a reusable C++ SDK and standalone observer, private ARC/GMD editing, fixture/profile gameplay matrices, and journaled mod profiles with conflict detection and merging. See [general modding workflows](docs/MODDING_WORKBENCH.md) for supported formats, examples and recovery.

Map editor: stage inspection and a local map viewer, layout and enemy-group editing, model/collision/navmesh readers and writers, and new playable areas in the open world. Seen working in the running game on 10-12 December 2026: new areas on the 78 shipped scenery cells with ground, hills, grass, enemies, copied objects, a place name and the world-map drawing, joined to the world by a door or on foot and seen from afar; generated continents with a mountain range (sixteen cells in the bay east of Gran Soren, seen across the water); scattered forests and round stone towers with a walkable ramp (one 300 m high was climbed to the top); islands on open-sea cells; new land on empty cells; renamed places. The minimap on new areas and some other parts do not work yet; each part of the guide says what was seen in game and what was only checked on files. `uv run python scripts/scenery_area.py --example island` prints a ready spec. `scripts/stage_viewer.py` is the editor for people: a local page with the map, tabs for moving objects, sculpting, new ground and new land, examples that fill the form, and a preview of a generated continent before it is built. Its Try tab puts a saved candidate into the game and takes it out again. The same is available to agents: `build_new_land`, `build_scenery_area`, `preview_land_shape`, `map_editor_examples` and the candidate tools (`save_`, `list_`, `check_`, `apply_`, `restore_map_candidate`). See [map editor workflows](docs/MAP_EDITOR.md), the [trials](docs/MAP_EDITOR_TRIALS.md) and the [plan and status](MAP_EDITOR_PLAN.md).

| Workflow | Tools |
| --- | --- |
| Native experiments | `run_native_experiment` |
| General parameters | `inspect_game_parameters`, `edit_game_parameters`, `diff_game_parameters` |
| Asset atlas and textures | `build_asset_index`, `search_assets`, `extract_indexed_asset`, `inspect_asset_references`, `export_texture`, `import_texture_dds`, `import_texture_png` |
| Native SDK events | `capture_native_sdk_events` |
| Diagnostics and isolation | `capture_session_diagnostic`, `list_crash_reports`, `analyze_crash_report`, `create_mod_isolation`, `advance_mod_isolation`, `mod_isolation_status` |
| Offline experiments | `experiment_catalog`, `create_experiment_plan`, `record_gameplay_observations`, `query_gameplay_events`, `replay_gameplay_experiment` |
| Item parameters | `item_parameter_catalog`, `inspect_item_parameters`, `edit_item_parameters`, `diff_item_parameters` |
| Behavior research | `compare_behavior`, `capture_behavior_experiment` |
| Reusable SDK | `ddda_sdk_catalog`, `generate_ddda_sdk`, `build_research_bridge`, `inspect_standalone_world` |
| Asset editing | `list_asset_archives`, `open_asset_archive`, `inspect_asset`, `edit_asset_text`, `diff_asset_text`, `repack_asset_archive` |
| Mod profiles | `import_mod`, `register_mod`, `compose_mod_profile`, `mod_profile` |
| Fixture suites | `register_gameplay_fixture`, `list_gameplay_fixtures`, `create_gameplay_suite`, `advance_gameplay_suite`, `gameplay_suite_status` |
| Gameplay development | `gameplay_catalog`, `control_gameplay`, `gameplay_action`, `inspect_world`, `diagnose_scenario`, `create_source_patch`, `create_patch_verification` |
| Project and knowledge | `project_status`, `verify_upstream`, `search_knowledge`, `lookup_symbol`, `read_source` |
| Executable analysis | `inspect_build`, `inspect_binary`, `decompile_symbol`, `investigate_symbol` |
| Owned research sessions | `session_status`, `start_session`, `stop_session`, `runtime_snapshot`, `capture_trace`, `run_scenario`, `list_scenarios` |
| Jobs and evidence | `job_status`, `cancel_job`, `read_artifact`, `list_artifacts`, `compare_runs` |
| Build and deployment | `build_and_test`, `compare_source_revisions`, `compare_builds`, `prepare_deployment`, `apply_deployment`, `rollback_deployment` |
| Refusal diagnostics and compatibility | `decode_death_diagnostic`, `check_upstream_compatibility`, `runtime_snapshot(group="death_refusals")` |
| Reusable diagnostics and timelines | `list_diagnostic_adapters`, `decode_diagnostic`, `replay_diagnostic`, `build_event_timeline`, `query_event_timeline`, `replay_event_timeline` |
| Future feature research | `investigate_feature` |
| Checkpoint gameplay | `create_gameplay_checkpoint`, `launch_gameplay_checkpoint`, `run_gameplay_harness` |
| Reviewed function tracing | `list_function_traces`, `trace_function` |
| Investigation memory | `record_investigation_note`, `read_investigation_note`, `search_investigations` |
| Repeated regression trials | `create_regression_campaign`, `advance_regression_campaign`, `regression_campaign_status` |
| Saves | `backup_saves`, `restore_saves`, `save_restore_status`, `recover_save_restore` |
| Stage graph | `build_stage_graph`, `stage_graph`, `inspect_stage`, `list_stage_cells`, `list_stage_archives`, `stage_format_registry` |
| Stage layout editing | `inspect_stage_layout`, `edit_stage_layout`, `inspect_layout_groups`, `edit_layout_group_units`, `export_stage_scene`, `inspect_model`, `export_model`, `import_model_gltf`, `append_model_mesh_gltf`, `remove_model_meshes`, `generate_terrain_model`, `export_terrain_heightmap`, `edit_waypoints`, `drape_waypoints`, `inspect_collision`, `generate_collision`, `append_collision_part`, `remove_collision_triangles`, `inspect_navigation`, `generate_navigation`, `inspect_waypoints`, `validate_stage_archive`, `inspect_materials`, `sculpt_terrain`, `edit_start_points`, `inspect_doors`, `add_entrance`, `inspect_stage_enemy_sets`, `add_stage_enemy_set`, `inspect_stage_npcs`, `add_stage_npc`, `add_ground_layer`, `build_scenery_area`, `build_new_land`, `add_scenery`, `list_scenery_files`, `add_teleport`, `add_scenery_kit`, `list_placeable_objects`, `add_placed_objects`, `preview_land_shape`, `map_editor_examples`, `save_map_candidate`, `list_map_candidates`, `check_map_candidate`, `apply_map_candidate`, `restore_map_candidate`, `map_candidate_status`, `list_monster_bases`, `create_monster`, `list_monsters`, `spawn_monster`, `list_creature_slots`, `list_creature_files`, `export_creature_files`, `list_creature_bones`, `build_creature_model`, `import_creature`, `inspect_place_areas`, `edit_place_areas`, `replace_stage_ground`, `replace_world_region`, `list_world_cells`, `add_world_cell`, `add_world_cell_layout`, `add_world_cell_props`, `name_world_place`, `rename_world_place`, `add_world_waypoints`, `link_world_waypoints`, `redraw_map_tiles` |

The table above is checked against the registered tools by the test suite. The `ddda://tools/catalog` resource returns the same workflow grouping with each tool's read-only/destructive hints and the active profile. Guided prompts (`start_here`, `investigate_game_function`, `edit_item_parameter`, `edit_game_parameter`, `edit_game_text`, `recover_interrupted_state`, `triage_crash`, `deploy_candidate`) describe safe tool order and evidence limits; clients that support MCP prompts usually show them as slash commands. Prompts only sequence existing tools and grant no capability.

The display name is **Dragons Dogma Dark MCP**; the repository and Python package name is `dragons-dogma-dark-mcp`. This is an experimental development toolkit; see the exact format coverage and native acceptance in the linked workflow documents.

## Install and connect

Use Python 3.13+ and [uv](https://docs.astral.sh/uv/). Extract or clone this project into its own folder. Configure your game location with `game_root`; the default is the parent folder. A missing `coop_source_root` selects bundled pinned research automatically. An existing invalid checkout is rejected. Full co-op builds/control optionally use [ddda-local-coop](https://github.com/thingolus/ddda-local-coop) containing commit `e6a64c28d24bf4abda26887b0edeccc8bfd9b2a4`; access to that optional repository may be restricted.

```powershell
uv sync --locked --extra live --python 3.13
.venv/Scripts/python.exe -m ddda_mcp --check
.venv/Scripts/python.exe -m ddda_mcp --print-client-config
```

Insert the generated `mcpServers` entry into your MCP client's configuration. It uses absolute paths and the project's own Python environment. Start the server manually with `scripts/Start-Mcp.ps1`, or use the `ddda-mcp` entry point after installation. `scripts/Install.ps1 -UvPath <path-to-uv.exe>` provides the same installation and preflight check; `-WithoutLive` omits Frida.

For Codex, run `.venv/Scripts/python.exe scripts/connect_codex.py`. It registers `dragons-dogma-dark` using the installed Codex CLI, preserves differing existing entries, and tests the saved command through an actual MCP handshake. A running chat may need a new session to discover the tools.

Journaled save recovery has been tested across actual test-process termination. Current native movement and cleanup evidence is recorded in [validation](docs/VALIDATION.md). [Workflow benchmarks](docs/BENCHMARKS.md) compare direct commands with MCP on four tasks, without claiming measured AI reasoning or token savings.

Version 0.4 adds a single-request investigation bundle, committed-source and named-build comparison, and Windows/Linux regression and release automation. Bundles gather research, source excerpts, disassembly, candidate references/callers, and optional Ghidra exports into private artifacts. Build reports flag changed exports, sections, signatures and settings without treating static findings as gameplay proof. See [analysis workflows](docs/ANALYSIS.md) and [versioned installation/releases](docs/RELEASES.md).

Version 0.4.1 pins the committed co-op 1.8 candidate at `e6a64c2`, including its new research and nine additional signatures (225 symbols plus three input thunks). The existing status, performance and input ABI remains unchanged. Shared-life state is separate from `.sav` backup/restore; see [operations](docs/OPERATIONS.md#saves).

Version 0.5 adds [death/refusal diagnostics and offline replay](docs/DIAGNOSTICS.md), plus [automated upstream compatibility checks](docs/UPSTREAM_COMPATIBILITY.md). Preflight detects committed source drift without automatically changing the reviewed baseline.

Version 0.6 adds [reviewed diagnostic adapters, event timelines, regression replay and feature investigations](docs/FUTURE_WORKFLOWS.md). Three copied-value schemas share validation and redacted replay storage. Timelines correlate compatible captured evidence and report rule findings while keeping different clocks separate. Feature reports gather pinned research, symbol/source/test candidates, include dependencies and missing evidence. All seven new tools work offline; future live fields still require native research and acceptance.

Version 0.7 adds [checkpoint gameplay, broader diagnostics, reviewed function tracing, persistent investigation memory and repeated regression campaigns](docs/LIVE_DEVELOPMENT.md). The harness requires advancing native callbacks; trials build immutable commits, deploy temporarily and restore originals. Native menu loading remains an observed client action. The diagnostic catalog now contains nine schemas.

The default profile is `read_only`. Copy [config/local.example.json](config/local.example.json) to ignored `config/local.json` to customize paths. Set `profile` to `development` explicitly to enable build jobs, native sessions, deployment, save operations, and decompilation. Relative paths resolve against this project. Starting the MCP server does not start the game.

## Develop

```powershell
uv run pytest -q
uv run ruff check src tests scripts
uv run python scripts/smoke.py
```

The smoke script uses the real stdio transport and local read-only inputs. Unit tests use temporary fixtures. Native acceptance must be performed separately when no other tool or player owns the game.

Read [operations](docs/OPERATIONS.md), [architecture](docs/ARCHITECTURE.md), and [validation](docs/VALIDATION.md). The original [implementation plan](IMPLEMENTATION_PLAN.md) records delivery gates; [reuse-manifest.json](reuse-manifest.json) pins the 50 inventoried upstream files. Private traces, saves, binaries, credentials, and decompiler databases stay outside version control.

Optional Ghidra setup uses the same hash-pinned distributions as the co-op source:

```powershell
.venv/Scripts/python.exe scripts/setup_ghidra.py
.venv/Scripts/python.exe scripts/prepare_ghidra.py --analyze
.venv/Scripts/python.exe scripts/decompile_smoke.py
```

Database preparation is an explicit CLI operation; ordinary MCP decompilation opens an existing database read-only. Native acceptance scripts are described in operations and should run when DDDA is closed.

## Credits and license

**Thingolus** is the creator and project owner. This project uses the [MIT license](LICENSE): others may use, modify, and redistribute it while retaining the copyright notice naming Thingolus and the license text in copies or substantial portions. It does not require an in-game credit screen. See [CREDITS.md](CREDITS.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
