"""Generated landforms: hills for a continent (no game data)."""

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.landforms import continent, hill_height


def test_a_continent_is_land_in_the_middle_and_sea_floor_at_the_rim():
    origin, size = (60000.0, 10000.0), (40000.0, 40000.0)
    hills, summit = continent(origin, size, {"seed": 2})
    assert hills == continent(origin, size, {"seed": 2})[0]  # the same seed gives the same land
    assert hills != continent(origin, size, {"seed": 3})[0]
    assert 40 < len(hills) <= 400
    # nothing reaches the block's border: there the ground stays at the base height
    for k in range(41):
        along = k * 1000.0
        for x, z in (
            (origin[0] + along, origin[1]),
            (origin[0] + along, origin[1] + size[1]),
            (origin[0], origin[1] + along),
            (origin[0] + size[0], origin[1] + along),
        ):
            assert hill_height(hills, x, z) == pytest.approx(0.0, abs=1e-6)
    # the middle is well above a sea 1,000 over the base, and the summit is the highest mountain
    assert hill_height(hills, 80000.0, 30000.0) > 1500.0
    top = hill_height(hills, *summit)
    assert top > 8000.0
    samples = [
        hill_height(hills, origin[0] + 400.0 * c, origin[1] + 400.0 * r)
        for r in range(101)
        for c in range(101)
    ]
    assert top >= max(samples) - 400.0
    land = sum(h > 1013.0 for h in samples) / len(samples)
    assert 0.3 < land < 0.7


def test_continent_options_are_checked():
    block = ((0.0, 0.0), (20000.0, 10000.0))
    flat, _ = continent(*block, {"peaks": 0, "roughness": 0})
    assert len(flat) == 14  # the dome, nine lobes and four bays
    assert max(hill_height(flat, 100.0 * c, 5000.0) for c in range(201)) < 2200.0 * 3
    for bad in ({"seed": -1}, {"peak": 1e6}, {"roughness": 2}, {"peaks": 99}, {"colour": "green"}):
        with pytest.raises(ToolFailure):
            continent(*block, bad)
    with pytest.raises(ToolFailure):
        continent((0.0, 0.0), (5000.0, 10000.0))
