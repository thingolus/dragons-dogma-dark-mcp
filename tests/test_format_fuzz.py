"""Malformed stage resources must be refused with ToolFailure, never crash a parser."""

import json
import random
import struct

import pytest
from test_gpl import SAMPLE as GPL_SAMPLE
from test_mod_write import QUAD, TRIANGLES, donor_mod, gltf_document
from test_mrl import SAMPLE as MRL_SAMPLE
from test_place_areas import spn
from test_sbc import grid
from test_stage_layout import light_record, lot, target_record
from test_way import NODES as WAY_NODES
from test_way import build_way
from test_workbench import labelled_gmd

from ddda_mcp.assets import gmd_edit, gmd_layout
from ddda_mcp.common import ToolFailure
from ddda_mcp.game_parameters import parse
from ddda_mcp.gpl import edit_units, group_overview
from ddda_mcp.mod_mesh import mesh_positions, mesh_strip, model_summary, model_to_gltf, parse_mod
from ddda_mcp.mod_write import (
    append_static_mesh,
    deform_heights,
    read_gltf,
    remove_static_mesh,
    static_mod_from_geometry,
)
from ddda_mcp.mrl import material_summary
from ddda_mcp.nav import build_nav, nav_vertices, navigation_summary, parse_nav, parse_tree
from ddda_mcp.place_areas import apply_operations as area_operations
from ddda_mcp.place_areas import build_spn, parse_spn
from ddda_mcp.sbc import (
    append_collision_part,
    build_sbc,
    bvh_leaves,
    collision_faces,
    collision_summary,
    collision_triangles,
    collision_vertices,
    cut_collision,
    deform_collision,
    parse_sbc,
    refit_collision,
    remove_collision_part,
)
from ddda_mcp.stage_layout import apply_operations, overview
from ddda_mcp.terrain import read_heightmap, terrain_model
from ddda_mcp.way import edit_waypoints, parse_way, shift_waypoints, waypoint_summary


def read_model(raw):
    model = parse_mod(raw)
    for mesh in model["meshes"]:
        mesh_positions(raw, model, mesh)
        mesh_strip(raw, model, mesh)
    model_summary(raw)
    model_to_gltf(raw)
    append_static_mesh(raw, [raw[0:28]] * 3, [(0, 1, 2)])
    deform_heights(raw, lambda x, y, z: 0.25 * x + 1.0)


def remove_meshes(raw):
    for number in (2, 0, 0):
        raw = remove_static_mesh(raw, number)


def three_mesh_model():
    raw = static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES)
    for _ in range(2):
        raw = append_static_mesh(raw, [raw[0:28]] * 3, [(0, 1, 2)])
    return raw


def read_collision(raw):
    model = parse_sbc(raw)
    collision_vertices(raw, model)
    collision_triangles(raw, model)
    collision_faces(raw, model)
    bvh_leaves(raw, model)
    collision_summary(raw)
    append_collision_part(raw, [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)], [(0, 2, 1)])
    refit_collision(raw, rewrite_all=True)
    deform_collision(raw, lambda x, y, z: 0.25 * x + 1.0)


def read_navigation(raw):
    model = parse_nav(raw)
    nav_vertices(raw, model)
    parse_tree(raw, model)
    navigation_summary(raw)


def read_groups(raw):
    parse(raw)
    group_overview(raw)
    edit_units(raw, [{"op": "add", "group_index": 0, "name": "em9999", "is_belong": 1}])


def read_layout(raw):
    parse(raw)
    overview(raw)
    apply_operations(raw, [{"op": "clone_record", "record": 0, "new_index": 4000}])


def read_waypoints(raw):
    parse_way(raw)
    waypoint_summary(raw)
    edit_waypoints(
        raw, [{"op": "add_node", "position": [50.0, 10.0, 50.0]}, {"op": "add_link", "a": 0, "b": 2}]
    )
    shift_waypoints(raw, lambda x, y, z: 2.0)


def read_terrain(raw):
    terrain_model(donor_mod(), read_heightmap(raw, 100.0, 500.0))


def cut_parts(raw):
    remove_collision_part(raw, 1)
    remove_collision_part(raw, 0)
    cut_collision(raw, lambda part, word, positions: word == 2 or positions[0][0] < 1.0)


def two_part_collision():
    vertices, triangles = grid(3)
    raw = build_sbc(
        vertices, triangles, group_flags=[1, 2], triangle_groups=[i % 2 for i in range(len(triangles))]
    )
    return append_collision_part(raw, [(x + 9.0, y, z) for x, y, z in vertices], triangles, group_index=1)


def read_place_areas(raw):
    rows = parse_spn(raw)
    build_spn(rows)
    area_operations(
        rows, [{"op": "set", "record": 0, "expected_position": rows[0]["position"], "radius": 10.0}]
    )


def read_labelled_text(raw):
    _start, strings, _labels = gmd_layout(raw)
    gmd_edit(raw, [{"index": 0, "expected": strings[0], "text": "changed"}])


GRID_VERTICES, GRID_TRIANGLES = grid(3)
CASES = {
    "mod": (static_mod_from_geometry(donor_mod(), QUAD, TRIANGLES), read_model),
    "mod_remove": (three_mesh_model(), remove_meshes),
    "sbc": (build_sbc(GRID_VERTICES, GRID_TRIANGLES, group_flags=[1, 2]), read_collision),
    "sbc_cut": (two_part_collision(), cut_parts),
    "nav": (build_nav(GRID_VERTICES, GRID_TRIANGLES), read_navigation),
    "gpl": (GPL_SAMPLE, read_groups),
    "lot": (lot([light_record(0), target_record(1)]), read_layout),
    "way": (build_way(WAY_NODES), read_waypoints),
    "gltf": (json.dumps(gltf_document(QUAD, [0, 2, 1, 1, 2, 3])[0]).encode(), read_gltf),
    "pgm": (b"P5\n4 3\n65535\n" + bytes(range(24)), read_terrain),
    "mrl": (MRL_SAMPLE, material_summary),
    "spn": (spn(), read_place_areas),
    "gmd_labelled": (
        labelled_gmd(["First Floor", ":", "Gran Soren"], [(0, "a0"), (2, "a2")]),
        read_labelled_text,
    ),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_valid_fixture_is_accepted_or_cleanly_refused(name):
    raw, reader = CASES[name]
    try:
        reader(raw)
    except ToolFailure:
        pass  # e.g. the empty glTF holds no triangles


@pytest.mark.parametrize("name", sorted(CASES))
def test_mutated_resources_never_escape_as_other_exceptions(name):
    raw, reader = CASES[name]
    rng = random.Random(20261209 + len(name))
    mutations = [
        raw[:cut] for cut in sorted({0, 1, 4, 8, 16, 40, len(raw) // 3, len(raw) // 2, len(raw) - 1})
    ]
    interesting = [0, 1, 2, 3, 0x7F, 0x80, 0xFF]
    for _ in range(400):
        blob = bytearray(raw)
        for _ in range(rng.choice((1, 1, 2, 4))):
            at = rng.randrange(min(len(blob), 2400))
            blob[at] = rng.choice(interesting) if rng.random() < 0.6 else rng.randrange(256)
        mutations.append(bytes(blob))
    for _ in range(60):
        blob = bytearray(raw)
        at = rng.randrange(0, max(1, min(len(blob), 2400) - 4))
        struct.pack_into("<I", blob, at, rng.choice((0xFFFFFFFF, 0x7FFFFFFF, 0x80000000, 65536, 100000)))
        mutations.append(bytes(blob))
    for blob in mutations:
        try:
            reader(blob)
        except ToolFailure:
            continue
