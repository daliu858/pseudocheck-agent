"""Tests for deploy/configure_qwenpaw.py on a fake QwenPaw workspace.

No QwenPaw needed: without MOONSHOT_API_KEY the script never imports it.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

_SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "configure_qwenpaw.py"
_spec = importlib.util.spec_from_file_location("configure_qwenpaw", _SCRIPT)
configure = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(configure)


class ConfigureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "BOOTSTRAP.md").write_text("first-run ritual", encoding="utf-8")
        self._write("agent.json", {
            "channels": {"qq": {"enabled": False, "app_id": "", "client_secret": ""}},
            "tools": {"builtin_tools": {
                "execute_shell_command": {"enabled": True},
                "get_current_time": {"enabled": True},
            }},
        })
        # A fresh `qwenpaw init` workspace: builtin skills, no pseudocode_compiler entry.
        self._write("skill.json", {"skills": {"docx": {"enabled": True}}})
        self.compiler = root / "pseudocode-translator"
        self.compiler.mkdir()
        (self.compiler / "compiler.py").write_text("", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, data):
        (self.workspace / name).write_text(json.dumps(data), encoding="utf-8")

    def _read(self, name):
        return json.loads((self.workspace / name).read_text(encoding="utf-8"))

    def run_script(self, *extra, env=None):
        environment = {"MOONSHOT_API_KEY": "", "QQ_BOT_SECRET": "", **(env or {})}
        output = io.StringIO()
        with mock.patch.dict(os.environ, environment), redirect_stdout(output):
            code = configure.main(["--workspace", str(self.workspace),
                                   "--compiler-root", str(self.compiler), *extra])
        return code, output.getvalue()

    def test_fresh_workspace_is_locked_down_and_ready(self):
        code, output = self.run_script()
        self.assertEqual(code, 0)
        agent = self._read("agent.json")
        tools = agent["tools"]["builtin_tools"]
        self.assertFalse(tools["execute_shell_command"]["enabled"])
        self.assertTrue(tools["get_current_time"]["enabled"])
        client = agent["mcp"]["clients"]["pseudocheck"]
        self.assertEqual(client["args"], ["-m", "pseudocheck.mcp_server"])
        self.assertEqual(client["env"]["PSEUDOCODE_COMPILER_ROOT"], str(self.compiler.resolve()))
        # QwenPaw would register the copied skill as disabled; it must start enabled.
        skills = self._read("skill.json")["skills"]
        self.assertTrue(skills["pseudocode_compiler"]["enabled"])
        self.assertFalse(skills["docx"]["enabled"])
        # The first student must not get QwenPaw's "who am I?" ritual.
        self.assertTrue((self.workspace / ".bootstrap_completed").exists())
        for name in ("AGENTS.md", "SOUL.md", "PROFILE.md"):
            self.assertTrue((self.workspace / name).exists(), name)

    def test_without_a_key_the_model_is_not_switched_and_todos_are_listed(self):
        _, output = self.run_script()
        self.assertNotIn("active_model", self._read("agent.json"))
        self.assertIn("still to do: choose a model", output)
        self.assertIn("still to do: connect QQ", output)

    def test_qq_channel_is_filled_in_from_app_id_and_secret_env(self):
        _, output = self.run_script("--qq-app-id", "123456", env={"QQ_BOT_SECRET": "s3cret"})
        qq = self._read("agent.json")["channels"]["qq"]
        self.assertTrue(qq["enabled"])
        self.assertEqual((qq["app_id"], qq["client_secret"]), ("123456", "s3cret"))
        self.assertFalse(qq["markdown_enabled"])
        self.assertEqual(qq["max_reconnect_attempts"], -1)
        self.assertNotIn("s3cret", output)  # the secret is never printed

    def test_app_id_without_secret_is_refused(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), \
                mock.patch("sys.stderr", io.StringIO()):
            self.run_script("--qq-app-id", "123456")

    def test_running_twice_is_harmless(self):
        self.run_script()
        self.run_script()
        self.assertTrue(self._read("skill.json")["skills"]["pseudocode_compiler"]["enabled"])


if __name__ == "__main__":
    unittest.main()
