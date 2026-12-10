"""Check, apply or restore a journaled test profile of stage archives (map editor trials).

  check   --target nativePC/... --asset <artifact id> [...]   validate only; changes nothing
  apply   --target nativePC/... --asset <artifact id> [...]   validate, back up saves, apply
  restore                                                     restore profile, then the save backup
  status                                                      show profile/save state
  list                                                        check every prepared candidate; changes nothing

--candidate A (or D2, D, DM, E, C2, B, C, P, S, L1, T, T2, W1, R1, R2, R3, N, G) names a prepared candidate instead.
--target/--asset may be repeated in pairs for edits that span several archives
(an open-world terrain cell and its waypoint tiles). apply refuses candidates
that fail the offline check unless --force is given. State is kept in
private/native-trial/profile-state.json. The game must be closed.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ddda_mcp.common import digest  # noqa: E402
from ddda_mcp.config import Config  # noqa: E402
from ddda_mcp.server import Application  # noqa: E402
from ddda_mcp.stage_check import named_candidate, preflight  # noqa: E402

STATE = ROOT / "private" / "native-trial" / "profile-state.json"


def saves(app):
    return {str(p): digest(p) for root in app.saves.roots() for p in sorted(root.glob("*.sav"))}


def pairs_from(args, parser):
    if args.candidate:
        return named_candidate(STATE.parent, args.candidate)
    targets, assets = args.target or [], args.asset or []
    if not targets or len(targets) != len(assets):
        parser.error("give --candidate, or --target and --asset in matching pairs")
    return list(zip(targets, assets, strict=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "apply", "restore", "status", "list"])
    parser.add_argument("--target", action="append")
    parser.add_argument("--asset", action="append")
    parser.add_argument("--candidate", help="a prepared candidate from private/native-trial (A, D2, D, DM, E, C2, B, C, P, S, L1, T, T2, W1, R1, R2, R3, N, G or NC1-NC9)")
    parser.add_argument("--label", default="Map editor stage trial")
    parser.add_argument("--force", action="store_true", help="apply even if the offline check reports problems")
    args = parser.parse_args()
    config = Config.load(ROOT)
    config.require_development()
    app = Application(config)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "list":
        rows = []
        for path in sorted(STATE.parent.glob("candidate_*.json")):
            key = path.stem.removeprefix("candidate_")
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                ok, reports = preflight(config, app.assets, named_candidate(STATE.parent, key))
                status = "ok" if ok else "; ".join(p for r in reports for p in r["problems"])[:120]
            except Exception as exc:  # noqa: BLE001 - one broken record must not hide the others
                record, status = {}, f"unreadable: {exc}"[:120]
            rows.append((key, len(record.get("archives", [])), status, (record.get("edit") or "")[:90]))
        width = max((len(r[0]) for r in rows), default=4)
        for key, count, status, edit in rows:
            print(f"{key:<{width}}  {count:>2} archives  {status:<6}  {edit}")
        return
    if args.command == "status":
        print(json.dumps({"profile": app.mods.status(), "saves": app.saves.status(), "save_files": saves(app)}, indent=1))
        return
    if args.command in ("check", "apply"):
        pairs = pairs_from(args, parser)
        ok, reports = preflight(config, app.assets, pairs)
        if args.command == "check":
            print(json.dumps({"ok": ok, "archives": reports}, indent=1))
            raise SystemExit(0 if ok else 1)
        if not ok and not args.force:
            print(json.dumps({"ok": ok, "archives": reports}, indent=1))
            raise SystemExit("offline check failed; nothing was applied (use --force to apply anyway)")
        before = saves(app)
        backup = app.saves.backup()
        mod = app.mods.register(args.label, [{"target": target, "asset_id": asset} for target, asset in pairs])
        profile = app.mods.compose(args.label, [mod["artifact_id"]])
        if profile["conflicts"]:
            raise SystemExit(f"profile conflicts: {profile['conflicts']}")
        applied = app.mods.apply(profile["artifact_id"], owner_id="stage_profile")
        STATE.write_text(json.dumps({"backup_id": backup["backup_id"], "save_before": before, "applied": applied}), encoding="utf-8")
        print(json.dumps({"applied": applied, "save_backup": backup["backup_id"], "check_ok": ok}))
        return
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    result = {"profile_restore": app.mods.restore()}
    if state and saves(app) != state["save_before"]:
        result["save_restore"] = app.saves.restore(state["backup_id"])
    result["save_matches_original"] = not state or saves(app) == state["save_before"]
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
