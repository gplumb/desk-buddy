"""Tests for the Windows Chat and Cowork helper (tools/win/appwatch.py). They use made-up windows, so
they need neither the Claude app nor Windows.
"""
import json, os, sys, tempfile, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, "tools"), os.path.join(ROOT, "tools", "win")]
import appwatch
from appwatch import Node


def window(title, *children, tabs=()):
    return Node("", "", [Node("", "", [Node("tab", t) for t in tabs]), Node("page", title, list(children))])


class Report(unittest.TestCase):
    def test_a_reply_in_progress(self):
        s = appwatch.snapshot([window("Plans - Claude", Node("button", "Stop response"), Node("status", "Claude is responding"), tabs=["Claude", "Code"])])
        self.assertEqual(s["pages"], {"Plans - Claude": {"buttons": ["Stop response"], "statuses": ["Claude is responding"], "markers": []}})
        self.assertEqual((s["account"], s["tabs"]), ("personal", ["Claude", "Code"]))

    def test_status_text_can_be_inside(self):
        s = appwatch.snapshot([window("Plans - Claude", Node("status", "", [Node("", "", [Node("text", "Claude is"), Node("text", "thinking")])]))])
        self.assertEqual(s["pages"]["Plans - Claude"]["statuses"], ["Claude is thinking"])

    def test_claude_code_pages_only_give_tabs_and_usage(self):
        s = appwatch.snapshot([window("Fix it - Claude Code", Node("button", "Allow once"), Node("row", "Tests Awaiting input"), Node("tab", "Claude, awaiting your input"),
                                      Node("button", "Usage: 2% of 5-hour limit, Resets at 3:10 PM"))])
        self.assertEqual((s["pages"], s["sidebar"]), ({}, []))
        self.assertEqual(s["tabs"], ["Claude, awaiting your input"])
        self.assertEqual(s["labels"], ["Usage: 2% of 5-hour limit, Resets at 3:10 PM"])

    def test_messages_are_never_sent(self):
        words = ["SECRET needs approval", "SECRET", "still waiting for SECRET, running costs and usage", "SECRET Awaiting answer"]
        inside = [Node(k, w) for w in words for k in ("text", "row", "")]
        s = appwatch.snapshot([window("Plans - Claude", Node("message", "SECRET is working", [Node("", "", inside), Node("button", "Allow once")]))])
        self.assertNotIn("SECRET", json.dumps(s))
        self.assertEqual(s["pages"]["Plans - Claude"]["buttons"], ["Allow once"])         # its buttons still count

    def test_bits_of_messages_outside_them_are_never_sent(self):
        # all seen in the real app: a reply's loose text, what a tool is doing, and buttons that quote messages
        loose = [Node("text", "SECRET needs approval"), Node("text", "still waiting for SECRET, sorry"),
                 Node("button", "Show message actions for Claude responded: SECRET and working"), Node("button", "SECRET running"),
                 Node("button", "Allow SECRET to be read from this very long command"), Node("button", "Usage of SECRET"),
                 Node("status", "Searching web SECRET"), Node("status", "", [Node("text", "SECRET running")])]
        s = appwatch.snapshot([window("Plans - Claude", *loose)])
        self.assertNotIn("SECRET", json.dumps(s))
        self.assertEqual((s["sidebar"], s["labels"]), ([], []))

    def test_what_you_type_is_not_a_status(self):
        s = appwatch.snapshot([window("Plans - Claude", Node("message", "", [Node("text", "waiting for approval")]))])
        self.assertEqual(s["pages"]["Plans - Claude"]["markers"], [])

    def test_waiting_for_you(self):
        s = appwatch.snapshot([window("Plans - Claude", Node("text", "Asking a question"), Node("button", "Allow once"), Node("button", "Always allow"), Node("button", "Copy"))])
        self.assertEqual(s["pages"]["Plans - Claude"], {"buttons": ["Allow once", "Always allow"], "statuses": [], "markers": ["Asking a question"]})

    def test_a_question_shown_as_a_status(self):
        s = appwatch.snapshot([window("Plans - Claude", Node("message", "", [Node("status", "Asking a question")]))])
        self.assertEqual(s["pages"]["Plans - Claude"]["markers"], ["Asking a question"])

    def test_carrying_on_after_your_answer(self):
        for said, want in (("Answer sent. Claude is responding.", ["Claude is responding"]), ("Answer sent. SECRET", [])):
            s = appwatch.snapshot([window("Plans - Claude", Node("status", said))])
            self.assertEqual(s["pages"]["Plans - Claude"]["statuses"], want)

    def test_open_files_are_not_section_tabs(self):
        s = appwatch.snapshot([window("Plans - Claude", tabs=["Claude, awaiting your input", "Code", "SECRET.txt", "Claude SECRET.md"])])
        self.assertEqual(s["tabs"], ["Claude, awaiting your input", "Code"])

    def test_sidebar_badges(self):
        s = appwatch.snapshot([window("Plans - Claude", Node("row", "Quarterly deck Awaiting answer"), Node("row", "Trip Running"), Node("row", "Running shoes"))])
        self.assertEqual(s["sidebar"], [{"row": "Quarterly deck", "status": "Awaiting answer"}, {"row": "Trip", "status": "Running"}])


class StuckLabels(unittest.TestCase):
    def test_live_while_things_change(self):
        c, a, b = appwatch.Changes(), [Node("text", "1 token")], [Node("text", "2 tokens")]
        self.assertTrue(c.live(a, 1000))
        self.assertTrue(c.live(a, 1000 + appwatch.LIVE - 1))
        self.assertFalse(c.live(a, 1000 + appwatch.LIVE))
        self.assertTrue(c.live(b, 1000 + appwatch.LIVE + 1))


class HowOften(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="deskbuddy-pace-"); self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "config.json")
        self.pace, self.n = appwatch.Pace(self.path), 0

    def write(self, text):
        with open(self.path, "w") as f: f.write(text)
        self.n += 1; os.utime(self.path, (self.n, self.n))

    def test_default_and_changes_without_a_restart(self):
        self.assertEqual(self.pace.wait(0.05), 2)
        self.write('{"app_scan_seconds": 10}'); self.assertEqual(self.pace.wait(0.05), 10)
        self.write('{}'); self.assertEqual(self.pace.wait(0.05), 2)

    def test_values_that_make_no_sense(self):
        for v, want in (("0", 1), ("-3", 1), ("0.2", 1), ('"5"', 2), ("true", 2), ("null", 2), ("NaN", 2), ("Infinity", 2), ("[1]", 2)):
            self.write('{"app_scan_seconds": %s}' % v)
            self.assertEqual(self.pace.wait(0), want, v)

    def test_a_half_saved_file_keeps_the_last_setting(self):
        self.write('{"app_scan_seconds": 7}'); self.assertEqual(self.pace.wait(0), 7)
        self.write('{"app_scan'); self.assertEqual(self.pace.wait(0), 7)

    def test_slow_scans_wait_longer(self):
        self.assertEqual(self.pace.wait(0.1), 2)
        self.assertEqual(self.pace.wait(0.5), 10)


if __name__ == "__main__":
    unittest.main()
