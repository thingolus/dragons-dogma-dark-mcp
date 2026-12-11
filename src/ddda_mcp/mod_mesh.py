"""DDDA MOD v212 mesh reader (map editor milestone M4). MIT, Thingolus.

Independent implementation from local byte analysis (see
docs/MAP_EDITOR_RESEARCH.md): header offsets, 48-byte mesh entries, shared
vertex buffers addressed as vertex_offset + (vertex_base + strip_index) *
stride, and
per-mesh triangle-strip slices of the u16 index buffer were each verified
arithmetically against shipped stage models. Only vertex formats whose
first 12 bytes hold float32 x,y,z positions are decoded; every other format
is refused by hash. Decoding is read-only evidence about serialized
geometry, not about rendering or engine behavior.
"""

import math
import struct

from .common import ToolFailure

VERSION = 212
HEADER = struct.Struct("<4sHHHH5I")
# Vertex-declaration hashes observed across 3,146 stage/om models, classified
# by a dual-hypothesis bbox survey (~650k sampled vertices, every format 100%
# on exactly one hypothesis; see docs/MAP_EDITOR_RESEARCH.md). F32 formats
# store float32 x,y,z at offset 0; QUANTIZED formats store s16 x,y,z,w
# normalized by 32767 and dequantized with the model bounding box.
F32_POSITION_FORMATS = {
    0x5E7F202C,
    0xA7D7D036,
    0xD8297028,
    0x49B4F029,
    0x9399C033,
    0x926FD02E,
    0x207D6037,
    0xAFA6302D,
    0x747D1031,
}
QUANTIZED_POSITION_FORMATS = {0x14D40020, 0x0CB68015, 0xBB424024, 0xA320C016, 0x77D87022}
MAX_MOD = 64 * 1024 * 1024


def invalid(message):
    raise ToolFailure("model_layout", message)


def parse_mod(raw):
    if len(raw) < 0xC0 or len(raw) > MAX_MOD or raw[:4] != b"MOD\0":
        invalid("Expected a MOD resource.")
    version = struct.unpack_from("<H", raw, 4)[0]
    if version != VERSION:
        raise ToolFailure("model_unsupported", f"Only reviewed MOD version 212 is supported, not {version}.")
    mesh_count, material_count = struct.unpack_from("<HH", raw, 8)
    vertex_total, index_total, edge_total, vbuf_bytes, _unk = struct.unpack_from("<5I", raw, 12)
    group_count = struct.unpack_from("<I", raw, 0x20)[0]
    groups_off, materials_off, mesh_off, vbuf_off, ibuf_off, end_off = struct.unpack_from("<6I", raw, 0x28)
    if not (
        0 < mesh_count <= 4096
        and groups_off <= materials_off <= mesh_off <= vbuf_off <= ibuf_off <= end_off <= len(raw)
    ):
        invalid("MOD section offsets are inconsistent.")
    if mesh_off + 48 * mesh_count > vbuf_off or ibuf_off - vbuf_off != vbuf_bytes:
        invalid("MOD mesh table or vertex buffer extent is inconsistent.")
    if (end_off - ibuf_off) // 2 != index_total:
        invalid("MOD index buffer extent differs from its declared count.")
    sphere = struct.unpack_from("<4f", raw, 0x40)
    box_min = struct.unpack_from("<3f", raw, 0x50)
    box_max = struct.unpack_from("<3f", raw, 0x60)
    materials = []
    for i in range(material_count):
        name = raw[materials_off + 128 * i : materials_off + 128 * i + 128].split(b"\0", 1)[0]
        materials.append(name.decode("ascii", "replace"))
    meshes = []
    for i in range(mesh_count):
        at = mesh_off + i * 48
        flags, vcount, packed, unk, stride_mode = struct.unpack_from("<HHIHH", raw, at)
        vertex_position, vertex_offset, fmt = struct.unpack_from("<3I", raw, at + 12)
        face_position, face_count, vertex_base = struct.unpack_from("<3I", raw, at + 24)
        min_vertex, max_vertex = struct.unpack_from("<2H", raw, at + 40)
        stride = stride_mode & 0xFF
        if stride == 0 or vcount == 0:
            meshes.append(None)
            continue
        # Strip indices are 16-bit, so a model with more than 65,536 vertices
        # restarts them at zero and stores the number of vertices to skip.
        vertex_start = vertex_offset + vertex_base * stride
        if vertex_start + (max_vertex + 1) * stride > vbuf_bytes:
            invalid(f"Mesh {i} vertex range exceeds the vertex buffer.")
        if (face_position + face_count) * 2 > end_off - ibuf_off:
            invalid(f"Mesh {i} strip range exceeds the index buffer.")
        meshes.append(
            {
                "mesh": i,
                "flags": flags,
                "vertex_count": vcount,
                # One 32-bit word: group id in bits 0-11, material index in bits
                # 12-23, LOD mask in bits 24-31. With this split every material
                # of every surveyed model is used by a mesh.
                "group": packed & 0xFFF,
                "material": (packed >> 12) & 0xFFF,
                "lod": packed >> 24,
                "stride": stride,
                "mode": stride_mode >> 8,
                "vertex_position": vertex_position,
                "vertex_offset": vertex_offset,
                "vertex_base": vertex_base,
                "vertex_start": vertex_start,
                "format": fmt,
                "face_position": face_position,
                "face_count": face_count,
                "min_vertex": min_vertex,
                "max_vertex": max_vertex,
            }
        )
    return {
        "version": version,
        "mesh_count": mesh_count,
        "material_count": material_count,
        "materials": materials,
        "vertex_total": vertex_total,
        "index_total": index_total,
        "edge_total": edge_total,
        "group_count": group_count,
        "vbuf_off": vbuf_off,
        "ibuf_off": ibuf_off,
        "end_off": end_off,
        "sphere": sphere,
        "box_min": box_min,
        "box_max": box_max,
        "meshes": [m for m in meshes if m],
    }


def mesh_strip(raw, model, mesh):
    at = model["ibuf_off"] + 2 * mesh["face_position"]
    try:
        strip = struct.unpack_from(f"<{mesh['face_count']}H", raw, at)
    except struct.error as exc:
        raise ToolFailure("model_layout", "Mesh strip exceeds the index buffer.") from exc
    if strip and not (mesh["min_vertex"] <= min(strip) and max(strip) <= mesh["max_vertex"]):
        invalid(f"Mesh {mesh['mesh']} strip references a vertex outside its range.")
    return strip


def mesh_positions(raw, model, mesh):
    """Decode positions for the strip-index range of one mesh (f32 or s16-dequant)."""
    base = model["vbuf_off"] + mesh["vertex_start"]
    positions = {}
    needed = 12 if mesh["format"] in F32_POSITION_FORMATS else 8
    if mesh["stride"] < needed or mesh["max_vertex"] - mesh["min_vertex"] > 65535:
        invalid(f"Mesh {mesh['mesh']} stride or vertex range is inconsistent with its format.")
    if mesh["format"] in QUANTIZED_POSITION_FORMATS and not all(
        math.isfinite(c) for c in (*model["box_min"], *model["box_max"])
    ):
        invalid("Model bounds are not finite.")
    if mesh["format"] in F32_POSITION_FORMATS:
        for index in range(mesh["min_vertex"], mesh["max_vertex"] + 1):
            x, y, z = struct.unpack_from("<3f", raw, base + index * mesh["stride"])
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                invalid(f"Nonfinite vertex position in mesh {mesh['mesh']}.")
            positions[index] = (x, y, z)
        return positions
    if mesh["format"] in QUANTIZED_POSITION_FORMATS:
        lo, hi = model["box_min"], model["box_max"]
        span = [hi[k] - lo[k] for k in range(3)]
        for index in range(mesh["min_vertex"], mesh["max_vertex"] + 1):
            q = struct.unpack_from("<3h", raw, base + index * mesh["stride"])
            positions[index] = tuple(lo[k] + (q[k] / 32767.0) * span[k] for k in range(3))
        return positions
    raise ToolFailure(
        "model_unsupported",
        f"Vertex format {mesh['format']:#010x} is not reviewed for position decode.",
    )


def strip_triangles(strip):
    """Expand a triangle strip with degenerate stitching into triangle index triples."""
    triangles = []
    for i in range(len(strip) - 2):
        a, b, c = strip[i], strip[i + 1], strip[i + 2]
        if a == b or b == c or a == c:
            continue
        triangles.append((b, a, c) if i % 2 else (a, b, c))
    return triangles


def model_summary(raw):
    model = parse_mod(raw)
    return {
        "version": model["version"],
        "meshes": [
            {
                "mesh": m["mesh"],
                "vertices": m["vertex_count"],
                "strip_indices": m["face_count"],
                "stride": m["stride"],
                "format": f"{m['format']:#010x}",
                "format_reviewed": m["format"] in F32_POSITION_FORMATS
                or m["format"] in QUANTIZED_POSITION_FORMATS,
                "lod": m["lod"],
                "material": model["materials"][m["material"]]
                if m["material"] < len(model["materials"])
                else m["material"],
                "group": m["group"],
            }
            for m in model["meshes"]
        ],
        "materials": model["materials"],
        "vertex_total": model["vertex_total"],
        "index_total": model["index_total"],
        "box_min": list(model["box_min"]),
        "box_max": list(model["box_max"]),
        "limitations": "Serialized geometry only; normals/UV/skinning and unreviewed vertex "
        "formats are not decoded, and nothing here verifies rendering behavior.",
    }


def model_to_gltf(raw, name="model", lod_only=None):
    """Convert reviewed meshes into a self-contained glTF 2.0 (JSON + raw buffer)."""
    import base64
    import json

    model = parse_mod(raw)
    blob = bytearray()
    accessors, views, primitives = [], [], []
    for mesh in model["meshes"]:
        if mesh["format"] not in F32_POSITION_FORMATS and mesh["format"] not in QUANTIZED_POSITION_FORMATS:
            continue
        if lod_only is not None and mesh["lod"] not in (lod_only, 0xFF):
            continue
        try:
            positions = mesh_positions(raw, model, mesh)
        except ToolFailure:
            continue
        triangles = strip_triangles(mesh_strip(raw, model, mesh))
        if not triangles:
            continue
        ordered = sorted(positions)
        remap = {index: slot for slot, index in enumerate(ordered)}
        coords = [component for index in ordered for component in positions[index]]
        flat = [remap[i] for tri in triangles for i in tri]
        vertex_at = len(blob)
        blob += struct.pack(f"<{len(coords)}f", *coords)
        index_at = len(blob)
        blob += struct.pack(f"<{len(flat)}I", *flat)
        blob += b"\0" * (-len(blob) % 4)
        lo = [min(coords[i::3]) for i in range(3)]
        hi = [max(coords[i::3]) for i in range(3)]
        views.append({"buffer": 0, "byteOffset": vertex_at, "byteLength": len(coords) * 4})
        accessors.append(
            {
                "bufferView": len(views) - 1,
                "componentType": 5126,
                "count": len(ordered),
                "type": "VEC3",
                "min": lo,
                "max": hi,
            }
        )
        views.append({"buffer": 0, "byteOffset": index_at, "byteLength": len(flat) * 4})
        accessors.append(
            {"bufferView": len(views) - 1, "componentType": 5125, "count": len(flat), "type": "SCALAR"}
        )
        primitives.append(
            {"attributes": {"POSITION": len(accessors) - 2}, "indices": len(accessors) - 1, "mode": 4}
        )
    if not primitives:
        raise ToolFailure("model_unsupported", "No reviewed mesh produced triangles.")
    gltf = {
        "asset": {"version": "2.0", "generator": "dragons-dogma-dark-mcp"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"primitives": primitives, "name": name}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [
            {
                "byteLength": len(blob),
                "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(blob)).decode(),
            }
        ],
    }
    return json.dumps(gltf).encode(), len(primitives)
