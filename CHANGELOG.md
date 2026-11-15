# Changelog

## Unreleased

- Workflow registry in `workflows.py`: every registered tool belongs to exactly one workflow, and tests check the README tool table against it.
- `ddda://tools/catalog` resource with workflow groups, read-only/destructive hints and the active profile.
- Seven guided MCP prompts (`start_here`, `investigate_game_function`, `edit_item_parameter`, `edit_game_text`, `recover_interrupted_state`, `triage_crash`, `deploy_candidate`). They only sequence existing allowlisted tools.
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
