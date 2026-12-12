"""Map tools for whole areas: shape preview, examples, the new-land contract and candidates (synthetic)."""

import asyncio
import json

import pytest
from mcp import Client

from ddda_mcp import map_candidates
from ddda_mcp.common import ToolFailure
from ddda_mcp.landforms import relief, relief_image
from ddda_mcp.map_examples import EXAMPLES
from ddda_mcp.server import create_server


def test_relief_is_the_base_plus_hills_and_reports_the_summit():
    flat = relief("51m60n", base_height=100.0, per_cell=8)
    assert flat["min"] == flat["max"] == 100.0 and flat["summit"] is None and flat["land_share"] is None
    assert (flat["x0"], flat["z0"], flat["step"]) == (100000.0, 10000.0, 1250.0)
    hill = relief(
        "51m60n", hills=[{"x": 105000.0, "z": 15000.0, "height": 500.0, "radius": 3000.0}], per_cell=8
    )
    assert hill["grid"][4][4] == pytest.approx(500.0) and hill["grid"][0][0] == 0.0
    land = relief(
        "51m56n", 2, 2, 29000.0, landform={"kind": "continent", "seed": 2}, sea=30013.0, per_cell=12
    )
    assert len(land["grid"]) == 25 and len(land["grid"][0]) == 25
    assert 0.2 < land["land_share"] < 0.8 and land["max"] > 35000.0
    sx, sz = land["summit"]
    assert 60000.0 < sx < 80000.0 and 10000.0 < sz < 30000.0
    w, h, pixels = relief_image(land, 30013.0)
    assert (w, h) == (25, 25) and len(pixels) == 25 * 25 * 4
    assert pixels[0:3] != pixels[(12 * 25 + 12) * 4 : (12 * 25 + 12) * 4 + 3]  # sea at the rim, land inside
    for bad in (
        {"cells_m": 5},
        {"base_height": float("nan")},
        {"landform": {"kind": "moon"}},
        {"per_cell": 100},
    ):
        with pytest.raises(ToolFailure):
            relief("51m56n", **bad)


def test_examples_name_their_builder():
    assert set(EXAMPLES) == {"land", "continent", "highmoor", "island", "highland"}
    assert EXAMPLES["continent"]["spec"]["landform"]["kind"] == "continent"
    assert {e["kind"] for e in EXAMPLES.values()} == {"new_land", "scenery_area"}
    json.dumps(EXAMPLES)


class FakeMods:
    def __init__(self):
        self.calls = []

    def register(self, label, files):
        self.calls.append(("register", files))
        return {"artifact_id": "mod1"}

    def compose(self, label, mods):
        return {"artifact_id": "profile1", "conflicts": []}

    def apply(self, profile, owner_id=None):
        self.calls.append(("apply", profile, owner_id))
        return {"profile": profile}

    def restore(self):
        self.calls.append(("restore",))
        return {"state": "restored"}

    def status(self):
        return {"applied": False}


class FakeSaves:
    def __init__(self, root):
        self.root, self.restored = root, []

    def roots(self):
        return [self.root]

    def backup(self):
        return {"backup_id": "backup1"}

    def restore(self, backup_id):
        self.restored.append(backup_id)
        (self.root / "DDDA.sav").write_bytes(b"original")
        return {"state": "completed"}

    def status(self):
        return {}


def test_candidates_are_saved_listed_applied_and_restored(config, tmp_path, monkeypatch):
    verdicts = {"good": True}
    monkeypatch.setattr(
        map_candidates,
        "preflight",
        lambda c, a, pairs: (verdicts["good"], [{"problems": [] if verdicts["good"] else ["bad archive"]}]),
    )
    rows = [{"target": "nativePC/rom/stage/stage100/split/m50/n60/st100_51m60n.arc", "archive_id": "a" * 32}]
    saved = map_candidates.save(config, None, "Trial1", 100, rows, "A test")
    assert saved["archives"] == 1 and (config.root / saved["saved"]).is_file()
    with pytest.raises(ToolFailure):  # names are not reused
        map_candidates.save(config, None, "Trial1", 100, rows, "again")
    listed = map_candidates.listing(config, None, check=True)
    assert [(r["candidate"], r["archives"], r["offline_check"]) for r in listed["candidates"]] == [
        ("Trial1", 1, "ok")
    ]
    assert listed["applied"] is None
    saves_root = tmp_path / "saves"
    saves_root.mkdir()
    (saves_root / "DDDA.sav").write_bytes(b"original")
    mods, saves = FakeMods(), FakeSaves(saves_root)
    done = map_candidates.apply(config, None, mods, saves, name="Trial1")
    assert done["save_backup"] == "backup1" and mods.calls[-1] == ("apply", "profile1", "stage_profile")
    assert mods.calls[0][1] == [{"target": rows[0]["target"], "asset_id": "a" * 32}]
    assert map_candidates.listing(config, None)["applied"] == "Trial1"
    assert map_candidates.status(config, mods, saves)["save_matches_original"] is True
    (saves_root / "DDDA.sav").write_bytes(b"played")  # the game saved while the candidate was in
    assert map_candidates.status(config, mods, saves)["save_matches_original"] is False
    back = map_candidates.restore(config, mods, saves)
    assert (
        back["candidate"] == "Trial1"
        and saves.restored == ["backup1"]
        and back["save_matches_original"] is True
    )
    verdicts["good"] = False
    with pytest.raises(ToolFailure) as refused:
        map_candidates.apply(config, None, mods, saves, name="Trial1")
    assert refused.value.code == "candidate_check_failed"
    with pytest.raises(ToolFailure):
        map_candidates.save(config, None, "Trial2", 100, rows, "fails the check")


def test_the_tools_pass_typed_specs_on(config, monkeypatch):
    seen = {}

    def fake_new_land(assets, cfg, spec):
        seen.update(spec)
        return {
            "archives": [
                {"target": "t", "repacked_archive_id": "b" * 32, "verdict": "clean", "entries": ["x"]}
            ],
            "heights": {"base_height": 1.0, "min": 0.0, "max": 2.0},
            "cells": [],
        }

    async def run():
        server, app = create_server(config)
        monkeypatch.setattr("ddda_mcp.new_cells.new_land", fake_new_land)
        monkeypatch.setattr(app.config, "require_development", lambda: None)
        async with Client(server) as client:
            shape = await client.call_tool(
                "preview_land_shape",
                {
                    "cell": "51m56n",
                    "cells_m": 2,
                    "cells_n": 2,
                    "base_height": 29000,
                    "landform": {"seed": 2},
                    "sea": 30013,
                    "rows": 4,
                },
            )
            data = shape.structured_content["data"]
            assert len(data["heights"]) == 9 and len(data["picture"]) == 9 and data["summit"]
            examples = await client.call_tool("map_editor_examples", {})
            assert "continent" in examples.structured_content["data"]["examples"]
            built = await client.call_tool(
                "build_new_land",
                {
                    "cell": "51m56n",
                    "donor_cell": "50m46n",
                    "cells_m": 4,
                    "cells_n": 4,
                    "base_height": 29000,
                    "landform": {"seed": 2, "peak": 11000},
                    "towers": [{"at": "summit", "height": 60000}, {"at": [91500, 17500], "height": 5000}],
                    "forest": {"trees": 110},
                    "grass": True,
                    "far_view": True,
                    "draw_on_map": True,
                },
            )
            report = built.structured_content["data"]
            assert report["archive_count"] == 1 and report["archives"] == [
                {"target": "t", "archive_id": "b" * 32}
            ]
            bad = await client.call_tool(
                "build_new_land", {"cell": "51m56n", "donor_cell": "50m46n", "towers": [{"at": "top"}]}
            )
            assert bad.is_error or bad.structured_content.get("success") is False

    asyncio.run(run())
    assert seen["landform"] == {
        "kind": "continent",
        "seed": 2,
        "shore": 2200.0,
        "peak": 11000.0,
        "peaks": 9,
        "roughness": 0.5,
    }
    assert seen["towers"][0]["at"] == "summit" and seen["towers"][1]["at"] == [91500.0, 17500.0]
    assert (
        seen["materials"] == "auto"
        and seen["grass"] is True
        and seen["map"] is True
        and seen["far_view"] is True
    )
    assert seen["forest"]["trees"] == 110 and "base_height" in seen
