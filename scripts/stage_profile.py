"""Apply or restore a one-archive journaled test profile (map editor trials).

  apply   --target nativePC/... --asset <artifact id>   back up saves, apply profile
  restore                                               restore profile, then the save backup
  status                                                show profile/save state

State is kept in private/native-trial/profile-state.json. The game must be closed.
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

STATE = ROOT / "private" / "native-trial" / "profile-state.json"


def saves(app):
    return {str(p): digest(p) for root in app.saves.roots() for p in sorted(root.glob("*.sav"))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["apply", "restore", "status"])
    parser.add_argument("--target")
    parser.add_argument("--asset")
    parser.add_argument("--label", default="Map editor stage trial")
    args = parser.parse_args()
    config = Config.load(ROOT)
    config.require_development()
    app = Application(config)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "status":
        print(json.dumps({"profile": app.mods.status(), "saves": app.saves.status(), "save_files": saves(app)}, indent=1))
        return
    if args.command == "apply":
        before = saves(app)
        backup = app.saves.backup()
        mod = app.mods.register(args.label, [{"target": args.target, "asset_id": args.asset}])
        profile = app.mods.compose(args.label, [mod["artifact_id"]])
        if profile["conflicts"]:
            raise SystemExit(f"profile conflicts: {profile['conflicts']}")
        applied = app.mods.apply(profile["artifact_id"], owner_id="stage_profile")
        STATE.write_text(json.dumps({"backup_id": backup["backup_id"], "save_before": before, "applied": applied}), encoding="utf-8")
        print(json.dumps({"applied": applied, "save_backup": backup["backup_id"]}))
        return
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    result = {"profile_restore": app.mods.restore()}
    if state and saves(app) != state["save_before"]:
        result["save_restore"] = app.saves.restore(state["backup_id"])
    result["save_matches_original"] = not state or saves(app) == state["save_before"]
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
