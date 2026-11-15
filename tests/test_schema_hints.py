"""Advertised allowlists in input schemas and commit-order refusals. Synthetic fixtures only."""

import asyncio

import pytest
from conftest import git
from mcp import Client

from ddda_mcp.common import ToolFailure
from ddda_mcp.config import Config, Settings
from ddda_mcp.control import ACTIONS
from ddda_mcp.scenarios import SCENARIOS
from ddda_mcp.server import create_server
from ddda_mcp.source import Source


def test_action_and_recipe_allowlists_are_advertised_and_still_enforced(config):
    async def run():
        server, _ = create_server(config)
        async with Client(server) as client:
            tools = {tool.name: tool.input_schema["properties"] for tool in (await client.list_tools()).tools}
            assert tools["gameplay_action"]["action"]["enum"] == sorted(ACTIONS)
            assert tools["capture_behavior_experiment"]["action"]["enum"] == sorted(ACTIONS)
            assert tools["create_regression_campaign"]["recipe"]["enum"] == [
                "observe_idle",
                "neutral_input",
                *SCENARIOS,
            ]
            assert tools["create_patch_verification"]["recipe"]["enum"] == ["observe_idle", *SCENARIOS]
            # The hint is not the guard: the operation still answers with a typed refusal.
            refused = await client.call_tool("gameplay_action", {"action": "teleport"})
            assert refused.structured_content["success"] is False
            assert refused.structured_content["error"]["code"] != "internal_error"

    asyncio.run(run())


def test_commit_order_is_checked_without_an_empty_error(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Fixture")
    git(repo, "config", "user.email", "fixture@example.invalid")
    commits = []
    for index in range(2):
        (repo / "file.txt").write_text(f"revision {index}\n")
        git(repo, "add", ".")
        git(repo, "commit", "-m", f"Revision {index}")
        commits.append(git(repo, "rev-parse", "HEAD"))
    (tmp_path / "project").mkdir()
    (tmp_path / "game").mkdir()
    source = Source(
        Config(
            tmp_path / "project",
            Settings(
                game_root=str(tmp_path / "game"), coop_source_root=str(repo), coop_source_commit=commits[1]
            ),
        )
    )
    assert source.is_ancestor(commits[0], commits[1]) is True
    assert source.is_ancestor(commits[1], commits[0]) is False
    with pytest.raises(ToolFailure) as unknown:
        source.is_ancestor(commits[0], "0" * 40)
    assert unknown.value.code == "source_unavailable" and str(unknown.value)
    # A failing git command without stderr still explains itself.
    with pytest.raises(ToolFailure) as silent:
        source.git("merge-base", "--is-ancestor", commits[1], commits[0])
    assert "exited with status 1" in str(silent.value)


def test_commit_order_needs_a_checkout(tmp_path):
    (tmp_path / "project").mkdir()
    source = Source(Config(tmp_path / "project", Settings(game_root="..", coop_source_root="absent")))
    with pytest.raises(ToolFailure) as bundled:
        source.is_ancestor("0" * 40, "1" * 40)
    assert bundled.value.code == "source_checkout_required"
