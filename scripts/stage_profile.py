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

from ddda_mcp import map_candidates  # noqa: E402
from ddda_mcp.common import ToolFailure  # noqa: E402
from ddda_mcp.config import Config  # noqa: E402
from ddda_mcp.server import Application  # noqa: E402
from ddda_mcp.stage_check import named_candidate, preflight  # noqa: E402

STATE = ROOT / "private" / "native-trial" / "profile-state.json"


def saves(app):
    return map_candidates.save_files(app.saves)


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
    parser.add_argument(
        "--candidate",
        help="a prepared candidate from private/native-trial (A, D2, D, DM, E, C2, B, C, P, S, L1, T, T2, W1, R1, R2, R3, N, G or NC1-NC9)",
    )
    parser.add_argument("--label", default="Map editor stage trial")
    parser.add_argument(
        "--force", action="store_true", help="apply even if the offline check reports problems"
    )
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
        print(
            json.dumps(
                {"profile": app.mods.status(), "saves": app.saves.status(), "save_files": saves(app)},
                indent=1,
            )
        )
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
        try:
            done = map_candidates.apply(
                config,
                app.assets,
                app.mods,
                app.saves,
                name=args.candidate,
                pairs=pairs,
                label=args.label,
                force=True,
            )
        except ToolFailure as exc:
            raise SystemExit(f"refused ({exc.code}): {exc}") from None
        print(json.dumps({"applied": done["applied"], "save_backup": done["save_backup"], "check_ok": ok}))
        return
    print(json.dumps(map_candidates.restore(config, app.mods, app.saves), default=str))


if __name__ == "__main__":
    main()
