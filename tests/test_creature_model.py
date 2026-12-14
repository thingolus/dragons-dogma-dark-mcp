"""Creature models from outside geometry (synthetic skeleton and archive, no game files)."""

import json
import struct

import pytest

from ddda_mcp import creature_model, creatures, mod_skin
from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import mesh_strip, parse_mod, strip_triangles
from ddda_mcp.mod_write import same_triangles
from ddda_mcp.new_cells import build_archive

BACK = chr(92)
SCALE, ORIGIN = 300.0, (-90.0, -1.0, -30.0)
# joint, parent joint, bind position: a two-legged figure with invented measures
FIGURE = [
    (0, None, (0, 90, 0)), (13, 0, (0, 90, 0)), (14, 13, (-9, 80, 0)), (15, 14, (-9, 48, 0)),
    (16, 15, (-9, 20, 0)), (18, 13, (9, 80, 0)), (19, 18, (9, 48, 0)), (20, 19, (9, 20, 0)),
    (1, 0, (0, 90, 0)), (2, 1, (0, 106, 0)), (3, 2, (0, 130, 0)), (4, 3, (0, 144, 0)),
    (145, 4, (0, 152, 6)), (136, 4, (0, 158, -3)), (5, 2, (-3, 122, 0)), (6, 5, (-16, 128, 0)),
    (7, 6, (-40, 128, 0)), (8, 7, (-70, 128, 0)), (9, 2, (3, 122, 0)), (10, 9, (16, 128, 0)),
    (11, 10, (40, 128, 0)), (12, 11, (70, 128, 0)),
]  # fmt: skip


def matrix(rows):
    return struct.pack("<16f", *[c for row in rows for c in row])


def donor(figure=FIGURE):
    """A creature model in the reviewed layout: bones, one group, one material, one skinned triangle."""
    index = {joint: n for n, (joint, _p, _at) in enumerate(figure)}
    records, local, inverse = b"", b"", b""
    for joint, parent, at in figure:
        up = (0, 0, 0) if parent is None else figure[index[parent]][2]
        records += bytes([joint, 255 if parent is None else index[parent], 0, 0]) + bytes(20)
        local += matrix([(1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (*[at[k] - up[k] for k in range(3)], 1)])
        inverse += matrix(
            [
                (SCALE, 0, 0, 0),
                (0, SCALE, 0, 0),
                (0, 0, SCALE, 0),
                (*[ORIGIN[k] - at[k] for k in range(3)], 1),
            ]
        )
    remap = bytearray(b"\xff" * 256)
    for joint, n in index.items():
        remap[joint] = n
    bones = records + local + inverse + bytes(remap)
    groups = struct.pack("<I", 0) + b"\xcd" * 12 + struct.pack("<4f", 0, 0, 0, 100)
    materials = b"body".ljust(128, b"\0")
    vertex = struct.pack("<3hh", 0, 0, 0, 32767) + bytes([127, 254, 127, 254] * 2) + bytes(4) + bytes(8)
    vbuf, ibuf = vertex * 3, struct.pack("<4H", 0, 1, 2, 2)
    entry = bytearray(48)
    struct.pack_into("<HHI", entry, 0, 0xFFFF, 3, 0x01000000)
    entry[8:12] = bytes([0x21, 0, 28, 4])
    struct.pack_into("<3I", entry, 12, 0, 0, mod_skin.SKIN_FORMAT)
    struct.pack_into("<3I", entry, 24, 0, 3, 0)
    entry[36:40] = bytes([0, 1, 1, 0])
    struct.pack_into("<2H", entry, 40, 0, 2)
    envelope = struct.pack("<I", 0) + bytes(140)
    groups_off = 0x84 + len(bones)
    mesh_off = groups_off + len(groups) + len(materials)
    vbuf_off = mesh_off + 48 + 144
    head = bytearray(0x84)
    head[:4] = b"MOD\0"
    struct.pack_into("<HHHH", head, 4, 212, len(figure), 1, 1)
    struct.pack_into("<5I", head, 12, 3, 4, 1, len(vbuf), 0)
    struct.pack_into("<2I", head, 0x20, 1, 0x84)
    struct.pack_into(
        "<6I", head, 0x28, groups_off, groups_off + len(groups), mesh_off, vbuf_off, vbuf_off + len(vbuf),
        vbuf_off + len(vbuf) + len(ibuf),
    )  # fmt: skip
    struct.pack_into("<4f", head, 0x40, 0, 90, 0, 100)
    struct.pack_into("<3f", head, 0x50, -90, -1, -30)
    struct.pack_into("<3f", head, 0x60, 90, 199, 30)
    struct.pack_into("<I", head, 0x80, 1)
    return bytes(head) + bones + groups + materials + bytes(entry) + envelope + vbuf + ibuf + bytes(4)


@pytest.fixture
def game(development):
    folder = development.game / "nativePC" / "rom" / "enemy"
    folder.mkdir(parents=True)
    entries = [
        (BACK.join(("model", "em", "e99", "e9900", "e9900")), creatures.MOD, donor(), 2),
        (BACK.join(("param", "e9900")), 0x12345678, b"param", 2),
    ]
    (folder / "em9900.arc").write_bytes(build_archive(entries))
    return development, Assets(development, Artifacts(development))


def test_bones_are_listed_with_scale_and_origin(game):
    config, _assets = game
    listed = creature_model.list_bones(config, "em9900")
    assert listed["model"] == "model/em/e99/e9900/e9900.mod" and len(listed["bones"]) == len(FIGURE)
    assert listed["bones"][3] == {"joint": 15, "parent_joint": 14, "position": [-9.0, 48.0, 0.0]}
    assert listed["position_range"]["min"] == [-390.0, -301.0, -330.0]
    rig = mod_skin.skeleton(donor())
    assert rig["scale"] == SCALE and rig["origin"] == list(ORIGIN)


def test_geometry_becomes_a_weighted_model_and_imports(game):
    config, assets = game
    folder = creatures.work_folder(config, "tri")
    folder.mkdir(parents=True)
    geometry = {
        "vertices": [
            {"position": [0, 100, 0], "uv": [0.25, 0.5], "weights": [[2, 0.75], [1, 0.25]]},
            {"position": [10, 100, 0], "weights": [[2, 1]]},
            {"position": [0, 110, 0], "weights": [[3, 1]]},
            {"position": [10, 110, 0], "weights": [[3, 2], [2, 1], [4, 1]]},
        ],
        "triangles": [[0, 1, 2], [1, 3, 2]],
    }
    (folder / "model.json").write_text(json.dumps(geometry))
    report = creature_model.build_model(config, "em9900", "tri")
    assert report["vertices"] == 4 and report["joints_used"] == [1, 2, 3, 4] and 13 in report["joints_unused"]
    raw = (folder / report["model"]).read_bytes()
    model = parse_mod(raw)
    mesh = model["meshes"][0]
    assert model["mesh_count"] == 1 and mesh["lod"] == 255 and mesh["format"] == mod_skin.SKIN_FORMAT
    assert same_triangles(strip_triangles(mesh_strip(raw, model, mesh)), [(0, 1, 2), (1, 3, 2)])
    assert struct.unpack_from("<I", raw, 0x80)[0] == 4 and mod_skin.skeleton(raw)["scale"] == SCALE
    first = raw[model["vbuf_off"] : model["vbuf_off"] + 28]
    x, y, z, weight = struct.unpack_from("<3hh", first)
    assert [round(q / 32767 * SCALE + ORIGIN[k], 1) for k, q in enumerate((x, y, z))] == [0.0, 100.0, 0.0]
    assert round(weight / 32767, 2) == 0.75 and list(first[16:20]) == [9, 8, 9, 9]  # joints 2 and 1 as bones
    assert first[8:11] == bytes([127, 127, 254])  # smoothed normal faces +z
    assert struct.unpack_from("<4e", first, 20) == (0.25, 0.5, 0.25, 0.0)
    last = raw[model["vbuf_off"] + 84 : model["vbuf_off"] + 112]
    assert list(last[16:20]) == [10, 9, 11, 10] and struct.unpack_from("<2e", last, 24) == (0.25, 0.25)
    imported = creatures.import_files(assets, config, "em9900", "tri")
    assert [r["role"] for r in imported["replaced"]] == ["model"]


def test_example_robot_faces_outward_and_builds(game):
    config, _assets = game
    report = creature_model.build_model(config, "em9900", "robot", example=True)
    assert report["vertices"] == 1169 and report["triangles"] == 1248 and report["pictures"] == []
    data = json.loads((creatures.work_folder(config, "robot") / "model.json").read_text())
    for a, b, c in data["triangles"]:
        pa, pb, pc = (data["vertices"][i]["position"] for i in (a, b, c))
        face = creature_model._cross(creature_model._sub(pb, pa), creature_model._sub(pc, pa))
        told = [sum(data["vertices"][i]["normal"][k] for i in (a, b, c)) for k in range(3)]
        assert sum(face[k] * told[k] for k in range(3)) > 0
    picture = creature_model.tin_robot_picture(256)
    assert picture[:8] == b"\x89PNG\r\n\x1a\n"


def test_refusals(game):
    config, _assets = game
    folder = creatures.work_folder(config, "bad")
    folder.mkdir(parents=True)
    vertex = {"position": [0, 100, 0], "weights": [[2, 1]]}
    with pytest.raises(ToolFailure, match="No geometry file"):
        creature_model.build_model(config, "em9900", "bad")
    (folder / "model.json").write_text(
        json.dumps({"vertices": [vertex, vertex, {**vertex, "weights": [[77, 1]]}], "triangles": [[0, 1, 2]]})
    )
    with pytest.raises(ToolFailure, match="joint 77 is not in the shipped model"):
        creature_model.build_model(config, "em9900", "bad")
    far = {"position": [900, 100, 0], "weights": [[2, 1]]}
    (folder / "model.json").write_text(
        json.dumps({"vertices": [vertex, far, vertex], "triangles": [[0, 1, 2]]})
    )
    with pytest.raises(ToolFailure, match="outside the range"):
        creature_model.build_model(config, "em9900", "bad")
    with pytest.raises(ToolFailure, match="no model"):
        creature_model.list_bones(config, "em9900", "model/em/e99/e9900/other.mod")
    short = [row for row in FIGURE if row[0] != 145]
    with pytest.raises(ToolFailure, match="needs joints the model lacks"):
        creature_model.tin_robot(mod_skin.skeleton(donor(short))["bones"])


def test_template_skips_the_undrawn_whole_body_mesh():
    def mesh(number, group, count, word):
        return {
            "mesh": number,
            "group": group,
            "vertex_count": count,
            "flags": word,
            "format": mod_skin.SKIN_FORMAT,
            "stride": mod_skin.SKIN_STRIDE,
        }

    body, arm, armour = (
        mesh(0, 0, 2070, mod_skin.UNDRAWN_WORD),
        mesh(1, 0, 887, 0xFDF7),
        mesh(2, 4, 3000, 0xFDF7),
    )
    assert mod_skin.default_template({"meshes": [body, arm, armour]})["mesh"] == 1
    # a model with nothing else keeps what it has
    assert mod_skin.default_template({"meshes": [body]})["mesh"] == 0
    assert mod_skin.default_template({"meshes": []}) is None
