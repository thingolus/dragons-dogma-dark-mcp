# Changelog

## Unreleased

- Map editor work on branch `map-editor` (see `docs/MAP_EDITOR.md`, `MAP_EDITOR_PLAN.md`, `docs/MAP_EDITOR_RESEARCH.md`). All of it is file-side: no change has been observed in the running game yet.
  - Stage graph over stage/dl1/map/quest archives with a format registry (`build_stage_graph`, `stage_graph`, `inspect_stage`, `list_stage_cells`, `list_stage_archives`, `stage_format_registry`).
  - LOT record clone/remove (`inspect_stage_layout`, `edit_stage_layout`) and a scene export (`export_stage_scene`) that also lists the stage's start positions; the viewer draws them as diamonds.
  - Edits can be stacked: `sculpt_terrain` and `edit_start_points` accept `base_archives` to continue from earlier candidates, and the offline check accepts a candidate that was repacked in several steps as long as the chain starts at the installed archive.
  - `edit_start_points` moves a stage's entry, autosave and restart points (position and facing of existing records, with optional snapping to the collision surface) and returns checked private archives.
  - GPL layout groups: all 197 shipped files parse; reviewed tunables through `edit_game_parameters`, unit kinds through `inspect_layout_groups` / `edit_layout_group_units`.
  - MOD v212 reader with 14 classified vertex formats, glTF export (`inspect_model`, `export_model`), and a static writer for three vertex formats covering 99% of stage vertices; new geometry takes the format of the mesh whose material it uses (`import_model_gltf`, `append_model_mesh_gltf`). `remove_model_meshes` takes meshes out of a model and leaves the others exactly as they were; written index buffers now join strips the way shipped models do. `generate_terrain_model` can add the terrain to the donor instead of replacing it (`keep_donor_meshes`), `generate_collision` can be limited to chosen meshes, `generate_navigation` to chosen surface groups, and `inspect_collision` lists surface groups with their flag words. Together these are the route to new ground inside an existing stage; three candidates in the Rift (R1, R2, N) were built with it and pass the offline check. `remove_collision_triangles` cuts triangles out of a collision file by region, part and surface group (parts that lose triangles are rebuilt, the rest keep their bytes), so replaced ground no longer has to keep its old collision; candidate R3 uses it. Text tables with labels (1,824 of the game's tables, among them the place-name list) can now be read and edited; labels are shown, searchable and kept byte for byte.
  - SBC collision reader (3,532 of 3,532 resources) and writers (`inspect_collision`, `generate_collision`, `append_collision_part`).
  - NAV interior navmesh reader and generator (`inspect_navigation`, `generate_navigation`); WAY open-world waypoint reader and in-tile editor (`inspect_waypoints`, `edit_waypoints`); the writer rebuilds all 309 shipped files byte for byte.
  - `scripts/stage_viewer.py`: localhost top-down viewer with overlays and a placement move queue that builds private candidate archives; `scripts/native_stage_trial.py` and `scripts/stage_profile.py` for journaled trials.
  - Heightfield terrain: `generate_terrain_model` builds a single-mesh terrain model from a PGM or JSON heightmap, and `export_terrain_heightmap` samples an existing model into a 16-bit PGM. A shipped open-world cell exported at 65x65 and regenerated differs by a median of 0 and at most 203 units.
  - `drape_waypoints` re-seats open-world waypoints on an edited terrain collision; `generate_collision` can copy surface flags, part group id and kind from a reference collision entry.
  - `validate_stage_archive` (read-only): offline consistency check and diff of a private stage archive. All 37,766 reviewed entries in the 1,543 shipped stage archives pass without a refusal.
  - `inspect_materials` (read-only): MRL v32 texture tables and per-material texture bindings, joined to a model's meshes by material name hash; all 28,152 shipped material files parse. `append_model_mesh_gltf` and `generate_terrain_model` take `template_mesh` to choose which existing material new geometry uses, and `validate_stage_archive` now parses material files and warns when a model names a material its material file lacks.
  - `sculpt_terrain`: raise or lower part of a stage in place with round world-space brushes. Existing model vertices, collision vertices, waypoint nodes and LOT placements under a brush move by the same height across every affected archive; meshes, materials, collision parts and surface groups are kept, and untouched entries stay byte-identical. The collision refit rules reproduce 7,282 of 7,362 shipped collision files byte for byte.
  - `sculpt_terrain` brushes can also `level` ground to an absolute height (keeping 2% of the relief by default so no collision triangle loses its area), the result carries `consistent` and names any file that could not follow, start positions (entry, autosave and restart points) under a brush move too, normals follow in all nine float vertex formats instead of one, and waypoints and placements now move by the change of the ground under them, keeping their height above it.
  - Viewer: brush mode places terrain brushes on the map, shows the collision heights under each, builds the sculpt archives with their check results and can save the set under a name the trial scripts accept (`--candidate <name>`).
  - Changed: generated collision trees (`generate_collision`, `append_collision_part`) store the tree root box in the chunk header, as every shipped file does, instead of the vertex box.
  - Fixed: the MOD reader ignored the per-mesh vertex base that models with more than 65,536 vertices use, and read the wrong vertices for 1,863 meshes in 52 stage models (geometry export, viewer footprints, bounds checks and in-place edits). With the base, every stored mesh bound of all 12,450 measured models matches its vertices exactly.
  - Fixed: the MOD reader split the mesh group/material/LOD word wrongly and reported material 0 for most meshes. Group id is bits 0-11, material index bits 12-23, LOD bits 24-31 (checked on 39,272 meshes). The single-mesh writer therefore also failed to refit the group bounding sphere for templates whose material index was not a multiple of 16.
  - `scripts/stage_profile.py check` and `--candidate <name>` on both trial scripts; trials refuse candidates that fail the offline check. `docs/MAP_EDITOR_TRIALS.md` is the runbook for the first game trials.
  - Stdio test client handshake timeouts raised to 60 s; cold starts exceeded 20 s on a loaded machine.

- Workflow registry in `workflows.py`: every registered tool belongs to exactly one workflow, and tests check the README tool table against it.
- `ddda://tools/catalog` resource with workflow groups, read-only/destructive hints and the active profile.
- Eight guided MCP prompts (`start_here`, `investigate_game_function`, `edit_item_parameter`, `edit_game_parameter`, `edit_game_text`, `recover_interrupted_state`, `triage_crash`, `deploy_candidate`). They only sequence existing allowlisted tools.
- `diff_asset_text` (tool 104) compares two private GMD entries by index and refuses different headers, names or string counts.
- Job receipts no longer stay `running` when a result is not strict JSON; they finish as `failed` with `result_encoding_failed`.
- `lookup_symbol` compares RVAs numerically (case, leading zeros and an omitted `0x` prefix match) and suggests close symbol names when nothing matches. `read_source` returns close path suggestions for missing files.
- `list_gameplay_fixtures` classifies artifacts from their header instead of parsing every stored artifact (11.5 s to 0.3 s on a local 839-artifact store); unclassifiable files are still parsed.
- `inspect_asset` text mode filters strings by `query` (case-insensitive literal) and reports `next_offset`; returned indexes still refer to the original table. Entries mode also reports `next_offset`.
- `job_status` without a `job_id` lists summaries of the 20 newest durable receipts, so lost job IDs can be recovered.
- `search_knowledge` accepts `match="any"` for partial-term searches; the default still requires every term.
- `record_investigation_note` and `search_investigations` advertise their length limits and kind/status values in the input schema.
- Mod profile apply and deployment apply flush each original backup (and profile candidate payloads) to disk before their journal admits replacement, so a power loss cannot leave an unflushed copy as the only original. Sudden power loss itself remains untested.
- Results containing non-finite floats or non-JSON values now return a `result_encoding_failed` envelope instead of escaping as an unstructured transport error.
- Fixed: `build_asset_index`, `build_research_bridge`, `advance_gameplay_suite` and `advance_mod_isolation` returned `internal_error` in the development profile and left a durable `queued` receipt, because they submitted their job from a worker thread. The defect is present in 0.9 through 0.11.1 for the tools each release has. They now submit on the event loop, and `Jobs.submit` refuses (`job_unavailable`) before writing a receipt when no loop is running. `advance_mod_isolation` also checks the profile before creating a job.
- Unknown suite, isolation and campaign IDs return `suite_not_found`, `isolation_not_found` or `campaign_not_found` instead of `internal_error`/`local_data_error` with a local path, and no longer create a stray lock file. A record lock held by another server is `suite_busy`/`isolation_busy`.
- Private asset blobs are written to a temporary file, flushed and renamed, so an interrupted write cannot leave a truncated file under the content-hash name (which then refused the same content as `asset_changed`). A blob deleted from private storage is reported as `asset_missing`.
- `list_asset_archives` and `build_asset_index` report `game_missing` when the configured game directory has no `nativePC` folder, instead of an empty list or an empty index.
- `build_asset_index` walks directories and reads archive headers off the event loop, so other tools and cancellation stay responsive during a full-game scan.
- `import_texture_dds` accepts two header spellings of the same single 2D surface: a mip count of 0 on a single-mip texture and depth 1 without the volume flag. Volumes, cubemaps, DX10 headers and any size, mip or format difference are still refused. Not checked against files from a specific external DDS writer.
- The knowledge index closes its SQLite handles after each use.
- Fixed: `edit_game_parameters` range-checked the expected original as well as the new value, so a field whose stored value lies outside the reviewed bounds could not be edited at all. Expected originals now only have to match the stored bytes; bounds still apply to new values. LOT `mDrawDistance` accepts -1, the value 48,084 of 48,209 such fields store in the installed game, so the field can be edited and restored; the engine meaning of -1 is not verified.
- `read_source` returns `file_sha256` and `file_bytes` for the whole committed file. `create_source_patch` checks `expected_sha256` against those exact committed bytes instead of re-encoded decoded text (identical for all 295 current C/C++ files; a byte-order mark or invalid UTF-8 would have made the old hash unusable in the isolated build).
- Unknown save backup, save restore and deployment receipt IDs return `backup_not_found` / `receipt_not_found` instead of `local_data_error` with a local path.
- A mod profile apply that fails before its journal exists removes its unreferenced private copies of game files. Journaled and marker-owned state is untouched.
- Extracting an entry (`inspect_asset` operation `extract`, `extract_indexed_asset`) returns `archive_id`, `entry_index`, `entry_name`, `type_hash`, `game_path`, `content_sha256` and `bytes`, and every private blob result returns `content_sha256` and `bytes`. A client can now build a `repack_asset_archive` replacement from tool results alone; before, the original entry hash was only inside the stored artifact. The existing `sha256` field still hashes the artifact record.
- `edit_game_parameter` guided prompt: atlas search, extraction, named-field edit, diff and private repack for XFS/PRPZ, SKL, LOT and IST resources.
- `job_status` reports a queued receipt whose server process has exited as `not_started` instead of `outcome_unknown`: the `running` state is saved before an operation is first awaited, so such a job ran nothing. Running receipts, live or unidentifiable owners stay `outcome_unknown`.
- `analyze_crash_report` returns `report_not_found` for an unknown report ID instead of `local_data_error` with a local path. It also links the fault location, not only the stack frames. An address inside `DDDA.exe` that is not a reviewed entry gets a `nearest_preceding_symbol` candidate (name, entry RVA, offset) when a reviewed entry lies at most 0x1000 bytes before it; function extents are unknown, so only `known_symbol` is an exact match. On the two crash reports retained locally (22 locations and frames, 4 in `DDDA.exe`) neither an exact match nor a candidate occurred.
- `gameplay_action`, `capture_behavior_experiment`, `create_regression_campaign` and `create_patch_verification` advertise their allowed action or scenario names in the input schema. The operations still validate the value themselves.
- `create_regression_campaign` answers revisions that are not in ancestor order with `invalid_revision` and an instruction to list them oldest first; before, git's silent exit status produced `source_unavailable` with an empty message. Any git failure without stderr now names the command and exit status.
- Fixed: a mod isolation whose last budgeted suite proved the one-minimal reproducing set ended as `budget_exhausted` instead of `completed`. The budget now only stops isolations that still have subsets to test. Model-tested only; no real isolation campaign was run.
- `list_artifacts` (tool 105, read-only) lists private artifacts newest first from their record headers, with kind counts, sizes and bounded summaries, optionally filtered by kind. It recovers artifact IDs (asset indexes, checkpoints, SDK bundles and other records) that an earlier session produced.
- Fixed: `gameplay_action` without an owned session returned `internal_error`; it now refuses with `session_unavailable`. A fixture-bound native plan is refused as `fixture_unverified` when no session exists instead of failing on the missing receipt.
- `list_gameplay_fixtures` orders fixtures by creation time and includes `created_at`, so the 100 it returns are the newest; before, a store with more than 100 fixtures returned an arbitrary 100 by ID.
- `python -m ddda_mcp` reports configuration refusals (missing explicit config, generated-state paths outside the project) as a setup error with exit code 2 instead of a traceback.

## 0.11.1

- Public experimental release with an audited manual-install Nexus ZIP, setup guide, checksums and upload description.
- Keep synthetic checkpoint setup independent of Windows process checks; real stdio calls still verify that native operations are refused on unsupported hosts.
- Resolve Windows temporary-directory aliases before checking generated SDK containment during isolated installation validation.

## 0.11.0

- Named XFS/PRPZ, SKL, LOT encounter and IST loot parameter editing, lossless patches and field-level conflict detection.
- Native fixed-input experiment execution with callback observations, measured outcomes, fixture-suite integration and cleanup receipts.
- Global ARC atlas, logical duplicates, candidate resource references, TEX/DDS round trips and PNG previews.
- Standalone Win32 event SDK with a bounded C ABI, reviewed native callback hook, event consumer example, loss/error counters and verified stop.
- Private exception/thread/minidump diagnostics and durable repeated mod-set isolation.
- Curated immutable research and licensed MinHook sources for public core/standalone installation without a co-op checkout.
- 103 typed MCP tools, explicit capability limits, synthetic regression tests and separately recorded native evidence.

## 0.10.0

Offline experiment plans, copied recording/event contracts, replay and structured ITL2 item editing. Historical validation is retained in `docs/VALIDATION.md`.
