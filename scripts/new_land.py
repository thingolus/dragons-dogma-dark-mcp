"""Build new open-world land from a JSON spec and save it as a trial candidate.

Copyright (c) 2026 Thingolus. MIT.

    python scripts/new_land.py spec.json --name MYLAND
    python scripts/new_land.py --example > spec.json
    python scripts/new_land.py --example continent > continent.json

The spec is new_land's (src/ddda_mcp/new_cells.py): a block of empty registered cells, the material
cell, heights and hills, a name, a way in and back, enemy sets at the border, objects, waypoint
tiles. Everything is built privately and checked offline; with --name the result is saved as
private/native-trial/candidate_<name>.json for scripts/stage_profile.py. Nothing is deployed.
docs/MAP_EDITOR.md says which parts have been seen working in the game.
"""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ddda_mcp.artifacts import Artifacts  # noqa: E402
from ddda_mcp.assets import Assets  # noqa: E402
from ddda_mcp.common import ToolFailure  # noqa: E402
from ddda_mcp.config import Config  # noqa: E402
from ddda_mcp.map_examples import CONTINENT  # noqa: E402
from ddda_mcp.map_examples import NEW_LAND as EXAMPLE  # noqa: E402
from ddda_mcp.new_cells import new_land  # noqa: E402
from ddda_mcp.new_place import save_candidate_record  # noqa: E402
from ddda_mcp.stage_check import preflight  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("spec", nargs="?", help="JSON file with the new_land spec")
    parser.add_argument("--name", help="save the result as candidate_<name>.json in private/native-trial")
    parser.add_argument(
        "--example",
        nargs="?",
        const="land",
        choices=("land", "continent"),
        help="print an example spec and stop: land (one cell, the default) or continent (sixteen)",
    )
    args = parser.parse_args()
    if args.example:
        print(json.dumps(CONTINENT if args.example == "continent" else EXAMPLE, indent=1))
        return
    if not args.spec:
        parser.error("give a spec file, or --example")
    config = Config.load(ROOT)
    config.require_development()
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Cannot read the spec: {exc}") from None
    if (
        not isinstance(spec, dict)
        or not isinstance(spec.get("cell"), str)
        or not isinstance(spec.get("donor_cell"), str)
    ):
        raise SystemExit("The spec is a JSON object with at least cell and donor_cell (see --example).")
    assets = Assets(config, Artifacts(config))
    started = time.time()
    try:
        report = new_land(assets, config, spec)
        archives = report["archives"]
        ok, checks = preflight(config, assets, [(a["target"], a["repacked_archive_id"]) for a in archives])
    except ToolFailure as exc:
        raise SystemExit(f"refused ({exc.code}): {exc}") from None
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"The spec has a value of the wrong kind or shape: {exc!r}") from None
    summary = {
        "seconds": round(time.time() - started),
        "cells": [(c["cell"], c["verdict"]) for c in report["cells"]],
        "heights": {k: report["heights"][k] for k in ("base_height", "min", "max")},
        "landform": report.get("landform"),
        "fitted_to": (report["heights"].get("edge_blend") or {}).get("joined"),
        "layouts": [e["entry"] for item in report["layouts"] for e in item["entries"]],
        "objects": [(p["cell"], p["records"]) for p in report.get("props", [])],
        "grass": [f"{g['cell']}: {g['tufts']} tufts in {g['host']}" for g in report.get("grass", [])],
        "forest": [f"{f['cell']}: {f['trees']} trees" for f in report.get("forest", [])],
        "towers": [
            f"{t['cell']} (held in {t['host']}): foot {t['foot']}, top {t['top']}, ramp {t['ramp_turns']} turns"
            for t in report.get("towers", [])
        ],
        "scenery": [
            f"{s['cell']}: {s['model']} at {s['at'][0]:g}, {s['at'][1]:g}, foot {s['foot']}, top {s['top']}"
            for s in report.get("scenery", [])
        ],
        "name": (report.get("name") or {}).get("slot"),
        "waypoint_tiles": [
            (t["cell"], "shipped" if t.get("shipped") else "new") for t in report["waypoints"]
        ],
        "left_out": report["left_out"],
        "archives": len(archives),
        "offline_check": "ok" if ok else [c["problems"] for c in checks if c["problems"]],
    }
    if args.name:
        if not ok:
            raise SystemExit("The offline check failed; nothing was saved.\n" + json.dumps(summary, indent=1))
        path = save_candidate_record(
            ROOT / "private" / "native-trial",
            args.name,
            {"stage": 100, "archives": archives},
            f"New land from {Path(args.spec).name}: {json.dumps(spec, sort_keys=True)[:600]}",
        )
        summary["saved"] = str(path.relative_to(ROOT))
        summary["next"] = f"python scripts/stage_profile.py check --candidate {args.name}"
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
