"""Install PseudoCheck into a QwenPaw (CoPaw) agent workspace.

Idempotent; ``agent.json`` and ``skill.json`` are backed up first.

1. copies agent/AGENTS.md, SOUL.md, PROFILE.md and the pseudocode_compiler
   skill, and marks QwenPaw's first-run "who am I?" ritual as done, so the
   first student is not greeted with it;
2. registers ``python -m pseudocheck.mcp_server`` as a stdio MCP client,
   pointed at your pseudocode-translator checkout;
3. disables every built-in tool except ``get_current_time`` (no shell, file,
   browser or screenshot access for chat users) and every other skill;
4. QQ: reconnect forever; with ``--qq-app-id`` and the ``QQ_BOT_SECRET``
   environment variable, also fills in and enables the channel;
5. model (bring your own key): with ``MOONSHOT_API_KEY`` set, stores it for
   the built-in ``kimi-cn`` provider, adds the model and makes it this
   agent's and the global active model.

Run it with the Python that has QwenPaw installed, while QwenPaw is stopped::

    python deploy/configure_qwenpaw.py --workspace ~/.qwenpaw/workspaces/default \\
        --compiler-root ../pseudocode-translator --qq-app-id 1234567890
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
PROMPT_FILES = ("AGENTS.md", "SOUL.md", "PROFILE.md")
KEEP_TOOLS = {"get_current_time"}
KEEP_SKILLS = {"pseudocode_compiler"}
MCP_CLIENT = "pseudocheck"
QQ_SETTINGS = {
    "enabled": True,
    "filter_tool_messages": True,  # students see the answer, not tool traffic
    "filter_thinking": True,
    "markdown_enabled": False,     # QQ bots usually may not send raw Markdown
    "max_reconnect_attempts": -1,
    "ack_message": "⏳ Processing...",
}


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
    parser.add_argument("--qq-app-id", help="QQ bot AppID; the secret comes from QQ_BOT_SECRET")
    parser.add_argument("--provider", default="kimi-cn")
    parser.add_argument("--model", default="kimi-k3.1-pro")
    parser.add_argument("--model-name", default="Kimi K3.1 Pro")
    args = parser.parse_args(argv)

    workspace = args.workspace.expanduser().resolve()
    compiler_root = args.compiler_root.expanduser().resolve()
    if not (workspace / "agent.json").is_file():
        parser.error(f"{workspace / 'agent.json'} not found - run `qwenpaw init` first")
    if not (compiler_root / "compiler.py").is_file():
        parser.error(f"{compiler_root} is not a pseudocode-translator checkout")
    qq_secret = os.environ.get("QQ_BOT_SECRET", "").strip()
    if bool(args.qq_app_id) != bool(qq_secret):
        parser.error("--qq-app-id and the QQ_BOT_SECRET environment variable go together")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    copy_prompts(workspace)
    todo = configure_agent(workspace / "agent.json", stamp, args, compiler_root, qq_secret)
    configure_skills(workspace / "skill.json", stamp)

    api_key = os.environ.get("MOONSHOT_API_KEY", "").strip()
    if api_key:
        asyncio.run(configure_provider(api_key, args.provider, args.model, args.model_name))
        set_agent_model(workspace / "agent.json", args.provider, args.model)
    else:
        todo.append("choose a model: set MOONSHOT_API_KEY and run this again, "
                    "or pick a provider/model in the web console")

    print("done - start (or restart) QwenPaw to apply")
    for item in todo:
        print(f"  still to do: {item}")
    return 0


def copy_prompts(workspace: Path) -> None:
    for name in PROMPT_FILES:
        shutil.copyfile(PROMPTS / name, workspace / name)
    skill_dir = workspace / "skills" / "pseudocode_compiler"
    skill_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROMPTS / "skills" / "pseudocode_compiler" / "SKILL.md",
                    skill_dir / "SKILL.md")
    # A fresh workspace has BOOTSTRAP.md; without this flag the agent opens
    # its first conversation with "I just came online. Who am I?".
    (workspace / ".bootstrap_completed").touch()
    print(f"prompts copied to {workspace}")


def configure_agent(path: Path, stamp: str, args, compiler_root: Path,
                    qq_secret: str) -> list[str]:
    """Update agent.json; return what the deployer still has to do."""
    config = _load(path)
    _backup(path, stamp)
    todo = []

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

    channels = config.setdefault("channels", {})
    qq = channels.setdefault("qq", {})
    qq["max_reconnect_attempts"] = -1
    if args.qq_app_id:
        qq.update(QQ_SETTINGS, app_id=args.qq_app_id, client_secret=qq_secret)
        print(f"qq channel: enabled for AppID {args.qq_app_id}")
    elif qq.get("enabled") and qq.get("app_id") and qq.get("client_secret"):
        print("qq channel: already configured, kept")
    else:
        todo.append("connect QQ: run this again with --qq-app-id and QQ_BOT_SECRET "
                    "(from https://q.qq.com)")
    _save(path, config)
    return todo


def set_agent_model(path: Path, provider: str, model: str) -> None:
    config = _load(path)
    config["active_model"] = {"provider_id": provider, "model": model}
    _save(path, config)
    print(f"agent model: {provider}/{model}")


def configure_skills(path: Path, stamp: str) -> None:
    """Only pseudocode_compiler on.  QwenPaw registers skills it finds in the
    workspace as *disabled*, so a missing entry is added already enabled;
    QwenPaw keeps that flag and fills in the metadata when it starts."""
    if not path.is_file():
        print("skill.json not found: enable pseudocode_compiler in the web console")
        return
    data = _load(path)
    _backup(path, stamp)
    skills = data.setdefault("skills", {})
    for name, entry in skills.items():
        if isinstance(entry, dict):
            entry["enabled"] = name in KEEP_SKILLS
    for name in KEEP_SKILLS - set(skills):
        skills[name] = {"enabled": True, "channels": ["all"], "source": "customized"}
    _save(path, data)
    print("skills: only pseudocode_compiler enabled")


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
