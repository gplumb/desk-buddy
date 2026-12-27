"""Tests for the bridge's mood rules, heartbeat and saved state.

Run with the bridge's own Python (it has pyserial):
    ~/.desk-buddy/venv/bin/python -m unittest discover -s tests -v
Nothing here touches the real board, speakers or ~/.desk-buddy: the bridge is pointed at a temp
folder and given fake device / focus / sound objects.
"""
import atexit, importlib.util, json, logging, os, struct, sys, tempfile, time, unittest
from unittest import mock

_home = tempfile.TemporaryDirectory(prefix="deskbuddy-test-")
HOME = _home.name
atexit.register(lambda: (logging.shutdown(), _home.cleanup()))      # Windows won't delete bridge.log while it's open
os.environ["DESKBUDDY_HOME"] = HOME
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))      # for platform_os
_spec = importlib.util.spec_from_file_location(
    "buddy_bridge", os.path.join(os.path.dirname(__file__), "..", "tools", "buddy_bridge.py"))
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)

# a fixed moment at local noon, so "night" never kicks in by accident
NOON = time.mktime(time.struct_time((2026, 11, 11, 12, 0, 0, 0, 0, -1)))


class FakeDevice:
    connected = True
    def __init__(self): self.sent = []
    def send(self, cmd, quiet=False): self.sent.append(cmd); return True


class FakeFocus:
    front, code_session = False, None


class FakeSounds:
    def __init__(self): self.played = []
    def settings(self): return {}
    def play(self, moment, force=False): self.played.append(moment); return True
    def play_gag(self, event, force=False): self.played.append(event); return True


class Clock:
    """Stands in for time.time() inside the bridge."""
    def __init__(self, t): self.t = t
    def __call__(self): return self.t
    def advance(self, s): self.t += s


class BridgeTest(unittest.TestCase):
    def setUp(self):
        for f in os.listdir(HOME):
            if not f.startswith("bridge.log"):             # the bridge has it open, so Windows won't delete it
                os.remove(os.path.join(HOME, f))
        self.clock = Clock(NOON)
        p = mock.patch.object(bridge.time, "time", self.clock)
        p.start(); self.addCleanup(p.stop)
        self.b = self.make()

    def make(self):
        return bridge.Buddy(dev=FakeDevice(), focus=FakeFocus(), sounds=FakeSounds(), start=False)

    def hook(self, ev, sid, **extra):
        self.b.hook({"hook_event_name": ev, "session_id": sid, "cwd": "/x", **extra})

    def mood(self):
        return self.b.mood()


class MoodRules(BridgeTest):
    def test_idle_with_nothing_going_on(self):
        self.assertEqual(self.mood(), "idle")

    def test_working_after_a_prompt(self):
        self.hook("UserPromptSubmit", "a")
        self.assertEqual(self.mood(), "working")

    def test_needs_you_beats_working(self):
        self.hook("UserPromptSubmit", "a")
        self.hook("UserPromptSubmit", "b")
        self.hook("PermissionRequest", "b")
        self.assertEqual(self.mood(), "alert")
        c = self.b.counts_locked(self.clock())
        self.assertEqual((c["working"], c["alert"]), (1, 1))

    def test_question_tool_counts_as_needs_you(self):
        self.hook("PreToolUse", "a", tool_name="AskUserQuestion")
        self.assertEqual(self.mood(), "alert")

    def test_answering_goes_back_to_work(self):
        self.hook("PermissionRequest", "a")
        self.hook("PostToolUse", "a")
        self.assertEqual(self.mood(), "working")

    def test_finish_while_others_busy_is_a_short_celebration(self):
        self.hook("UserPromptSubmit", "a")
        self.hook("UserPromptSubmit", "b")
        self.hook("Stop", "b")
        self.assertEqual(self.mood(), "done")
        self.clock.advance(bridge.CELEBRATE_SECS + 0.1)
        self.assertEqual(self.mood(), "working")

    def test_finish_when_quiet_celebrates_longer_then_waits_to_be_seen(self):
        self.hook("UserPromptSubmit", "a")
        self.hook("Stop", "a")
        self.clock.advance(bridge.CELEBRATE_SECS + 0.1)
        self.assertEqual(self.mood(), "done")
        self.clock.advance(bridge.DONE_SECS)
        self.assertEqual(self.mood(), "awake")                 # finished but you haven't looked
        self.assertEqual(self.b.counts_locked(self.clock())["unseen"], 1)

    def test_next_prompt_marks_result_seen(self):
        self.hook("UserPromptSubmit", "a")
        self.hook("Stop", "a")
        self.clock.advance(bridge.DONE_SECS + 1)
        self.hook("UserPromptSubmit", "a")
        self.assertEqual(self.b.counts_locked(self.clock())["unseen"], 0)

    def test_unseen_mark_expires(self):
        self.hook("UserPromptSubmit", "a")
        self.hook("Stop", "a")
        self.clock.advance(bridge.UNSEEN_SECS + 1)
        self.assertEqual(self.mood(), "idle")

    def test_silent_working_session_goes_stale(self):
        self.hook("UserPromptSubmit", "a")
        self.clock.advance(bridge.STALE["working"] + 1)
        self.assertEqual(self.mood(), "idle")

    def test_session_end_forgets_it(self):
        self.hook("PermissionRequest", "a")
        self.hook("SessionEnd", "a")
        self.assertEqual(self.mood(), "idle")

    def test_failure_never_interrupts_needs_you(self):
        self.hook("PermissionRequest", "a")
        self.hook("PostToolUseFailure", "b")
        self.assertFalse(any(c.startswith("e oops") for c in self.b.dev.sent))

    def test_failure_while_working_plays_oops(self):
        self.hook("UserPromptSubmit", "a")
        self.hook("PostToolUseFailure", "a")
        self.assertIn("e oops", self.b.dev.sent)

    def test_tap_snoozes_needs_you_but_keeps_the_count(self):
        self.hook("PermissionRequest", "a")
        self.b.tapped()
        self.assertNotEqual(self.mood(), "alert")
        self.assertEqual(self.b.counts_locked(self.clock())["alert"], 1)
        self.clock.advance(bridge.TAP_SNOOZE + 1)
        self.assertEqual(self.mood(), "alert")

    def test_night(self):
        self.clock.t = NOON + 13 * 3600                         # 01:00
        self.assertEqual(self.mood(), "night")

    def test_night_is_midnight_to_eight(self):
        for hour, want in ((23, "idle"), (0, "night"), (7, "night"), (8, "idle")):
            self.clock.t = NOON + (hour - 12) % 24 * 3600 + 30 * 24 * 3600   # well after anything happened
            self.assertEqual(self.mood(), want, f"{hour}:00")

    def test_regular_sleep_for_a_few_minutes_before_night(self):
        self.clock.t = NOON + 13 * 3600                         # 01:00, busy
        self.hook("PermissionRequest", "a")
        self.assertEqual(self.mood(), "alert")
        self.hook("SessionEnd", "a")
        self.clock.advance(4 * 60)
        self.assertEqual(self.mood(), "idle")                   # just been up: plain sleep first
        self.clock.advance(2 * 60)
        self.assertEqual(self.mood(), "night")                  # then the blanket comes up


class MeetingPrep(BridgeTest):
    """While a meeting is coming up (or its alarm is ringing) the board is told "p 1", so a tap plays meeting prep."""
    def meeting_in(self, secs):
        with open(bridge.MEETINGS_FILE, "w") as f:
            json.dump([{"start": self.clock() + secs, "title": "standup"}], f)

    def prep_flags(self):
        return [c for c in self.b.dev.sent if c.startswith("p ")]

    def test_no_meeting_means_no_prep(self):
        self.b.update()
        self.assertEqual(self.prep_flags(), ["p 0"])

    def test_countdown_turns_prep_on_then_off_after_the_alarm(self):
        self.meeting_in(30 * 60)
        self.b.update()
        self.clock.advance(21 * 60); self.b.update()              # 9 minutes to go: countdown
        self.clock.advance(9 * 60 + 10); self.b.update()           # alarm ringing
        self.clock.advance(60); self.b.update()                    # alarm window over
        self.assertEqual(self.prep_flags(), ["p 0", "p 1", "p 0"])

    def test_resend_repeats_the_prep_flag(self):
        self.meeting_in(5 * 60)
        self.b.update(); self.b.dev.sent.clear()
        self.b.resend()
        self.assertIn("p 1", self.b.dev.sent)


class PlayOnRequest(BridgeTest):
    def test_named_gag_plays_and_mood_is_reasserted_after(self):
        self.assertTrue(self.b.play("Disco\n"))
        self.assertEqual(self.b.dev.sent[-1], "e tap_disco")
        self.assertGreater(self.b.resync_at, 0)

    def test_random_gag_is_left_to_the_board(self):
        self.b.play("tap")
        self.assertEqual(self.b.dev.sent[-1], "e tap")

    def test_startle_and_events_map_to_board_names(self):
        self.b.play("startle"); self.assertEqual(self.b.dev.sent[-1], "e tap_startle_night")
        self.b.play("hello"); self.assertEqual(self.b.dev.sent[-1], "e hello")

    def test_unknown_animation_sends_nothing(self):
        before = list(self.b.dev.sent)
        self.assertIsNone(self.b.play("e tap; rm -rf"))
        self.assertEqual(self.b.dev.sent, before)

    def test_playing_is_not_a_tap(self):
        self.hook("PermissionRequest", "a")
        self.b.play("tap")
        self.assertEqual(self.mood(), "alert")

    def test_no_board_reports_failure(self):
        self.b.dev.send = lambda cmd, quiet=False: False
        self.assertFalse(self.b.play("bomb"))

    def test_every_gag_has_a_name(self):
        for g in bridge.GAGS:
            self.assertEqual(bridge.ANIMATIONS[g], f"tap_{g}")


class RunNow:
    """Stands in for threading.Thread: runs straight away."""
    def __init__(self, target, args=(), daemon=None): self.target, self.args = target, args
    def start(self): self.target(*self.args)


class WorkClips(BridgeTest):
    """Clips that show what Claude is doing."""
    def setUp(self):
        super().setUp()
        every = [n for names in (*bridge.WORK_CLIPS.values(), *bridge.CLIP_SETS.values()) for n in names] + ["tests_pass"]
        for p in (mock.patch.object(bridge, "clip_names", lambda: every), mock.patch.object(bridge.threading, "Thread", RunNow),
                  mock.patch.object(bridge.Buddy, "send_clip", self.sending)):
            p.start(); self.addCleanup(p.stop)
        self.while_sending = None
        self.hook("UserPromptSubmit", "a")

    def sending(self, name, tap=False):
        if self.while_sending: self.while_sending()
        return True

    def played(self):
        """The kinds of clip played since last asked."""
        kinds = {n: k for k, names in bridge.WORK_CLIPS.items() for n in names}
        names = [c[2:] for c in self.b.dev.sent if c.startswith("e ")]
        self.b.dev.sent.clear()
        return [kinds.get(n, n) for n in names]

    def tool(self, name, ev="PostToolUse", **extra):
        self.hook(ev, "a", tool_name=name, **extra)

    def test_every_clip_named_has_a_script(self):
        clips = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "design", "clips")
        for names in bridge.WORK_CLIPS.values():
            for n in names: self.assertTrue(os.path.exists(os.path.join(clips, n + ".js")), n)

    def test_each_kind_of_work_has_its_clips(self):
        for tool, ev, extra, kind in (("Read", "PostToolUse", {}, "search"), ("Edit", "PostToolUse", {}, "edit"), ("Agent", "PreToolUse", {}, "agent"),
                                      ("EnterPlanMode", "PreToolUse", {}, "plan"),
                                      ("Bash", "PostToolUse", {"tool_input": {"command": "cd /x && grep -n foo bar"}}, "search")):
            self.clock.advance(5 * 60); self.hook("UserPromptSubmit", "a")
            self.tool(tool, ev, **extra)
            self.assertEqual(self.played(), [kind], tool)
        self.clock.advance(5 * 60); self.hook("UserPromptSubmit", "a")
        self.hook("SubagentStop", "a", agent_type="Explore")
        self.assertEqual(self.played(), ["agent_done"])

    def test_edits_wait_until_they_are_done_so_a_permission_prompt_is_not_held_up(self):
        self.tool("Edit", "PreToolUse")
        self.assertEqual(self.played(), [])

    def test_claude_codes_own_helpers_are_not_agents(self):
        self.hook("SubagentStop", "a", agent_type="")
        self.assertEqual(self.played(), [])

    def test_prompt_in_plan_mode(self):
        self.hook("UserPromptSubmit", "a", permission_mode="plan")
        self.assertEqual(self.played(), ["plan"])

    def test_not_too_often(self):
        self.tool("Read"); self.assertEqual(self.played(), ["search"])
        self.clock.advance(30); self.tool("Edit"); self.assertEqual(self.played(), [])        # any two: a minute apart
        self.clock.advance(40); self.tool("Edit"); self.assertEqual(self.played(), ["edit"])
        self.clock.advance(70); self.tool("Read"); self.assertEqual(self.played(), [])        # the same kind: four minutes

    def test_never_the_same_one_twice_running(self):
        last = None
        for _ in range(12):
            self.clock.advance(4 * 60 + 1); self.hook("UserPromptSubmit", "a"); self.tool("Edit")
            name = [c for c in self.b.dev.sent if c.startswith("e ")][-1]
            self.assertNotEqual(name, last); last = name

    def test_does_not_hold_back_how_the_tests_went(self):
        self.tool("Read"); self.played()
        self.clock.advance(20)
        self.tool("Bash", tool_input={"command": "pytest"})
        self.assertEqual(self.played(), ["tests_pass"])

    def test_dropped_if_claude_asks_for_you_meanwhile(self):
        self.while_sending = lambda: self.hook("PermissionRequest", "a", tool_name="Bash")
        self.tool("Read")
        self.assertEqual(self.played(), [])

    def test_only_while_working(self):
        self.hook("PermissionRequest", "b", tool_name="Bash")
        self.tool("Read")
        self.assertEqual(self.played(), [])

    def test_a_long_command_gets_one(self):
        self.tool("Bash", "PreToolUse", tool_input={"command": "make"})
        self.clock.advance(30); self.b.clip_tick(self.clock()); self.assertEqual(self.played(), [])
        self.clock.advance(20); self.b.clip_tick(self.clock()); self.assertEqual(self.played(), ["long"])
        self.clock.advance(400); self.b.clip_tick(self.clock()); self.assertEqual(self.played(), [])

    def test_no_long_command_clip_once_it_has_finished(self):
        self.tool("Bash", "PreToolUse"); self.tool("Bash")
        self.clock.advance(60); self.b.clip_tick(self.clock())
        self.assertEqual(self.played(), [])

    def test_still_looks_tired_after_ten_minutes(self):
        p = mock.patch.object(bridge, "BUSY_LOOPS", ["working"]); p.start(); self.addCleanup(p.stop)      # just typing: BusyLoops has the mix
        for _ in range(11):
            self.b.sound_tick(self.clock()); self.clock.advance(60); self.tool("Read")
        self.b.update()
        self.assertEqual(self.b.sent_mood, "longhaul")
        self.hook("PermissionRequest", "a", tool_name="Bash")
        self.assertEqual(self.b.sent_mood, "alert")


class BusyLoops(BridgeTest):
    """What he does while Claude works: team, reading, or a random one."""
    def setUp(self):
        super().setUp()
        self.hook("UserPromptSubmit", "a")

    def sent(self):
        return self.b.sent_mood

    def tool(self, name, ev="PreToolUse", sid="a", **extra):
        self.hook(ev, sid, tool_name=name, **extra)

    def wait(self, secs):
        for _ in range(secs):
            self.clock.advance(1); self.b.tick(self.clock())

    def test_every_loop_is_drawn(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "design", "lump.html"), encoding="utf-8") as f:
            moments = f.read().split("const MOMENTS = [")[1].split("]")[0]
        for n in bridge.BUSY_LOOPS + ["reading", "team"]:
            self.assertIn(f"'{n}'", moments)

    def test_random_ones_change_and_never_repeat(self):
        seen, since = [self.sent()], 0
        for _ in range(500):
            self.wait(1); since += 1; self.b.sessions["a"]["t"] = self.clock()
            if self.sent() != seen[-1]:
                self.assertGreaterEqual(since, 30); self.assertLessEqual(since, 62)
                seen.append(self.sent()); since = 0
        self.assertGreater(len(seen), 7)
        self.assertLessEqual(set(seen), set(bridge.BUSY_LOOPS))

    def test_reading_starts_after_the_minimum_and_ends_by_itself(self):
        first = self.sent()
        self.tool("Read"); self.wait(13)
        self.assertEqual(self.sent(), first)
        self.wait(3)
        self.assertEqual(self.sent(), "reading")
        self.wait(30)
        self.assertIn(self.sent(), bridge.BUSY_LOOPS)

    def test_a_different_tool_ends_reading_but_not_before_the_minimum(self):
        self.wait(16); self.tool("Bash", tool_input={"command": "grep -rn x ."})
        self.assertEqual(self.sent(), "reading")
        self.tool("Edit"); self.wait(5)
        self.assertEqual(self.sent(), "reading")
        self.wait(11)
        self.assertIn(self.sent(), bridge.BUSY_LOOPS)

    def test_a_late_answer_from_a_read_does_not_bring_reading_back(self):
        self.tool("Read"); self.tool("Edit"); self.tool("Read", "PostToolUse"); self.wait(16)
        self.assertIn(self.sent(), bridge.BUSY_LOOPS)

    def test_team_until_the_last_agent_is_back(self):
        self.wait(16); self.tool("Agent"); self.tool("Agent"); self.tool("Read"); self.wait(16)
        self.assertEqual(self.sent(), "team")
        self.hook("SubagentStop", "a", agent_type="Explore"); self.wait(16)
        self.assertEqual(self.sent(), "team")
        self.hook("SubagentStop", "a", agent_type=""); self.wait(2)              # one of Claude Code's own helpers
        self.assertEqual(self.sent(), "team")
        self.hook("SubagentStop", "a", agent_type="Explore"); self.wait(1)
        self.assertNotEqual(self.sent(), "team")

    def test_an_agent_that_never_started_or_went_quiet_is_forgotten(self):
        self.wait(16); self.tool("Agent"); self.tool("Agent", "PermissionDenied"); self.wait(16)
        self.assertNotEqual(self.sent(), "team")
        self.tool("Agent"); self.wait(9 * 60)
        self.assertEqual(self.sent(), "awake" if self.b.sessions["a"].get("unseen") else "idle")
        self.tool("Edit"); self.wait(16)
        self.assertNotEqual(self.sent(), "team")

    def test_carries_on_after_a_permission_prompt(self):
        self.wait(5); before = self.sent()
        self.hook("PermissionRequest", "a", tool_name="Bash")
        self.assertEqual(self.sent(), "alert")
        self.wait(5); self.tool("Bash", "PostToolUse")
        self.assertEqual(self.sent(), before)

    def test_no_change_during_a_clip_then_the_same_one_again(self):
        self.wait(16); before = self.sent()
        self.b.event("loading"); self.tool("Agent"); self.wait(7)
        self.assertEqual(self.sent(), before)
        self.wait(14)                                                       # 8 s for the clip, then the minimum
        self.assertEqual(self.sent(), before)
        self.wait(3)
        self.assertEqual(self.sent(), "team")

    def test_back_from_a_celebration_he_stays_at_it(self):
        for after in range(5, 65, 6):                                       # however far through the last one he was
            self.wait(after); before = self.sent()
            self.hook("UserPromptSubmit", "b"); self.hook("Stop", "b")
            self.assertEqual(self.sent(), "done")
            seen = []
            for _ in range(int(bridge.CELEBRATE_SECS) + 14):
                self.wait(1); self.b.sessions["a"]["t"] = self.clock(); seen.append(self.sent())
            self.assertEqual(set(seen), {"done", before})

    def test_a_new_job_later_does_not_start_with_an_old_reading(self):
        self.wait(16); self.tool("Read"); self.assertEqual(self.sent(), "reading")
        self.hook("Stop", "a"); self.wait(bridge.LOOP_RESUME + 5)
        self.hook("UserPromptSubmit", "a")
        self.assertIn(self.sent(), bridge.BUSY_LOOPS)

    def test_a_tap_puts_him_back(self):
        before = self.sent(); self.b.board_line("tap"); self.b.dev.sent.clear(); self.wait(9)
        self.assertIn("s " + before, self.b.dev.sent)

    def test_older_drawings_get_typing(self):
        self.wait(16); self.tool("Agent"); self.assertEqual(self.sent(), "team")
        self.b.board_line("err unknown mood")
        self.assertEqual(self.b.dev.sent[-1], "s working")
        self.wait(20); self.assertEqual(self.sent(), "working")
        self.b.resend(); self.assertEqual(self.sent(), "team")

    def test_long_job_only_changes_the_typing(self):
        seen = set()
        for _ in range(1500):
            self.wait(1); self.b.sessions["a"]["t"] = self.clock()
            if self.clock() - NOON > 602: seen.add(self.sent())
        self.assertEqual(seen, {"longhaul", "scribble", "hammer", "pace"})

    def test_status_still_says_working(self):
        self.wait(16); self.tool("Agent")
        st = self.b.status()
        self.assertEqual((st["mood"], st["sent"]), ("working", "team"))


class AppWatcher(BridgeTest):
    """Chat/Cowork state read from the Claude app's screen."""
    def snap(self, title, buttons=(), statuses=()):
        self.b_pages.snapshot({"trusted": True, "pages": {title: {"buttons": list(buttons), "statuses": list(statuses), "markers": []}}})

    def setUp(self):
        super().setUp()
        self.b_pages = bridge.AppPages(self.b)

    def test_claudes_stop_button_means_a_chat_is_working(self):
        self.snap("Planning - Claude", buttons=["Stop response"])
        self.assertEqual(self.mood(), "working")

    def test_a_web_page_with_its_own_stop_button_is_not_a_chat(self):
        self.snap("Lump Gag Sounds", buttons=["Play all", "Stop"])
        self.assertEqual(self.mood(), "idle")

    def report(self, *working, idle=(), live=True):
        pages = {t + " - Claude": {"buttons": ["Stop response"] if t in working else [], "statuses": [], "markers": []} for t in (*working, *idle)}
        self.b_pages.snapshot({"trusted": True, "copies": [{"account": "personal", "pages": pages, "live": live}] if pages else []})

    def test_a_new_chat_getting_its_title_is_still_one_chat(self):
        for title in ("New chat", "Lighthouse", "Lighthouse and haiku"):      # seen in the real app, mid-reply
            self.report(title)
            self.assertEqual(list(self.b.sessions), ["app:" + title])
        self.report(idle=["Lighthouse and haiku"])
        self.assertEqual(self.mood(), "done")

    def test_no_celebration_when_a_new_chat_gets_its_title(self):
        self.report("Claude")                                       # the app's outer page is always called that
        self.report("Quiz", idle=["Claude"])
        self.assertEqual((self.mood(), list(self.b.sessions)), ("working", ["app:Quiz"]))

    def test_a_chat_that_finishes_before_it_has_a_title(self):
        self.report("Claude"); self.report(idle=["Claude"])
        self.assertEqual(self.mood(), "done")

    def test_minimised_while_working_then_opened_again(self):
        self.report("Plans"); self.report()                         # minimised: nothing to read
        self.assertEqual(self.mood(), "working")
        self.clock.advance(60); self.report(idle=["Plans"])         # finished meanwhile
        self.assertEqual(self.mood(), "done")

    def test_minimised_and_opened_again_while_still_working(self):
        self.report("Plans"); self.report(); self.clock.advance(60); self.report("Plans")
        self.assertIsNone(self.b.sessions["app:Plans"]["stale"])
        self.clock.advance(bridge.AppPages.APP_STALE + 1)
        self.assertEqual(self.mood(), "working")

    def test_minimised_for_long_he_gives_up_quietly(self):
        self.report("Plans"); self.report()
        self.clock.advance(bridge.AppPages.APP_STALE + 1)
        self.assertNotEqual(self.mood(), "working")
        self.report(idle=["Plans"])
        self.assertNotEqual(self.mood(), "done")

    def test_a_long_job_keeps_him_working_only_while_the_labels_are_live(self):
        self.report("Plans")
        for _ in range(20): self.clock.advance(60); self.report("Plans")
        self.assertEqual(self.mood(), "working")
        for _ in range(9): self.clock.advance(60); self.report("Plans", live=False)
        self.assertNotEqual(self.mood(), "working")

    def test_needs_your_input(self):
        self.b_pages.snapshot({"trusted": True, "pages": {"Plans - Claude": {"buttons": [], "statuses": [], "markers": ["Needs your input"]}}})
        self.assertEqual(self.mood(), "alert")


class Heartbeat(BridgeTest):
    def beats(self):
        return [c for c in self.b.dev.sent if c.startswith("h ")]

    def test_heartbeat_carries_time_of_day(self):
        self.b.tick(self.clock())
        self.assertEqual(self.beats(), ["h 43200"])             # noon

    def test_heartbeat_is_paced(self):
        self.b.tick(self.clock())
        self.clock.advance(5); self.b.tick(self.clock())
        self.assertEqual(len(self.beats()), 1)
        self.clock.advance(bridge.HEARTBEAT_EVERY); self.b.tick(self.clock())
        self.assertEqual(len(self.beats()), 2)

    def test_resend_beats_straight_away(self):
        self.b.tick(self.clock())
        self.clock.advance(1)
        self.b.resend()
        self.b.tick(self.clock())
        self.assertEqual(len(self.beats()), 2)

    def test_resend_repeats_mood_colour_and_overlay(self):
        self.b.update()
        self.b.dev.sent.clear()
        self.b.resend()
        kinds = {c.split()[0] for c in self.b.dev.sent}
        self.assertTrue({"s", "c", "o"} <= kinds, self.b.dev.sent)

    def test_a_broken_sound_doesnt_stop_heartbeat_or_saving(self):
        with mock.patch.object(self.b, "sound_tick", side_effect=RuntimeError("boom")):
            self.b.tick(self.clock())
        self.assertEqual(len(self.beats()), 1)
        self.assertTrue(os.path.exists(bridge.STATE_FILE))


class SavedState(BridgeTest):
    def test_sessions_survive_a_restart(self):
        self.hook("PermissionRequest", "a")
        self.hook("UserPromptSubmit", "b")
        self.b.save_state()
        again = self.make()
        self.assertEqual(again.mood(), "alert")
        self.assertEqual(set(again.sessions), {"a", "b"})

    def test_app_sessions_and_old_ones_are_not_restored(self):
        self.b.external("app:Some chat", "working")
        self.hook("UserPromptSubmit", "old")
        self.b.save_state()
        self.clock.advance(bridge.FORGET + 1)
        again = self.make()
        self.assertEqual(again.sessions, {})

    def test_no_hello_after_a_quick_restart(self):
        self.hook("UserPromptSubmit", "a")
        self.b.save_state()
        again = self.make()
        again.dev.sent.clear()
        again.hook({"hook_event_name": "SessionStart", "session_id": "b", "source": "startup"})
        self.assertNotIn("e hello", again.dev.sent)

    def test_unreadable_state_is_ignored(self):
        with open(bridge.STATE_FILE, "w") as f:
            f.write("{not json")
        self.assertEqual(self.make().sessions, {})

    def test_only_writes_when_something_changed(self):
        self.b.save_state()
        m = os.path.getmtime(bridge.STATE_FILE)
        os.utime(bridge.STATE_FILE, (m - 100, m - 100))
        self.b.save_state()
        self.assertEqual(os.path.getmtime(bridge.STATE_FILE), m - 100)


class DeviceLinks(unittest.TestCase):
    def device(self):
        d = bridge.Device.__new__(bridge.Device)               # no thread, no real ports
        d._last_err, d.lock, d.ser, d.link, d._lost, d._wifi_next = {}, bridge.threading.Lock(), None, None, time.time(), 0.0
        return d

    def write_config(self, cfg):
        with open(bridge.CONFIG_FILE, "w") as f:
            json.dump(cfg, f)
        self.addCleanup(lambda: os.path.exists(bridge.CONFIG_FILE) and os.remove(bridge.CONFIG_FILE))

    def test_callback_errors_are_contained(self):
        def bad(): raise RuntimeError("boom")
        bridge.Device._call(bad)                                # must not raise

    def test_usb_first_then_wifi_when_paired(self):
        self.write_config({"lump_token": "abcdef123456"})
        with mock.patch.object(bridge.Device, "usb_ports", staticmethod(lambda: ["/dev/cu.usbmodem1"])):
            self.assertEqual(self.device()._targets(), ["/dev/cu.usbmodem1", "socket://lump.local:4210"])

    def test_no_wifi_without_pairing(self):
        self.write_config({"calendar_ics": "x"})
        with mock.patch.object(bridge.Device, "usb_ports", staticmethod(lambda: [])):
            self.assertEqual(self.device()._targets(), [])

    def test_wifi_tries_slow_down_but_usb_does_not(self):
        self.write_config({"lump_token": "abcdef123456"})
        d, tried, clock = self.device(), [], Clock(NOON)
        d._lost = NOON
        with mock.patch.object(bridge.time, "time", clock), mock.patch.object(bridge.Device, "usb_ports", staticmethod(lambda: ["COM3"])), \
             mock.patch.object(d, "_connect", lambda p: tried.append(p)):
            d._open(); clock.advance(3); d._open()
            self.assertEqual(tried, ["COM3", "socket://lump.local:4210"] * 2)
            clock.advance(bridge.RETRY_FAST_FOR); d._open(); tried.clear()
            clock.advance(3); d._open()
            self.assertEqual(tried, ["COM3"])
            clock.advance(bridge.RETRY_WIFI_SLOW); d._open()
            self.assertEqual(tried, ["COM3", "COM3", "socket://lump.local:4210"])

    def test_stays_on_wifi_while_the_usb_port_is_busy(self):
        d, wifi, usb = self.device(), mock.Mock(), mock.Mock()
        d.ser, d.link = wifi, "wifi"
        with mock.patch.object(bridge.Device, "usb_ports", staticmethod(lambda: ["COM3"])):
            with mock.patch.object(d, "_connect", lambda p: None):
                self.assertFalse(d._to_usb())
            self.assertIs(d.ser, wifi); wifi.close.assert_not_called()
            with mock.patch.object(d, "_connect", lambda p: usb):
                self.assertTrue(d._to_usb())
        self.assertIs(d.ser, usb); wifi.close.assert_called_once()

    def test_repeated_failures_are_logged_once(self):
        d = self.device()
        with self.assertLogs("bridge", "INFO") as logs:
            for _ in range(5): d._fail("socket://lump.local:4210", OSError("no route"))
            d._fail("socket://lump.local:4210", OSError("refused"))
        self.assertEqual(len(logs.output), 2)


class GagSoundTest(unittest.TestCase):
    """The board says "gag tap_<gag>_<mood>" when a gag starts; the bridge plays tap_<gag>.wav in step."""

    def setUp(self):
        import wave
        tmp = tempfile.TemporaryDirectory(prefix="deskbuddy-sounds-"); self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        for g in ("shock", "prep", "prep_alarm", "startle"):
            with wave.open(os.path.join(self.dir, f"tap_{g}.wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes(b"\0\0" * 44100)
        self.cfg = os.path.join(self.dir, "sounds.json")
        self.write({"enabled": True, "volume": 0.4})
        self.patches = [mock.patch.object(bridge, "SOUNDS_DIR", self.dir), mock.patch.object(bridge, "SOUNDS_FILE", self.cfg)]
        for p in self.patches: p.start()
        self.timers = []
        self.patches.append(mock.patch.object(bridge.threading, "Timer", side_effect=lambda d, fn, args: self.timers.append((d, fn, args)) or mock.Mock()))
        self.patches[-1].start()
        self.s = bridge.Sounds()

    def tearDown(self):
        for p in self.patches: p.stop()

    def write(self, cfg):
        with open(self.cfg, "w") as f: json.dump(cfg, f)
        os.utime(self.cfg, (time.time() + len(getattr(self, "timers", [])), time.time() + len(getattr(self, "timers", []))))

    def fire(self):
        d, fn, args = self.timers[-1]
        with mock.patch.object(bridge.platform_os, "play_sound") as play:
            fn(*args)
        return d, play.call_args[0] if play.called else None

    def test_plays_the_gags_sound_after_his_way_in_at_your_volume(self):
        self.assertTrue(self.s.play_gag("tap_shock_idle"))
        d, played = self.fire()
        self.assertAlmostEqual(d, bridge.GAG_LEAD - bridge.SOUND_LAG)
        self.assertEqual(played, (os.path.join(self.dir, "tap_shock.wav"), 0.4))

    def test_volume_is_read_when_the_sound_starts(self):
        self.s.play_gag("tap_shock_working")
        self.write({"enabled": True, "volume": 1.7})
        self.assertEqual(self.fire()[1][1], 1.7)

    def test_meeting_alarm_prep_has_its_own_sound_and_startle_has_no_lead(self):
        self.s.play_gag("tap_prep_meeting"); self.assertTrue(self.fire()[1][0].endswith("tap_prep_alarm.wav"))
        self.s.play_gag("tap_prep_idle"); self.assertTrue(self.fire()[1][0].endswith("tap_prep.wav"))
        self.s.play_gag("tap_startle_night"); self.assertEqual(self.fire()[0], 0)

    def test_switched_off_means_silent(self):
        self.write({"enabled": False, "volume": 1})
        self.assertFalse(self.s.play_gag("tap_shock_idle"))
        self.write({"enabled": True, "moments": {"tap_gags": {"on": False}}})
        self.assertFalse(self.s.play_gag("tap_shock_idle"))
        self.assertEqual(self.timers, [])

    def test_two_quick_switches_both_count(self):
        with mock.patch.object(bridge.os.path, "getmtime", return_value=1.0):      # as if saved in the same clock tick
            self.assertTrue(self.s.settings()["enabled"])
            self.assertFalse(self.s.set_enabled("toggle")); self.assertFalse(self.s.settings()["enabled"])
            self.assertTrue(self.s.set_enabled("toggle")); self.assertTrue(self.s.settings()["enabled"])

    def test_other_moments_dont_talk_over_a_gag(self):
        self.write({"enabled": True, "moments": {"thanks": {"on": True, "pick": ["a"]}, "needs_you": {"on": True, "pick": ["a"]}}})
        for m in ("thanks", "needs_you"):
            open(os.path.join(self.dir, f"{m}_a.wav"), "wb").close()
        self.s.play_gag("tap_shock_idle")
        self.s.last_any = 0
        with mock.patch.object(bridge.platform_os, "play_sound"):
            self.assertFalse(self.s.play("thanks"))
            self.assertTrue(self.s.play("needs_you"))          # needing you still gets through

    def test_board_gag_line_reaches_the_sounds(self):
        b = bridge.Buddy(dev=FakeDevice(), focus=FakeFocus(), sounds=FakeSounds(), start=False)
        with mock.patch.object(bridge.time, "time", return_value=NOON):
            b.board_line("gag tap_moon_idle")
        self.assertEqual(b.sounds.played, ["tap_moon_idle"])


class PlaySound(unittest.TestCase):
    """platform_os.play_sound: afplay on a Mac, Windows' own player on Windows. Nothing here makes a noise."""
    def setUp(self):
        import wave
        self.os = bridge.platform_os
        tmp = tempfile.TemporaryDirectory(prefix="deskbuddy-play-"); self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "a.wav")
        with wave.open(self.path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(1000)
            w.writeframes(struct.pack("<4h", 100, -100, 30000, -30000) * 250)              # 1 s

    def samples(self, data):
        import io, wave
        with wave.open(io.BytesIO(data)) as w:
            return struct.unpack("<4h", w.readframes(4))

    def test_mac_uses_afplay(self):
        with mock.patch.object(self.os, "IS_WIN", False), mock.patch.object(self.os.subprocess, "Popen") as popen:
            self.assertIs(self.os.play_sound(self.path, 0.4), popen.return_value)
        self.assertEqual(popen.call_args[0][0], ["afplay", "-v", "0.4", self.path])

    def test_volume_changes_the_samples_without_wrapping_round(self):
        self.assertEqual(self.samples(self.os.louder(self.path, 1)), (100, -100, 30000, -30000))
        self.assertEqual(self.samples(self.os.louder(self.path, 0.5)), (50, -50, 15000, -15000))
        self.assertEqual(self.samples(self.os.louder(self.path, 2)), (200, -200, 32767, -32768))

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows only")
    def test_windows_plays_one_at_a_time_and_can_be_stopped(self):
        import ctypes
        with mock.patch.object(ctypes, "WinDLL") as dll, mock.patch.object(self.os.time, "monotonic", return_value=5.0) as clock:
            call = dll.return_value.PlaySoundW
            first = self.os.play_sound(self.path, 1)
            self.assertIsNone(first.poll())
            second = self.os.play_sound(self.path, 1)
            self.assertEqual((first.poll(), second.poll()), (0, None))                 # Windows stopped the first
            calls = call.call_count
            first.terminate()
            self.assertEqual((call.call_count, second.poll()), (calls, None))          # too late to stop it, and the second plays on
            clock.return_value = 6.1
            self.assertEqual(second.poll(), 0)
            third = self.os.play_sound(self.path, 1); third.terminate()
            self.assertEqual((call.call_args[0], third.poll()), ((None, None, 0), 0))
            call.return_value = 0
            self.assertRaises(OSError, self.os.play_sound, self.path, 1)


class FakeSlack:
    """Stands in for slack.com: a few users, DMs with them, unread counts and search results."""
    def __init__(self):
        self.users = [{"id": "UME", "name": "joe", "profile": {"display_name": "Joe"}},
                      {"id": "UBOSS", "name": "sam", "real_name": "Sam Boss", "profile": {"display_name": "Sam"}},
                      {"id": "UPAL", "name": "pat", "real_name": "Pat Pal", "profile": {}},
                      {"id": "UBOT", "name": "jira", "is_bot": True, "profile": {}}]
        self.ims = {"UBOSS": "DBOSS", "UPAL": "DPAL"}
        self.unread = {"DBOSS": 0, "DPAL": 0}
        self.latest = {"DBOSS": "1.0", "DPAL": "1.0"}
        self.found = {"to:me": [], "<@UME>": []}
        self.calls = []

    def __call__(self, method, **p):
        self.calls.append((method, p))
        if method == "auth.test": return {"ok": True, "user_id": "UME"}
        if method == "users.list": return {"ok": True, "members": self.users}
        if method == "users.conversations": return {"ok": True, "channels": [{"id": c, "user": u} for u, c in self.ims.items()]}
        if method == "conversations.info":
            ch = p["channel"]
            return {"ok": True, "channel": {"id": ch, "unread_count_display": self.unread[ch], "latest": {"ts": self.latest[ch]}, "last_read": "0"}}
        if method == "search.messages": return {"ok": True, "messages": {"matches": self.found[p["query"]]}}
        raise AssertionError("unexpected call " + method)

    def message(self, query, user, ts, ch="DPAL", im=True, **extra):
        self.found[query].insert(0, {"user": user, "ts": "%.6f" % ts, "channel": {"id": ch, "is_im": im}, "text": "secret words", **extra})


class SlackTest(BridgeTest):
    def setUp(self):
        super().setUp()
        with open(bridge.CONFIG_FILE, "w") as f:
            json.dump({"slack_token": "xoxp-test-token", "slack_vips": ["Sam Boss"]}, f)
        self.api = FakeSlack()
        self.w = bridge.SlackWatch(self.b, api=self.api, start=False)
        p = mock.patch.object(bridge.SlackWatch, "slack_in_front", staticmethod(lambda: self.in_slack))
        p.start(); self.addCleanup(p.stop)
        self.in_slack = False

    def poll(self):
        self.w.poll(self.clock())

    def planes(self):
        return self.b.dev.sent.count("e tap_plane")

    def test_vip_dm_holds_a_letter_until_read(self):
        self.poll()
        self.assertEqual(self.mood(), "idle")
        self.api.unread["DBOSS"], self.api.latest["DBOSS"] = 1, "5.0"
        self.poll()
        self.assertEqual(self.mood(), "letter")
        self.b.update()
        self.assertIn("s letter", self.b.dev.sent)
        self.clock.advance(60); self.poll()
        self.assertEqual(self.mood(), "letter")            # still unread: still holding it
        self.api.unread["DBOSS"] = 0
        self.poll()
        self.assertEqual(self.mood(), "idle")              # read in Slack: put away

    def test_letter_beats_working_but_not_needs_you(self):
        self.hook("UserPromptSubmit", "a")
        self.api.unread["DBOSS"] = 1
        self.poll()
        self.assertEqual(self.mood(), "letter")
        self.hook("PermissionRequest", "a")
        self.assertEqual(self.mood(), "alert")
        self.hook("PostToolUse", "a")
        self.assertEqual(self.mood(), "letter")

    def test_letter_times_out_and_a_newer_message_brings_it_back(self):
        self.api.unread["DBOSS"], self.api.latest["DBOSS"] = 1, "5.0"
        self.poll()
        self.clock.advance(bridge.SLACK_VIP_HOLD + 1)
        self.assertEqual(self.mood(), "idle")
        self.poll()                                         # same unread message: stays put away
        self.assertEqual(self.mood(), "idle")
        self.api.latest["DBOSS"] = "9.0"
        self.poll()
        self.assertEqual(self.mood(), "letter")

    def test_hold_time_comes_from_config(self):
        with open(bridge.CONFIG_FILE, "w") as f:
            json.dump({"slack_token": "xoxp-test-token", "slack_vips": ["Sam Boss"], "slack_vip_minutes": 5}, f)
        self.api.unread["DBOSS"] = 1
        self.poll()
        self.clock.advance(5 * 60 + 1)
        self.assertEqual(self.mood(), "idle")

    def test_letters_survive_a_restart(self):
        self.api.unread["DBOSS"] = 1
        self.poll(); self.b.save_state()
        self.b = self.make()
        self.assertEqual(self.mood(), "letter")

    def test_vips_matched_by_display_name_too(self):
        with open(bridge.CONFIG_FILE, "w") as f:
            json.dump({"slack_token": "xoxp-test-token", "slack_vips": ["sam"]}, f)
        self.api.unread["DBOSS"] = 1
        self.poll()
        self.assertEqual(self.mood(), "letter")

    def test_dm_or_mention_sends_one_plane(self):
        self.poll()
        self.clock.advance(30)
        self.api.message("to:me", "UPAL", self.clock() - 5)
        self.api.message("<@UME>", "UPAL", self.clock() - 3, ch="CGEN", im=False)
        self.poll()
        self.assertEqual(self.planes(), 1)
        self.clock.advance(30); self.poll()
        self.assertEqual(self.planes(), 1)                 # nothing new: no second plane
        self.clock.advance(bridge.PLANE_GAP)
        self.api.message("<@UME>", "UPAL", self.clock() - 1, ch="CGEN", im=False)
        self.poll()
        self.assertEqual(self.planes(), 2)

    def test_planes_are_rationed(self):
        self.api.message("to:me", "UPAL", self.clock() + 1)
        self.clock.advance(5); self.poll()
        self.api.message("to:me", "UPAL", self.clock() + 1)
        self.clock.advance(5); self.poll()
        self.assertEqual(self.planes(), 1)

    def test_no_plane_for_own_bot_old_or_vip_messages(self):
        t = self.clock()
        self.api.message("to:me", "UME", t + 1)
        self.api.message("to:me", "UBOT", t + 2)
        self.api.message("to:me", "UPAL", t + 3, bot_id="B1")
        self.api.message("to:me", "UBOSS", t + 4, ch="DBOSS")
        self.clock.advance(10); self.poll()
        self.assertEqual(self.planes(), 0)
        self.w.seen = 0                                     # Mac asleep for an hour: stale messages
        self.api.found["to:me"] = []
        self.api.message("to:me", "UPAL", t - bridge.PLANE_FRESH - 60)
        self.poll()
        self.assertEqual(self.planes(), 0)

    def test_needs_you_and_night_get_no_plane(self):
        self.hook("PermissionRequest", "a")
        self.api.message("to:me", "UPAL", self.clock() + 1)
        self.clock.advance(5); self.poll()
        self.assertEqual(self.planes(), 0)

    def test_no_plane_while_youre_in_slack_and_letter_waits_a_poll(self):
        self.in_slack = True
        self.api.message("to:me", "UPAL", self.clock() + 1)
        self.api.unread["DBOSS"] = 1
        self.clock.advance(5); self.poll()
        self.assertEqual(self.planes(), 0)
        self.assertEqual(self.mood(), "idle")              # you may be reading it right now
        self.api.unread["DBOSS"] = 0
        self.poll()
        self.assertEqual(self.mood(), "idle")              # you did: no letter at all
        self.api.unread["DBOSS"], self.api.latest["DBOSS"] = 1, "7.0"
        self.poll(); self.poll()
        self.assertEqual(self.mood(), "letter")            # still unread a poll later: letter

    def test_only_searches_for_messages_to_you(self):
        self.poll()
        methods = {m for m, _ in self.api.calls}
        self.assertNotIn("conversations.history", methods)
        self.assertEqual({p["query"] for m, p in self.api.calls if m == "search.messages"}, {"to:me", "<@UME>"})
        self.assertEqual({p["channel"] for m, p in self.api.calls if m == "conversations.info"}, {"DBOSS"})   # only VIP DMs

    def test_without_a_token_nothing_is_called(self):
        with open(bridge.CONFIG_FILE, "w") as f:
            json.dump({}, f)
        self.poll()
        self.assertEqual(self.api.calls, [])

    def test_token_and_message_text_never_reach_the_log(self):
        self.api.message("to:me", "UPAL", self.clock() + 1)
        def boom(method, **p): raise RuntimeError("bad url https://slack.com/api/x token=xoxp-test-token")
        with self.assertLogs("bridge", level="INFO") as logs:
            self.clock.advance(5); self.poll()
            self.w.call = boom
            with mock.patch.object(bridge.time, "time", self.clock):
                try: self.w.poll(self.clock())
                except RuntimeError as e: self.w._fail(type(e).__name__ + ": " + str(e).replace(self.w.token, "<token>"))
        text = "\n".join(logs.output)
        self.assertNotIn("xoxp-test-token", text)
        self.assertNotIn("secret words", text)


WORK_TRANSCRIPT = "/Users/me/.claude-work/projects/-x/abc.jsonl"


class TwoAccounts(BridgeTest):
    """Personal and work Claude accounts running side by side (Claude Switcher)."""
    def copy(self, account, title=None, buttons=(), sidebar=()):
        c = {"account": account, "pages": {}, "sidebar": [{"row": r, "status": st} for r, st in sidebar], "tabs": [], "labels": []}
        if title: c["pages"][title] = {"buttons": list(buttons), "statuses": [], "markers": []}
        return c

    def setUp(self):
        super().setUp()
        self.pages = bridge.AppPages(self.b)
        self.b.app = self.pages

    def test_accounts_from_paths(self):
        self.assertEqual(bridge.account_of_config(WORK_TRANSCRIPT), "work")
        self.assertEqual(bridge.account_of_config("/Users/me/.claude/projects/-x/abc.jsonl"), "personal")
        self.assertEqual(bridge.account_of_config(None), "personal")
        self.assertEqual(bridge.account_of_config(r"C:\Users\me\.claude-work\projects\x\abc.jsonl"), "work")
        self.assertEqual(bridge.account_of_config(r"C:\Users\me\.claude\projects\x\abc.jsonl"), "personal")
        self.assertEqual(bridge.account_of_data_dir("/Users/me/Library/Application Support/Claude-Work"), "work")
        self.assertEqual(bridge.account_of_data_dir("/Users/me/Library/Application Support/Claude"), "personal")

    def test_a_work_code_session_drives_lump(self):
        self.hook("UserPromptSubmit", "work1", transcript_path=WORK_TRANSCRIPT)
        self.assertEqual(self.mood(), "working")
        self.hook("PermissionRequest", "work1", transcript_path=WORK_TRANSCRIPT)
        self.assertEqual(self.mood(), "alert")
        self.hook("PostToolUse", "work1", transcript_path=WORK_TRANSCRIPT)
        self.hook("Stop", "work1", transcript_path=WORK_TRANSCRIPT)
        self.assertEqual(self.mood(), "done")
        self.assertEqual(self.b.status()["sessions"]["work1"]["account"], "work")

    def test_needs_you_in_either_account_wins(self):
        self.hook("UserPromptSubmit", "mine", transcript_path="/Users/me/.claude/projects/-x/m.jsonl")
        self.hook("PermissionRequest", "work1", transcript_path=WORK_TRANSCRIPT)
        self.assertEqual(self.mood(), "alert")
        self.assertEqual(self.b.status()["sessions"]["mine"]["account"], "personal")

    def test_usage_colour_follows_the_busier_account(self):
        self.b.set_usage({"five_hour": {"used_percentage": 30, "resets_at": NOON + 3600}})
        self.b.set_usage({"five_hour": {"used_percentage": 85, "resets_at": NOON + 3600}}, account="work")
        self.assertEqual(self.b.usage["five_hour"]["pct"], 30)
        self.assertEqual(self.b.usage["work:five_hour"]["pct"], 85)
        self.assertAlmostEqual(self.b.usage_frac(NOON), 0.85)

    def test_each_copy_of_the_app_has_its_own_chats(self):
        self.pages.snapshot({"trusted": True, "copies": [self.copy("personal", "Plans - Claude"),
                                                         self.copy("work", "Plans - Claude", buttons=["Stop response"])]})
        self.assertEqual(self.b.sessions["app:work:Plans"]["state"], "working")
        self.assertEqual(self.b.sessions["app:work:Plans"]["account"], "work")
        self.assertNotIn("app:Plans", self.b.sessions)
        self.assertEqual(self.mood(), "working")
        # the work copy quits: its conversation gets the short grace, the personal copy is untouched
        self.pages.snapshot({"trusted": True, "copies": [self.copy("personal", "Plans - Claude")]})
        self.assertEqual(self.b.sessions["app:work:Plans"]["stale"], bridge.AppPages.APP_STALE)

    def test_work_cowork_needing_you_from_the_sidebar(self):
        self.pages.snapshot({"trusted": True, "copies": [self.copy("work", sidebar=[("Quarterly deck", "Awaiting answer")])]})
        self.assertEqual(self.mood(), "alert")

    def test_an_older_helper_is_read_as_the_personal_copy(self):
        self.pages.snapshot({"trusted": True, "pages": {"Plans - Claude": {"buttons": ["Stop response"], "statuses": [], "markers": []}}})
        self.assertEqual(self.b.sessions["app:Plans"]["state"], "working")

    def test_a_chat_only_counts_as_seen_in_the_copy_in_front(self):
        self.pages.snapshot({"trusted": True, "copies": [self.copy("work", "Plans - Claude", buttons=["Stop response"])]})
        self.b.focus.front = True
        self.b.focus.account = "personal"                 # the work window is behind the personal one
        self.pages.snapshot({"trusted": True, "copies": [self.copy("work", "Plans - Claude")]})
        self.assertTrue(self.b.sessions["app:work:Plans"].get("unseen"))
        self.assertTrue(self.pages.showing("work:Plans", "work"))
        self.assertFalse(self.pages.showing("work:Plans", "personal"))

    def test_app_usage_ring_per_account(self):
        c = self.copy("work"); c["labels"] = ["Usage: Weekly · all models: 64%, Resets Mon 8:00 AM"]
        self.pages.snapshot({"trusted": True, "copies": [c]})
        self.assertEqual(self.b.usage["work:seven_day"]["pct"], 64)


USAGE_TEXT = """You are currently using your subscription to power your Claude Code usage

Current session: 12.5% used \u00b7 18m of 5h \u00b7 resets Dec 27, 3:10pm (Europe/London)
Current week (all models): 64% used \u00b7 day 2 of 7 \u00b7 resets Jan 2, 2027, 8am (Europe/London)
Current week (Fable): 90% used \u00b7 resets Jan 2, 2027, 8am (Europe/London)

Last 24h \u00b7 430 requests \u00b7 27 sessions
  54%  Start fresh when you switch tasks
"""


class UsageFromTheCLI(BridgeTest):
    def setUp(self):
        super().setUp()
        self.w = bridge.UsageWatch(self.b, start=False)

    def answers(self, stdout=b"", **kw):
        p = mock.patch.object(bridge.subprocess, "run", return_value=mock.Mock(stdout=stdout, returncode=1), **kw)
        q = mock.patch.object(bridge.platform_os, "claude_cli", return_value="claude.exe")
        q.start(); self.addCleanup(q.stop)
        run = p.start(); self.addCleanup(p.stop)
        return run

    def test_reads_both_limits_and_not_the_per_model_one(self):
        run = self.answers(json.dumps({"result": USAGE_TEXT}, ensure_ascii=False).encode())
        self.w.check()
        self.assertEqual({k: v["pct"] for k, v in self.b.usage.items()}, {"five_hour": 12.5, "seven_day": 64})
        self.assertEqual(self.w.status, "ok")
        self.assertIn('{"disableAllHooks":true}', run.call_args[0][0])      # or he'd see a new session each time

    def test_a_problem_keeps_the_last_reading_and_is_logged_once(self):
        self.b.set_usage({"five_hour": {"used_percentage": 30}}, source="cli")
        for bad in (b"", b"not json", b"[]", b'{"result": null}', b'{"result": "Usage: plenty left"}'):
            self.answers(bad)
            with self.assertLogs(bridge.log, "INFO") as logged:
                self.w.status = "ok"
                self.w.check(); self.w.check()
            self.assertEqual(len(logged.output), 1, bad)
            self.assertEqual(self.b.usage["five_hour"]["pct"], 30)

    def test_a_timeout_or_no_claude_is_not_fatal(self):
        self.answers(side_effect=bridge.subprocess.TimeoutExpired("claude", 20))
        self.w.check()
        self.assertIn("too long", self.w.status)
        with mock.patch.object(bridge.platform_os, "claude_cli", return_value=""):
            self.w.check()
        self.assertIn("can't find", self.w.status)

    def test_checks_more_often_while_claude_is_in_use(self):
        self.assertTrue(self.w.due(NOON))                      # first time
        self.w.checked = NOON
        self.assertFalse(self.w.due(NOON + bridge.USAGE_EVERY + 1))
        self.assertTrue(self.w.due(NOON + bridge.USAGE_EVERY_IDLE))
        self.b.last_event = NOON + bridge.USAGE_EVERY
        self.assertFalse(self.w.due(NOON + bridge.USAGE_EVERY - 1))
        self.assertTrue(self.w.due(NOON + bridge.USAGE_EVERY + 1))
        self.assertTrue(self.w.due(NOON - 3600))               # the clock was put back


class FocusAcrossAccounts(unittest.TestCase):
    """Which Code session is on screen, with both copies writing to the same log."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="deskbuddy-support-"); self.addCleanup(tmp.cleanup)
        self.support = tmp.name
        for folder, local, cli in (("Claude", "local_aaa", "cli-personal"), ("Claude-Work", "local_bbb", "cli-work")):
            d = os.path.join(self.support, folder, "claude-code-sessions", "acct", "org")
            os.makedirs(d)
            with open(os.path.join(d, local + ".json"), "w") as f:
                json.dump({"cliSessionId": cli}, f)
        p = mock.patch.object(bridge.Focus, "SUPPORT", self.support)
        p.start(); self.addCleanup(p.stop)
        self.f = bridge.Focus(start=False)

    def test_each_copy_remembers_its_own_session(self):
        self.f.set_front("personal"); self.f._apply("local_aaa")
        self.f.set_front("work"); self.f._apply("local_bbb")
        self.assertEqual(self.f.code_session, "cli-work")
        self.f.set_front("personal")
        self.assertEqual(self.f.code_session, "cli-personal")

    def test_a_session_id_is_credited_to_its_own_copy_even_from_behind(self):
        self.f.set_front("personal"); self.f._apply("local_aaa")
        self.f._apply("local_bbb")                           # the work copy logged it in the background
        self.assertEqual(self.f.code_session, "cli-personal")
        self.assertEqual(self.f.focused["work"], "cli-work")

    def test_null_clears_the_copy_in_front(self):
        self.f.set_front("work"); self.f._apply("local_bbb"); self.f._apply("null")
        self.assertIsNone(self.f.code_session)
        self.f.set_front(None)                               # another app in front: remembers the last copy
        self.assertFalse(self.f.front)
        self.assertEqual(self.f.last_account, "work")

    def test_front_account_from_lsappinfo(self):
        with mock.patch.object(bridge, "account_of_pid", lambda pid: "work" if pid == 7 else "personal"):
            self.assertEqual(self.f._front_account('"CFBundleIdentifier"="com.anthropic.claudefordesktop"\n"pid"=7'), "work")
            self.assertEqual(self.f._front_account('"CFBundleIdentifier"="com.anthropic.claudefordesktop"\n"pid"=8'), "personal")
            self.assertIsNone(self.f._front_account('"CFBundleIdentifier"="com.apple.Terminal"\n"pid"=9'))


if __name__ == "__main__":
    unittest.main()
