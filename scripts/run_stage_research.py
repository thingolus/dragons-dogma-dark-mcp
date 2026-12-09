"""Run the StageResearch Ghidra export against the existing analyzed database.

Read-only analysis; writes private/format-research/stage_exe_research.json.
Usage: .venv/Scripts/python.exe scripts/run_stage_research.py [--script StageResearch.java]
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ddda_mcp.artifacts import Artifacts  # noqa: E402
from ddda_mcp.binary import Binary  # noqa: E402
from ddda_mcp.build import Builds, ghidra_command, run_process  # noqa: E402
from ddda_mcp.config import GAME_SHA256, Config  # noqa: E402
from ddda_mcp.source import Source  # noqa: E402


async def main(script: str, extra: list[str]):
    config = Config.load(ROOT)
    config.require_development()
    source = Source(config)
    inventory = Binary(config).inventory()
    assert inventory["sha256"] == GAME_SHA256, "Unsupported executable"
    settings = config.settings
    home = (ROOT / settings.ghidra_home).resolve()
    projects = (ROOT / settings.ghidra_project_dir).resolve()
    if not (projects / (settings.ghidra_project_name + ".gpr")).exists():
        raise RuntimeError("No analyzed Ghidra project; run scripts/prepare_ghidra.py --analyze first")
    folder = ROOT / "private/format-research"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / (Path(script).stem.lower() + ".json")
    java = Builds(config, source, Artifacts(config)).executable(settings.java, "java", "jdk21/**/java.exe")
    args = ghidra_command(home, java, folder) + [
        str(projects),
        settings.ghidra_project_name,
        "-process",
        "DDDA.exe",
        "-noanalysis",
        "-scriptPath",
        str(ROOT / "scripts/ghidra"),
        "-postScript",
        script,
        GAME_SHA256,
        str(output),
        *extra,
        "-max-cpu",
        "2",
    ]
    result = await run_process(args, folder, folder / (Path(script).stem.lower() + ".log"), 1800)
    if result["exit_code"] != 0 or not output.exists():
        print(result["log_tail"][-4000:])
        raise RuntimeError(f"ghidra exited {result['exit_code']}")
    data = json.loads(output.read_text(encoding="utf-8"))
    print(json.dumps({k: v for k, v in data.items() if not isinstance(v, list)}, indent=2))
    print(f"wrote {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", default="StageResearch.java")
    parser.add_argument("extra", nargs="*")
    args = parser.parse_args()
    asyncio.run(main(args.script, args.extra))
