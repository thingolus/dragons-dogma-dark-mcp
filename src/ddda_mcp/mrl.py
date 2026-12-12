"""DDDA material list (MRL version 32) reader — map editor milestone M4.

Copyright (c) 2026 Thingolus. MIT. Independent implementation from local
byte analysis of shipped resources (docs/MAP_EDITOR_RESEARCH.md).

Layout, little-endian:
  'MRL\\0', u32 version 32, u32 material count, u32 texture count, u32 hash,
  u32 texture table offset, u32 material table offset
  texture entry (76 bytes): u32 resource type hash, 8 bytes, 64-byte path
  material record (60 bytes): u32 type hash, u32 name hash, u32 block size,
    three state hashes, a packed word whose low 12 bits count the commands,
    further words, and at +52 the offset of the material's block
  block: commands of 12 bytes {u32 info, u32 value, u32 object hash}; the low
    nibble of info is the command kind, and kind 3 binds texture `value`
    (1-based index into the texture table, 0 for none) to the shader slot
    named by the object hash. The rest of the block is constant data.
A material's name hash is the bitwise complement of CRC-32 over the material
name stored in the MOD model, which is how the two files are joined. Only
the texture bindings are interpreted; states, constants and other commands
are not. The one writer, append_materials, copies whole material records and
blocks from one file to another: kind-1 command values are offsets inside
the material's own block (3,999 of 3,999 surveyed), so a block can move.
The record's word at +56 is the offset of a further data area after the
blocks (616 of 1,867 surveyed materials; water and other animated ones);
materials that have one are not copied.
"""

import struct
import zlib

from .common import ToolFailure

VERSION = 32
MAX_MRL = 4 * 1024 * 1024
TEXTURE_SIZE = 76
MATERIAL_SIZE = 60
TEXTURE_COMMAND = 3


def invalid(message):
    raise ToolFailure("material_layout", message)


def name_hash(name):
    return ~zlib.crc32(name.encode("ascii", "replace")) & 0xFFFFFFFF


def parse_mrl(raw):
    if len(raw) < 28 or len(raw) > MAX_MRL or raw[:4] != b"MRL\0":
        invalid("Expected an MRL material resource.")
    version, material_count, texture_count, _hash, tex_off, mat_off = struct.unpack_from("<6I", raw, 4)
    if version != VERSION:
        raise ToolFailure(
            "material_unsupported", f"Only reviewed MRL version 32 is supported, not {version}."
        )
    if material_count > 4096 or texture_count > 4096:
        invalid("Material or texture count is out of bounds.")
    if texture_count and (tex_off != 28 or mat_off != tex_off + TEXTURE_SIZE * texture_count):
        invalid("Texture table does not sit between the header and the material table.")
    blocks_off = mat_off + MATERIAL_SIZE * material_count
    if mat_off < 28 or blocks_off > len(raw):
        invalid("Material table exceeds the resource.")
    textures = []
    for index in range(texture_count):
        at = tex_off + TEXTURE_SIZE * index
        kind = struct.unpack_from("<I", raw, at)[0]
        path = raw[at + 12 : at + TEXTURE_SIZE].split(b"\0", 1)[0]
        try:
            textures.append({"index": index + 1, "type_hash": kind, "path": path.decode("ascii")})
        except UnicodeError:
            invalid(f"Texture {index + 1} has a non-ASCII path.")
    materials, expected = [], blocks_off
    for index in range(material_count):
        at = mat_off + MATERIAL_SIZE * index
        type_hash, hashed, block_size = struct.unpack_from("<3I", raw, at)
        packed = struct.unpack_from("<I", raw, at + 24)[0]
        block_off = struct.unpack_from("<I", raw, at + 52)[0]
        commands = packed & 0xFFF
        if block_off < blocks_off or block_off + block_size > len(raw) or commands * 12 > block_size:
            invalid(f"Material {index} block is out of bounds.")
        bindings = []
        for command in range(commands):
            info, value, object_hash = struct.unpack_from("<3I", raw, block_off + 12 * command)
            if info & 0xF != TEXTURE_COMMAND:
                continue
            if value > texture_count:
                invalid(f"Material {index} binds texture {value}, which does not exist.")
            bindings.append({"slot_hash": object_hash, "texture": value})
        materials.append(
            {
                "material": index,
                "type_hash": type_hash,
                "name_hash": hashed,
                "commands": commands,
                "block_offset": block_off,
                "block_size": block_size,
                "bindings": bindings,
            }
        )
        expected = max(expected, block_off + block_size)
    return {"version": version, "textures": textures, "materials": materials, "accounted_bytes": expected}


def material_summary(raw, model_materials=None):
    """Textures and per-material texture bindings; names come from a MOD model's material list."""
    model = parse_mrl(raw)
    names = {name_hash(name): name for name in (model_materials or [])}
    paths = {t["index"]: t["path"] for t in model["textures"]}
    materials = []
    for material in model["materials"]:
        materials.append(
            {
                "material": material["material"],
                "name": names.get(material["name_hash"]),
                "name_hash": f"{material['name_hash']:08x}",
                "type_hash": f"{material['type_hash']:08x}",
                "textures": [
                    {
                        "slot_hash": f"{b['slot_hash']:08x}",
                        "texture": b["texture"],
                        "path": paths.get(b["texture"]),
                    }
                    for b in material["bindings"]
                ],
            }
        )
    unmatched = sorted(set(names.values()) - {m["name"] for m in materials if m["name"]})
    return {
        "version": VERSION,
        "textures": model["textures"],
        "materials": materials,
        "model_materials_without_record": unmatched,
        "limitations": "Only texture bindings are decoded. Slot hashes are not named, render states "
        "and constants are not interpreted; the only write is copying whole materials between files.",
    }


def append_materials(host_raw, donor_raw, materials, paths=None):
    """Copy materials from one MRL into another; returns (raw, report).

    materials is [(donor material name, name in the host)]. Each record and block is copied whole,
    with its texture bindings pointed at the host's texture table, which gains the textures it
    lacks. The host's own records, blocks and trailing data keep their bytes and move down by the
    size of the added table entries. A name the host already holds is refused, as is a donor
    material with a data area outside its block.
    paths {a donor texture path in lower case: another path} binds the copies to other textures.
    """
    host, donor = parse_mrl(host_raw), parse_mrl(donor_raw)
    if not materials:
        invalid("Name at least one material to copy.")
    held = {m["name_hash"] for m in host["materials"]}
    by_hash = {m["name_hash"]: m for m in donor["materials"]}
    donor_mat_off = 28 + TEXTURE_SIZE * len(donor["textures"])
    host_mat_off = 28 + TEXTURE_SIZE * len(host["textures"])
    host_blocks_off = host_mat_off + MATERIAL_SIZE * len(host["materials"])
    index_of = {(t["type_hash"], t["path"].lower()): t["index"] for t in host["textures"]}
    new_textures, picked = [], []
    for source_name, name in materials:
        source = by_hash.get(name_hash(source_name))
        if source is None:
            invalid(f"The donor file has no material {source_name}.")
        if name_hash(name) in held:
            invalid(f"The host file already has a material {name}.")
        held.add(name_hash(name))
        record = bytearray(donor_raw[donor_mat_off + MATERIAL_SIZE * source["material"] :][:MATERIAL_SIZE])
        if struct.unpack_from("<I", record, 56)[0]:
            invalid(f"Material {source_name} has a data area outside its block; it cannot be copied.")
        block = bytearray(donor_raw[source["block_offset"] : source["block_offset"] + source["block_size"]])
        bound = []
        for command in range(source["commands"]):
            info, value, _slot = struct.unpack_from("<3I", block, 12 * command)
            if info & 0xF != TEXTURE_COMMAND or not value:
                continue
            texture = donor["textures"][value - 1]
            path = (paths or {}).get(texture["path"].lower(), texture["path"])
            key = (texture["type_hash"], path.lower())
            if key not in index_of:
                index_of[key] = len(host["textures"]) + len(new_textures) + 1
                entry = bytearray(donor_raw[28 + TEXTURE_SIZE * (value - 1) :][:TEXTURE_SIZE])
                if path != texture["path"]:
                    encoded = path.encode("ascii", "replace")
                    if len(encoded) >= TEXTURE_SIZE - 12:
                        invalid(f"Texture path too long: {path}")
                    entry[12:] = encoded + b"\0" + b"\xcd" * (TEXTURE_SIZE - 13 - len(encoded))
                new_textures.append(bytes(entry))
            struct.pack_into("<I", block, 12 * command + 4, index_of[key])
            bound.append(path)
        struct.pack_into("<I", record, 4, name_hash(name))
        picked.append((name, source_name, record, bytes(block), bound))
    shift = TEXTURE_SIZE * len(new_textures) + MATERIAL_SIZE * len(picked)
    records = bytearray(host_raw[host_mat_off:host_blocks_off])
    for index in range(len(host["materials"])):
        for field in (52, 56):
            at = MATERIAL_SIZE * index + field
            value = struct.unpack_from("<I", records, at)[0]
            if value:
                struct.pack_into("<I", records, at, value + shift)
    body = bytearray(host_raw[host_blocks_off:])
    start = host_blocks_off + shift
    added = []
    for name, source_name, record, block, bound in picked:
        body += bytes(-(start + len(body)) % 16)
        struct.pack_into("<I", record, 52, start + len(body))
        added.append({"material": name, "from": source_name, "textures": bound})
        records += record
        body += block
    header = bytearray(host_raw[:28])
    struct.pack_into(
        "<2I", header, 8, len(host["materials"]) + len(picked), len(host["textures"]) + len(new_textures)
    )
    struct.pack_into("<2I", header, 20, 28, 28 + TEXTURE_SIZE * (len(host["textures"]) + len(new_textures)))
    raw = bytes(header) + host_raw[28:host_mat_off] + b"".join(new_textures) + bytes(records) + bytes(body)
    check = parse_mrl(raw)
    for before, after in zip(host["materials"], check["materials"], strict=False):
        old = host_raw[before["block_offset"] : before["block_offset"] + before["block_size"]]
        if raw[after["block_offset"] : after["block_offset"] + after["block_size"]] != old:
            invalid("A host material changed while appending.")
    return raw, {"materials": added, "textures_added": len(new_textures)}
