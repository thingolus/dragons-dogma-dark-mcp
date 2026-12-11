"""Build new open-world land from a JSON spec and save it as a trial candidate.

Copyright (c) 2026 Thingolus. MIT.

    python scripts/new_land.py spec.json --name MYLAND
    python scripts/new_land.py --example > spec.json

The spec is new_land's (src/ddda_mcp/new_cells.py): a block of empty registered cells, the material
cell, heights and hills, enemy layouts for any of the new cells, waypoint tiles with minimaps joined
to the tiles around. Everything is built privately and checked offline; with --name the result is
saved as private/native-trial/candidate_<name>.json for scripts/stage_profile.py. Nothing is
deployed and nothing here has been seen in the game.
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
from ddda_mcp.new_cells import new_land  # noqa: E402
from ddda_mcp.new_place import save_candidate_record  # noqa: E402
from ddda_mcp.stage_check import preflight  # noqa: E402

EXAMPLE = {
    "cell": "47m45n",
    "donor_cell": "49m46n",
    "cells_m": 2,
    "cells_n": 4,
    "base_height": None,
    "hills": [
        {"x": -40000.0, "z": -22000.0, "height": 2500.0, "radius": 7000.0},
        {"x": -26000.0, "z": -24000.0, "height": 1500.0, "radius": 5000.0},
    ],
    "edge_blend": 5000.0,
    "uv_repeat": 8.0,
    "layouts": [{"cell": "48m48n", "donor": "51m49n", "entries": ["st100_51m49n_e104"], "keep_set_numbers": False}],
    "waypoints": True,
    "spacing": 540.0,
    "max_slope": 1.0,
    "minimap": True,
    "walkable": 0.45,
    "link_waypoints": True,
    "reach": 900.0,
    "bridge_old_ground": False,
    "bridge_distance": 6000.0,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("spec", nargs="?", help="JSON file with the new_land spec")
    parser.add_argument("--name", help="save the result as candidate_<name>.json in private/native-trial")
    parser.add_argument("--example", action="store_true", help="print an example spec and stop")
    args = parser.parse_args()
    if args.example:
        print(json.dumps(EXAMPLE, indent=1))
        return
    if not args.spec:
        parser.error("give a spec file, or --example")
    config = Config.load(ROOT)
    config.require_development()
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Cannot read the spec: {exc}") from None
    if not isinstance(spec, dict) or not isinstance(spec.get("cell"), str) or not isinstance(spec.get("donor_cell"), str):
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
        "fitted_to": (report["heights"].get("edge_blend") or {}).get("joined"),
        "layouts": [e["entry"] for item in report["layouts"] for e in item["entries"]],
        "objects": [(p["cell"], p["records"]) for p in report.get("props", [])],
        "name": (report.get("name") or {}).get("slot"),
        "waypoint_tiles": [(t["cell"], "shipped" if t.get("shipped") else "new") for t in report["waypoints"]],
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
