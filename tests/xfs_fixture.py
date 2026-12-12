"""A small XFS 0x109 writer for tests: classes of named fields and nested objects. Synthetic data only."""

import struct

KINDS = {"u32": 6, "s32": 10, "f32": 12, "bool": 3, "string": 14, "vec": 20, "box": 47, "object": 1}
PACK = {"u32": "<I", "s32": "<i", "f32": "<f", "bool": "<B"}


def build(classes, root):
    """classes: [[(name, kind, is_array)]]; root: (class index, [values]) with nested objects as such tuples."""
    count = len(classes)
    table_size = count * 4
    descriptors, names = bytearray(), bytearray()
    sizes = [12 + 24 * len(fields) for fields in classes]
    names_at = table_size + sum(sizes)
    offsets, at = [], table_size
    for fields, size in zip(classes, sizes, strict=True):
        offsets.append(at)
        at += size
        descriptors += struct.pack("<III", 0x1000 + len(offsets), 16, len(fields))
        for name, kind, is_array in fields:
            descriptors += struct.pack(
                "<IBBH", names_at + len(names), KINDS[kind], 0x20 if is_array else 0, 4
            )
            descriptors += b"\0" * 16
            names += name.encode() + b"\0"
    block = b"".join(struct.pack("<I", o) for o in offsets) + bytes(descriptors) + bytes(names)
    block += b"\0" * (-len(block) % 4)
    counter = [0]

    def scalar(kind, value):
        if kind in PACK:
            return struct.pack(PACK[kind], value)
        if kind == "string":
            return value.encode() + b"\0"
        if kind in ("vec", "box"):
            return struct.pack(f"<{len(value)}f", *value)
        return obj(value)

    def obj(node):
        index, values = node
        identity = counter[0]
        counter[0] += 1
        body = bytearray()
        for (_name, kind, is_array), value in zip(classes[index], values, strict=True):
            items = value if is_array else [value]
            body += struct.pack("<I", len(items))
            for item in items:
                body += scalar(kind, item)
        return struct.pack("<HHI", (index << 1) | 1, identity, len(body) + 4) + bytes(body)

    data = obj(root)
    header = b"XFS\0" + struct.pack("<HHIII", 0x109, 1, counter[0], count, len(block))
    return header + block + data


ENTRY_CLASSES = [
    [("mQuality", "u32", False), ("InfoList", "object", False)],
    [("mAutoDelete", "bool", False), ("mpArray", "object", True)],
    [("Pos", "vec", False), ("Ang", "f32", False), ("OfsPos", "vec", True), ("OfsAng", "f32", True)],
]


def entry_file(points):
    """points: [(x, y, z, angle, party spread)]"""
    records = [
        (
            2,
            [
                [x, y, z, 0.0],
                angle,
                [[spread, 0.0, 0.0, 0.0], [0.0, 0.0, spread, 0.0], [-spread, 0.0, 0.0, 0.0]],
                [0.0, 0.0, 0.0],
            ],
        )
        for x, y, z, angle, spread in points
    ]
    return build(ENTRY_CLASSES, (0, [2, (1, [False, records])]))


DOOR_CLASSES = [
    [("mQuality", "u32", False), ("mArray", "object", False)],
    [("mAutoDelete", "bool", False), ("mpArray", "object", True)],
    [("Param", "object", False), ("Shape", "object", False), ("Arg", "object", False)],
    [
        ("mTaskType", "s32", False),
        ("mBootType", "s32", False),
        ("mGsfNo", "s32", False),
        ("mStatus", "s32", False),
    ],
    [
        ("Name", "string", False),
        ("AngleFlag", "bool", False),
        ("TowardFlag", "bool", False),
        ("mpZone", "object", False),
        ("mZoneBoundingBox", "box", False),
    ],
    [
        ("mVertex", "vec", True),
        ("mBottom", "f32", False),
        ("mHeight", "f32", False),
        ("mFlgConvex", "bool", False),
    ],
    [
        ("mStageNo", "s32", False),
        ("mPosNo", "s32", False),
        ("mFadeType", "s32", False),
        ("mTouchType", "s32", False),
        ("mFlagNo", "s32", False),
    ],
]


def door_record(stage, entry, corners, bottom, height, touch=29, name="door"):
    xs, zs = [c[0] for c in corners], [c[1] for c in corners]
    box = [min(xs), bottom, min(zs), 0.0, max(xs), bottom + height, max(zs), 0.0]
    zone = (5, [[[x, bottom, z, 0.0] for x, z in corners], bottom, height, True])
    return (2, [(3, [2, 6, 605, 4]), (4, [name, True, False, zone, box]), (6, [stage, entry, 1, touch, 12])])


def door_file(records):
    return build(DOOR_CLASSES, (0, [2, (1, [False, records])]))
