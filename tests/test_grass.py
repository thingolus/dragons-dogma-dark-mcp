"""Grass files: layout round trip and planting on new ground (synthetic files only)."""

import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.grass import (
    MAGIC,
    VERSION,
    build_grass,
    grass_summary,
    parse_grass,
    plant_grass,
    shipped_density,
    tuft_positions,
)

FOOTER = b"".join(
    struct.pack("<I", len(name) + 1) + name + b"\0"
    for name in (b"scr\\st100\\model\\grass\\f00_graR60", b"scr\\st100\\model\\grass\\f00_graG60")
)


def tuft(x, y, z, look):
    """Eight vertices: the position bytes, the vertex number, and a look byte to recognise copies by."""
    return b"".join(
        bytes([x, y, z, vertex << 4 | 5, look, 0xFF, 0x60, 0x55 * (vertex // 2)]) for vertex in range(8)
    )


def seed_grass(blocks=1):
    """A grass file with `blocks` blocks of three tufts (two of kind one, one of kind three) in one node."""
    head = MAGIC + struct.pack("<4I8f", VERSION, 0, 1, 0xFFFFFFFF, 4.0, 1000.0, 0.2, 1.0, 0.3, 1.0, 1.0, 0.0)
    nodes = [{"box": None, "counts": (0, 0, 0)} for _ in range(25)]
    nodes[7] = {"box": (100.0, 10.0, 200.0, 300.0, 20.0, 400.0), "counts": (2, 0, 1)}
    block = {
        "ids": (1, 2, 3, 4),
        "box": (100.0, 10.0, 200.0, 300.0, 20.0, 400.0),
        "flags": 0x20000000,
        "scale": struct.pack("<f", 15.5),
        "word": 9857,
        "nodes": nodes,
        "tufts": tuft(0, 0, 0, 0x11) + tuft(255, 255, 255, 0x22) + tuft(128, 128, 128, 0x33),
    }
    described = {
        "head": head,
        "box": (100.0, 10.0, 200.0, 300.0, 20.0, 400.0),
        "blocks": [dict(block) for _ in range(blocks)],
        "footer": FOOTER,
    }
    return build_grass(described)


def test_a_grass_file_reads_back_and_rebuilds_byte_for_byte():
    raw = seed_grass(2)
    grass = parse_grass(raw)
    assert build_grass(grass) == raw
    summary = grass_summary(grass)
    assert summary["blocks"] == 2 and summary["tufts"] == 6 and summary["tufts_by_kind"] == [4, 0, 2]
    assert summary["textures"] == [
        "scr\\st100\\model\\grass\\f00_graR60",
        "scr\\st100\\model\\grass\\f00_graG60",
    ]
    places = tuft_positions(grass["blocks"][0])
    assert places[0] == (0, 100.0, 10.0, 200.0) and places[1] == (0, 300.0, 20.0, 400.0)
    assert places[2][0] == 2 and places[2][1] == pytest.approx(200.4, abs=0.1)
    assert shipped_density(grass) == pytest.approx(6 / (2 * 200.0 * 200.0))


def test_files_that_are_not_laid_out_as_known_are_refused():
    raw = seed_grass()
    wrong_table = bytearray(raw)
    wrong_table[0x50 + 60 + 24] ^= 1  # the first node table no longer matches the second
    wrong_count = bytearray(raw)
    struct.pack_into("<I", wrong_count, 0x50 + 40, 5)
    for bad in (b"XXXX" + raw[4:], raw[:200], bytes(wrong_table), bytes(wrong_count), raw[: -40 - 3 * 64]):
        with pytest.raises(ToolFailure):
            parse_grass(bad)


def test_planted_grass_stands_on_the_ground_and_keeps_off_slopes_and_low_ground():
    grass = parse_grass(seed_grass())

    def ground(x, z):
        if x > 19000:
            return None  # no ground there
        if x > 16000:
            return 500.0 + 3.0 * (x - 16000)  # too steep
        return 500.0 + 0.05 * (z + 4000) if z > -4000 else 100.0  # gentle rise, then a low shelf

    planted = plant_grass(
        grass, (10000.0, -10000.0, 20000.0, 0.0), ground, density=0.00005, max_slope=0.6, min_height=300.0
    )
    assert planted["blocks"] == 4 and 0 < planted["tufts"] < 5000
    again = parse_grass(build_grass(grass))
    assert len(again["blocks"]) == 5 and again["box"][0] == 100.0 and again["box"][3] > 15000
    looks, kinds, count = set(), set(), 0
    for block in again["blocks"][1:]:
        assert block["ids"] == (1, 2, 3, 4) and block["word"] == 9857
        for kind, x, y, z in tuft_positions(block):
            assert 10000 <= x <= 16050 and -4050 <= z <= 0
            assert y == pytest.approx(ground(x, z), abs=1.0)
            kinds.add(kind)
            count += 1
        for at in range(0, len(block["tufts"]), 64):
            one = block["tufts"][at : at + 64]
            looks.add(one[4])
            assert [one[v * 8 + 3] >> 4 for v in range(8)] == list(range(8))
            assert len({one[v * 8 : v * 8 + 3] for v in range(8)}) == 1
    assert count == planted["tufts"] and looks == {0x11, 0x22, 0x33} and kinds == {0, 2}
    # the same seed plants the same grass
    second = parse_grass(seed_grass())
    plant_grass(second, (10000.0, -10000.0, 20000.0, 0.0), ground, density=0.00005, min_height=300.0)
    assert build_grass(second) == build_grass(grass)


def test_planting_needs_shipped_tufts_to_copy_and_a_sane_density():
    empty = parse_grass(seed_grass(0))
    with pytest.raises(ToolFailure):
        plant_grass(empty, (0.0, 0.0, 10000.0, 10000.0), lambda x, z: 0.0)
    donor = parse_grass(seed_grass())
    planted = plant_grass(empty, (0.0, 0.0, 10000.0, 10000.0), lambda x, z: 0.0, looks=donor, density=0.00002)
    assert planted["tufts"] > 1000 and empty["box"][1] == 0.0 and len(empty["blocks"]) == 9
    with pytest.raises(ToolFailure):
        plant_grass(donor, (0.0, 0.0, 10000.0, 10000.0), lambda x, z: 0.0, density=1.0)
