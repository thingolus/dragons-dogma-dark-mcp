"""Owned native trial for a private stage-archive candidate (map editor M5a).

Checks the candidate archives offline (stage_check.preflight) and refuses to
go on if that fails, then applies them through a journaled mod profile,
launches the owned offline game, publishes copied world state to a status
file while an operator drives the menus, and always stops the game,
restores the profile and restores the save backup. Uses only the project's
guarded machinery.

Usage:
  .venv/Scripts/python.exe scripts/native_stage_trial.py \
      --target nativePC/rom/stage/stage200/stage220.arc --asset <artifact id> \
      [--target ... --asset ...] [--minutes 20] [--force]
--target/--asset repeat in pairs for edits that span several archives;
--candidate A (or D2, D, DM, E, C2, B, C, P, S, L1, T, T2, W1, R1, R2, R3, N, G) names a prepared candidate instead.
Create private/native-trial/stop to end the trial early.
"""

import argparse
import asyncio
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ddda_mcp.common import digest  # noqa: E402
from ddda_mcp.config import Config  # noqa: E402
from ddda_mcp.server import Application  # noqa: E402
from ddda_mcp.stage_check import named_candidate, preflight  # noqa: E402

FOLDER = ROOT / "private" / "native-trial"


def log(message):
    FOLDER.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%H:%M:%S')} {message}"
    print(line, flush=True)
    with (FOLDER / "log.txt").open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def publish(state):
    (FOLDER / "status.json").write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")


async def main(pairs, minutes, label, force=False):
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / "stop").unlink(missing_ok=True)
    config = Config.load(ROOT)
    config.require_development()
    app = Application(config)
    report = {
        "archives": [{"target": target, "asset": asset} for target, asset in pairs],
        "phase": "preflight",
    }
    ok, checks = preflight(config, app.assets, pairs)
    report["offline_check"] = {"ok": ok, "archives": checks}
    log(
        f"offline check ok={ok}: "
        + "; ".join(f"{c['target']}: {c['verdict']} {c['problems']}" for c in checks)
    )
    if not ok and not force:
        report["phase"] = "refused"
        publish(report)
        log("offline check failed; nothing was applied or launched (use --force to run anyway)")
        return
    save_roots = app.saves.roots()
    save_before = {str(p): digest(p) for root in save_roots for p in sorted(root.glob("*.sav"))}
    report["save_before"] = save_before
    log(f"preflight: saves {app.saves.status()} profile {app.mods.status()}")
    backup = app.saves.backup()
    backup_id = backup.get("backup_id") or backup.get("artifact_id") or backup.get("id")
    report["backup"] = backup
    log(f"journaled save backup: {backup_id}")
    applied = False
    try:
        mod = app.mods.register(label, [{"target": target, "asset_id": asset} for target, asset in pairs])
        profile = app.mods.compose(label, [mod["artifact_id"]])
        if profile["conflicts"]:
            raise RuntimeError(f"profile conflicts: {profile['conflicts']}")
        report["profile_apply"] = app.mods.apply(profile["artifact_id"], owner_id="native_stage_trial")
        applied = True
        log(f"profile applied: {report['profile_apply']}")
        report["phase"] = "launching"
        publish(report)
        started = await app.sessions.start()
        report["session"] = started["session"]
        log(f"owned session started: pid {started['session'].get('pid')}")
        deadline = time.monotonic() + 60 * minutes
        samples = 0
        while time.monotonic() < deadline:
            if (FOLDER / "stop").exists():
                log("stop file seen")
                break
            status = app.sessions.status()
            if not status["running"]:
                log("owned session is no longer running")
                break
            try:
                row = await app.sessions._snapshot()
            except Exception as exc:  # keep polling; menus can stall copied callbacks
                row = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
            samples += 1
            report.update(phase="running", samples=samples, world=row, updated=time.strftime("%H:%M:%S"))
            publish(report)
            await asyncio.sleep(2)
        report["phase"] = "stopping"
        publish(report)
    except BaseException as exc:
        report["error"] = f"{type(exc).__name__}: {str(exc)[:400]}"
        log("trial error: " + report["error"])
        log(traceback.format_exc()[-1500:])
    finally:
        try:
            report["stop"] = await app.sessions.stop()
            log(f"session stop: {report['stop']}")
        except BaseException as exc:
            report["stop_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            log("stop error: " + report["stop_error"])
        await asyncio.sleep(3)
        if applied:
            try:
                report["profile_restore"] = app.mods.restore()
                log(f"profile restore: {report['profile_restore']}")
            except BaseException as exc:
                report["profile_restore_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                log("PROFILE RESTORE ERROR: " + report["profile_restore_error"])
        save_after = {str(p): digest(p) for root in save_roots for p in sorted(root.glob("*.sav"))}
        report["save_after"] = save_after
        if save_after != save_before:
            try:
                report["save_restore"] = app.saves.restore(backup_id)
                log(f"save changed during the trial; restored backup: {report['save_restore']}")
            except BaseException as exc:
                report["save_restore_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                log("SAVE RESTORE ERROR: " + report["save_restore_error"])
            report["save_final"] = {
                str(p): digest(p) for root in save_roots for p in sorted(root.glob("*.sav"))
            }
        report["save_matches_original"] = report.get("save_final", save_after) == save_before
        report["phase"] = "finished"
        publish(report)
        log(f"finished; save matches original: {report['save_matches_original']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", action="append", default=[])
    parser.add_argument("--asset", action="append", default=[])
    parser.add_argument(
        "--candidate",
        help="a prepared candidate from private/native-trial (A, D2, D, DM, E, C2, B, C, P, S, L1, T, T2, W1, R1, R2, R3, N or G)",
    )
    parser.add_argument("--force", action="store_true", help="run even if the offline check reports problems")
    parser.add_argument("--minutes", type=float, default=20)
    parser.add_argument("--label", default="Map editor native stage trial")
    args = parser.parse_args()
    if args.candidate:
        chosen = named_candidate(FOLDER, args.candidate)
    elif args.target and len(args.target) == len(args.asset):
        chosen = list(zip(args.target, args.asset, strict=True))
    else:
        parser.error("give --candidate, or --target and --asset in matching pairs")
    asyncio.run(main(chosen, args.minutes, args.label, args.force))
