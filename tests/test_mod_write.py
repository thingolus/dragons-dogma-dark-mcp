import base64
import json
import struct

import pytest

from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import mesh_positions, mesh_strip, parse_mod, strip_triangles
from ddda_mcp.mod_write import (
    FORMAT,
    build_static_mod,
    encode_vertex,
    read_gltf,
    static_mod_from_geometry,
    static_mod_from_gltf,
    triangles_to_strip,
)


def donor_mod():
    """Synthetic single-mesh donor in the reviewed static layout (not game data)."""
    record = encode_vertex((0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    vbuf = record * 3
    ibuf = struct.pack("<4H", 0, 1, 2, 0)
    groups = struct.pack("<I", 47) + b"\xcd" * 12 + struct.pack("<4f", 0.0, 0.0, 0.0, 1.0)
    material = b"fixture_material".ljust(128, b"\0")
    entry = bytearray(48)
    struct.pack_into("<6H", entry, 0, 0xFFFF, 3, 47, 0xFF00, 1, 28 | (0x44 << 8))
    struct.pack_into("<3I", entry, 12, 0, 0, FORMAT)
    struct.pack_into("<3I", entry, 24, 0, 3, 0)
    entry[36:40] = b"\x00\x01\x01\x00"
    struct.pack_into("<2H", entry, 40, 0, 2)
    entry[44:48] = b"\xe0\x00\x2d\x22"
    header = bytearray(0x84)
    header[:4] = b"MOD\0"
    struct.pack_into("<HHHH", header, 4, 212, 0, 1, 1)
    mesh_off = 0x84 + 32 + 128
    vbuf_off = mesh_off + 192
    ibuf_off = vbuf_off + len(vbuf)
    struct.pack_into("<5I", header, 12, 3, len(ibuf) // 2, 1, len(vbuf), 0)
    struct.pack_into("<2I", header, 0x20, 1, 0)
    struct.pack_into("<6I", header, 0x28, 0x84, 0x84 + 32, mesh_off, vbuf_off, ibuf_off, ibuf_off + len(ibuf))
    struct.pack_into("<3I", header, 0x70, 1000, 3000, 1)
    struct.pack_into("<I", header, 0x80, 1)
    return bytes(header) + groups + material + bytes(entry) + b"\0" * 144 + vbuf + ibuf + b"\0" * 4


QUAD = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 0.0, 10.0), (10.0, 2.0, 10.0)]
TRIANGLES = [(0, 2, 1), (1, 2, 3)]


def test_strip_keeps_triangles_and_winding():
    from ddda_mcp.mod_write import same_triangles

    assert same_triangles(strip_triangles(triangles_to_strip(TRIANGLES)), TRIANGLES)
    assert len(triangles_to_strip(TRIANGLES)) == 4  # a quad chains into one run
    many = [(i, i + 1, i + 2) for i in range(0, 30, 3)]
    assert strip_triangles(triangles_to_strip(many)) == many
    grid = []
    for row in range(3):
        for col in range(4):
            a = row * 5 + col
            grid += [(a, a + 5, a + 1), (a + 1, a + 5, a + 6)]
    strip = triangles_to_strip(grid)
    assert same_triangles(strip_triangles(strip), grid)
    assert len(strip) <= 3 * (2 * 5 + 3)  # two indices per quad plus the joins between rows
    assert not same_triangles([(0, 1, 2)], [(0, 2, 1)])


def test_static_mod_reads_back_geometry_and_keeps_donor_blocks():
    donor = donor_mod()
    raw = static_mod_from_geometry(donor, QUAD, TRIANGLES)
    model = parse_mod(raw)
    mesh = model["meshes"][0]
    assert (model["mesh_count"], mesh["vertex_count"], mesh["format"], mesh["group"]) == (1, 4, FORMAT, 47)
    assert model["materials"] == ["fixture_material"]
    positions = mesh_positions(raw, model, mesh)
    assert [positions[i] for i in range(4)] == QUAD
    assert strip_triangles(mesh_strip(raw, model, mesh)) == TRIANGLES
    assert struct.unpack_from("<I", raw, 0x14)[0] == 2
    assert tuple(model["box_max"]) == (10.0, 2.0, 10.0)
    assert raw[0x70:0x7C] == donor[0x70:0x7C]


def test_normal_bytes_follow_measured_encoding():
    record = encode_vertex((1.0, 2.0, 3.0), (0.0, 1.0, 0.0), uv=(0.25, 0.5))
    assert len(record) == 28
    assert record[12:15] == bytes([127, 254, 127])
    assert struct.unpack_from("<2e", record, 20) == (0.25, 0.5)
    assert record[20:24] == record[24:28]


def test_writer_refuses_bad_input():
    donor = donor_mod()
    with pytest.raises(ToolFailure):
        build_static_mod(donor, [b"\0" * 27] * 3, [(0, 1, 2)])
    records = [encode_vertex(p, (0.0, 1.0, 0.0)) for p in QUAD]
    with pytest.raises(ToolFailure):
        build_static_mod(donor, records, [(0, 1, 9)])
    with pytest.raises(ToolFailure):
        build_static_mod(donor[:-4], records, TRIANGLES)


def test_append_mesh_keeps_existing_meshes_and_reads_back():
    from ddda_mcp.mod_write import append_static_mesh

    donor = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    shifted = [(x + 100.0, y + 5.0, z) for x, y, z in QUAD]
    records = [encode_vertex(p, (0.0, 1.0, 0.0)) for p in shifted]
    raw = append_static_mesh(donor, records, TRIANGLES)
    again = append_static_mesh(raw, records, [TRIANGLES[0]])
    model = parse_mod(again)
    assert model["mesh_count"] == 3
    assert struct.unpack_from("<I", again, 0x80)[0] == 3
    assert struct.unpack_from("<I", again, 0x14)[0] == 5
    first, second, third = model["meshes"]
    assert [mesh_positions(again, model, first)[i] for i in range(4)] == QUAD
    assert [mesh_positions(again, model, second)[i] for i in range(4)] == shifted
    assert strip_triangles(mesh_strip(again, model, first)) == TRIANGLES
    assert strip_triangles(mesh_strip(again, model, second)) == TRIANGLES
    assert strip_triangles(mesh_strip(again, model, third)) == [TRIANGLES[0]]
    assert second["vertex_offset"] == 4 * 28 and third["vertex_offset"] == 8 * 28
    assert tuple(model["box_max"]) == (110.0, 7.0, 10.0)
    with pytest.raises(ToolFailure):
        append_static_mesh(donor, records, TRIANGLES, template_mesh=7)


def gltf_document(positions, indices):
    blob = struct.pack(f"<{len(positions) * 3}f", *[c for p in positions for c in p])
    index_at = len(blob)
    blob += struct.pack(f"<{len(indices)}H", *indices)
    return {
        "asset": {"version": "2.0"},
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(positions), "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": index_at},
            {"buffer": 0, "byteOffset": index_at, "byteLength": len(blob) - index_at},
        ],
        "buffers": [
            {
                "byteLength": len(blob),
                "uri": "data:application/octet-stream;base64," + base64.b64encode(blob).decode(),
            }
        ],
    }, blob


def test_gltf_embedded_and_glb_import():
    document, blob = gltf_document(QUAD, [0, 2, 1, 1, 2, 3])
    embedded = json.dumps(document).encode()
    geometry = read_gltf(embedded)
    assert geometry["positions"] == QUAD and geometry["triangles"] == TRIANGLES
    binary_doc = {**document, "buffers": [{"byteLength": len(blob)}]}
    text = json.dumps(binary_doc).encode()
    text += b" " * (-len(text) % 4)
    padded = blob + b"\0" * (-len(blob) % 4)
    glb = (
        b"glTF"
        + struct.pack("<II", 2, 12 + 8 + len(text) + 8 + len(padded))
        + struct.pack("<II", len(text), 0x4E4F534A)
        + text
        + struct.pack("<II", len(padded), 0x004E4942)
        + padded
    )
    assert read_gltf(glb)["triangles"] == TRIANGLES
    raw, _ = static_mod_from_gltf(donor_mod(), glb, scale=100.0, offset=(5.0, 0.0, 0.0))
    model = parse_mod(raw)
    positions = mesh_positions(raw, model, model["meshes"][0])
    assert positions[1] == (1005.0, 0.0, 0.0)


def test_offset_mesh_moves_only_the_selected_mesh():
    from ddda_mcp.mod_write import append_static_mesh, offset_mesh

    donor = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    records = [encode_vertex((x + 100.0, y, z), (0.0, 1.0, 0.0)) for x, y, z in QUAD]
    two = append_static_mesh(donor, records, TRIANGLES)
    moved = offset_mesh(two, 1, (0.0, 50.0, 0.0))
    model = parse_mod(moved)
    first, second = model["meshes"]
    assert [mesh_positions(moved, model, first)[i] for i in range(4)] == QUAD
    assert mesh_positions(moved, model, second)[0] == (100.0, 50.0, 0.0)
    assert tuple(model["box_max"])[1] == 52.0
    assert len(moved) == len(two)
    changed = sum(a != b for a, b in zip(two, moved, strict=True))
    assert 0 < changed < 200
    with pytest.raises(ToolFailure):
        offset_mesh(two, 7, (0.0, 1.0, 0.0))
    with pytest.raises(ToolFailure):
        offset_mesh(two, 0, (0.0, float("nan"), 0.0))


def test_append_mesh_from_gltf_adds_double_sided_mesh():
    from ddda_mcp.mod_write import append_mesh_from_gltf

    document, _ = gltf_document(QUAD, [0, 2, 1, 1, 2, 3])
    donor = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    raw, geometry = append_mesh_from_gltf(
        donor, json.dumps(document).encode(), scale=10.0, offset=(0.0, 50.0, 0.0), double_sided=True
    )
    model = parse_mod(raw)
    assert model["mesh_count"] == 2 and len(geometry["triangles"]) == 2
    added = model["meshes"][1]
    assert mesh_positions(raw, model, added)[3] == (100.0, 70.0, 100.0)
    assert len(strip_triangles(mesh_strip(raw, model, added))) == 4
    assert strip_triangles(mesh_strip(raw, model, model["meshes"][0])) == TRIANGLES


def test_gltf_refuses_external_buffers_and_garbage():
    document, _ = gltf_document(QUAD, [0, 2, 1])
    document["buffers"][0]["uri"] = "external.bin"
    with pytest.raises(ToolFailure):
        read_gltf(json.dumps(document).encode())
    with pytest.raises(ToolFailure):
        read_gltf(b"not a gltf file at all....")


def test_group_sphere_is_refitted_when_the_template_uses_a_later_material():
    from ddda_mcp.mod_write import build_static_mod

    donor = bytearray(donor_mod())
    mesh_off = 0x84 + 32 + 128
    struct.pack_into("<I", donor, mesh_off + 4, 47 | (1 << 12) | (0xFF << 24))
    raw = static_mod_from_geometry(bytes(donor), QUAD, TRIANGLES)
    mesh = parse_mod(raw)["meshes"][0]
    assert (mesh["group"], mesh["material"], mesh["lod"]) == (47, 1, 0xFF)
    centre_and_radius = struct.unpack_from("<4f", raw, 0x84 + 16)
    assert centre_and_radius[:3] == pytest.approx((5.0, 1.0, 5.0)) and centre_and_radius[3] > 7.0
    records = [encode_vertex(p, (0.0, 1.0, 0.0)) for p in QUAD]
    assert parse_mod(build_static_mod(bytes(donor), records, TRIANGLES, template_mesh=0))["mesh_count"] == 1
    with pytest.raises(ToolFailure):
        build_static_mod(bytes(donor), records, TRIANGLES, template_mesh=3)


def donor_in(vertex_format, stride):
    """The synthetic donor with its one mesh declared in another vertex format."""
    donor = bytearray(donor_mod())
    mesh_off = 0x84 + 32 + 128
    donor[mesh_off + 10] = stride
    struct.pack_into("<I", donor, mesh_off + 20, vertex_format)
    return bytes(donor)


@pytest.mark.parametrize(
    ("vertex_format", "stride", "uv_at"), [(0xA7D7D036, 20, 16), (0xD8297028, 24, 20), (FORMAT, 28, 20)]
)
def test_new_geometry_is_written_in_the_template_mesh_format(vertex_format, stride, uv_at):
    from ddda_mcp.mod_write import append_static_mesh, writable_format

    donor = donor_in(vertex_format, stride)
    assert writable_format(donor) == vertex_format
    record = encode_vertex((1.0, 2.0, 3.0), (0.0, 1.0, 0.0), uv=(0.25, 0.5), vertex_format=vertex_format)
    assert len(record) == stride and struct.unpack_from("<3f", record) == (1.0, 2.0, 3.0)
    assert record[12:16] == bytes([127, 254, 127, 255]) and struct.unpack_from("<2e", record, uv_at) == (
        0.25,
        0.5,
    )
    if stride >= 24:
        assert record[16:20] == bytes([254, 127, 127, 254])
    if stride == 28:
        assert record[24:28] == record[20:24]
    raw = static_mod_from_geometry(donor, QUAD, TRIANGLES)
    model = parse_mod(raw)
    mesh = model["meshes"][0]
    assert (mesh["format"], mesh["stride"], mesh["vertex_count"]) == (vertex_format, stride, 4)
    assert struct.unpack_from("<I", raw, 0x18)[0] == 4 * stride
    assert list(mesh_positions(raw, model, mesh).values()) == [tuple(p) for p in QUAD]
    assert strip_triangles(mesh_strip(raw, model, mesh)) == TRIANGLES
    shifted = [(x + 50.0, y, z) for x, y, z in QUAD]
    records = [encode_vertex(p, (0.0, 1.0, 0.0), vertex_format=vertex_format) for p in shifted]
    two = append_static_mesh(raw, records, TRIANGLES)
    both = parse_mod(two)
    assert [(m["format"], m["stride"]) for m in both["meshes"]] == [(vertex_format, stride)] * 2
    assert list(mesh_positions(two, both, both["meshes"][1]).values()) == [tuple(p) for p in shifted]
    assert list(mesh_positions(two, both, both["meshes"][0]).values()) == [tuple(p) for p in QUAD]
    wrong = [encode_vertex(p, (0.0, 1.0, 0.0), vertex_format=vertex_format) + b"\0" for p in shifted]
    with pytest.raises(ToolFailure):
        append_static_mesh(raw, wrong, TRIANGLES)
    with pytest.raises(ToolFailure):
        build_static_mod(donor, wrong, TRIANGLES)


def test_unwritable_formats_are_refused_or_fall_back_to_the_reviewed_one():
    from ddda_mcp.mod_write import append_static_mesh, writable_format

    odd = donor_in(0x207D6037, 24)
    with pytest.raises(ToolFailure):
        encode_vertex((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), vertex_format=0x207D6037)
    assert writable_format(odd) == FORMAT
    with pytest.raises(ToolFailure):
        writable_format(odd, fallback=False)
    with pytest.raises(ToolFailure):
        writable_format(odd, template_mesh=0)
    records = [encode_vertex(p, (0.0, 1.0, 0.0)) for p in QUAD]
    assert parse_mod(build_static_mod(odd, records, TRIANGLES))["meshes"][0]["format"] == FORMAT
    with pytest.raises(ToolFailure):
        append_static_mesh(odd, records, TRIANGLES)
    # a format hash with the wrong record size is not treated as writable
    assert writable_format(donor_in(0xA7D7D036, 24)) == FORMAT


def test_a_material_name_is_added_and_a_mesh_can_take_another_models_material():
    from ddda_mcp.mod_write import add_material_name, append_static_mesh, encode_vertex

    host = donor_mod()
    other = donor_in(0xD8297028, 24)
    before = parse_mod(host)
    out, index = add_material_name(host, "brought_grass")
    model = parse_mod(out)
    assert index == before["material_count"] and model["materials"] == before["materials"] + ["brought_grass"]
    for old, new in zip(before["meshes"], model["meshes"], strict=True):
        assert mesh_positions(host, before, old) == mesh_positions(out, model, new)
    records = [
        encode_vertex(p, (0.0, 1.0, 0.0), vertex_format=0xD8297028)
        for p in ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 0.0, 10.0))
    ]
    out = append_static_mesh(out, records, [(0, 2, 1)], foreign=(other, 0, index))
    added = parse_mod(out)["meshes"][-1]
    assert added["material"] == index and added["format"] == 0xD8297028 and added["stride"] == 24
    assert added["group"] == before["meshes"][0]["group"]
    with pytest.raises(ToolFailure):
        add_material_name(out, "brought_grass")  # already there
    with pytest.raises(ToolFailure):
        append_static_mesh(out, records, [(0, 2, 1)], foreign=(other, 0, 99))
