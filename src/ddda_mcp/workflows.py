"""Workflow registry, tool catalog resource and guided MCP prompts.

Copyright (c) 2026 Thingolus. MIT.

The registry is the single source for grouping the typed tools into workflows. The
README tool table and every registered tool are checked against it in tests, so the
catalog cannot silently drift from the implementation. Prompts only describe how to
sequence existing allowlisted tools; they grant no capability and execute nothing.
"""

from collections.abc import Callable
from dataclasses import dataclass

from . import __version__

CATALOG_URI = "ddda://tools/catalog"


@dataclass(frozen=True)
class Workflow:
    key: str
    label: str
    tools: tuple[str, ...]


WORKFLOWS: tuple[Workflow, ...] = (
    Workflow("native_experiments", "Native experiments", ("run_native_experiment",)),
    Workflow(
        "game_parameters",
        "General parameters",
        ("inspect_game_parameters", "edit_game_parameters", "diff_game_parameters"),
    ),
    Workflow(
        "asset_atlas",
        "Asset atlas and textures",
        (
            "build_asset_index",
            "search_assets",
            "extract_indexed_asset",
            "inspect_asset_references",
            "export_texture",
            "import_texture_dds",
            "import_texture_png",
        ),
    ),
    Workflow("native_sdk_events", "Native SDK events", ("capture_native_sdk_events",)),
    Workflow(
        "crash_isolation",
        "Diagnostics and isolation",
        (
            "capture_session_diagnostic",
            "list_crash_reports",
            "analyze_crash_report",
            "create_mod_isolation",
            "advance_mod_isolation",
            "mod_isolation_status",
        ),
    ),
    Workflow(
        "offline_experiments",
        "Offline experiments",
        (
            "experiment_catalog",
            "create_experiment_plan",
            "record_gameplay_observations",
            "query_gameplay_events",
            "replay_gameplay_experiment",
        ),
    ),
    Workflow(
        "item_parameters",
        "Item parameters",
        ("item_parameter_catalog", "inspect_item_parameters", "edit_item_parameters", "diff_item_parameters"),
    ),
    Workflow("behavior_research", "Behavior research", ("compare_behavior", "capture_behavior_experiment")),
    Workflow(
        "sdk",
        "Reusable SDK",
        ("ddda_sdk_catalog", "generate_ddda_sdk", "build_research_bridge", "inspect_standalone_world"),
    ),
    Workflow(
        "asset_editing",
        "Asset editing",
        (
            "list_asset_archives",
            "open_asset_archive",
            "inspect_asset",
            "edit_asset_text",
            "diff_asset_text",
            "repack_asset_archive",
        ),
    ),
    Workflow(
        "mod_profiles", "Mod profiles", ("import_mod", "register_mod", "compose_mod_profile", "mod_profile")
    ),
    Workflow(
        "fixture_suites",
        "Fixture suites",
        (
            "register_gameplay_fixture",
            "list_gameplay_fixtures",
            "create_gameplay_suite",
            "advance_gameplay_suite",
            "gameplay_suite_status",
        ),
    ),
    Workflow(
        "gameplay_development",
        "Gameplay development",
        (
            "gameplay_catalog",
            "control_gameplay",
            "gameplay_action",
            "inspect_world",
            "diagnose_scenario",
            "create_source_patch",
            "create_patch_verification",
        ),
    ),
    Workflow(
        "project_knowledge",
        "Project and knowledge",
        ("project_status", "verify_upstream", "search_knowledge", "lookup_symbol", "read_source"),
    ),
    Workflow(
        "executable_analysis",
        "Executable analysis",
        ("inspect_build", "inspect_binary", "decompile_symbol", "investigate_symbol"),
    ),
    Workflow(
        "owned_sessions",
        "Owned research sessions",
        (
            "session_status",
            "start_session",
            "stop_session",
            "runtime_snapshot",
            "capture_trace",
            "run_scenario",
            "list_scenarios",
        ),
    ),
    Workflow(
        "jobs_evidence",
        "Jobs and evidence",
        ("job_status", "cancel_job", "read_artifact", "list_artifacts", "compare_runs"),
    ),
    Workflow(
        "build_deployment",
        "Build and deployment",
        (
            "build_and_test",
            "compare_source_revisions",
            "compare_builds",
            "prepare_deployment",
            "apply_deployment",
            "rollback_deployment",
        ),
    ),
    Workflow(
        "refusal_compatibility",
        "Refusal diagnostics and compatibility",
        ("decode_death_diagnostic", "check_upstream_compatibility"),
    ),
    Workflow(
        "diagnostics_timelines",
        "Reusable diagnostics and timelines",
        (
            "list_diagnostic_adapters",
            "decode_diagnostic",
            "replay_diagnostic",
            "build_event_timeline",
            "query_event_timeline",
            "replay_event_timeline",
        ),
    ),
    Workflow("feature_research", "Future feature research", ("investigate_feature",)),
    Workflow(
        "checkpoint_gameplay",
        "Checkpoint gameplay",
        ("create_gameplay_checkpoint", "launch_gameplay_checkpoint", "run_gameplay_harness"),
    ),
    Workflow("function_tracing", "Reviewed function tracing", ("list_function_traces", "trace_function")),
    Workflow(
        "investigation_memory",
        "Investigation memory",
        ("record_investigation_note", "read_investigation_note", "search_investigations"),
    ),
    Workflow(
        "regression_campaigns",
        "Repeated regression trials",
        ("create_regression_campaign", "advance_regression_campaign", "regression_campaign_status"),
    ),
    Workflow(
        "saves",
        "Saves",
        ("backup_saves", "restore_saves", "save_restore_status", "recover_save_restore"),
    ),
    Workflow(
        "stage_graph",
        "Stage graph",
        (
            "build_stage_graph",
            "stage_graph",
            "inspect_stage",
            "list_stage_cells",
            "list_stage_archives",
            "stage_format_registry",
        ),
    ),
    Workflow(
        "stage_layout",
        "Stage layout editing",
        (
            "inspect_stage_layout",
            "edit_stage_layout",
            "inspect_layout_groups",
            "edit_layout_group_units",
            "export_stage_scene",
            "inspect_model",
            "export_model",
            "import_model_gltf",
            "append_model_mesh_gltf",
            "remove_model_meshes",
            "generate_terrain_model",
            "export_terrain_heightmap",
            "edit_waypoints",
            "drape_waypoints",
            "inspect_collision",
            "generate_collision",
            "append_collision_part",
            "remove_collision_triangles",
            "inspect_navigation",
            "generate_navigation",
            "inspect_waypoints",
            "validate_stage_archive",
            "inspect_materials",
            "sculpt_terrain",
            "edit_start_points",
            "inspect_doors",
            "add_entrance",
            "inspect_stage_enemy_sets",
            "add_stage_enemy_set",
            "inspect_stage_npcs",
            "add_stage_npc",
            "add_ground_layer",
            "build_scenery_area",
            "build_new_land",
            "preview_land_shape",
            "map_editor_examples",
            "save_map_candidate",
            "list_map_candidates",
            "check_map_candidate",
            "apply_map_candidate",
            "restore_map_candidate",
            "map_candidate_status",
            "list_monster_bases",
            "create_monster",
            "list_monsters",
            "spawn_monster",
            "list_creature_slots",
            "list_creature_files",
            "export_creature_files",
            "list_creature_bones",
            "build_creature_model",
            "list_scenery_files",
            "add_scenery",
            "add_scenery_kit",
            "list_placeable_objects",
            "add_placed_objects",
            "add_teleport",
            "import_creature",
            "replace_stage_ground",
            "replace_world_region",
            "list_world_cells",
            "add_world_cell",
            "add_world_cell_layout",
            "add_world_cell_props",
            "name_world_place",
            "rename_world_place",
            "add_world_waypoints",
            "link_world_waypoints",
            "redraw_map_tiles",
            "inspect_place_areas",
            "edit_place_areas",
        ),
    ),
)

EVIDENCE_RULES = (
    "Static, synthetic, offline_supplied and replayed results are never native gameplay acceptance; "
    "report the evidence class and its limitations with every conclusion.\n"
    "Lexical references, call encodings and function contexts are candidates, not verified call graphs.\n"
    "Large results arrive as artifact IDs: page them with `read_artifact`; `list_artifacts` recovers "
    "IDs from earlier sessions. Asynchronous operations "
    "return job IDs: poll `job_status` (omit job_id to list recent jobs), stop them with `cancel_job`."
)


def _header(app, purpose: str) -> str:
    profile = app.config.settings.profile
    note = (
        "Live sessions, builds, deployment, save changes and decompilation refuse with "
        "profile_disabled. Do not change config/local.json yourself; ask the user if the goal needs "
        "the development profile."
        if profile == "read_only"
        else "Mutating and live tools are enabled. Confirm each destructive step with the user first, "
        "keep DDDA closed for file replacement, and never take over a game another program owns."
    )
    return (
        f"Dragons Dogma Dark MCP {__version__} by Thingolus. Active profile: {profile}. {note}\n\n"
        f"Purpose: {purpose}\n\n"
    )


def _text(value: str, fallback: str) -> str:
    value = " ".join(value.split())[:200]
    return value or fallback


def tool_catalog(app, registered: list) -> dict:
    by_name = {tool.name: tool for tool in registered}
    workflows = []
    for workflow in WORKFLOWS:
        entries = []
        for name in workflow.tools:
            tool = by_name.get(name)
            if tool is None:
                continue
            hints = tool.annotations
            entries.append(
                {
                    "name": name,
                    "read_only": bool(hints and hints.read_only_hint),
                    "destructive": bool(hints and hints.destructive_hint),
                }
            )
        workflows.append({"key": workflow.key, "label": workflow.label, "tools": entries})
    assigned = {name for workflow in WORKFLOWS for name in workflow.tools}
    return {
        "profile": app.config.settings.profile,
        "tool_count": len(by_name),
        "workflows": workflows,
        "unassigned_tools": sorted(set(by_name) - assigned),
        "prompts": sorted(PROMPT_NAMES),
        "profile_note": "read_only refuses live, build, deployment, save-changing and decompilation "
        "operations with profile_disabled; annotations are client hints, not permissions.",
    }


PROMPT_NAMES = (
    "start_here",
    "investigate_game_function",
    "edit_item_parameter",
    "edit_game_parameter",
    "edit_game_text",
    "recover_interrupted_state",
    "triage_crash",
    "deploy_candidate",
)


def prompt_texts(app) -> dict[str, Callable[..., str]]:
    """Return prompt builders keyed by name; exposed for registration and static tests."""

    def start_here(goal: str = "") -> str:
        return _header(app, _text(goal, "not stated yet; ask the user what they want to build or learn.")) + (
            "1. Call `project_status` for the source pin, compatibility gate, profile and limits.\n"
            '2. Call `save_restore_status` and `mod_profile` with operation "status". If either reports '
            "an unfinished transaction, use the recover_interrupted_state prompt before anything else.\n"
            "3. Call `inspect_build` if the goal touches the executable or native sessions.\n"
            f"4. Read the `{CATALOG_URI}` resource and choose the smallest workflow that answers the goal. "
            "Prefer read-only tools until a change is actually needed.\n"
            "5. Check `search_investigations` for earlier hypotheses and record new conclusions with "
            "`record_investigation_note`.\n\n" + EVIDENCE_RULES
        )

    def investigate_game_function(target: str) -> str:
        target = _text(target, "the function the user names")
        return _header(app, f"static investigation of {target}.") + (
            f"1. `search_investigations` with query {target!r} to reuse earlier findings.\n"
            f"2. `lookup_symbol` with name_or_rva {target!r} (symbol name or hexadecimal RVA). If nothing "
            'matches, check its suggestions, or use `search_knowledge` (match "any" for broad terms) and retry with a returned symbol.\n'
            "3. `read_source` on the source paths cited by the evidence, in bounded passages.\n"
            '4. `inspect_binary` with mode "disassembly" at the RVA (size up to 1024), then mode '
            '"references" for candidate references.\n'
            "5. For one consolidated report call `investigate_symbol`, then `job_status` and "
            "`read_artifact`. include_decompilation needs the development profile and an existing "
            "hash-matched Ghidra database; otherwise leave it false.\n"
            "6. For a gameplay feature spanning several functions, use `investigate_feature`.\n"
            "7. Record the result with `record_investigation_note` (kind finding or hypothesis) and cite "
            "artifact IDs in evidence_ids.\n\n" + EVIDENCE_RULES
        )

    def edit_item_parameter(item_id: str = "", field: str = "") -> str:
        item = _text(item_id, "the item the user names")
        name = _text(field, "the field the user names")
        return _header(app, f"private ITL2 edit of item {item}, field {name}.") + (
            '1. `open_asset_archive` with relative_path "nativePC/rom/bbs_rpg.arc".\n'
            '2. `inspect_asset` with operation "entries" and query "itemList"; then operation '
            '"extract" with the observed index to get the entry ID.\n'
            "3. `item_parameter_catalog` for the supported fields and bounds. Refuse fields it does not "
            "list; never infer other layouts.\n"
            "4. `inspect_item_parameters` with the entry ID and item_id to read the current value.\n"
            "5. `edit_item_parameters` with edits [{item_id, field, expected, value}], using the inspected "
            "value as expected.\n"
            "6. `diff_item_parameters` before/after: expect only the named change and zero unmodeled bytes.\n"
            "7. Package privately with `repack_asset_archive`, `register_mod` and `compose_mod_profile`. "
            'Installing through `mod_profile` operation "apply" is a separate step that needs the '
            "development profile, DDDA closed and the user's explicit approval.\n\n"
            "File round trips do not prove in-game effects.\n" + EVIDENCE_RULES
        )

    def edit_game_parameter(resource: str = "") -> str:
        query = _text(resource, "the parameter resource the user names, for example charparam/em")
        return _header(app, f"private named-parameter edit in {query}.") + (
            "1. `build_asset_index` (development profile), then `job_status` until it completes; the "
            "job result holds the index artifact ID. To reuse an earlier index, find it with `list_artifacts` "
            "and kind asset_index.\n"
            f"2. `search_assets` with the index ID and query {query!r}. Logical names repeat across "
            "archives, so confirm which occurrence the user means.\n"
            "3. `extract_indexed_asset` with the chosen asset ID. Keep its artifact ID (the entry), "
            "archive ID, entry index and content hash for step 7.\n"
            "4. `inspect_game_parameters` with the entry ID and a query on the field path. Only fields "
            "reported editable can change; minimum and maximum bound the new value.\n"
            "5. `edit_game_parameters` with edits [{path, expected, value}], using the inspected value as "
            "expected. At most 100 edits per call.\n"
            "6. `diff_game_parameters` before/after: expect only the named changes and zero unmodeled bytes.\n"
            "7. `repack_asset_archive` with the archive ID and one replacement: the entry index, the edited "
            "artifact ID and the original content hash as expected_sha256. Then `register_mod` and "
            '`compose_mod_profile`. Installing through `mod_profile` operation "apply" is a separate step '
            "that needs the development profile, DDDA closed and the user's explicit approval.\n\n"
            "Supported: XFS 0x109 (including PRPZ), SKL 0x200, LOT 16 and IST 0. Unknown versions or record "
            "classes refuse the whole edit; never infer other layouts. Item tables use the "
            "edit_item_parameter prompt. File round trips do not prove in-game effects.\n" + EVIDENCE_RULES
        )

    def edit_game_text(search: str = "") -> str:
        query = _text(search, "the text table the user names, for example itemName_eng")
        return _header(app, f"private GMD text edit in {query}.") + (
            '1. `list_asset_archives` to find the archive (item names are in "nativePC/rom/bbsrpg_core.arc"), '
            "then `open_asset_archive` with its relative_path.\n"
            '2. `inspect_asset` with operation "entries" and a query such as "itemName_eng"; then operation '
            '"extract" with the observed index to get the entry ID.\n'
            '3. `inspect_asset` with operation "text", the entry ID and a query of the visible words to find '
            "the index and exact current text; offset/limit page the matches.\n"
            "4. `edit_asset_text` with edits [{index, expected, text}], using the observed text as expected. "
            "Indexes stay stable; at most 100 edits per call.\n"
            "5. `diff_asset_text` with the extracted entry as before_id and the edit result as after_id: "
            "expect exactly the intended indexes.\n"
            "6. Package privately with `repack_asset_archive`, `register_mod` and `compose_mod_profile`. "
            'Installing through `mod_profile` operation "apply" is a separate step that needs the '
            "development profile, DDDA closed and the user's explicit approval.\n\n"
            "GMD v0x10201 tables with or without labels are editable; labels themselves are "
            "read-only. File round trips do not prove in-game font coverage or line layout.\n"
            + EVIDENCE_RULES
        )

    def recover_interrupted_state() -> str:
        return _header(app, "find and safely finish interrupted transactions.") + (
            "Inspect everything first and change nothing until the user approves each step.\n"
            "1. `save_restore_status`: for an unfinished restore, `recover_save_restore` with its "
            'receipt_id and action "rollback" (default) or "resume". A started rollback must finish '
            "as rollback.\n"
            '2. `mod_profile` with operation "status": an interrupted profile needs operation '
            '"restore". Restore profiles before any deployment rollback.\n'
            "3. Interrupted deployments: `rollback_deployment` with the applied receipt ID.\n"
            "4. Durable trials: `regression_campaign_status`, `gameplay_suite_status` or "
            "`mod_isolation_status`, then the matching `advance_regression_campaign`, "
            '`advance_gameplay_suite` or `advance_mod_isolation` with action "abort".\n'
            "5. A job reported outcome_unknown: read its `job_status` receipt and `session_status` before "
            "any manual action. A job reported not_started never ran anything and can be submitted again.\n\n"
            "Never delete the game-directory recovery marker, journals or backups, launch DDDA manually, "
            "or edit saves during recovery. Changing tools require the development profile and a closed "
            "game; refusals are safety results, not errors to work around."
        )

    def triage_crash(session_id: str = "") -> str:
        scope = _text(session_id, "all retained reports")
        return _header(app, f"crash triage for {scope}.") + (
            "1. `list_crash_reports` (pass session_id when known).\n"
            "2. `analyze_crash_report` with a report_id; follow exact game RVAs with `lookup_symbol` and "
            "`inspect_binary` disassembly.\n"
            "3. For a hang in a running owned game, `capture_session_diagnostic` (include_dump only with the "
            "user's consent; dumps stay private). It does not diagnose hangs automatically.\n"
            "4. If a mod set is suspected, `create_mod_isolation` with at least two registered mod_ids, a "
            'suite case and criterion "crash"; then alternate `advance_mod_isolation` prepare/evaluate, '
            "with the client loading the game between them, and read `mod_isolation_status`.\n\n"
            "Keep observed exceptions, fatal crash reports and unexpected detach separate. Unknown or "
            "flaky outcomes never establish a culprit.\n" + EVIDENCE_RULES
        )

    def deploy_candidate(candidate_name: str) -> str:
        name = _text(candidate_name, "a candidate named in deployment_candidates")
        return _header(app, f"deploy candidate {name} with a recoverable receipt.") + (
            "1. `inspect_build`: confirm the executable is the supported fingerprint.\n"
            '2. `save_restore_status` and `mod_profile` operation "status": stop on pending recovery.\n'
            "3. Optionally `compare_builds` between the installed and candidate builds.\n"
            f"4. `prepare_deployment` with candidate_name {name!r}; show the user the file hashes and "
            "before-state.\n"
            "5. Only after the user's explicit yes and with DDDA closed, `apply_deployment` with the "
            "receipt ID.\n"
            "6. Undo with `rollback_deployment` and the same receipt; it refuses unrelated edits.\n\n"
            "Deployment receipts prove file state, not gameplay behavior.\n" + EVIDENCE_RULES
        )

    builders = {
        "start_here": start_here,
        "investigate_game_function": investigate_game_function,
        "edit_item_parameter": edit_item_parameter,
        "edit_game_parameter": edit_game_parameter,
        "edit_game_text": edit_game_text,
        "recover_interrupted_state": recover_interrupted_state,
        "triage_crash": triage_crash,
        "deploy_candidate": deploy_candidate,
    }
    if tuple(builders) != PROMPT_NAMES:
        raise RuntimeError("Prompt registry and builders differ.")
    return builders


DESCRIPTIONS = {
    "start_here": "Orient a session: status, pending recovery, catalog and evidence rules.",
    "investigate_game_function": "Static investigation of a symbol or RVA through pinned research and PE data.",
    "edit_item_parameter": "Private ITL2 item edit, diff and packaging without installing it.",
    "edit_game_parameter": "Private skill, enemy, encounter or loot parameter edit through the asset atlas.",
    "edit_game_text": "Private GMD text edit, index diff and packaging without installing it.",
    "recover_interrupted_state": "Find and finish interrupted save, profile, deployment and trial transactions.",
    "triage_crash": "Analyze retained crash reports and isolate a suspected mod set.",
    "deploy_candidate": "Prepare, approve, apply and roll back a named deployment candidate.",
}


def register_tools(mcp, app) -> None:
    @mcp.resource(CATALOG_URI)
    async def tool_catalog_resource() -> str:
        async def build():
            return tool_catalog(app, await mcp.list_tools())

        result = await app.invoke("tool_catalog", build)
        return result.content[0].text

    for name, builder in prompt_texts(app).items():
        mcp.prompt(name=name, description=DESCRIPTIONS[name])(builder)
