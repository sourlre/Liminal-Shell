"""Offline contract tests. No credentials, machine-local config or network."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from unittest.mock import patch

from liminal import PreflightFailure, Store, codex, prompt_for


def echo(events):
    return dict(thread_id="fixture", replies=["reply " + events[-2]["text"]])


class WorkroomTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "db.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.home = self.store.new()

    def test_reenter_after_restart_refreshes_parent_without_copying(self):
        s = self.store
        for item in ("too old", "two", "three", "four"):
            s.send(self.home, item, echo)
        room = s.fork(self.home, "报价")
        s.send(room, "blue draft", echo)
        self.assertNotIn("too old", prompt_for(s.context(room)))
        self.assertIn("reply two", prompt_for(s.context(room)))
        s.close()
        self.store = s = Store(self.path)
        s.send(self.home, "new deadline", echo)
        self.assertEqual(room, s.fork(self.home, " 报价 "))
        self.assertEqual(s.rooms(self.home), [{"name": "报价", "session": room}])

        def observe(events):
            prompt = prompt_for(events)
            self.assertIn("reply blue draft", prompt)
            self.assertIn("reply new deadline", prompt)
            self.assertNotIn("reply two", prompt)
            self.assertNotIn("new deadline", str(s.events(room)))
            return echo(events)

        s.send(room, "next", observe)
        self.assertNotIn("blue draft", str(s.events(self.home)))
        self.assertNotIn("blue draft", prompt_for(s.context(self.home)))

    def test_explicit_note_only_once_and_siblings_stay_separate(self):
        s = self.store
        room, sibling = [s.fork(self.home, name) for name in ("A", "B")]
        self.assertNotEqual(room, s.fork(s.new(), "A"))
        s.send(room, "private discussion", echo)
        self.assertNotIn("private discussion", prompt_for(s.context(sibling)))
        self.assertEqual(s.handoff(room, "ship Friday"), self.home)
        self.assertEqual(s.handoff(room, "ship Friday"), self.home)
        with self.assertRaises(ValueError):
            s.handoff(room, "different note")
        s.send(self.home, "next", echo)
        prompt = prompt_for(s.context(self.home))
        self.assertEqual(prompt.count("ship Friday"), 1)
        self.assertIn("workroom.note", prompt)
        self.assertNotIn("private discussion", prompt)
        self.assertNotIn("ship Friday", prompt_for(s.context(sibling)))
        s.send(room, "reopen", echo)
        s.handoff(room, "updated")
        self.assertIn("updated", prompt_for(s.context(self.home)))

    def test_invalid_routes(self):
        s = self.store
        room = s.fork(self.home, "topic")
        for name in (" ", "a\nb", "x" * 81):
            with self.assertRaises(ValueError):
                s.fork(self.home, name)
        for source in (room, "invalid"):
            with self.assertRaises(ValueError):
                s.fork(source, "nested")
        for source in (self.home, room):
            with self.assertRaises(ValueError):
                s.handoff(source, "no completed work")
        s.send(room, "ready", echo)
        for note in (" ", "x" * 1001):
            with self.assertRaises(ValueError):
                s.handoff(room, note)

    def test_failed_and_busy_turns_do_not_leak_or_unblock(self):
        s = self.store
        room = s.fork(self.home, "A")
        s.send(room, "ready", echo)

        def offline(events):
            raise PreflightFailure()

        with self.assertRaises(PreflightFailure):
            s.send(self.home, "unseen", offline)
        self.assertNotIn("unseen", prompt_for(s.context(room)))

        def busy(events):
            other = Store(self.path)
            try:
                with self.assertRaisesRegex(ValueError, "Unresolved"):
                    other.handoff(room, "try later")
                self.assertNotIn("pending", prompt_for(other.context(room)))
            finally:
                other.close()
            raise RuntimeError("unknown execution")

        with self.assertRaises(RuntimeError):
            s.send(self.home, "pending", busy)
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            s.handoff(room, "try later")
        self.assertEqual(s.events(self.home)[-1]["kind"], "turn.uncertain")

    def test_handoff_cannot_mask_active_room_turn(self):
        s = self.store
        room = s.fork(self.home, "topic")
        def running(events):
            with self.assertRaisesRegex(ValueError, "Unresolved"):
                s.handoff(room, "not done")
            return echo(events)
        s.send(room, "work", running)
        self.assertEqual(len(s.events(self.home)), 1)

    def test_handoff_atomic_on_write_failure(self):
        s = self.store
        room = s.fork(self.home, "topic")
        s.send(room, "ready", echo)
        s.db.execute("""CREATE TRIGGER fail BEFORE INSERT ON events
            WHEN NEW.kind='workroom.note' BEGIN SELECT RAISE(ABORT, 'full'); END""")
        before = s.events(room)
        with self.assertRaises(sqlite3.IntegrityError):
            s.handoff(room, "ok")
        self.assertEqual(s.events(room), before)
        s.db.execute("DROP TRIGGER fail")
        s.handoff(room, "ok")

    def test_demo_never_opens_user_db(self):
        unused = self.path.with_name("unused.sqlite3")
        text = subprocess.check_output(
            [sys.executable, "liminal.py", "--db", str(unused), "demo"], text=True)
        self.assertFalse(unused.exists())
        self.assertIn("simulated", text)
        self.assertNotIn("blue draft", text.split("2. Back home")[1])

    @patch("liminal.shutil.which", return_value="codex")
    @patch("liminal.subprocess.run")
    def test_actual_adapter_request_boundary(self, run, _which):
        requests = []

        def child(command, **kwargs):
            if "login" in command:
                return subprocess.CompletedProcess([], 0, "", "Logged in using ChatGPT")
            requests.append(json.loads(kwargs["input"].split("\n", 1)[1]))
            rows = [dict(type="thread.started", thread_id="fixture"),
                    dict(type="item.completed", item=dict(type="agent_message", text="OK")),
                    dict(type="turn.completed")]
            return subprocess.CompletedProcess([], 0, "\n".join(map(json.dumps, rows)), "")

        run.side_effect = child
        s = self.store
        s.send(self.home, "schedule", codex)
        room, _ = s.work(self.home, "release", "draft", codex)
        s.handoff(room, "approved")
        s.send(self.home, "continue", codex)
        self.assertEqual(requests[1]["recent_home"], requests[0] + [
            dict(seq=4, speaker="assistant", text="OK")])
        self.assertEqual(requests[1]["room"][-1]["text"], "draft")
        self.assertEqual(requests[2][-2], dict(seq=6, speaker="workroom.note",
                                              room_name="release", text="approved"))
        self.assertNotIn("draft", str(requests[2]))

    def test_cli_redirected_json_is_utf8_on_legacy_locales(self):
        room = self.store.fork(self.home, "文案")
        raw = subprocess.check_output(
            [sys.executable, "liminal.py", "--db", str(self.path), "preview", room],
            env=dict(os.environ, PYTHONIOENCODING="gbk"))
        self.assertEqual(json.loads(raw.decode("utf-8"))["room_name"], "文案")

    def test_agent_api_and_cli_interoperate(self):
        s = self.store
        cmd = [sys.executable, "liminal.py", "--db", str(self.path)]

        def cli(*args):
            return subprocess.check_output(cmd + list(args), text=True, encoding="utf-8",
                                           env=dict(os.environ, PYTHONIOENCODING="utf-8")).strip()

        room = cli("fork", self.home, "release")
        self.assertEqual(json.loads(cli("rooms", self.home))["session"], room)
        self.assertEqual(s.work(self.home, "release", "draft", echo), (room, "reply draft"))
        self.assertEqual(cli("handoff", room, "ready"), self.home)
        self.assertIn("ready", cli("preview", self.home))
        self.assertNotIn("draft", cli("preview", self.home))
        self.assertIn("draft", cli("preview", room))
