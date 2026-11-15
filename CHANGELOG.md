# Changelog

## Unreleased

- Workflow registry in `workflows.py`: every registered tool belongs to exactly one workflow, and tests check the README tool table against it.
- `ddda://tools/catalog` resource with workflow groups, read-only/destructive hints and the active profile.
- Six guided MCP prompts (`start_here`, `investigate_game_function`, `edit_item_parameter`, `recover_interrupted_state`, `triage_crash`, `deploy_candidate`). They only sequence existing allowlisted tools.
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
