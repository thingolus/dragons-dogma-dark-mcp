import json
import struct

import pytest
from test_mod_write import donor_mod

from ddda_mcp.common import ToolFailure
from ddda_mcp.mod_mesh import mesh_positions, mesh_strip, parse_mod, strip_triangles
from ddda_mcp.sbc import collision_from_model, collision_summary
from ddda_mcp.terrain import heightfield_geometry, read_heightmap, terrain_model

HEIGHTS = [[0.0, 10.0, 20.0], [5.0, 15.0, 25.0], [0.0, 0.0, 40.0], [1.0, 2.0, 3.0]]


def pgm(width, rows, maximum, values):
    body = struct.pack(f">{len(values)}H", *values) if maximum > 255 else bytes(values)
    return f"P5\n# made for a test\n{width} {rows}\n{maximum}\n".encode() + body


def test_geometry_is_a_regular_grid_with_upward_triangles():
    positions, triangles, uvs = heightfield_geometry(HEIGHTS, 300.0, 600.0, (1000.0, 2000.0), uv_repeat=2.0)
    assert len(positions) == 12 and len(triangles) == 12
    assert positions[0] == (1000.0, 0.0, 2000.0) and positions[-1] == (1300.0, 3.0, 2600.0)
    assert positions[4] == pytest.approx((1150.0, 15.0, 2200.0)) and uvs[4] == pytest.approx((1.0, 2 / 3))
    for a, b, c in triangles:
        u = [positions[b][k] - positions[a][k] for k in range(3)]
        v = [positions[c][k] - positions[a][k] for k in range(3)]
        assert u[2] * v[0] - u[0] * v[2] > 0  # y component of (b - a) x (c - a)


def test_terrain_model_reads_back_and_feeds_collision():
    raw, stats = terrain_model(donor_mod(), HEIGHTS)
    model = parse_mod(raw)
    mesh = model["meshes"][0]
    positions = mesh_positions(raw, model, mesh)
    assert model["mesh_count"] == 1 and len(positions) == 12
    assert positions[11] == (10000.0, 3.0, 10000.0)
    assert len(strip_triangles(mesh_strip(raw, model, mesh))) == 12
    assert (stats["rows"], stats["columns"], stats["height_min"], stats["height_max"]) == (4, 3, 0.0, 40.0)
    assert stats["spacing"] == [5000.0, 10000.0 / 3] and stats["edges"]["x_max"] == [20.0, 25.0, 40.0, 3.0]
    assert tuple(model["box_min"])[:3] == (0.0, 0.0, 0.0) and tuple(model["box_max"])[:3] == (
        10000.0,
        40.0,
        10000.0,
    )
    collision, _ = collision_from_model(raw)
    summary = collision_summary(collision)
    assert summary["triangle_count"] == 12 and summary["vertex_count"] == 12


def test_pgm_and_json_heightmaps():
    eight = read_heightmap(pgm(3, 2, 255, [0, 255, 51, 102, 0, 255]), base=100.0, height_range=510.0)
    assert eight == [[100.0, 610.0, 202.0], [304.0, 100.0, 610.0]]
    sixteen = read_heightmap(
        pgm(2, 2, 65535, [0, 65535, 13107, 0]), base=-50.0, height_range=100.0, flip_rows=True
    )
    assert sixteen[0] == [-30.0, -50.0] and sixteen[1] == [-50.0, 50.0]
    assert read_heightmap(json.dumps({"heights": HEIGHTS}).encode()) == HEIGHTS


@pytest.mark.parametrize(
    "data",
    [
        b"P5\n3 2\n255\n" + bytes(5),
        b"P5\n1 2\n255\n" + bytes(2),
        b"P5\n2 2\n15\n" + bytes([0, 1, 2, 99]),
        b"P2\n2 2\n255\n0 1 2 3",
        b'{"heights": [[0, 1], [2]]}',
        b'{"heights": [[0, 1], [2, "x"]]}',
        b'{"heights": [[0, 1]]}',
        b'{"rows": []}',
        b"\xff\xfe not text",
    ],
)
def test_bad_heightmaps_are_refused(data):
    with pytest.raises(ToolFailure) as failure:
        read_heightmap(data)
    assert failure.value.code == "terrain_invalid"


def test_bad_grids_and_sizes_are_refused():
    for heights in ([[0.0, 1.0], [float("nan"), 0.0]], [[0.0] * 256, [0.0] * 256], [[True, 1.0], [0.0, 0.0]]):
        with pytest.raises(ToolFailure):
            heightfield_geometry(heights)
    with pytest.raises(ToolFailure):
        heightfield_geometry(HEIGHTS, size_x=0.0)


def test_sampling_recovers_a_heightfield_and_pgm_round_trips():
    from ddda_mcp.terrain import heightmap_pgm, sample_heights

    positions, triangles, _ = heightfield_geometry(HEIGHTS, 300.0, 600.0, (1000.0, 2000.0))
    heights, covered = sample_heights(positions, triangles, 4, 3, 300.0, 600.0, (1000.0, 2000.0))
    assert covered == 1.0
    for got, expected in zip(heights, HEIGHTS, strict=True):
        assert got == pytest.approx(expected, abs=1e-6)
    wider, covered = sample_heights(positions, triangles, 4, 5, 600.0, 600.0, (1000.0, 2000.0))
    assert covered == pytest.approx(0.6) and wider[0][4] == wider[0][2] == pytest.approx(20.0)
    pgm_bytes, base, span = heightmap_pgm(HEIGHTS)
    assert (base, span) == (0.0, 40.0)
    back = read_heightmap(pgm_bytes, base, span)
    assert (
        max(abs(a - b) for ra, rb in zip(back, HEIGHTS, strict=True) for a, b in zip(ra, rb, strict=True))
        < 0.001
    )
    flat, base, span = heightmap_pgm([[7.0, 7.0], [7.0, 7.0]])
    assert (base, span) == (7.0, 0.0) and read_heightmap(flat, base, span) == [[7.0, 7.0], [7.0, 7.0]]
    with pytest.raises(ToolFailure):
        sample_heights(positions, triangles, 3, 3, 100.0, 100.0, (90000.0, 0.0))
    with pytest.raises(ToolFailure):
        sample_heights(positions, [], 3, 3)


def test_terrain_can_be_added_to_the_donor_instead_of_replacing_it():
    from ddda_mcp.mod_write import static_mod_from_geometry

    donor = static_mod_from_geometry(
        donor_mod(), [(0.0, 0.0, 0.0), (9.0, 0.0, 0.0), (0.0, 0.0, 9.0)], [(0, 2, 1)]
    )
    heights = [[0.0, 1.0, 0.0], [1.0, 4.0, 1.0], [0.0, 1.0, 0.0]]
    raw, stats = terrain_model(donor, heights, 20.0, 20.0, (100.0, 100.0), keep_meshes=True)
    model = parse_mod(raw)
    assert model["mesh_count"] == 2 and stats["mesh"] == 1
    assert list(mesh_positions(raw, model, model["meshes"][0]).values()) == [
        (0.0, 0.0, 0.0),
        (9.0, 0.0, 0.0),
        (0.0, 0.0, 9.0),
    ]
    assert len(mesh_positions(raw, model, model["meshes"][1])) == 9
    single, single_stats = terrain_model(donor, heights, 20.0, 20.0, (100.0, 100.0))
    assert parse_mod(single)["mesh_count"] == 1 and single_stats["mesh"] == 0
    only_terrain, stats_one = collision_from_model(raw, meshes=[1])
    everything, stats_all = collision_from_model(raw)
    assert (stats_one["triangles"], stats_all["triangles"]) == (8, 9)
    summary = collision_summary(only_terrain)
    assert summary["groups"] == [
        {"group": 0, "flags": "0x1", "triangles": 8, "floor": 8, "wall": 0, "ceiling": 0}
    ]
    with pytest.raises(ToolFailure):
        collision_from_model(raw, meshes=[5])
