"""Build a new area on scenery cells of the open world from a JSON spec and save it as a trial candidate.

Copyright (c) 2026 Thingolus. MIT.

    python scripts/scenery_area.py spec.json --name MYAREA
    python scripts/scenery_area.py --example > spec.json
    python scripts/scenery_area.py --example island > spec.json

The spec is scenery_area's (src/ddda_mcp/scenery_area.py): a block of up to four scenery cells
(list_world_cells: scenery_cells), a height or "border", hills, a way in and back, enemy sets, a
donor cell's objects, a place name, the world-map drawing. Everything is built privately and
checked offline; with --name the result is saved as private/native-trial/candidate_<name>.json for
scripts/stage_profile.py. Nothing is deployed. docs/MAP_EDITOR.md says which parts have been seen
working in the game.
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
from ddda_mcp.new_place import save_candidate_record  # noqa: E402
from ddda_mcp.scenery_area import scenery_area  # noqa: E402
from ddda_mcp.stage_check import preflight  # noqa: E402

# The setup walked in the game on 11 December 2026 (NC84): scenery cell 45m51n rebuilt at the height
# of the level walked ground east of it, so the party walks between the two; a door beside Gran
# Soren's west gate also leads onto it and one leads back; goblins on the hill, a forest copied from
# 50m46n, and the banner "Highmoor" on walking into the named circle.
EXAMPLE = {
    "cell": "45m51n",
    "base_height": "border",
    "materials": "auto",
    "hills": [{"x": 14000.0, "z": -46000.0, "height": 700.0, "radius": 2500.0}],
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [17500.0, -47000.0],
        "back": {"at": [16000.0, -44500.0], "to_stage": 100, "to_entry": 9},
    },
    "guards": [{"set": 25, "at": [14500.0, -45000.0], "any_hour": True}],
    "props": [{"cell": "45m51n", "donor": "50m46n"}],
    "name": {"text": "Highmoor", "at": [15500.0, -46500.0], "radius": 1500.0},
    "map": True,
}

# The island walked in the game on 11 December 2026 (NC87, NC90): two open-sea cells built a little
# above the water in the grass and rock of forest cell 50m46n, with that cell's objects on the
# first cell, goblins on the hill and a name. The arrival point is on the cell nearer the mainland;
# arriving on the outer cell did not finish loading.
ISLAND = {
    "cell": "60m53n",
    "cells_n": 2,
    "base_height": 30300.0,
    "ground_from": "50m46n",
    "hills": [
        {"x": 40000.0, "z": 105000.0, "height": 1500.0, "radius": 4500.0},
        {"x": 34500.0, "z": 105000.0, "height": 600.0, "radius": 2500.0},
        {"x": 46000.0, "z": 104000.0, "height": 500.0, "radius": 2500.0},
    ],
    "entrance": {
        "door": {
            "stage": 100,
            "center": [26268.0, 32100.0, 59347.0],
            "size": [800.0, 800.0],
            "height": 600.0,
        },
        "arrive": [35500.0, 103000.0],
        "angle": 0.05,  # facing the tower
        "back": {"at": [36500.0, 102000.0], "to_stage": 100, "to_entry": 9},
    },
    "guards": [{"set": 25, "at": [41000.0, 104000.0], "any_hour": True}],
    "forest": {"like": "50m46n", "trees": 120},  # that cell's trees, scattered (NC119)
    # a round tower 300 m high with a ramp winding up to its top (NC118); far_view shows it from afar (NC120)
    # in the stone blocks of 50m61n's paving (NC123, NC124); without "stone" it is the island's rock
    "towers": [
        {"at": [35000.0, 106500.0], "height": 30000.0, "stone": {"cell": "50m61n", "texture": "stone10"}}
    ],
    # an enemy set at the tower's middle stands on its top (NC129)
    "guards": [{"set": 25, "at": [35000.0, 106500.0], "any_hour": True}],
    "name": {"text": "Brine Rock", "at": [38000.0, 104000.0], "radius": 2000.0},
    "map": True,
    "far_view": True,  # the island's shape is then seen from beyond three cells (NC109)
    "grass": {"min_height": 30120.0},  # grass tufts above the beach (NC114); the outer cell stays bare
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("spec", nargs="?", help="JSON file with the scenery_area spec")
    parser.add_argument("--name", help="save the result as candidate_<name>.json in private/native-trial")
    parser.add_argument(
        "--example",
        nargs="?",
        const="area",
        choices=("area", "island"),
        help="print an example spec and stop: area (joined to walked ground, the default) or island",
    )
    args = parser.parse_args()
    if args.example:
        print(json.dumps(ISLAND if args.example == "island" else EXAMPLE, indent=1))
        return
    if not args.spec:
        parser.error("give a spec file, or --example")
    config = Config.load(ROOT)
    config.require_development()
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Cannot read the spec: {exc}") from None
    if not isinstance(spec, dict) or not isinstance(spec.get("cell"), str):
        raise SystemExit("The spec is a JSON object with at least cell (see --example).")
    assets = Assets(config, Artifacts(config))
    started = time.time()
    try:
        report = scenery_area(assets, config, spec)
        archives = report["archives"]
        ok, checks = preflight(config, assets, [(a["target"], a["repacked_archive_id"]) for a in archives])
    except ToolFailure as exc:
        raise SystemExit(f"refused ({exc.code}): {exc}") from None
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"The spec has a value of the wrong kind or shape: {exc!r}") from None
    summary = {
        "seconds": round(time.time() - started),
        "cells": report["cells"],
        "base_height": report.get("base_height"),
        "borders": [
            {k: b.get(k) for k in ("side", "walked_cells", "passable_share", "longest_passable")}
            for b in report.get("borders", [])
        ],
        "objects": [(p["cell"], p["records"]) for p in report.get("props", [])],
        "object_hosts": [h["cell"] for h in report.get("object_hosts", [])],
        "grass": [f"{g['cell']}: {g['tufts']} tufts in {g['host']}" for g in report.get("grass", [])],
        "forest": [f"{f['cell']}: {f['trees']} trees" for f in report.get("forest", [])],
        "towers": [
            f"{t['cell']}: foot {t['foot']}, top {t['top']}, ramp {t['ramp_turns']} turns, {t['ramp_walk']} to walk"
            for t in report.get("towers", [])
        ],
        "enemy_sets": [g.get("set") for g in report.get("guards", [])],
        "name": (report.get("name") or {}).get("slot"),
        "warnings": report.get("warnings", []),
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
            f"Scenery area from {Path(args.spec).name}: {json.dumps(spec, sort_keys=True)[:600]}",
        )
        summary["saved"] = str(path.relative_to(ROOT))
        summary["next"] = f"python scripts/stage_profile.py check --candidate {args.name}"
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
