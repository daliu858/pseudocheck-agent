"""Install PseudoCheck into a QwenPaw (CoPaw) agent workspace.

Idempotent; ``agent.json`` and ``skill.json`` are backed up first.

1. copies agent/AGENTS.md, agent/SOUL.md and the pseudocode_compiler skill;
2. registers ``python -m pseudocheck.mcp_server`` as a stdio MCP client,
   pointed at your pseudocode-translator checkout;
3. disables every built-in tool except ``get_current_time`` (no shell, file,
   browser or screenshot access for chat users) and every other skill;
4. makes the QQ channel reconnect forever;
5. if ``MOONSHOT_API_KEY`` is set (bring your own key): stores it for the
   built-in ``kimi-cn`` provider, adds the model and makes it this agent's
   and the global active model.

Run it with the Python that has QwenPaw installed, while QwenPaw is stopped::

    python deploy/configure_qwenpaw.py --workspace ~/.qwenpaw/workspaces/default \\
        --compiler-root ../pseudocode-translator
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import time

REPO_ROOT = Path(__file__).resolve().parent.parent
PROMPTS = REPO_ROOT / "agent"
KEEP_TOOLS = {"get_current_time"}
KEEP_SKILLS = {"pseudocode_compiler"}
MCP_CLIENT = "pseudocheck"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--workspace", required=True, type=Path,
                        help="QwenPaw agent workspace (the folder with agent.json)")
    parser.add_argument("--compiler-root", type=Path,
                        default=os.environ.get("PSEUDOCODE_COMPILER_ROOT")
                        or REPO_ROOT.parent / "pseudocode-translator",
                        help="pseudocode-translator checkout (default: sibling folder)")
    parser.add_argument("--python", default=sys.executable,
                        help="Python that runs the MCP server (needs the mcp package)")
    parser.add_argument("--provider", default="kimi-cn")
    parser.add_argument("--model", default="kimi-k3.1-pro")
    parser.add_argument("--model-name", default="Kimi K3.1 Pro")
    args = parser.parse_args(argv)

    workspace = args.workspace.expanduser().resolve()
    compiler_root = args.compiler_root.expanduser().resolve()
    if not (workspace / "agent.json").is_file():
        parser.error(f"{workspace / 'agent.json'} not found")
    if not (compiler_root / "compiler.py").is_file():
        parser.error(f"{compiler_root} is not a pseudocode-translator checkout")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    copy_prompts(workspace)
    configure_agent(workspace / "agent.json", stamp, args, compiler_root)
    configure_skills(workspace / "skill.json", stamp)

    api_key = os.environ.get("MOONSHOT_API_KEY", "").strip()
    if api_key:
        asyncio.run(configure_provider(api_key, args.provider, args.model, args.model_name))
    else:
        print("MOONSHOT_API_KEY not set: provider and model left unchanged")
    print("done - restart QwenPaw to apply")
    return 0


def copy_prompts(workspace: Path) -> None:
    for name in ("AGENTS.md", "SOUL.md"):
        shutil.copyfile(PROMPTS / name, workspace / name)
    skill_dir = workspace / "skills" / "pseudocode_compiler"
    skill_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROMPTS / "skills" / "pseudocode_compiler" / "SKILL.md",
                    skill_dir / "SKILL.md")
    print(f"prompts copied to {workspace}")


def configure_agent(path: Path, stamp: str, args, compiler_root: Path) -> None:
    config = _load(path)
    _backup(path, stamp)

    tools = config.setdefault("tools", {}).setdefault("builtin_tools", {})
    disabled = [name for name, tool in tools.items()
                if isinstance(tool, dict) and tool.get("enabled") and name not in KEEP_TOOLS]
    for name in disabled:
        tools[name]["enabled"] = False
    print(f"built-in tools disabled: {', '.join(disabled) or '(none)'}")

    mcp = config.get("mcp") or {}
    clients = mcp.get("clients") or {}
    clients[MCP_CLIENT] = {
        "name": MCP_CLIENT,
        "description": "CAIE pseudocode compiler with bounded execution",
        "enabled": True,
        "transport": "stdio",
        "url": "",
        "headers": {},
        "command": str(Path(args.python).resolve()),
        "args": ["-m", "pseudocheck.mcp_server"],
        "env": {"PSEUDOCODE_COMPILER_ROOT": str(compiler_root), "PYTHONIOENCODING": "utf-8"},
        "cwd": str(REPO_ROOT),
    }
    config["mcp"] = {**mcp, "clients": clients}
    print(f"MCP client '{MCP_CLIENT}': {REPO_ROOT} (compiler: {compiler_root})")

    qq = (config.get("channels") or {}).get("qq")
    if isinstance(qq, dict):
        qq["max_reconnect_attempts"] = -1
        print("qq channel: reconnect forever")

    config["active_model"] = {"provider_id": args.provider, "model": args.model}
    print(f"agent model: {args.provider}/{args.model}")
    _save(path, config)


def configure_skills(path: Path, stamp: str) -> None:
    if not path.is_file():
        print("skill.json not found: enable pseudocode_compiler in the console")
        return
    data = _load(path)
    _backup(path, stamp)
    skills = data.get("skills", {})
    for name, entry in skills.items():
        if isinstance(entry, dict):
            entry["enabled"] = name in KEEP_SKILLS
    _save(path, data)
    missing = sorted(KEEP_SKILLS - set(skills))
    print("skills: only pseudocode_compiler enabled"
          + (f" (not registered yet: {missing})" if missing else ""))


async def configure_provider(api_key: str, provider_id: str, model: str, model_name: str) -> None:
    from qwenpaw.providers.provider import ModelInfo
    from qwenpaw.providers.provider_manager import ProviderManager

    manager = ProviderManager.get_instance()
    if not manager.update_provider(provider_id, {"api_key": api_key}):
        raise SystemExit(f"provider {provider_id!r} not found")
    if not manager.get_provider(provider_id).has_model(model):
        await manager.add_model_to_provider(provider_id, ModelInfo(
            id=model, name=model_name, supports_multimodal=True,
            supports_image=True, supports_video=False, probe_source="documentation"))
    await manager.activate_model(provider_id, model)
    print(f"provider {provider_id}: key stored (encrypted), active model {model}")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _backup(path: Path, stamp: str) -> None:
    shutil.copyfile(path, path.with_name(f"{path.name}.bak-{stamp}"))


if __name__ == "__main__":
    raise SystemExit(main())
