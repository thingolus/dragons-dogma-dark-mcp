"""Generated landforms: lists of round hills that shape a block of new land.

A landform is only a recipe for the `hills` the builders already take, so everything made from
one is built, checked and drawn exactly like hand-placed hills.
"""

import math
import random

from .common import ToolFailure

MAX_GENERATED_HILLS = 400


def invalid(message):
    raise ToolFailure("invalid_parameters", message)


def hill_height(hills, x, z):
    """The summed height of hills [{x, z, height, radius}] at x, z (the builders' own formula)."""
    total = 0.0
    for hill in hills:
        d = math.hypot(x - hill["x"], z - hill["z"])
        if d < hill["radius"]:
            total += hill["height"] * (0.5 + 0.5 * math.cos(math.pi * d / hill["radius"]))
    return total


def continent(origin, size, options=None):
    """Hills for a continent over a block: a landmass with bays, a mountain range and foothills.

    origin is the block's lowest (x, z) and size its (x, z) extent. options: seed (default 1);
    shore (how far the land rises above the base at its broad middle, default 2,200: build with a
    base_height about 1,000 under the sea so that the rim stays under water and the coast forms
    by itself); peak (the highest summit above the base, default 10,000); peaks (mountains along
    the range, default 9); roughness (0 to 1, default 0.5: how many small hills and hollows).
    Returns (hills, summit): summit is the (x, z) of the highest mountain, a place for a tower.
    """
    options = dict(options or {})
    unknown = set(options) - {"seed", "shore", "peak", "peaks", "roughness"}
    if unknown:
        invalid(f"A continent takes seed, shore, peak, peaks and roughness, not {sorted(unknown)}.")
    seed = options.get("seed", 1)
    shore = options.get("shore", 2200.0)
    peak = options.get("peak", 10000.0)
    peaks = options.get("peaks", 9)
    roughness = options.get("roughness", 0.5)
    if type(seed) is not int or not 0 <= seed <= 2**31:
        invalid("seed is a whole number from 0.")
    for name, value, low, high in (
        ("shore", shore, 200.0, 20000.0),
        ("peak", peak, 0.0, 60000.0),
        ("roughness", roughness, 0.0, 1.0),
    ):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not low <= value <= high:
            invalid(f"{name} is a number from {low:g} to {high:g}.")
    if type(peaks) is not int or not 0 <= peaks <= 40:
        invalid("peaks is a whole number from 0 to 40.")
    x0, z0 = float(origin[0]), float(origin[1])
    sx, sz = float(size[0]), float(size[1])
    if min(sx, sz) < 10000.0:
        invalid("A continent needs a block of at least one cell.")
    rng = random.Random(seed)
    cx, cz = x0 + sx / 2, z0 + sz / 2
    reach = min(sx, sz) / 2
    hills = []

    def add(x, z, height, radius):
        hills.append(
            {"x": round(x, 1), "z": round(z, 1), "height": round(height, 1), "radius": round(radius, 1)}
        )

    # the landmass: one broad dome and lobes around it; where they overlap is upland, and bites
    # taken out of the rim make bays. Nothing reaches the block's border, so the rim stays at the
    # base (under the sea) and the coast forms by itself.
    def inside(px, pz, radius):
        return min(radius, px - x0 - 400, x0 + sx - px - 400, pz - z0 - 400, z0 + sz - pz - 400)

    add(cx, cz, shore * 0.75, reach * 0.98)
    lobes = 9
    turn = rng.uniform(0, 2 * math.pi)
    for k in range(lobes):
        angle = turn + 2 * math.pi * k / lobes + rng.uniform(-0.3, 0.3)
        out = rng.uniform(0.42, 0.66)
        px = cx + math.cos(angle) * out * sx / 2
        pz = cz + math.sin(angle) * out * sz / 2
        add(px, pz, shore * rng.uniform(0.55, 0.8), inside(px, pz, rng.uniform(0.5, 0.7) * reach))
    for _ in range(4):
        angle = rng.uniform(0, 2 * math.pi)
        px = cx + math.cos(angle) * 0.8 * sx / 2
        pz = cz + math.sin(angle) * 0.8 * sz / 2
        add(px, pz, -shore * rng.uniform(0.5, 0.9), inside(px, pz, rng.uniform(0.16, 0.26) * reach))
    land = len(hills)
    # the range: mountains along a bent line through the middle, the summit near its centre
    summit = (cx, cz)
    if peaks and peak > 0:
        bearing = rng.uniform(0, math.pi)
        bend = rng.uniform(-0.5, 0.5)
        length = reach * 1.15
        for k in range(peaks):
            t = (k + 0.5) / peaks - 0.5  # -0.5 .. 0.5 along the range
            a = bearing + bend * t
            px = cx + math.cos(a) * t * length + rng.uniform(-0.05, 0.05) * reach
            pz = cz + math.sin(a) * t * length + rng.uniform(-0.05, 0.05) * reach
            tall = (1.0 - (2 * abs(t)) ** 1.5) * rng.uniform(0.6, 1.0)
            if k == peaks // 2:
                tall = 1.0
            height = (peak - shore * 1.3) * (0.3 + 0.7 * tall)
            if height <= 0:
                continue
            radius = max(1800.0, height * rng.uniform(0.5, 0.68))
            add(px, pz, height, radius)
            # crags around each mountain: lower, narrower tops that break up its round shape
            for _ in range(4):
                side = rng.uniform(0, 2 * math.pi)
                away = radius * rng.uniform(0.35, 0.85)
                if k == peaks // 2 and away < radius * 0.5:
                    away = radius * 0.6  # the summit itself stays the highest point
                add(
                    px + math.cos(side) * away,
                    pz + math.sin(side) * away,
                    height * rng.uniform(0.15, 0.38),
                    radius * rng.uniform(0.22, 0.42),
                )
    # foothills and hollows, only where there is land
    for _ in range(int(140 * roughness)):
        px = rng.uniform(x0 + sx * 0.12, x0 + sx * 0.88)
        pz = rng.uniform(z0 + sz * 0.12, z0 + sz * 0.88)
        if hill_height(hills[:land], px, pz) < shore * 0.85:
            continue
        radius = rng.uniform(900.0, 2600.0)
        add(px, pz, rng.choice((1, 1, 1, -0.6)) * radius * rng.uniform(0.12, 0.3), radius)
    if len(hills) > MAX_GENERATED_HILLS:
        del hills[MAX_GENERATED_HILLS:]
    # mountains add up where they overlap, so the highest point is looked for, not assumed
    best, step = -1.0, min(sx, sz) / 160
    for r in range(int(sz / step) + 1):
        for c in range(int(sx / step) + 1):
            px, pz = x0 + c * step, z0 + r * step
            h = hill_height(hills, px, pz)
            if h > best:
                best, summit = h, (round(px, 1), round(pz, 1))
    return hills, summit
