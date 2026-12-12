"""Append an element to an array of objects in an XFS 0x109 file.

Copyright (c) 2026 Thingolus. MIT.

The new element is a byte copy of an existing element of the same array
(the template). Its objects get the next free instance numbers, the array
count and the lengths of the enclosing objects grow, and the header's
instance count follows. Every other byte is kept. Values of the new element
are then set through the named-field patcher. Whether the game accepts a
longer array is a question for a native trial of each file kind.
"""

import struct

from .common import ToolFailure
from .game_parameters import SCALARS, VECTORS, xfs_fields

MAX_OBJECTS = 100000


def invalid(message):
    raise ToolFailure("parameter_layout", message)


def _classes(raw):
    count, extent = struct.unpack_from("<II", raw, 12)
    rows = []
    for index in range(count):
        at = 20 + struct.unpack_from("<I", raw, 20 + index * 4)[0]
        fields = struct.unpack_from("<I", raw, at + 8)[0]
        row = []
        for j in range(fields):
            name_at, kind, flags, _size = struct.unpack_from("<IBBH", raw, at + 12 + 24 * j)
            end = raw.index(b"\0", 20 + name_at)
            row.append((raw[20 + name_at : end].decode("utf-8"), kind, flags))
        rows.append(row)
    return rows, 20 + extent


def _walk(raw, classes, pos, path, found, chain, budget):
    """Walk one object at pos. Returns the position after it.

    found maps array paths to (count offset, [(start, end) of each element],
    [length offsets of the enclosing objects]). Only arrays of objects are
    recorded.
    """
    budget[0] += 1
    if budget[0] > MAX_OBJECTS:
        invalid("XFS object budget exceeded.")
    kind = struct.unpack_from("<H", raw, pos)[0]
    if not kind & 1:
        return pos + 4
    length_at = pos + 4
    end = length_at + struct.unpack_from("<I", raw, length_at)[0]
    here = chain + [length_at]
    pos += 8
    for index, (name, field_type, flags) in enumerate(classes[kind >> 1]):
        count_at = pos
        n = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        escaped = name.replace("~", "~0").replace("/", "~1")
        field_path = f"{path}/{index}:{escaped}"
        spans = []
        for element in range(n):
            start = pos
            if field_type in (1, 2):
                p = f"{field_path}/{element}" if flags & 0x20 else field_path
                pos = _walk(raw, classes, pos, p, found, here, budget)
            elif field_type in SCALARS:
                pos += struct.calcsize(SCALARS[field_type][1])
            elif field_type in (14, 32):
                pos = raw.index(b"\0", pos) + 1
            elif field_type in VECTORS:
                pos += 4 * VECTORS[field_type]
            elif field_type == 56:
                pos += 4
            else:
                raise ToolFailure(
                    "parameter_unsupported", f"XFS serialized type {field_type} is not reviewed."
                )
            spans.append((start, pos))
        if field_type in (1, 2) and flags & 0x20:
            found[field_path] = (count_at, spans, here)
    if pos != end:
        invalid("XFS class did not consume its declared extent.")
    return end


def object_arrays(raw):
    """Arrays of objects in an XFS file: {path: number of elements}."""
    xfs_fields(raw)
    classes, start = _classes(raw)
    found = {}
    _walk(raw, classes, start, "$", found, [], [0])
    return {path: len(spans) for path, (_at, spans, _chain) in found.items()}


def _renumber(raw, classes, pos, next_id, budget):
    """Give every object of the element at pos a new instance number, in order."""
    starts = []

    def collect(at):
        budget[0] += 1
        if budget[0] > MAX_OBJECTS:
            invalid("XFS object budget exceeded.")
        kind = struct.unpack_from("<H", raw, at)[0]
        if not kind & 1:
            return at + 4
        starts.append(at)
        end = at + 4 + struct.unpack_from("<I", raw, at + 4)[0]
        at += 8
        for _name, field_type, _flags in classes[kind >> 1]:
            n = struct.unpack_from("<I", raw, at)[0]
            at += 4
            for _ in range(n):
                if field_type in (1, 2):
                    at = collect(at)
                elif field_type in SCALARS:
                    at += struct.calcsize(SCALARS[field_type][1])
                elif field_type in (14, 32):
                    at = raw.index(b"\0", at) + 1
                elif field_type in VECTORS:
                    at += 4 * VECTORS[field_type]
                else:
                    at += 4
        return end

    collect(pos)
    for offset, at in enumerate(starts):
        struct.pack_into("<H", raw, at + 2, next_id + offset)
    return len(starts)


def append_element(raw, array_path, template):
    """Append a copy of element `template` to the object array at array_path.

    Returns (new bytes, index of the new element). The path is the one the
    field parser gives for the array, for example `$/1:InfoList/1:mpArray`.
    """
    xfs_fields(raw)
    classes, start = _classes(raw)
    found = {}
    _walk(raw, classes, start, "$", found, [], [0])
    if array_path not in found:
        invalid("No array of objects at that path.")
    count_at, spans, chain = found[array_path]
    if not isinstance(template, int) or not 0 <= template < len(spans):
        invalid(f"The array has elements 0-{len(spans) - 1}.")
    a, b = spans[template]
    if not struct.unpack_from("<H", raw, a)[0] & 1:
        invalid("The template element is an empty reference.")
    max_id = struct.unpack_from("<I", raw, 8)[0]
    clone = bytearray(raw[a:b])
    added = _renumber(clone, classes, 0, max_id, [0])
    if max_id + added > 0xFFFF:
        invalid("The file has no instance numbers left.")
    insert = spans[-1][1]
    out = bytearray(raw[:insert]) + clone + bytearray(raw[insert:])
    struct.pack_into("<I", out, 8, max_id + added)
    struct.pack_into("<I", out, count_at, len(spans) + 1)
    for length_at in chain:
        struct.pack_into("<I", out, length_at, struct.unpack_from("<I", out, length_at)[0] + len(clone))
    result = bytes(out)
    xfs_fields(result)
    return result, len(spans)
