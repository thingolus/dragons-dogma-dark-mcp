import json
import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import (
    mesh_positions,
    mesh_strip,
    model_summary,
    model_to_gltf,
    parse_mod,
    strip_triangles,
)


def build_mod(meshes, box=(0.0, 0.0, 0.0, 10.0, 20.0, 30.0)):
    """Synthetic MOD v212: meshes = [(fmt, stride, positions, strip)]."""
    vbuf = bytearray()
    ibuf = bytearray()
    entries = []
    for fmt, stride, positions, strip in meshes:
        voff = len(vbuf)
        for p in positions:
            if fmt in {0x5E7F202C}:
                vertex = struct.pack("<3f", *p) + b"\0" * (stride - 12)
            else:
                lo, hi = box[:3], box[3:]
                q = [round((p[k] - lo[k]) / max(hi[k] - lo[k], 1e-6) * 32767) for k in range(3)]
                vertex = struct.pack("<4h", *q, 32767) + b"\0" * (stride - 8)
            vbuf += vertex
        fpos = len(ibuf) // 2
        ibuf += struct.pack(f"<{len(strip)}H", *strip)
        entries.append((fmt, stride, voff, fpos, len(strip), len(positions)))
    group_count, material = 1, b"fixture_material".ljust(128, b"\0")
    groups = struct.pack("<I", 1) + b"\0" * 28
    header_size = 0xC0
    groups_off = header_size
    materials_off = groups_off + len(groups)
    mesh_off = materials_off + len(material)
    vbuf_off = mesh_off + 48 * len(entries)
    ibuf_off = vbuf_off + len(vbuf)
    end_off = ibuf_off + len(ibuf)
    header = bytearray(header_size)
    header[:4] = b"MOD\0"
    struct.pack_into("<HHHH", header, 4, 212, 0, len(entries), 1)
    struct.pack_into(
        "<5I", header, 12, sum(e[5] for e in entries), len(ibuf) // 2, 0, len(vbuf), 0
    )
    struct.pack_into("<2I", header, 0x20, group_count, 0)
    struct.pack_into("<6I", header, 0x28, groups_off, materials_off, mesh_off, vbuf_off, ibuf_off, end_off)
    struct.pack_into("<4f", header, 0x40, 5.0, 10.0, 15.0, 40.0)
    struct.pack_into("<3f", header, 0x50, *box[:3])
    struct.pack_into("<3f", header, 0x60, *box[3:])
    table = b""
    for fmt, stride, voff, fpos, fcount, vcount in entries:
        entry = bytearray(48)
        struct.pack_into("<6H", entry, 0, 0xFFFF, vcount, 0, 0xFF00, 1, stride | (0x44 << 8))
        struct.pack_into("<3I", entry, 12, 0, voff, fmt)
        struct.pack_into("<3I", entry, 24, fpos, fcount, 0)
        struct.pack_into("<2H", entry, 40, 0, vcount - 1)
        table += entry
    return bytes(header) + groups + material + table + vbuf + ibuf


QUAD = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 20.0, 30.0), (10.0, 20.0, 30.0)]


def test_f32_round_trip_and_strip_expansion():
    raw = build_mod([(0x5E7F202C, 28, QUAD, [0, 1, 2, 3])])
    model = parse_mod(raw)
    mesh = model["meshes"][0]
    positions = mesh_positions(raw, model, mesh)
    assert positions[0] == (0.0, 0.0, 0.0) and positions[3] == (10.0, 20.0, 30.0)
    triangles = strip_triangles(mesh_strip(raw, model, mesh))
    assert triangles == [(0, 1, 2), (1, 3, 2)]
    assert model["materials"] == ["fixture_material"]


def test_quantized_positions_dequantize_with_bbox():
    raw = build_mod([(0x14D40020, 28, QUAD, [0, 1, 2, 3])])
    model = parse_mod(raw)
    positions = mesh_positions(raw, model, model["meshes"][0])
    for got, expected in zip(positions.values(), QUAD, strict=True):
        assert all(abs(g - e) < 0.01 for g, e in zip(got, expected, strict=True))


def test_strip_skips_degenerate_stitching():
    assert strip_triangles([0, 1, 2, 2, 3, 3, 3, 4]) == [(0, 1, 2)]


def test_gltf_export_counts_and_bounds():
    raw = build_mod(
        [
            (0x5E7F202C, 28, QUAD, [0, 1, 2, 3]),
            (0x14D40020, 28, QUAD, [0, 1, 2, 3]),
        ]
    )
    gltf, primitives = model_to_gltf(raw, "fixture")
    assert primitives == 2
    doc = json.loads(gltf)
    assert doc["accessors"][0]["min"] == [0.0, 0.0, 0.0]
    assert doc["accessors"][0]["max"] == [10.0, 20.0, 30.0]
    assert doc["meshes"][0]["primitives"][0]["mode"] == 4
    summary = model_summary(raw)
    assert all(m["format_reviewed"] for m in summary["meshes"])


def test_unreviewed_format_and_bad_version_refused():
    raw = build_mod([(0x12345678, 28, QUAD, [0, 1, 2, 3])])
    model = parse_mod(raw)
    with pytest.raises(ToolFailure) as failure:
        mesh_positions(raw, model, model["meshes"][0])
    assert failure.value.code == "model_unsupported"
    bad = bytearray(raw)
    struct.pack_into("<H", bad, 4, 210)
    with pytest.raises(ToolFailure) as failure:
        parse_mod(bytes(bad))
    assert failure.value.code == "model_unsupported"


def test_inconsistent_offsets_refused():
    raw = bytearray(build_mod([(0x5E7F202C, 28, QUAD, [0, 1, 2, 3])]))
    struct.pack_into("<I", raw, 0x10, 999)  # index count no longer matches buffer
    with pytest.raises(ToolFailure) as failure:
        parse_mod(bytes(raw))
    assert failure.value.code == "model_layout"


def test_mesh_word_splits_into_group_material_and_lod():
    raw = bytearray(build_mod([(0x5E7F202C, 28, QUAD, [0, 1, 2, 3])]))
    mesh_off = struct.unpack_from("<I", raw, 0x30)[0]
    struct.pack_into("<I", raw, mesh_off + 4, 5 | (0x123 << 12) | (3 << 24))
    mesh = parse_mod(bytes(raw))["meshes"][0]
    assert (mesh["group"], mesh["material"], mesh["lod"]) == (5, 0x123, 3)


def test_vertex_base_selects_vertices_past_the_16_bit_index_range():
    second = [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0), (7.0, 8.0, 9.0), (10.0, 11.0, 12.0)]
    raw = bytearray(build_mod([(0x5E7F202C, 28, QUAD, [0, 1, 2, 3]), (0x5E7F202C, 28, second, [0, 1, 2, 3])]))
    mesh_off = struct.unpack_from("<I", raw, 0x30)[0]
    # Same bytes addressed the way large shipped models do: buffer offset 0, skip four vertices.
    struct.pack_into("<I", raw, mesh_off + 48 + 16, 0)
    struct.pack_into("<I", raw, mesh_off + 48 + 32, 4)
    model = parse_mod(bytes(raw))
    mesh = model["meshes"][1]
    assert (mesh["vertex_offset"], mesh["vertex_base"], mesh["vertex_start"]) == (0, 4, 4 * 28)
    assert list(mesh_positions(bytes(raw), model, mesh).values()) == second
    struct.pack_into("<I", raw, mesh_off + 48 + 32, 5)
    with pytest.raises(ToolFailure) as failure:
        parse_mod(bytes(raw))
    assert failure.value.code == "model_layout"
