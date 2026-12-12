import struct
import zlib

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.mrl import material_summary, name_hash, parse_mrl

TEX = 0x241F5DEB
BASE_SLOT, NORMAL_SLOT = 0xCD06F347, 0x2266034A


def build_mrl(textures, materials, trailing=b""):
    """Synthetic MRL v32: materials = [(name, [(kind, value, object hash)])]."""
    tex_off = 28
    mat_off = tex_off + 76 * len(textures)
    blocks_off = mat_off + 60 * len(materials)
    table, records, blocks = bytearray(), bytearray(), bytearray()
    for path in textures:
        table += struct.pack("<I8x64s", TEX, path.encode())
    for name, commands in materials:
        block = b"".join(struct.pack("<3I", 0x12300000 | kind, value, slot) for kind, value, slot in commands)
        block += b"\0" * (-len(block) % 16) + struct.pack("<4f", 1.0, 1.0, 1.0, 1.0)
        record = bytearray(60)
        struct.pack_into("<3I", record, 0, 0x7D2B31B3, name_hash(name), len(block))
        struct.pack_into("<I", record, 24, 0x804DC000 | len(commands))
        struct.pack_into("<I", record, 52, blocks_off + len(blocks))
        records += record
        blocks += block
    header = b"MRL\0" + struct.pack("<6I", 32, len(materials), len(textures), 0xB46006D5, tex_off, mat_off)
    return bytes(header + table + records + blocks) + trailing


SAMPLE = build_mrl(
    ["scr\\st900\\tex\\rock_NM", "scr\\st900\\tex\\rock_BM", "scr\\st900\\tex\\grass_BM"],
    [
        ("XfB_N__m00_1", [(0, 5, 6), (3, 1, NORMAL_SLOT), (2, 7, 7), (3, 2, BASE_SLOT)]),
        ("XfB__m00_2", [(3, 3, BASE_SLOT), (3, 0, NORMAL_SLOT), (1, 0x130, 9)]),
    ],
)


def test_name_hash_is_complemented_crc32():
    assert name_hash("XfB_N__m00_1") == ~zlib.crc32(b"XfB_N__m00_1") & 0xFFFFFFFF


def test_parse_textures_and_bindings():
    model = parse_mrl(SAMPLE)
    assert [t["path"] for t in model["textures"]] == [
        "scr\\st900\\tex\\rock_NM",
        "scr\\st900\\tex\\rock_BM",
        "scr\\st900\\tex\\grass_BM",
    ]
    first, second = model["materials"]
    assert first["commands"] == 4 and first["bindings"] == [
        {"slot_hash": NORMAL_SLOT, "texture": 1},
        {"slot_hash": BASE_SLOT, "texture": 2},
    ]
    assert second["bindings"] == [
        {"slot_hash": BASE_SLOT, "texture": 3},
        {"slot_hash": NORMAL_SLOT, "texture": 0},
    ]
    assert model["accounted_bytes"] == len(SAMPLE)
    assert parse_mrl(build_mrl([], []))["materials"] == []


def test_summary_joins_model_material_names():
    summary = material_summary(SAMPLE, ["XfB__m00_2", "XfB_N__m00_1", "XfB_missing"])
    assert [m["name"] for m in summary["materials"]] == ["XfB_N__m00_1", "XfB__m00_2"]
    assert summary["materials"][0]["textures"][1] == {
        "slot_hash": "cd06f347",
        "texture": 2,
        "path": "scr\\st900\\tex\\rock_BM",
    }
    assert summary["materials"][1]["textures"][1]["path"] is None
    assert summary["model_materials_without_record"] == ["XfB_missing"]
    assert material_summary(SAMPLE)["materials"][0]["name"] is None


def test_malformed_resources_are_refused():
    with pytest.raises(ToolFailure):
        parse_mrl(SAMPLE[:20])
    with pytest.raises(ToolFailure):
        parse_mrl(b"MOD\0" + SAMPLE[4:])
    old = bytearray(SAMPLE)
    struct.pack_into("<I", old, 4, 31)
    with pytest.raises(ToolFailure) as failure:
        parse_mrl(bytes(old))
    assert failure.value.code == "material_unsupported"
    bad_texture = build_mrl(["a_BM"], [("m", [(3, 2, BASE_SLOT)])])
    with pytest.raises(ToolFailure):
        parse_mrl(bad_texture)
    truncated = SAMPLE[:-20]
    with pytest.raises(ToolFailure):
        parse_mrl(truncated)
    shifted = bytearray(SAMPLE)
    struct.pack_into("<I", shifted, 24, 28)
    with pytest.raises(ToolFailure):
        parse_mrl(bytes(shifted))


def test_materials_are_copied_into_another_file_with_their_textures():
    from ddda_mcp.mrl import append_materials

    host = build_mrl(
        ["scr\\st900\\tex\\rock_BM", "scr\\st900\\tex\\wall_BM"],
        [("XfB_N__m00_9", [(3, 2, BASE_SLOT), (1, 0x20, 9)])],
        trailing=b"TAIL",
    )
    out, report = append_materials(host, SAMPLE, [("XfB__m00_2", "XfB__m00_2"), ("XfB_N__m00_1", "ground_n")])
    model = material_summary(out, ["XfB_N__m00_9", "XfB__m00_2", "ground_n"])
    by_name = {m["name"]: [t["path"] for t in m["textures"]] for m in model["materials"]}
    # the host's material is untouched; a texture it already has is shared, new ones are added after
    assert by_name["XfB_N__m00_9"] == ["scr\\st900\\tex\\wall_BM"]
    assert by_name["XfB__m00_2"] == ["scr\\st900\\tex\\grass_BM", None]
    assert by_name["ground_n"] == ["scr\\st900\\tex\\rock_NM", "scr\\st900\\tex\\rock_BM"]
    assert [t["path"].rsplit("\\", 1)[-1] for t in model["textures"]] == [
        "rock_BM",
        "wall_BM",
        "grass_BM",
        "rock_NM",
    ]
    assert report["textures_added"] == 2 and [m["material"] for m in report["materials"]] == [
        "XfB__m00_2",
        "ground_n",
    ]
    before, after = parse_mrl(host)["materials"][0], parse_mrl(out)["materials"][0]
    assert after["block_offset"] == before["block_offset"] + 2 * 76 + 2 * 60
    assert all(m["block_offset"] % 16 == 0 for m in parse_mrl(out)["materials"][1:])
    assert b"TAIL" in out  # data after the host's blocks is carried along
    with pytest.raises(ToolFailure):
        append_materials(host, SAMPLE, [("XfB__m00_2", "XfB_N__m00_9")])  # name taken
    with pytest.raises(ToolFailure):
        append_materials(host, SAMPLE, [("missing", "x")])
