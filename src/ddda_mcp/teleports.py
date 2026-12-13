"""Teleports in the open world: a walk-in door at one place that arrives at another, and back.

Each end is a door area of stage 100 leading to a new entry point of stage 100 in front of the
other end, marked (unless marker is None) by a piece of scenery, by default the built-in stone
archway whose opening holds the door area. Nothing here is new to the game: the door and entry
point are entrances.add_entrance records and the marker is scenery.add_scenery geometry.
"""

from __future__ import annotations

import math

from .common import ToolFailure

MARKERS = ("archway",)
BOX = (200.0, 110.0, 320.0)  # the door area inside the archway's opening: across, through, high
AHEAD = 450.0  # how far in front of an end its arrival stands
MIN_APART = 1500.0
VERIFIED = (
    "In game (13 December 2026, TP1): an archway on the bridge west of Gran Soren and one on cell 62m51n, "
    "seven cells south. Walking between the pillars of the first loaded the world with the party in front "
    "of the second, and walking into the second brought them back in front of the first. On new land "
    "(TPL1): an archway on new land in 51m60n and one on the bridge, with the land's shipped archives as "
    "base_archives; walking into either loaded the world in front of the other."
)


def invalid(message):
    raise ToolFailure("invalid_argument", message)


def teleport_end(spec, what):
    """Check one end: {at [x, z], turn (radians, anticlockwise seen from above; 0 faces south), height}."""
    if not isinstance(spec, dict) or set(spec) - {"at", "turn", "height"}:
        invalid(f"{what} is {{at, turn, height}}.")
    at = spec.get("at")
    numbers = [*(at if isinstance(at, (list, tuple)) else []), spec.get("turn", 0.0)]
    if spec.get("height") is not None:
        numbers.append(spec["height"])
    if (
        not isinstance(at, (list, tuple))
        or len(at) != 2
        or not all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1e6 for v in numbers)
        or abs(spec.get("turn", 0.0)) > 7.0
    ):
        invalid(f"{what} stands at [x, z] in world units, with turn in radians and an optional height.")
    height = spec.get("height")
    return {
        "at": [float(at[0]), float(at[1])],
        "turn": float(spec.get("turn", 0.0)),
        "height": None if height is None else float(height),
    }


def ahead(end, distance=AHEAD):
    """The place that far in front of an end, the way its opening faces."""
    return (
        end["at"][0] + math.sin(end["turn"]) * distance,
        end["at"][1] + math.cos(end["turn"]) * distance,
    )


def _can_arrive(config, at, name):
    """Refuse an arrival where the game is known not to finish loading."""
    from .new_cells import arrival_detail_cell, cell_target

    m, n = 50 + math.floor(at[1] / 10000.0), 50 + math.floor(at[0] / 10000.0)
    around = [(m + a, n + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]
    if not any((config.game / cell_target(*cell)).is_file() for cell in around):
        invalid(
            f"The party would arrive in front of end {name} on {m}m{n}n, new land more than one cell from "
            "shipped land: the game does not finish loading there. Put the end on a cell next to shipped land."
        )
    if arrival_detail_cell(config, m, n) is None:
        invalid(
            f"The party would arrive in front of end {name} on {m}m{n}n, and neither it nor any cell around "
            "it ships a detail archive: the game does not finish loading there."
        )


def add_teleport(assets, config, a, b, two_way=True, marker="archway", base_archives=(), base_limit=16):
    """Join two places of the open world by a walk-in door at a (and at b, when two_way).

    Walking into the door area at one end loads the world again with the party 4.5 m in front of
    the other end, facing away from it. Each end must stand on a cell the game ships with terrain.
    Returns private archives; nothing is deployed.
    """
    from .entrances import add_entrance
    from .scenery import add_scenery
    from .stage_check import candidate_bases
    from .stage_scene import ground_heights

    config.require_development()
    ends = [teleport_end(a, "End a"), teleport_end(b, "End b")]
    if marker is not None and marker not in MARKERS:
        invalid(f"marker is one of: {', '.join(MARKERS)}, or null for a bare door area.")
    if type(two_way) is not bool:
        invalid("two_way is true or false.")
    if math.dist(ends[0]["at"], ends[1]["at"]) < MIN_APART:
        invalid(f"The two ends stand at least {MIN_APART:g} apart.")
    archives = {t: i for t, i in base_archives}
    bases = candidate_bases(config, assets, list(base_archives), base_limit)
    overrides = {target: raw for target, (_id, raw) in bases.items()}
    cache, warnings = {}, []
    for end, name in zip(ends, "ab", strict=True):
        here = ground_heights(config, 100, *end["at"], cache, overrides)["heights"]
        if end["height"] is None:
            if not here:
                invalid(f"No ground was found at end {name}; give a height.")
            if len(here) > 1:
                warnings.append(
                    f"{len(here)} surfaces lie over end {name} ({', '.join(f'{h:.0f}' for h in here)}); "
                    "it stands on the highest. Give a height for another."
                )
            end["height"] = max(here)
        front = ground_heights(config, 100, *ahead(end), cache, overrides)["heights"]
        if not front:
            invalid(
                f"No ground was found {AHEAD:g} in front of end {name}, where the party arrives; turn it."
            )
        end["arrive"] = [*ahead(end)]
        _can_arrive(config, end["arrive"], name)
        end["arrive_height"] = min(front, key=lambda h: abs(h - end["height"]))
        if abs(end["arrive_height"] - end["height"]) > 300.0:
            warnings.append(
                f"The ground in front of end {name} is {abs(end['arrive_height'] - end['height']):.0f} "
                "above or below it."
            )

    def merge(report):
        for row in report["archives"]:
            archives[row["target"]] = row["repacked_archive_id"]
        warnings.extend(report.get("warnings") or [])

    rows = [None, None]
    if marker is not None:
        marked = ends if two_way else ends[:1]
        made = add_scenery(
            assets,
            config,
            [{"example": marker, "at": e["at"], "turn": e["turn"], "height": e["height"]} for e in marked],
            list(archives.items()),
            base_limit,
        )
        merge(made)
        rows[: len(marked)] = made["scenery"]
    out = []
    for index, (end, other) in enumerate(((ends[0], ends[1]), (ends[1], ends[0]))):
        row = {
            "at": end["at"],
            "turn": end["turn"],
            "foot": end["height"],
            "marker": rows[index] and {k: rows[index][k] for k in ("cell", "model", "top", "texture")},
        }
        if index == 0 or two_way:
            way = add_entrance(
                assets,
                config,
                100,
                {
                    "center": [end["at"][0], end["height"] - 40.0, end["at"][1]],
                    "size": [BOX[0], BOX[1]],
                    "height": BOX[2] + 40.0,
                    "turn": -end["turn"],
                },
                100,
                {
                    "position": [other["arrive"][0], other["arrive_height"] + 5.0, other["arrive"][1]],
                    # an entry point takes -pi to pi; a turn may be given past that
                    "angle": math.atan2(math.sin(other["turn"]), math.cos(other["turn"])),
                },
                base_archives=list(archives.items()),
                base_limit=base_limit,
            )
            merge(way)
            row["door"] = {k: way["door"][k] for k in ("record", "corners", "height", "to_entry")}
            row["leads_to"] = way["arrival"]["position"]
        out.append(row)
    return {
        "stage": 100,
        "ends": out,
        "two_way": two_way,
        "archives": [{"target": t, "repacked_archive_id": i} for t, i in archives.items()],
        "warnings": list(dict.fromkeys(warnings)),
        "verified": VERIFIED,
        "limitations": "A teleport is a door: the game shows its loading screen and loads the world again "
        "at the other end. No prompt is shown; the party walks into the area between the pillars. The "
        "new entry points are in game_main.arc, which every stage shares.",
    }
