"""3D preview triangles on a synthetic stage. No game assets."""

import struct

import pytest
from test_new_place import MASTER, spec, stage  # noqa: F401  (stage is a fixture)

from ddda_mcp.common import ToolFailure
from ddda_mcp.new_place import replace_stage_ground
from ddda_mcp.preview import stage_triangles


def corners(raw):
    values = struct.unpack(f"<{len(raw) // 4}f", raw)
    return [values[i : i + 3] for i in range(0, len(values), 3)]


def test_layers_come_out_as_packed_triangles(stage):  # noqa: F811
    config, assets, _master = stage
    model, stats = stage_triangles(config, assets, 900, "model")
    assert len(model) == 36 * stats["triangles"] and stats["decimation"] == 1
    assert stats["box_min"][1] <= stats["box_max"][1]
    h, h_stats = stage_triangles(config, assets, 900, "h")
    assert h_stats["triangles"] == 74 and len(corners(h)) == 3 * 74  # 72 floor + 2 wall triangles
    e, _ = stage_triangles(config, assets, 900, "e")
    assert e == h  # the fixture's two collision files are the same


def test_a_candidate_replaces_the_installed_archive(stage):  # noqa: F811
    config, assets, _master = stage
    built = replace_stage_ground(assets, config, 900, spec())
    candidate = built["archives"][0]["repacked_archive_id"]
    before, _ = stage_triangles(config, assets, 900, "h")
    after, stats = stage_triangles(config, assets, 900, "h", candidate)
    assert stats["candidate"] == candidate and after != before
    assert max(c[1] for c in corners(after)) == pytest.approx(30.0)  # the plateau of the new ground


def test_open_world_cells_are_placed_in_world_space(development):
    from test_sculpt import open_world

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets

    open_world(development)
    assets = Assets(development, Artifacts(development))
    raw, stats = stage_triangles(development, assets, 100, "h", cell="51m52n")
    xs = [c[0] for c in corners(raw)]
    zs = [c[2] for c in corners(raw)]
    assert (min(xs), max(xs)) == (20000.0, 20006.0) and (min(zs), max(zs)) == (10000.0, 10006.0)
    model, model_stats = stage_triangles(development, assets, 100, "model", cell="50m51n")  # a neighbour
    assert model_stats["triangles"] > 0 and min(c[0] for c in corners(model)) >= 20000.0
    with pytest.raises(ToolFailure):
        stage_triangles(development, assets, 100, "model")  # the open world needs a cell
    with pytest.raises(ToolFailure):
        stage_triangles(development, assets, 100, "model", cell="10m10n")  # nothing there
    with pytest.raises(ToolFailure):
        stage_triangles(development, assets, 100, "model", cell="51x52")


def test_cells_far_from_the_world_origin_are_kept(development):
    from test_sculpt import open_world

    from ddda_mcp.artifacts import Artifacts
    from ddda_mcp.assets import Assets

    files = open_world(development)
    far = development.game / "nativePC" / "rom" / "stage/stage100/split/m70/n40/st100_75m45n.arc"
    far.parent.mkdir(parents=True, exist_ok=True)
    far.write_bytes(files["stage/stage100/split/m50/n50/st100_51m52n.arc"])  # same content, cell 75m45n
    assets = Assets(development, Artifacts(development))
    raw, stats = stage_triangles(development, assets, 100, "h", cell="75m45n")
    zs = [c[2] for c in corners(raw)]
    assert stats["triangles"] > 0 and min(zs) >= 250000.0  # z = 10000 (75 - 50)


def test_wide_meshes_are_skipped_and_bad_requests_refused(stage):  # noqa: F811
    config, assets, _master = stage
    _raw, stats = stage_triangles(config, assets, 900, "model", max_extent=1000.0)
    assert stats["skipped_large_triangles"] == 0
    low, low_stats = stage_triangles(config, assets, 900, "h", above=-0.5)  # floor at 0 and 5, wall from -1
    assert (low_stats["triangles"], low_stats["cut_away_triangles"]) == (2, 72)
    assert min(c[1] for c in corners(low)) == -1.0
    with pytest.raises(ToolFailure):
        stage_triangles(config, assets, 900, "model", above=1e9)
    with pytest.raises(ToolFailure) as empty:
        stage_triangles(config, assets, 900, "model", max_extent=0.5)  # every mesh is wider: nothing left
    assert empty.value.code == "preview_empty"
    with pytest.raises(ToolFailure):
        stage_triangles(config, assets, 900, "model", cell="49m47n")  # cells are for the open world
    with pytest.raises(ToolFailure):
        stage_triangles(config, assets, 900, "sky")
    with pytest.raises(ToolFailure):
        stage_triangles(config, assets, 900, "model", max_triangles=0)
    other = assets.blob(b"not an archive")["artifact_id"]
    with pytest.raises(ToolFailure):
        stage_triangles(config, assets, 900, "model", other)
