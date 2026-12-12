"""Named map-editor candidates: save, list, check, apply to the game directory and restore.

Copyright (c) 2026 Thingolus. MIT.

A candidate is a private note (private/native-trial/candidate_<name>.json) listing target paths and
the private archive artifacts built for them. Applying one goes through the journaled mod profile
and a save backup, the same route `scripts/stage_profile.py` has always used; restoring puts the
profile and, when the save changed, the save back. The game must be closed for apply and restore.
"""

import json

from .common import ToolFailure, digest
from .new_place import save_candidate_record
from .stage_check import named_candidate, preflight

OWNER = "stage_profile"


def folder(config):
    return config.root / "private" / "native-trial"


def state_path(config):
    return folder(config) / "profile-state.json"


def save_files(saves):
    return {str(p): digest(p) for root in saves.roots() for p in sorted(root.glob("*.sav"))}


def save(config, assets, name, stage, archives, edit):
    """Save built archives ([{target, archive_id}]) as a named candidate after the offline check."""
    pairs = [(a["target"], a["archive_id"]) for a in archives]
    ok, reports = preflight(config, assets, pairs)
    if not ok:
        raise ToolFailure(
            "candidate_check_failed",
            "The offline check failed; nothing was saved: "
            + "; ".join(p for r in reports for p in r["problems"])[:300],
        )
    report = {
        "stage": stage,
        "archives": [{"target": t, "repacked_archive_id": a, "verdict": "clean"} for t, a in pairs],
    }
    path = save_candidate_record(folder(config), name, report, edit[:700])
    return {
        "candidate": name,
        "saved": str(path.relative_to(config.root)),
        "archives": len(pairs),
        "offline_check": "ok",
    }


def listing(config, assets, check=False, query="", offset=0, limit=25):
    paths = sorted(
        (p for p in folder(config).glob("candidate_*.json") if query.lower() in p.stem.lower()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    rows = []
    for path in paths[offset : offset + limit]:
        key = path.stem.removeprefix("candidate_")
        row = {"candidate": key}
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            row.update(
                archives=len(record.get("archives", [])),
                stage=record.get("stage"),
                edit=(record.get("edit") or "")[:100],
            )
            if check:
                ok, reports = preflight(config, assets, named_candidate(folder(config), key))
                row["offline_check"] = (
                    "ok" if ok else "; ".join(p for r in reports for p in r["problems"])[:200]
                )
        except Exception as exc:  # noqa: BLE001 - one broken record must not hide the others
            row["offline_check"] = f"unreadable: {exc}"[:200]
        rows.append(row)
    more = offset + limit < len(paths)
    return {
        "candidates": rows,
        "total": len(paths),
        "next_offset": offset + limit if more else None,
        "applied": applied_name(config),
    }


def applied_name(config):
    path = state_path(config)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("candidate")
    except ValueError:
        return None


def check(config, assets, name):
    pairs = named_candidate(folder(config), name)
    ok, reports = preflight(config, assets, pairs)
    problems = [{"target": r.get("target"), "problems": r["problems"][:6]} for r in reports if r["problems"]]
    return {"candidate": name, "ok": ok, "archives": len(reports), "problems": problems[:20]}


def status(config, mods, saves):
    state = json.loads(state_path(config).read_text(encoding="utf-8")) if state_path(config).exists() else {}
    return {
        "applied_candidate": state.get("candidate"),
        "profile": mods.status(),
        "saves": saves.status(),
        "save_matches_original": not state or save_files(saves) == state.get("save_before"),
    }


def apply(config, assets, mods, saves, name=None, pairs=None, label="Map editor stage trial", force=False):
    """Check a candidate, back up the saves and apply it as a journaled profile. The game must be closed."""
    if pairs is None:
        pairs = named_candidate(folder(config), name)
    ok, reports = preflight(config, assets, pairs)
    if not ok and not force:
        raise ToolFailure(
            "candidate_check_failed",
            "The offline check failed; nothing was applied: "
            + "; ".join(p for r in reports for p in r["problems"])[:300],
        )
    folder(config).mkdir(parents=True, exist_ok=True)
    before = save_files(saves)
    backup = saves.backup()
    mod = mods.register(label, [{"target": target, "asset_id": asset} for target, asset in pairs])
    profile = mods.compose(label, [mod["artifact_id"]])
    if profile["conflicts"]:
        raise ToolFailure("profile_conflict", f"The profile has conflicts: {profile['conflicts']}"[:300])
    applied = mods.apply(profile["artifact_id"], owner_id=OWNER)
    state_path(config).write_text(
        json.dumps(
            {"backup_id": backup["backup_id"], "save_before": before, "applied": applied, "candidate": name}
        ),
        encoding="utf-8",
    )
    return {
        "candidate": name,
        "applied": applied,
        "save_backup": backup["backup_id"],
        "check_ok": ok,
        "next": "Play, close the game, then restore.",
    }


def restore(config, mods, saves):
    """Take the applied candidate out again; the save backup is restored only if the save changed."""
    path = state_path(config)
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    result = {"candidate": state.get("candidate"), "profile_restore": mods.restore()}
    if state and save_files(saves) != state["save_before"]:
        result["save_restore"] = saves.restore(state["backup_id"])
    result["save_matches_original"] = not state or save_files(saves) == state["save_before"]
    if result["save_matches_original"] and path.exists():
        path.unlink()  # nothing is applied any more
    return result
