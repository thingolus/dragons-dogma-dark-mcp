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
    report = redraw_map_tiles(config, assets, 900, candidate, "st900_md00", built["model"]["new_mesh"], (1.0, 0.0, 0.0), 10.0)
    assert [t["tile"] for t in report["tiles"]] == [[0, 0]]
    (drawn,) = report["tiles"]
    assert drawn["verdict"] == "clean" and drawn["pixels_drawn"] == 36
    _, raw = assets.read(drawn["repacked_archive_id"], "asset_archive")
    after = decode(unpack_entry(raw, arc_table(raw)[0]))[2]
    assert after != decode(tile())[2]
    with pytest.raises(ToolFailure):
        redraw_map_tiles(config, assets, 900, candidate, "st900_md00", built["model"]["new_mesh"], (1.0, 5000.0, 5000.0))
    with pytest.raises(ToolFailure):
        redraw_map_tiles(config, assets, 901, candidate, "st900_md00", built["model"]["new_mesh"], (1.0, 0.0, 0.0))
    with pytest.raises(ToolFailure):
        redraw_map_tiles(config, assets, 900, candidate, "st900_md99", 0, (1.0, 0.0, 0.0))
    with pytest.raises(ToolFailure):
        redraw_map_tiles(config, assets, 900, candidate, "st900_md00", 0, (0.0, 0.0, 0.0))
