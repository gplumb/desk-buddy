"""Tests for the Claude Code hook installer. They only touch temporary folders:

    python -m unittest discover -s tests -p test_install_hooks.py
"""
import contextlib, io, json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import install_hooks

THEIRS = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo caf\u00e9"}]}


class InstallHooks(unittest.TestCase):
    windows = True

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="deskbuddy-hooks-")
        self.addCleanup(tmp.cleanup)
        self.config, self.runtime = os.path.join(tmp.name, "claude"), os.path.join(tmp.name, "runtime")
        self.path = os.path.join(self.config, "settings.json")
        for p in (mock.patch.object(install_hooks.platform_os, "IS_WIN", self.windows),
                  mock.patch.object(install_hooks, "RUNTIME", self.runtime)):
            p.start(); self.addCleanup(p.stop)

    def run_it(self, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["install_hooks.py", "--config-dir", self.config, *args]), contextlib.redirect_stdout(out):
            install_hooks.main()
        return out.getvalue()

    def write(self, settings, encoding="utf-8"):
        os.makedirs(self.config, exist_ok=True)
        with open(self.path, "w", encoding=encoding) as f:
            json.dump(settings, f, ensure_ascii=False)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def test_new_install_covers_every_event(self):
        self.run_it()
        hooks = self.read()["hooks"]
        self.assertEqual(set(hooks), set(install_hooks.EVENTS))
        for event, groups in hooks.items():
            self.assertEqual(groups[0].get("matcher"), install_hooks.EVENTS[event])
            self.assertTrue(groups[0]["hooks"][0]["async"])

    def test_a_second_run_changes_nothing(self):
        self.run_it()
        first = self.read()
        self.assertIn("Nothing to change", self.run_it())
        self.assertEqual(self.read(), first)

    def test_uninstall_leaves_only_what_was_there_before(self):
        before = {"model": "opus", "hooks": {"PreToolUse": [THEIRS]}}
        self.write(before)
        self.run_it()
        self.assertEqual(self.read()["hooks"]["PreToolUse"][0], THEIRS)
        self.assertEqual(len(self.read()["hooks"]["PreToolUse"]), 2)
        self.run_it("--uninstall")
        self.assertEqual(self.read(), before)

    def test_someone_elses_status_line_is_left_alone(self):
        line = {"type": "command", "command": "my-status-line"}
        self.write({"statusLine": line})
        self.run_it()
        self.assertEqual(self.read()["statusLine"], line)
        self.run_it("--uninstall")
        self.assertEqual(self.read()["statusLine"], line)

    def test_accents_survive_and_a_byte_order_mark_is_fine(self):
        self.write({"note": "caf\u00e9 \u65e5\u672c"}, encoding="utf-8-sig")
        self.run_it()
        self.assertEqual(self.read()["note"], "caf\u00e9 \u65e5\u672c")

    def test_backs_up_first(self):
        self.write({"model": "opus"})
        self.run_it()
        backup = [f for f in os.listdir(self.config) if ".bak-" in f]
        self.assertEqual(len(backup), 1)
        with open(os.path.join(self.config, backup[0]), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"model": "opus"})

    def test_the_command(self):
        self.run_it()
        hook = self.read()["hooks"]["Stop"][0]["hooks"][0]
        self.assertEqual(hook["command"], "cmd.exe")
        self.assertEqual(hook["args"][-4:], ["&", "exit", "/b", "0"])
        self.assertFalse([a for a in hook["args"] if " " in a or '"' in a])       # nothing that needs quoting
        self.assertNotIn("statusLine", self.read())


class InstallHooksMac(InstallHooks):
    windows = False

    def test_the_command(self):
        self.run_it()
        hook = self.read()["hooks"]["Stop"][0]["hooks"][0]
        self.assertEqual(hook["command"], install_hooks.HOOK_CMD)
        self.assertNotIn("args", hook)
        script = os.path.join(self.runtime, "statusline.sh")
        self.assertEqual(self.read()["statusLine"], {"type": "command", "command": script})
        self.assertTrue(os.path.isfile(script))
        self.run_it("--uninstall")
        self.assertNotIn("statusLine", self.read())


if __name__ == "__main__":
    unittest.main()
