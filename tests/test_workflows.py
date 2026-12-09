import asyncio
import json
import re
from collections import Counter
from pathlib import Path

from mcp import Client

from ddda_mcp.server import Envelope, create_server
from ddda_mcp.workflows import CATALOG_URI, PROMPT_NAMES, WORKFLOWS, prompt_texts

README = Path(__file__).resolve().parents[1] / "README.md"


def registered_tools(config):
    server, _ = create_server(config)
    return {tool.name for tool in asyncio.run(server.list_tools())}


def test_every_registered_tool_belongs_to_exactly_one_workflow(config):
    grouped = Counter(name for workflow in WORKFLOWS for name in workflow.tools)
    assert [name for name, count in grouped.items() if count > 1] == []
    assert set(grouped) == registered_tools(config)
    assert len({workflow.key for workflow in WORKFLOWS}) == len(WORKFLOWS)


def test_readme_tool_table_matches_workflow_registry():
    rows = {}
    for line in README.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 2 and "`" in cells[1]:
            rows[cells[0]] = set(re.findall(r"`([a-z_]+)`", cells[1]))
    expected = {workflow.label: set(workflow.tools) for workflow in WORKFLOWS}
    assert rows == expected


def test_prompts_reference_only_registered_tools(config):
    _, app = create_server(config)
    tools = registered_tools(config)
    builders = prompt_texts(app)
    assert tuple(builders) == PROMPT_NAMES
    for name, builder in builders.items():
        text = builder(**{key: "x" for key in builder.__code__.co_varnames[: builder.__code__.co_argcount]})
        referenced = set(re.findall(r"`([a-z_]+)`", text))
        assert referenced, name
        assert referenced <= tools, (name, referenced - tools)
        assert "Active profile: read_only" in text


def test_prompt_arguments_are_bounded_and_normalized(config):
    _, app = create_server(config)
    text = prompt_texts(app)["investigate_game_function"]("pawn\n" + "x" * 5000)
    assert "\npawn" not in text
    assert "x" * 201 not in text
    blank = prompt_texts(app)["start_here"]("   ")
    assert "ask the user" in blank


def test_real_client_lists_prompts_and_reads_catalog(config):
    async def run():
        server, _ = create_server(config)
        async with Client(server) as client:
            prompts = await client.list_prompts()
            assert {prompt.name for prompt in prompts.prompts} == set(PROMPT_NAMES)
            assert all(prompt.description for prompt in prompts.prompts)
            result = await client.get_prompt("investigate_game_function", {"target": "pawn_movement_consume"})
            text = result.messages[0].content.text
            assert "`lookup_symbol`" in text and "pawn_movement_consume" in text
            recovery = await client.get_prompt("recover_interrupted_state")
            assert "recovery marker" in recovery.messages[0].content.text
            resource = await client.read_resource(CATALOG_URI)
            document = json.loads(resource.contents[0].text)
            Envelope.model_validate(document)
            data = document["data"]
            assert data["tool_count"] == 119
            assert data["unassigned_tools"] == []
            assert data["profile"] == "read_only"
            flat = {tool["name"]: tool for workflow in data["workflows"] for tool in workflow["tools"]}
            assert flat["project_status"]["read_only"] is True
            assert flat["apply_deployment"]["destructive"] is True
            assert sorted(data["prompts"]) == sorted(PROMPT_NAMES)

    asyncio.run(run())


def test_unencodable_results_return_structured_errors(config):
    async def run():
        _, app = create_server(config)
        for value in (float("nan"), float("inf"), Path("private"), b"raw"):
            result = await app.invoke("encoding_fixture", lambda value=value: {"value": value})
            assert result.is_error
            document = json.loads(result.content[0].text)
            assert document == result.structured_content
            Envelope.model_validate(document)
            assert document["error"]["code"] == "result_encoding_failed"
            assert "private" not in document["error"]["message"]

    asyncio.run(run())
