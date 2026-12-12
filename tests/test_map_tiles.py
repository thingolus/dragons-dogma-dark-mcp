"""Drawing new ground onto map-screen tiles, on a synthetic stage. No game assets."""

import pytest
from test_new_place import spec, stage  # noqa: F401  (stage is a fixture)
from test_png_import import gradient, tex
from test_stage_check import archive

from ddda_mcp.assets import arc_table, unpack_entry
from ddda_mcp.common import ToolFailure
from ddda_mcp.map_tiles import draw_tile, redraw_map_tiles
from ddda_mcp.new_place import replace_stage_ground
from ddda_mcp.textures import decode, from_image

TEX = 0x241F5DEB


def tile(width=8):
    base = tex(width, width, 1)
    return from_image(base, width, width, gradient(width, width))


def test_draw_tile_shades_only_the_footprint():
    rgba = bytes((200, 180, 150, 255)) * 64

    def ground(x, z):
        return 10.0 * x if x < 4 else None  # a slope on the left half

    out, touched = draw_tile(rgba, 8, 8, 0, 0, (1.0, 0.0, 0.0), ground, contour=15.0)
    assert touched == 32
    assert out[4 * 7 : 4 * 8] == rgba[4 * 7 : 4 * 8]  # right half untouched
    assert out[:4] != rgba[:4]


def test_transparent_parts_of_a_tile_become_visible_where_ground_is_drawn():
    rgba = bytes((0, 0, 0, 0)) * 64

    def ground(x, z):
        return 0.0

    out, touched = draw_tile(rgba, 8, 8, 0, 0, (1.0, 0.0, 0.0), ground)
    assert touched == 64 and all(out[i] >= 235 for i in range(3, len(out), 4))
    assert out[:3] != bytes(3)  # parchment, not the black of the transparent texels


def test_other_floor_tiles_are_left_alone_and_drawings_accumulate(stage):  # noqa: F811
    config, assets, _master = stage
    folder = config.game / "nativePC" / "rom" / "map" / "st900"
    folder.mkdir(parents=True)
    for suffix in ("", "d01"):
        name = f"map900_0000{suffix}_ID"
        (folder / f"{name}.arc").write_bytes(archive([(f"id\\map\\st900\\{name}", TEX, tile())]))
    built = replace_stage_ground(assets, config, 900, spec())
    candidate, mesh = built["archives"][0]["repacked_archive_id"], built["model"]["new_mesh"]
    first = redraw_map_tiles(config, assets, 900, candidate, "st900_md00", mesh, (1.0, 0.0, 0.0))
    assert [t["target"].rsplit("/", 1)[-1] for t in first["tiles"]] == ["map900_0000_ID.arc"]
    assert first["other_floor_tiles_skipped"] == 1  # the d01 floor
    from ddda_mcp.stage_check import candidate_bases

    pairs = [(t["target"], t["repacked_archive_id"]) for t in first["tiles"]]
    again = redraw_map_tiles(
        config,
        assets,
        900,
        candidate,
        "st900_md00",
        mesh,
        (1.0, 2.0, 2.0),
        bases=candidate_bases(config, assets, pairs),
    )
    assert all(t["continued_from"] in {a for _t, a in pairs} for t in again["tiles"])


def test_a_partial_calibration_is_refused_cleanly(stage):  # noqa: F811
    config, assets, _master = stage
    for bad in ((1.0, None, None), (1.0, 2.0), "x", (float("nan"), 0.0, 0.0)):
        with pytest.raises(ToolFailure):
            redraw_map_tiles(config, assets, 900, "0" * 32, "st900_md00", 0, bad)


def test_redraw_touches_only_tiles_under_the_new_ground(stage):  # noqa: F811
    config, assets, _master = stage
    folder = config.game / "nativePC" / "rom" / "map" / "st900"
    folder.mkdir(parents=True)
    for row, col in ((0, 0), (0, 1), (3, 3)):
        name = f"id\\\\map\\\\st900\\\\map900_{row:02d}{col:02d}_ID"
        (folder / f"map900_{row:02d}{col:02d}_ID.arc").write_bytes(archive([(name, TEX, tile())]))
    built = replace_stage_ground(assets, config, 900, spec())
    candidate = built["archives"][0]["repacked_archive_id"]
    # 1 world unit per pixel, origin at 0: the 6 by 6 ground covers tile (0, 0) only.
    report = redraw_map_tiles(
        config, assets, 900, candidate, "st900_md00", built["model"]["new_mesh"], (1.0, 0.0, 0.0), 10.0
    )
    assert [t["tile"] for t in report["tiles"]] == [[0, 0]]
    (drawn,) = report["tiles"]
    assert drawn["verdict"] == "clean" and drawn["pixels_drawn"] == 36
    _, raw = assets.read(drawn["repacked_archive_id"], "asset_archive")
    after = decode(unpack_entry(raw, arc_table(raw)[0]))[2]
    assert after != decode(tile())[2]
    with pytest.raises(ToolFailure):
        redraw_map_tiles(
            config, assets, 900, candidate, "st900_md00", built["model"]["new_mesh"], (1.0, 5000.0, 5000.0)
        )
    with pytest.raises(ToolFailure):
        redraw_map_tiles(
            config, assets, 901, candidate, "st900_md00", built["model"]["new_mesh"], (1.0, 0.0, 0.0)
        )
    with pytest.raises(ToolFailure):
        redraw_map_tiles(config, assets, 900, candidate, "st900_md99", 0, (1.0, 0.0, 0.0))
    with pytest.raises(ToolFailure):
        redraw_map_tiles(config, assets, 900, candidate, "st900_md00", 0, (0.0, 0.0, 0.0))
    with pytest.raises(ToolFailure) as uncalibrated:
        redraw_map_tiles(config, assets, 900, candidate, "st900_md00", 0)
    assert uncalibrated.value.code == "map_uncalibrated"


def test_replace_stage_ground_can_redraw_the_map(stage, monkeypatch):  # noqa: F811
    import ddda_mcp.map_tiles as map_tiles

    config, assets, _master = stage
    folder = config.game / "nativePC" / "rom" / "map" / "st900"
    folder.mkdir(parents=True)
    (folder / "map900_0000_ID.arc").write_bytes(archive([("id\\map\\st900\\map900_0000_ID", TEX, tile())]))
    monkeypatch.setitem(map_tiles.KNOWN_CALIBRATIONS, 900, (1.0, 0.0, 0.0))
    report = replace_stage_ground(assets, config, 900, spec(redraw_map=True))
    assert [t["tile"] for t in report["map_tiles"]] == [[0, 0]]
    assert "nativePC/rom/map/st900/map900_0000_ID.arc" in [a["target"] for a in report["archives"]]
    monkeypatch.delitem(map_tiles.KNOWN_CALIBRATIONS, 900)
    with pytest.raises(ToolFailure):
        replace_stage_ground(assets, config, 900, spec(redraw_map=True))
