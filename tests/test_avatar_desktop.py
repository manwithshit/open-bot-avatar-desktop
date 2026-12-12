"""Regression suite: state machine, privacy projection, hook process behavior,
HTTP/SSE integration, semantic hook management, port isolation, and cleanup.

Run: python3 -B -m unittest discover -s tests -v
Uses only the stdlib; the bundled runtime works too:
  build/out/OpenBotAvatar.app/Contents/Resources/runtime/bin/python3 -B -m unittest discover -s tests -v
"""
import http.client
import json
import os
from pathlib import Path
import plistlib
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.request import urlopen
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "hookcore"))

from hookcore.projection import (
    AGENTS,
    ALLOWED_HOST_BUNDLES,
    _bundle_id_if_gui_app,
    _host_bundle_from_env,
    _outer_app_bundle_path,
    project,
    resolve_host_bundle_id,
    send,
)
from bridge.bridge import Bridge, server
from hookcore.rollback import remove
from hookcore import manager
from hookcore.manager import build_snippet, is_ours

PROJECTION = str(ROOT / "app" / "hookcore" / "projection.py")


def wb_project(raw):
    msg = project("workbuddy", raw)
    if msg:
        return dict(event=msg["event"], session=msg["session_hash"], tool=msg["tool_name"], error=msg["is_error"])


class StateMachine(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.b = Bridge(clock=lambda: self.t, dwell=1.5, done=5, stale=100)

    def post(self, event, session="abcdef123456", tool="", error=False):
        self.b.put(dict(event=event, session=session, tool=tool, error=error))
        return self.b.snapshot()["state"]

    def test_full_lifecycle(self):
        self.assertEqual(self.post("SessionStart"), "idle")
        self.assertEqual(self.post("UserPromptSubmit"), "thinking")
        self.assertEqual(self.post("PreToolUse", tool="Read"), "working")
        self.assertEqual(self.post("PostToolUse", tool="Read"), "working")
        self.t += 2
        self.assertEqual(self.b.snapshot()["state"], "thinking")
        self.assertEqual(self.post("PermissionRequest"), "waiting")
        self.assertEqual(self.post("PostToolUseFailure"), "blocked")
        self.assertEqual(self.post("Stop"), "done")
        self.t += 6
        self.assertEqual(self.b.snapshot()["state"], "idle")

    def test_late_start(self):
        self.post("UserPromptSubmit")
        self.assertEqual(self.post("SessionStart"), "thinking")

    def test_end_keeps_celebration(self):
        self.post("Stop")
        self.assertEqual(self.post("SessionEnd"), "done")
        self.t += 6
        self.assertEqual(self.b.snapshot()["state"], "idle")

    def test_abandoned_run_expires(self):
        self.post("PreToolUse")
        self.t += 101
        self.assertEqual(self.b.snapshot()["state"], "idle")

    def test_multiple_sessions(self):
        self.post("PermissionRequest")
        self.post("Stop", session="000000000001")
        self.assertEqual(self.b.snapshot()["state"], "waiting")
        self.assertEqual(self.post("SessionEnd"), "done")

    def test_notice_then_resume(self):
        self.assertEqual(self.post("Notification"), "waiting")
        self.assertEqual(self.post("PreToolUse"), "working")

    def test_error_inside_success_event(self):
        self.assertEqual(self.post("PostToolUse", tool="Bash", error=True), "blocked")

    def test_history_is_bounded(self):
        for _ in range(50):
            self.post("UserPromptSubmit")
        self.assertEqual(len(self.b.snapshot()["events"]), 36)


class Privacy(unittest.TestCase):
    def test_minimal_projection(self):
        raw = dict(session_id="private-session", hook_event_name="PostToolUse", tool_name="some-sensitive-name",
                   prompt="private prompt", tool_input={"key": "PRIVATE"},
                   tool_response={"stdout": "sensitive file", "is_error": True}, env={"fake_secret": "sample"})
        msg = wb_project(raw)
        self.assertEqual(set(msg), {"event", "session", "tool", "error"})
        self.assertEqual(msg["tool"], "Other")
        self.assertTrue(msg["error"])
        self.assertNotIn("private", json.dumps(msg))
        self.assertEqual(len(msg["session"]), 12)

    def test_auth_notifications_ignored(self):
        self.assertIsNone(wb_project(dict(session_id="x", hook_event_name="Notification", notification_type="auth_success")))
        self.assertIsNone(wb_project(dict(hook_event_name="SessionStart")))

    def test_permission_notice(self):
        self.assertEqual(wb_project(dict(session_id="x", hook_event_name="Notification", notification_type="permission_prompt"))["event"], "Notification")
        self.assertEqual(wb_project(dict(session_id="x", hook_event_name="Notification", notification_type="elicitation_dialog"))["event"], "Notification")

    def test_idle_prompt_ignored(self):
        # WorkBuddy / Claude emit idle_prompt after 60s of inactivity; it must NOT trigger 'waiting'.
        for agent in ("workbuddy", "claude"):
            self.assertIsNone(project(agent, dict(session_id="x", hook_event_name="Notification", notification_type="idle_prompt")))
            self.assertIsNone(project(agent, dict(session_id="x", hook_event_name="Notification")))

    def test_explicit_question_waits_then_resumes_without_leaking_choices(self):
        for agent, tool in (("workbuddy", "AskUserQuestion"), ("workbuddy", "ask_followup_question"),
                            ("claude", "AskUserQuestion"), ("codex", "request_user_input")):
            with self.subTest(agent=agent, tool=tool):
                raw = dict(session_id="private", hook_event_name="PreToolUse", tool_name=tool,
                           tool_input={"questions": ["SECRET"]})
                bridge = Bridge()
                bridge.put(project(agent, raw))
                snap = bridge.snapshot()
                self.assertEqual(snap["agents"][agent], {"state": "waiting", "tool": "Ask", "sessions": 1})
                self.assertNotIn("SECRET", json.dumps(snap))
                bridge.put(project(agent, dict(raw, hook_event_name="PostToolUse")))
                self.assertEqual(bridge.snapshot()["agents"][agent]["state"], "thinking")
        self.assertEqual(wb_project(dict(session_id="x", hook_event_name="PreToolUse",
                                         tool_name="UnknownQuestion"))["tool"], "Other")

    def test_unknown_event(self):
        self.assertIsNone(wb_project(dict(session_id="x", hook_event_name="unknown")))

    def test_rollback_preserves_sibling_hook(self):
        target = {"type": "command", "command": "companion"}
        other = {"type": "command", "command": "user"}
        cfg = {"sandbox": {}, "hooks": {"Stop": [{"hooks": [target, other]}]}}
        remove(cfg, {"hooks": {"Stop": [{"hooks": [target]}]}})
        self.assertEqual(cfg, {"sandbox": {}, "hooks": {"Stop": [{"hooks": [other]}]}})


class HookProcess(unittest.TestCase):
    def hook(self, data, port):
        start = time.monotonic()
        p = subprocess.run([sys.executable, "-B", PROJECTION, "--agent", "workbuddy"],
                           input=data, capture_output=True, timeout=1.5,
                           env=dict(os.environ, OPEN_BOT_AVATAR_PORT=str(port)))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
        return time.monotonic() - start

    def test_empty(self):
        self.assertLess(self.hook(b"", 1), 0.3)

    def test_malformed(self):
        self.assertLess(self.hook(b"{", 1), 0.3)

    def test_service_closed(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            self.assertLess(self.hook(b'{"session_id":"x","hook_event_name":"Stop"}', port), 0.3)

    def test_unresponsive_service(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            self.assertLess(self.hook(b'{"session_id":"x","hook_event_name":"Stop"}', listener.getsockname()[1]), 0.45)


class HttpIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = server(0)
        cls.loop = threading.Thread(target=cls.s.serve_forever, daemon=True)
        cls.loop.start()
        cls.port = cls.s.server_port
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown()
        cls.s.server_close()
        cls.loop.join()

    def sse(self, last=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        conn.request("GET", "/events", headers={"Last-Event-ID": str(last)} if last else {})
        self.addCleanup(conn.close)
        response = conn.getresponse()
        self.addCleanup(response.close)
        return response

    def next_event(self, response):
        while True:
            line = response.readline()
            if line.startswith(b"data: "):
                return json.loads(line[6:])

    def test_sse_hook_private_and_reconnect(self):
        stream = self.sse()
        before = self.next_event(stream)["seq"]
        start = time.monotonic()
        subprocess.run([sys.executable, "-B", PROJECTION, "--agent", "workbuddy"],
                       env=dict(os.environ, OPEN_BOT_AVATAR_PORT=str(self.port)),
                       input=b'{"session_id":"hidden-id","hook_event_name":"PreToolUse","tool_name":"Read","tool_input":{"text":"NEVER-SAVE"},"env":{"secret":"NEVER-SAVE"},"prompt":"NEVER-SAVE"}',
                       check=True)
        snap = self.next_event(stream)
        elapsed = time.monotonic() - start
        print(f"Hook process through SSE {elapsed*1000:.1f} ms")
        self.assertLess(elapsed, 0.5)
        self.assertGreater(snap["seq"], before)
        stream.close()
        self.assertEqual(self.next_event(self.sse(before)), snap)
        with urlopen(self.base + "/state") as r:
            self.assertEqual(snap, json.load(r))
        self.assertNotIn("NEVER-SAVE", json.dumps(snap))
        self.assertNotIn("hidden-id", json.dumps(snap))

    def test_cross_origin_and_host_rejected(self):
        for headers in ({"Origin": "https://other.example"}, {"Host": "other.example"}):
            conn = http.client.HTTPConnection("127.0.0.1", self.port)
            conn.request("POST", "/hook", "{}", headers)
            self.assertEqual(conn.getresponse().status, 403)
            conn.close()

    def test_invalid_payload_rejected(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("POST", "/hook", '{"event":"Stop","session":"my text"}', {"Content-Type": "application/json"})
        self.assertEqual(c.getresponse().status, 400)
        c.close()


class Zoo(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.bridge = Bridge(clock=lambda: self.t, done=8, stale=30)
        self.sid = "07d1e3a900ff"

    def emit(self, agent, event, tool="", sid=None):
        self.bridge.put(dict(agent=agent, event=event, session_hash=sid or self.sid, tool_name=tool))

    def test_same_session_hash_across_engines(self):
        self.emit("workbuddy", "PermissionRequest", "Bash")
        self.emit("claude", "PreToolUse", "Read")
        self.emit("codex", "agent-turn-complete")
        self.emit("antigravity", "PostToolUse", "Bash")
        self.bridge.put(dict(agent="antigravity", event="PostToolUse", session_hash=self.sid, tool_name="Bash", is_error=True))
        snap = self.bridge.snapshot()
        self.assertEqual(list(snap["agents"].keys()), ["workbuddy", "claude", "codex", "antigravity"])
        self.assertEqual([v["state"] for v in snap["agents"].values()], ["waiting", "working", "done", "blocked"])
        self.assertEqual(snap["tool"], "Bash")
        self.assertEqual([e["event"] for e in snap["events"]], ["PermissionRequest"])

    def test_independent_retirement(self):
        self.emit("claude", "UserPromptSubmit")
        self.emit("codex", "Stop")
        self.t = 9
        snapshot = self.bridge.snapshot()["agents"]
        self.assertEqual(snapshot["codex"]["sessions"], 0)
        self.assertEqual(snapshot["claude"]["state"], "thinking")

    def test_one_engine_cannot_evict_another(self):
        self.emit("workbuddy", "PreToolUse", "Read")
        for n in range(131):
            self.emit("codex", "UserPromptSubmit", sid=f"{n:012x}")
        snapshot = self.bridge.snapshot()["agents"]
        self.assertEqual(snapshot["codex"]["sessions"], 128)
        self.assertEqual(snapshot["workbuddy"]["state"], "working")

    def test_antigravity_lifecycle_and_post_invocation_preserves_state(self):
        self.emit("antigravity", "SessionStart")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "idle")
        self.emit("antigravity", "PreInvocation")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "thinking")
        self.emit("antigravity", "PreToolUse", "Bash")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"], {"state": "working", "tool": "Bash", "sessions": 1})
        self.emit("antigravity", "PostToolUse", "Bash")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "working")
        self.emit("antigravity", "PostInvocation")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "working")
        self.t = 2
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "thinking")
        self.emit("antigravity", "PermissionRequest", "Ask")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"], {"state": "waiting", "tool": "Ask", "sessions": 1})
        self.bridge.put(dict(agent="antigravity", event="PostToolUse", session_hash=self.sid, tool_name="Bash", is_error=True))
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "blocked")
        self.emit("antigravity", "Stop")
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "done")
        self.t = 11
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "idle")
        self.bridge.put(dict(agent="antigravity", event="Stop", session_hash=self.sid, tool_name="", is_error=True))
        self.assertEqual(self.bridge.snapshot()["agents"]["antigravity"]["state"], "blocked")

    def test_engine_boundaries(self):
        for agent, event in (("doubao", "Stop"), ("qwenwork", "session.error"), ("antigravity", "UserPromptSubmit"), ("claude", "agent-turn-complete")):
            with self.assertRaises(ValueError):
                self.emit(agent, event)

    def test_lifecycle_six_fields(self):
        raw = dict(session_id="private", hook_event_name="PostToolUse", tool_name="Read", tool_input={"file_path": "PRIVATE"},
                   tool_response={"stdout": "PRIVATE"}, transcript_path="PRIVATE", permission_mode="default")
        for agent in ("workbuddy", "claude", "codex"):
            msg = project(agent, raw)
            self.assertEqual(set(msg), {"agent", "event", "tool_name", "session_hash", "is_error", "ts"})
            self.assertNotIn("PRIVATE", json.dumps(msg))
            self.assertEqual(msg["tool_name"], "Read")

    def test_antigravity_projection_and_redaction(self):
        base = {
            "conversationId": "secret-conv-123",
            "workspacePaths": ["/SECRET/path"],
            "transcriptPath": "/SECRET/transcript.jsonl",
            "lastUserInput": "SECRET prompt",
            "modelName": "gemini-pro",
        }
        msg = project("antigravity", {**base, "hookEventName": "PreToolUse", "toolCall": {"name": "run_command", "args": {"CommandLine": "SECRET"}}})
        self.assertEqual(set(msg), {"agent", "event", "tool_name", "session_hash", "is_error", "ts"})
        self.assertEqual((msg["agent"], msg["event"], msg["tool_name"], msg["is_error"]), ("antigravity", "PreToolUse", "Bash", False))
        self.assertNotIn("SECRET", json.dumps(msg))
        self.assertNotIn("secret-conv-123", json.dumps(msg))

        ask = project("antigravity", {**base, "hookEventName": "PreToolUse", "toolCall": {"name": "ask_question", "args": {}}})
        self.assertEqual((ask["event"], ask["tool_name"]), ("PermissionRequest", "Ask"))

        browser = project("antigravity", {**base, "hookEventName": "PreToolUse", "toolCall": {"name": "preview_snapshot", "args": {}}})
        self.assertEqual(browser["tool_name"], "Browser")

        post_err = project("antigravity", {**base, "hookEventName": "PostToolUse", "toolCall": {"name": "run_command"}, "error": "exit status 1"})
        self.assertTrue(post_err["is_error"])

        stop_ok = project("antigravity", {**base, "hookEventName": "Stop", "terminationReason": "NO_TOOL_CALL", "error": ""})
        self.assertFalse(stop_ok["is_error"])

        stop_err = project("antigravity", {**base, "hookEventName": "Stop", "terminationReason": "ERROR", "error": ""})
        self.assertTrue(stop_err["is_error"])

    def test_antigravity_cli_stdout_contract(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            closed_port = s.getsockname()[1]
        env = dict(os.environ, OPEN_BOT_AVATAR_PORT=str(closed_port))
        for ev in ("PreToolUse", "Stop", "PostToolUse", "PreInvocation", "SessionStart"):
            for payload in (b"", b"{bad-json", b'{"conversationId":"c1"}'):
                p = subprocess.run([sys.executable, "-BS", PROJECTION, "--agent", "antigravity", "--event", ev],
                                   input=payload, capture_output=True, timeout=1.5, env=env)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))

    def test_antigravity_live_bridge_sse(self):
        with server(0) as httpd:
            loop = threading.Thread(target=httpd.serve_forever, daemon=True)
            loop.start()
            try:
                payload = json.dumps({
                    "conversationId": "conv-live-01",
                    "hookEventName": "PreToolUse",
                    "lastUserInput": "NEVER-LEAK",
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "NEVER-LEAK"}},
                }).encode()
                p = subprocess.run([sys.executable, "-BS", PROJECTION, "--agent", "antigravity", "--event", "PreToolUse"],
                                   input=payload, capture_output=True, timeout=1.5,
                                   env=dict(os.environ, OPEN_BOT_AVATAR_PORT=str(httpd.server_port)))
                self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"", b""))
                with urlopen(f"http://127.0.0.1:{httpd.server_port}/state", timeout=2) as response:
                    snap = json.load(response)
                self.assertEqual(snap["agents"]["antigravity"], {"state": "working", "tool": "Bash", "sessions": 1})
                self.assertNotIn("NEVER-LEAK", json.dumps(snap))
            finally:
                httpd.shutdown()
                loop.join()

    def test_codex_argv_projection(self):
        raw = {"thread-id": "private", "type": "agent-turn-complete", "last-assistant-message": "PRIVATE", "input-messages": ["PRIVATE"]}
        msg = project("codex", raw)
        self.assertEqual(msg["event"], "agent-turn-complete")
        self.assertNotIn("PRIVATE", json.dumps(msg))
        self.assertIsNone(project("claude", raw))

    def test_sse_multi_snapshot(self):
        with server(0) as httpd:
            loop = threading.Thread(target=httpd.serve_forever, daemon=True)
            loop.start()
            try:
                httpd.bridge.put(dict(agent="claude", event="PreToolUse", session_hash=self.sid, tool_name="Read"))
                with urlopen(f"http://127.0.0.1:{httpd.server_port}/events", timeout=2) as response:
                    response.readline()
                    snapshot = json.loads(response.readline()[6:])
                self.assertEqual(snapshot["state"], "idle")
                self.assertEqual(snapshot["agents"]["claude"]["tool"], "Read")
            finally:
                httpd.shutdown()
                loop.join()

    def test_hook_silent_on_incomplete_pipe(self):
        proc = subprocess.Popen([sys.executable, "-BS", PROJECTION, "--agent", "claude"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.assertEqual(proc.wait(timeout=0.8), 0)
            self.assertEqual(proc.communicate(), (b"", b""))
        finally:
            proc.kill()
            proc.wait()

    def test_delayed_stdin_100ms_is_received(self):
        with server(0) as httpd:
            loop = threading.Thread(target=httpd.serve_forever, daemon=True)
            loop.start()
            try:
                proc = subprocess.Popen(
                    [sys.executable, "-BS", PROJECTION, "--agent", "claude"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=dict(os.environ, OPEN_BOT_AVATAR_PORT=str(httpd.server_port)),
                )
                try:
                    time.sleep(0.10)
                    out, err = proc.communicate(
                        b'{"session_id":"slow-pipe","hook_event_name":"PreToolUse","tool_name":"Read"}',
                        timeout=1.5,
                    )
                    self.assertEqual((proc.returncode, out, err), (0, b"", b""))
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                snap = httpd.bridge.snapshot()
                self.assertEqual(snap["agents"]["claude"], {"state": "working", "tool": "Read", "sessions": 1})
            finally:
                httpd.shutdown()
                loop.join()


class HookManagement(unittest.TestCase):
    """Semantic install/status/uninstall against a throwaway HOME."""

    def setUp(self):
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPEN_BOT_AVATAR_PORT"):
            os.environ.pop(key, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.support = self.home / "support"
        os.environ["OPEN_BOT_AVATAR_HOME"] = str(self.support)
        self.addCleanup(os.environ.pop, "OPEN_BOT_AVATAR_HOME", None)
        self.helper = str(self.support / "helper" / "avatar-hook")
        for rel in (".workbuddy", ".claude", ".codex", ".gemini/config"):
            (self.home / rel).mkdir(parents=True)

    def test_install_backup_idempotent_and_uninstall(self):
        wb_orig = {"sandbox": {"extraAllowWrite": ["~/.tmp"]}}
        cl_orig = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "keep-me"}]}]}}
        codex_toml = 'notify = ["echo", "keep"]\n'
        agy_orig = {"custom-hook": {"Stop": [{"type": "command", "command": "keep-agy"}]}}
        (self.home / ".workbuddy/settings.json").write_text(json.dumps(wb_orig))
        (self.home / ".claude/settings.json").write_text(json.dumps(cl_orig))
        (self.home / ".codex/config.toml").write_text(codex_toml)
        (self.home / ".gemini/config/hooks.json").write_text(json.dumps(agy_orig))

        for agent in AGENTS:
            manager.install(agent, self.home)
            manager.install(agent, self.home)  # idempotent
            self.assertTrue(manager.status(agent, self.home)["installed"], agent)
        self.assertEqual(len(list((self.home / ".workbuddy").glob("settings.json.bak-avatar-*"))), 1)
        self.assertEqual((self.home / ".codex/config.toml").read_text(), codex_toml)

        # No duplicated handlers after double install.
        cl = json.loads((self.home / ".claude/settings.json").read_text())
        stop_handlers = [h for grp in cl["hooks"]["Stop"] for h in grp["hooks"]]
        self.assertEqual(sum(1 for h in stop_handlers if is_ours(h, "claude")), 1)
        self.assertIn({"type": "command", "command": "keep-me"}, stop_handlers)

        for agent in AGENTS:
            manager.uninstall(agent, self.home)
            self.assertFalse(manager.status(agent, self.home)["installed"], agent)
        self.assertEqual(json.loads((self.home / ".workbuddy/settings.json").read_text()), wb_orig)
        self.assertEqual(json.loads((self.home / ".claude/settings.json").read_text()), cl_orig)
        self.assertFalse((self.home / ".codex/hooks.json").exists())
        self.assertEqual(json.loads((self.home / ".gemini/config/hooks.json").read_text()), agy_orig)
        self.assertEqual((self.home / ".codex/config.toml").read_text(), codex_toml)

    def test_legacy_demo_hooks_never_touched(self):
        legacy = {"type": "command",
                  "command": "/usr/bin/python3 -B '/Users/someone/Vault/works/demo/agent_hook.py' --agent claude",
                  "timeout": 5}
        third = {"type": "command", "command": "/usr/local/bin/my-own-observer --agent claude"}
        cfg = {"hooks": {"Stop": [{"hooks": [legacy, third]}]}}
        path = self.home / ".claude/settings.json"
        path.write_text(json.dumps(cfg))
        manager.install("claude", self.home)
        manager.uninstall("claude", self.home)
        after = json.loads(path.read_text())
        self.assertEqual(after["hooks"]["Stop"][0]["hooks"], [legacy, third])

    def test_same_named_external_helper_preserved(self):
        old_helper = "/Applications/OldLocation.app/helper/avatar-hook"
        stale = {"type": "command", "command": f'"{old_helper}" --agent codex', "timeout": 3}
        cfg = {"hooks": {"Stop": [{"hooks": [stale]}]}}
        path = self.home / ".codex/hooks.json"
        path.write_text(json.dumps(cfg))
        manager.install("codex", self.home)
        after = json.loads(path.read_text())
        handlers = [h for grp in after["hooks"]["Stop"] for h in grp["hooks"]]
        self.assertEqual(len(handlers), 2)
        self.assertIn(stale, handlers)
        manager.uninstall("codex", self.home)
        self.assertEqual(json.loads(path.read_text()), cfg)

    def test_t3_discovery_no_hardcoded_hash(self):
        random_hash = "f" * 64
        t3_cfg = self.home / f".t3/userdata/providers/antigravity/{random_hash}/config"
        t3_cfg.mkdir(parents=True)
        (t3_cfg / "hooks.json").write_text(json.dumps({"other-hook": {"Stop": [{"type": "command", "command": "keep"}]}}))
        manager.install("antigravity", self.home)
        merged = json.loads((t3_cfg / "hooks.json").read_text())
        self.assertIn("open-bot-avatar", merged)
        self.assertIn("other-hook", merged)
        self.assertTrue(manager.status("antigravity", self.home)["t3"][0]["exists"])
        manager.uninstall("antigravity", self.home)
        after = json.loads((t3_cfg / "hooks.json").read_text())
        self.assertEqual(after, {"other-hook": {"Stop": [{"type": "command", "command": "keep"}]}})

    def test_t3_dir_override_config(self):
        custom = self.home / "elsewhere" / "agy-config"
        custom.mkdir(parents=True)
        self.support.mkdir(parents=True)
        (self.support / "config.json").write_text(json.dumps({"t3AntigravityConfigDirs": [str(custom)]}))
        found = manager.discover_t3_hook_paths(self.home)
        self.assertEqual(found, [custom / "hooks.json"])

    def test_t3_link_to_primary_hooks_survives_disconnect(self):
        primary = self.home / ".gemini/config/hooks.json"
        primary.parent.mkdir(parents=True, exist_ok=True)
        original = {"other-observer": {"Stop": []}}
        primary.write_text(json.dumps(original))
        link = self.home / ".t3/userdata/providers/antigravity/profile/config/hooks.json"
        link.parent.mkdir(parents=True)
        link.symlink_to(primary)
        manager.install("antigravity", self.home)
        manager.uninstall("antigravity", self.home)
        self.assertTrue(link.is_symlink())
        self.assertTrue(link.samefile(primary))
        self.assertEqual(json.loads(primary.read_text()), original)

    def test_foreign_symlink_preserved(self):
        t3_cfg = self.home / ".t3/userdata/providers/antigravity/abc123/config"
        t3_cfg.mkdir(parents=True)
        foreign_target = self.home / "foreign.json"
        foreign_target.write_text("{}")
        link = t3_cfg / "hooks.json"
        link.symlink_to(foreign_target)
        manager.install("antigravity", self.home)
        self.assertTrue(link.is_symlink())
        manager.uninstall("antigravity", self.home)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), str(foreign_target))

    def test_malformed_existing_config_raises_not_overwrites(self):
        path = self.home / ".claude/settings.json"
        path.write_text("{ not json")
        with self.assertRaises(ValueError):
            manager.install("claude", self.home)
        self.assertEqual(path.read_text(), "{ not json")

    def test_rollback_each_generated_snippet(self):
        for agent in ("workbuddy", "claude", "codex"):
            snippet = build_snippet(agent, self.helper)
            cfg = json.loads(json.dumps(snippet))
            sibling = {"type": "command", "command": "some-other-hook"}
            cfg["hooks"]["Stop"][0]["hooks"].append(sibling)
            remove(cfg, snippet)
            self.assertEqual(cfg, {"hooks": {"Stop": [{"hooks": [sibling]}]}})
        agy_snippet = build_snippet("antigravity", self.helper)
        agy_cfg = json.loads(json.dumps(agy_snippet))
        agy_cfg["user-linter"] = {"PostToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": "lint"}]}]}
        remove(agy_cfg, agy_snippet)
        self.assertEqual(agy_cfg, {"user-linter": {"PostToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": "lint"}]}]}})

    def test_codebuddy_cli_only_and_dual_workbuddy_targets(self):
        # Case A: only ~/.codebuddy exists -> installs directly there without creating ~/.workbuddy.
        with tempfile.TemporaryDirectory() as tmp_a:
            home_a = Path(tmp_a)
            (home_a / ".codebuddy").mkdir()
            manager.install("workbuddy", home_a)
            self.assertTrue((home_a / ".codebuddy/settings.json").is_file())
            self.assertFalse((home_a / ".workbuddy").exists())
            st_a = manager.status("workbuddy", home_a)
            self.assertTrue(st_a["installed"])
            self.assertEqual(st_a["path"], str(home_a / ".codebuddy/settings.json"))
            manager.uninstall("workbuddy", home_a)
            self.assertFalse(manager.status("workbuddy", home_a)["installed"])

        # Case B: both ~/.workbuddy and ~/.codebuddy exist -> installs and uninstalls both.
        (self.home / ".codebuddy").mkdir()
        manager.install("workbuddy", self.home)
        st = manager.status("workbuddy", self.home)
        self.assertTrue(st["installed"])
        self.assertFalse(st["partial"])
        self.assertEqual(
            st["paths"],
            [str(self.home / ".workbuddy/settings.json"), str(self.home / ".codebuddy/settings.json")],
        )
        self.assertTrue((self.home / ".codebuddy/settings.json").is_file())
        manager.uninstall("workbuddy", self.home)
        self.assertFalse(manager.status("workbuddy", self.home)["installed"])
        self.assertFalse((self.home / ".codebuddy/settings.json").exists())

    def test_env_var_config_dirs_claude_and_codex(self):
        custom_claude = self.home / "custom-claude"
        custom_codex = self.home / "custom-codex"
        custom_claude.mkdir()
        custom_codex.mkdir()
        old_cl = os.environ.get("CLAUDE_CONFIG_DIR")
        old_cx = os.environ.get("CODEX_HOME")
        os.environ["CLAUDE_CONFIG_DIR"] = str(custom_claude)
        os.environ["CODEX_HOME"] = str(custom_codex)
        try:
            manager.install("claude", self.home)
            manager.install("codex", self.home)
            self.assertTrue((custom_claude / "settings.json").is_file())
            self.assertTrue((custom_codex / "hooks.json").is_file())
            self.assertFalse((self.home / ".claude/settings.json").exists())
            self.assertFalse((self.home / ".codex/hooks.json").exists())
            self.assertTrue(manager.status("claude", self.home)["installed"])
            self.assertTrue(manager.status("codex", self.home)["installed"])
            manager.uninstall("claude", self.home)
            manager.uninstall("codex", self.home)
            self.assertFalse((custom_codex / "hooks.json").exists())
        finally:
            if old_cl is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = old_cl
            if old_cx is None:
                os.environ.pop("CODEX_HOME", None)
            else:
                os.environ["CODEX_HOME"] = old_cx

    def test_disabled_hook_flags_detected(self):
        (self.home / ".claude/settings.json").write_text(json.dumps({"disableAllHooks": True}))
        manager.install("claude", self.home)
        cl_st = manager.status("claude", self.home)
        self.assertTrue(cl_st["disabled_by_config"])
        self.assertTrue(any("disableAllHooks" in w for w in cl_st["warnings"]))

        manager.install("antigravity", self.home)
        agy_path = self.home / ".gemini/config/hooks.json"
        agy_cfg = json.loads(agy_path.read_text())
        agy_cfg["open-bot-avatar"]["enabled"] = False
        agy_path.write_text(json.dumps(agy_cfg))
        agy_st = manager.status("antigravity", self.home)
        self.assertTrue(agy_st["disabled_by_config"])
        self.assertTrue(any("enabled" in w for w in agy_st["warnings"]))

        (self.home / ".codex/config.toml").write_text("[features]\ncodex_hooks = false\n")
        manager.install("codex", self.home)
        cx_st = manager.status("codex", self.home)
        self.assertTrue(cx_st["disabled_by_config"])
        self.assertTrue(any("codex_hooks" in w or "hooks" in w for w in cx_st["warnings"]))

        # Verify actual Codex CLI 0.173+ [features] hooks = false key is also detected.
        (self.home / ".codex/config.toml").write_text("[features]\nhooks = false\n")
        cx_st2 = manager.status("codex", self.home)
        self.assertTrue(cx_st2["disabled_by_config"])

    def test_symlink_to_unhooked_target_not_false_positive(self):
        (self.home / ".codebuddy").mkdir()
        unhooked = self.home / "external_codebuddy.json"
        unhooked.write_text("{}")
        cb_link = self.home / ".codebuddy/settings.json"
        cb_link.symlink_to(unhooked)
        manager.install("workbuddy", self.home)
        self.assertTrue(cb_link.is_symlink())
        self.assertEqual(json.loads(unhooked.read_text()), {})
        st = manager.status("workbuddy", self.home)
        self.assertFalse(st["installed"])
        self.assertTrue(st["partial"])
        self.assertTrue(any("软链接" in w for w in st["warnings"]))

    def test_multi_target_uninstall_atomic_and_skip_invalid(self):
        (self.home / ".codebuddy").mkdir()
        manager.install("workbuddy", self.home)
        wb_path = self.home / ".workbuddy/settings.json"
        cb_path = self.home / ".codebuddy/settings.json"
        wb_before = wb_path.read_text()
        cb_path.write_text("{ broken json")

        # Default atomic uninstall aborts without touching WorkBuddy.
        with self.assertRaises(ValueError):
            manager.uninstall("workbuddy", self.home)
        self.assertEqual(wb_path.read_text(), wb_before)

        # Explicit skip_invalid disconnects WorkBuddy cleanly and leaves broken CodeBuddy untouched.
        out = manager.uninstall("workbuddy", self.home, skip_invalid=True)
        self.assertTrue(out["changed"])
        self.assertEqual(cb_path.read_text(), "{ broken json")
        self.assertFalse(manager.status("workbuddy", self.home)["any_installed"])

    def test_commit_concurrent_edit_and_backup_preserved_on_rollback_failure(self):
        from unittest import mock

        (self.home / ".codebuddy").mkdir()
        wb_path = self.home / ".workbuddy/settings.json"
        cb_path = self.home / ".codebuddy/settings.json"
        wb_path.write_text(json.dumps({"userKey": 1}))
        cb_path.write_text(json.dumps({"cliKey": 2}))

        # 1. Concurrent edit between prepare and commit must abort without clobbering.
        snippet = build_snippet("workbuddy", self.helper)
        prepared = [manager._prepare_install_target(wb_path, "workbuddy", "hooks", snippet)]
        wb_path.write_text(json.dumps({"userKey": 1, "concurrent": True}))
        with self.assertRaises(RuntimeError):
            manager._commit_prepared_targets(prepared)
        self.assertEqual(json.loads(wb_path.read_text()), {"userKey": 1, "concurrent": True})

        # 2. If second target fails AND first target rollback fails, first target's backup MUST survive.
        wb_path.write_text(json.dumps({"userKey": 1}))
        real_write = manager._atomic_write_json
        calls = {"n": 0}

        def fail_second(path, data, default_mode=0o644):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated disk full on second target")
            return real_write(path, data, default_mode=default_mode)

        with mock.patch.object(manager, "_atomic_write_json", side_effect=fail_second), \
             mock.patch.object(manager, "_restore_item", side_effect=OSError("simulated rollback failure")):
            with self.assertRaises(RuntimeError) as ctx:
                manager.install("workbuddy", self.home)
        self.assertIn("备份保留", str(ctx.exception))
        backups = list(wb_path.parent.glob("settings.json.bak-avatar-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads(backups[0].read_text()), {"userKey": 1})

    def test_ensure_helper_restores_lost_execute_bit(self):
        from hookcore.provision import ensure_helper
        fake_app = self.home / "OpenBotAvatar.app"
        fake_app.mkdir()
        helper = Path(ensure_helper(app_bundle=fake_app))
        self.assertTrue(os.access(helper, os.X_OK))
        os.chmod(helper, 0o644)
        self.assertFalse(os.access(helper, os.X_OK))
        ensure_helper(app_bundle=fake_app)
        self.assertTrue(os.access(helper, os.X_OK))

    def test_multi_target_install_aborts_before_touching_primary(self):
        primary = self.home / ".gemini/config/hooks.json"
        orig = {"other": {"Stop": []}}
        primary.write_text(json.dumps(orig))
        t3_cfg = self.home / ".t3/userdata/providers/antigravity/badhash/config"
        t3_cfg.mkdir(parents=True)
        (t3_cfg / "hooks.json").write_text("{ broken json")
        with self.assertRaises(ValueError):
            manager.install("antigravity", self.home)
        # Primary file must remain completely untouched and have no orphan backup.
        self.assertEqual(json.loads(primary.read_text()), orig)
        self.assertEqual(list(primary.parent.glob("hooks.json.bak-avatar-*")), [])

    def test_ephemeral_bundle_location_rejected_by_provision(self):
        from hookcore.provision import bundle_location_warning, ensure_helper
        self.assertIsNotNone(bundle_location_warning("/Volumes/桌宠小聚落 · 安装/OpenBotAvatar.app"))
        self.assertIsNotNone(bundle_location_warning("/private/var/folders/xx/yy/T/AppTranslocation/1234/d/OpenBotAvatar.app"))
        self.assertIsNone(bundle_location_warning("/Applications/OpenBotAvatar.app"))
        with self.assertRaises(ValueError):
            ensure_helper(app_bundle="/Volumes/DMG/OpenBotAvatar.app")

    def test_helper_wrapper_works_with_empty_path_and_mismatched_home(self):
        from hookcore.provision import ensure_helper
        spaced_support = self.home / "Support With Spaces" / "OpenBotAvatar"
        old_home_env = os.environ.get("OPEN_BOT_AVATAR_HOME")
        os.environ["OPEN_BOT_AVATAR_HOME"] = str(spaced_support)
        try:
            # Build a fake .app layout pointing to sys.executable and repo projection.py
            fake_app = self.home / "Apps With Spaces" / "OpenBotAvatar.app"
            rt_bin = fake_app / "Contents/Resources/runtime/bin"
            hc_dir = fake_app / "Contents/Resources/hookcore"
            rt_bin.mkdir(parents=True)
            hc_dir.mkdir(parents=True)
            (rt_bin / "python3").symlink_to(sys.executable)
            (hc_dir / "projection.py").symlink_to(PROJECTION)
            helper = ensure_helper(app_bundle=fake_app)

            with server(0) as httpd:
                loop = threading.Thread(target=httpd.serve_forever, daemon=True)
                loop.start()
                try:
                    (spaced_support / "runtime.json").write_text(json.dumps({"port": httpd.server_port, "pid": os.getpid()}))
                    # Run helper with empty PATH, mismatched HOME, and NO OPEN_BOT_AVATAR_HOME env!
                    res = subprocess.run(
                        [helper, "--agent", "claude"],
                        input=b'{"session_id":"env-empty-1","hook_event_name":"PreToolUse","tool_name":"Read"}',
                        capture_output=True,
                        timeout=2.0,
                        env={"HOME": "/nonexistent/other/user", "PATH": ""},
                    )
                    self.assertEqual((res.returncode, res.stdout, res.stderr), (0, b"", b""))
                    snap = httpd.bridge.snapshot()
                    self.assertEqual(snap["agents"]["claude"], {"state": "working", "tool": "Read", "sessions": 1})
                finally:
                    httpd.shutdown()
                    loop.join()
        finally:
            if old_home_env is None:
                os.environ.pop("OPEN_BOT_AVATAR_HOME", None)
            else:
                os.environ["OPEN_BOT_AVATAR_HOME"] = old_home_env


class PortIsolation(unittest.TestCase):
    def test_conflicting_port_falls_back_to_isolated_port(self):
        with socket.socket() as squatter:
            squatter.bind(("127.0.0.1", 0))
            squatter.listen()
            taken = squatter.getsockname()[1]
            httpd = server(taken)
            try:
                self.assertNotEqual(httpd.server_port, taken)
                self.assertGreater(httpd.server_port, 0)
            finally:
                httpd.server_close()

    def test_port_file_roundtrip_and_hook_resolution(self):
        from hookcore.projection import resolve_port, support_dir, PORT_FILE_NAME
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["OPEN_BOT_AVATAR_HOME"] = tmp
            try:
                os.environ.pop("OPEN_BOT_AVATAR_PORT", None)
                self.assertIsNone(resolve_port())  # default when app not running
                Path(tmp, PORT_FILE_NAME).write_text(json.dumps({"port": 45123, "pid": 1}))
                self.assertEqual(resolve_port(), 45123)
                Path(tmp, PORT_FILE_NAME).write_text("{bad")
                self.assertIsNone(resolve_port())
            finally:
                os.environ.pop("OPEN_BOT_AVATAR_HOME", None)

    def test_late_start_after_parent_exit_never_publishes(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, "-B", str(ROOT / "app/bridge/bridge.py")],
                                  env=dict(os.environ, OPEN_BOT_AVATAR_HOME=tmp, OPEN_BOT_AVATAR_PARENT_PID="0"),
                                  capture_output=True, timeout=3)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(proc.stdout)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_bridge_lock_prevents_second_instance_clobbering_runtime(self):
        bridge_script = str(ROOT / "app" / "bridge" / "bridge.py")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, OPEN_BOT_AVATAR_HOME=tmp)
            p1 = subprocess.Popen(
                [sys.executable, "-B", bridge_script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            try:
                port_line = p1.stdout.readline().decode().strip()
                self.assertTrue(port_line.isdigit(), f"unexpected port line: {port_line!r}")
                port1 = int(port_line)
                rt_path = Path(tmp) / "runtime.json"
                rt1 = json.loads(rt_path.read_text())
                self.assertEqual(rt1["port"], port1)
                self.assertEqual(rt1["pid"], p1.pid)

                # Second bridge for the same support dir must fail with exit 17 and leave runtime.json intact.
                p2 = subprocess.run(
                    [sys.executable, "-B", bridge_script],
                    capture_output=True,
                    timeout=3.0,
                    env=env,
                )
                self.assertEqual(p2.returncode, 17)
                self.assertEqual(json.loads(rt_path.read_text()), rt1)
            finally:
                p1.terminate()
                p1.wait(timeout=3.0)
                if p1.stdout:
                    p1.stdout.close()
                if p1.stderr:
                    p1.stderr.close()


class AdminApi(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPEN_BOT_AVATAR_PORT"):
            os.environ.pop(key, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        os.environ["OPEN_BOT_AVATAR_HOME"] = str(self.home / "support")
        self.addCleanup(os.environ.pop, "OPEN_BOT_AVATAR_HOME", None)
        for rel in (".workbuddy", ".claude", ".codex", ".gemini/config"):
            (self.home / rel).mkdir(parents=True)
        # manager uses Path.home(); point HOME at the sandbox for this test.
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)
        self.addCleanup(lambda: os.environ.__setitem__("HOME", self._old_home) if self._old_home else os.environ.pop("HOME", None))
        self.httpd = server(0)
        self.loop = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.loop.start()
        self.port = self.httpd.server_port

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.loop.join()

    def admin(self, path, body=None):
        if body is not None and "revision" not in body:
            body = dict(body, revision=self.admin("/admin/status")[1]["_meta"]["revision"])
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        if body is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        res = conn.getresponse()
        data = json.loads(res.read())
        conn.close()
        return res.status, data

    def test_connect_status_disconnect_cycle(self):
        code, status = self.admin("/admin/status")
        self.assertEqual(code, 200)
        self.assertFalse(status["claude"]["configured"]["installed"])
        self.assertEqual(status["claude"]["events_received"], 0)

        code, out = self.admin("/admin/connect", {"agent": "claude"})
        self.assertEqual(code, 200)
        self.assertTrue((self.home / "support/helper/avatar-hook").exists())

        code, status = self.admin("/admin/status")
        self.assertTrue(status["claude"]["configured"]["installed"])
        # Configured but no events yet: the two must be distinguishable.
        self.assertEqual(status["claude"]["events_received"], 0)
        self.assertIsNone(status["claude"]["last_event_ts"])

        # Simulate one real wire event, then status must show receipt.
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.request("POST", "/hook", json.dumps(dict(agent="claude", event="PreToolUse", session_hash="a" * 12, tool_name="Read")),
                     {"Content-Type": "application/json"})
        self.assertEqual(conn.getresponse().status, 204)
        conn.close()
        code, status = self.admin("/admin/status")
        self.assertEqual(status["claude"]["events_received"], 1)
        self.assertIsNotNone(status["claude"]["last_event_age_ms"])

        code, out = self.admin("/admin/disconnect", {"agent": "claude"})
        self.assertEqual(code, 200)
        code, status = self.admin("/admin/status")
        self.assertFalse(status["claude"]["configured"]["installed"])
        # Receipt history survives disconnect (it is runtime truth, not config).
        self.assertEqual(status["claude"]["events_received"], 1)

    def test_uninstall_all_removes_helper(self):
        self.admin("/admin/connect", {"agent": "codex"})
        self.assertTrue((self.home / "support/helper/avatar-hook").exists())
        for invalid in ({}, {"confirm": "true"}, {"confirm": 1}):
            self.assertEqual(self.admin("/admin/uninstall", invalid)[0], 409)
            self.assertTrue((self.home / ".codex/hooks.json").exists())
        code, out = self.admin("/admin/uninstall", {"confirm": True})
        self.assertEqual(code, 200)
        self.assertFalse((self.home / "support/helper/avatar-hook").exists())
        self.assertFalse((self.home / ".codex/hooks.json").exists())

    def test_uninstall_invalid_last_target_leaves_all_clients_and_helper_intact(self):
        for agent in AGENTS:
            self.assertEqual(self.admin("/admin/connect", {"agent": agent})[0], 200)
        (self.home / ".gemini/config/hooks.json").write_text("{")
        before = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        self.assertNotEqual(self.admin("/admin/uninstall", {"confirm": True})[0], 200)
        self.assertEqual(before, {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()})

    def test_stale_target_confirmation_cannot_write_a_different_directory(self):
        revision = self.admin("/admin/status")[1]["_meta"]["revision"]
        (self.home / "support").mkdir()
        new = self.home / "different location"
        (self.home / "support/config.json").write_text(json.dumps({"codexConfigDir": str(new)}))
        code, out = self.admin("/admin/connect", {"agent": "codex", "confirm_missing": True, "revision": revision})
        self.assertEqual((code, out["code"]), (409, "targets_changed"))
        self.assertFalse(new.exists())

    def test_confirmation_cannot_follow_a_switched_profile_alias(self):
        a, b = self.home / "first", self.home / "second"
        a.mkdir()
        b.mkdir()
        current = self.home / "current"
        current.symlink_to(a, target_is_directory=True)
        os.environ["CODEX_HOME"] = str(current)
        revision = self.admin("/admin/status")[1]["_meta"]["revision"]
        current.unlink()
        current.symlink_to(b, target_is_directory=True)
        code, out = self.admin("/admin/connect", {"agent": "codex", "revision": revision})
        self.assertEqual((code, out["code"]), (409, "targets_changed"))
        self.assertFalse((a / "hooks.json").exists())
        self.assertFalse((b / "hooks.json").exists())

    def test_t3_does_not_bypass_main_directory_confirmation(self):
        t3 = self.home / ".t3/userdata/providers/antigravity/test/config"
        t3.mkdir(parents=True)
        primary = self.home / ".gemini/config"
        primary.rmdir()
        cfg = self.admin("/admin/status")[1]["antigravity"]["configured"]
        self.assertTrue(cfg["detected"])
        self.assertTrue(cfg["needs_directory"])
        self.assertEqual(self.admin("/admin/connect", {"agent": "antigravity"})[0], 409)
        self.assertFalse(primary.exists())
        self.assertFalse((t3 / "hooks.json").exists())

    def test_missing_directory_needs_explicit_confirmation(self):
        target = self.home / ".codex"
        target.rmdir()
        for data in ({"agent": "codex"}, {"agent": "codex", "confirm_missing": "false"}):
            self.assertEqual(self.admin("/admin/connect", data)[0], 409)
            self.assertFalse(target.exists())
        self.assertEqual(self.admin("/admin/connect", {"agent": "codex", "confirm_missing": True})[0], 200)
        self.assertTrue((target / "hooks.json").is_file())

    def test_disconnect_clears_only_its_pending_bubble_and_host(self):
        for agent in ("claude", "codex"):
            self.assertEqual(self.admin("/admin/connect", {"agent": agent})[0], 200)
            self.httpd.bridge.put(dict(agent=agent, session="f" * 12, event="PermissionRequest"),
                                  host_bundle_id="com.apple.Terminal")
        self.assertEqual(self.admin("/admin/disconnect", {"agent": "claude"})[0], 200)
        late = dict(agent="claude", session="f" * 12, event="PermissionRequest")
        self.httpd.bridge.put(late, host_bundle_id="com.apple.Terminal")
        agents = self.admin("/state")[1]["agents"]
        self.assertEqual(agents["claude"]["state"], "idle")
        self.assertEqual(agents["codex"]["state"], "waiting")
        self.assertIsNone(self.admin("/admin/host?agent=claude")[1]["bundle_id"])
        self.assertEqual(self.admin("/admin/status")[1]["claude"]["events_received"], 1)
        self.assertEqual(self.admin("/admin/connect", {"agent": "claude"})[0], 200)
        self.httpd.bridge.put(late)
        self.assertEqual(self.admin("/state")[1]["agents"]["claude"]["state"], "waiting")

    def test_preview_never_modifies_an_existing_install(self):
        self.assertEqual(self.admin("/admin/connect", {"agent": "codex"})[0], 200)
        target = self.home / ".codex/hooks.json"
        before = target.read_bytes()
        for bundle in ("/Volumes/x/O.app", "/tmp/AppTranslocation/uuid/d/O.app"):
            self.httpd.app_bundle = bundle
            for action in ("disconnect", "uninstall"):
                self.assertEqual(self.admin("/admin/" + action, {"agent": "codex", "confirm": True})[0], 409)
            self.assertEqual(before, target.read_bytes())
            self.assertTrue((self.home / "support/helper/avatar-hook").exists())

    def test_missing_helper_reported_then_repaired(self):
        self.assertEqual(self.admin("/admin/connect", {"agent": "claude"})[0], 200)
        (self.home / "support/helper/avatar-hook").unlink()
        cfg = self.admin("/admin/status")[1]["claude"]["configured"]
        self.assertFalse(cfg["installed"])
        self.assertTrue(cfg["any_installed"])
        self.assertIn("入口", cfg["error"])
        self.assertEqual(self.admin("/admin/connect", {"agent": "claude"})[0], 200)
        self.assertTrue(self.admin("/admin/status")[1]["claude"]["configured"]["installed"])

    def test_corrupt_override_visible_without_writing_default_settings(self):
        (self.home / "support").mkdir()
        (self.home / "support/config.json").write_text("{")
        code, status = self.admin("/admin/status")
        self.assertEqual(code, 200)
        self.assertTrue(status["claude"]["configured"]["error"])
        self.assertNotEqual(self.admin("/admin/connect", {"agent": "claude"})[0], 200)
        self.assertFalse((self.home / ".claude/settings.json").exists())

    def test_host_bundle_tracking_and_validation(self):
        # Initially idle with no host bundle recorded for codex.
        code, out = self.admin("/admin/host?agent=codex")
        self.assertEqual(code, 200)
        self.assertEqual(out, {"agent": "codex", "active": False, "bundle_id": None})

        # Real send() carries allowlisted X-Hook-Host-Bundle header without leaking into /state or SSE.
        msg = project("codex", dict(session_id="sess-host-1", hook_event_name="PreToolUse", tool_name="Bash"))
        self.assertEqual(set(msg), {"agent", "event", "tool_name", "session_hash", "is_error", "ts"})
        send(msg, port=self.port, host_bundle_id="com.openai.codex")

        code, out = self.admin("/admin/host?agent=codex")
        self.assertEqual(code, 200)
        self.assertEqual(out, {"agent": "codex", "active": True, "bundle_id": "com.openai.codex"})

        # Verify /state and SSE stream never expose host bundle metadata.
        code, st = self.admin("/state")
        self.assertEqual(code, 200)
        self.assertEqual(st["agents"]["codex"], {"state": "working", "tool": "Bash", "sessions": 1})
        self.assertNotIn("com.openai.codex", json.dumps(st))
        self.assertNotIn("bundle", json.dumps(st))
        with urlopen(f"http://127.0.0.1:{self.port}/events", timeout=2) as sse:
            event_lines = []
            for _ in range(4):
                line = sse.readline().decode("utf-8", errors="replace")
                event_lines.append(line)
                if line.startswith("data:"):
                    break
            sse_blob = "".join(event_lines)
            self.assertIn('"codex"', sse_blob)
            self.assertNotIn("com.openai.codex", sse_blob)

        # Malformed, self, or non-allowlisted bundle IDs (e.g. Finder/Keychain) are rejected.
        for bad in (
            "../etc/passwd",
            "bad bundle id",
            "dev.openbotavatar.desktop",
            "com.apple.finder",
            "com.apple.keychainaccess",
            "a" * 200,
        ):
            conn = http.client.HTTPConnection("127.0.0.1", self.port)
            conn.request(
                "POST",
                "/hook",
                json.dumps(dict(agent="codex", event="PostToolUse", session_hash=msg["session_hash"], tool_name="Bash")),
                {"Content-Type": "application/json", "X-Hook-Host-Bundle": bad},
            )
            self.assertEqual(conn.getresponse().status, 204)
            conn.close()
        code, out = self.admin("/admin/host?agent=codex")
        self.assertEqual(out, {"agent": "codex", "active": True, "bundle_id": "com.openai.codex"})

        # Unknown agent returns 400; cross-origin request returns 403.
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.request("GET", "/admin/host?agent=unknown")
        self.assertEqual(conn.getresponse().status, 400)
        conn.close()

        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.request("GET", "/admin/host?agent=codex", headers={"Origin": "https://evil.example"})
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()

    def test_session_scoped_host_clears_stale_fallback_on_unknown_origin(self):
        t = [0.0]
        b = Bridge(clock=lambda: t[0], dwell=1.5, done=5, stale=60)
        # Session 1 starts in ChatGPT/Codex desktop.
        b.put(dict(agent="codex", event="PreToolUse", session_hash="1" * 12, tool_name="Bash"),
              host_bundle_id="com.openai.codex")
        self.assertEqual(b.host_target("codex"), {"agent": "codex", "active": True, "bundle_id": "com.openai.codex"})
        # Session 1 expires; idle fallback still remembers last known host.
        t[0] = 61.0
        self.assertEqual(b.host_target("codex"), {"agent": "codex", "active": False, "bundle_id": "com.openai.codex"})
        # Session 2 starts from unknown/headless origin (no host bundle): must NOT inherit Session 1's host.
        b.put(dict(agent="codex", event="PreToolUse", session_hash="2" * 12, tool_name="Bash"),
              host_bundle_id=None)
        self.assertEqual(b.host_target("codex"), {"agent": "codex", "active": True, "bundle_id": None})
        # Even after Session 2 ends, stale Session 1 fallback stays cleared.
        t[0] = 130.0
        self.assertEqual(b.host_target("codex"), {"agent": "codex", "active": False, "bundle_id": None})

    def test_idle_host_bundle_expires_after_ttl(self):
        t = [0.0]
        b = Bridge(clock=lambda: t[0], dwell=1.5, done=5, stale=60, host_ttl=300)
        b.put(dict(agent="claude", event="PreToolUse", session_hash="a" * 12, tool_name="Read"),
              host_bundle_id="com.apple.Terminal")
        t[0] = 100.0  # session expired, still inside 300s host_ttl
        self.assertEqual(b.host_target("claude"), {"agent": "claude", "active": False, "bundle_id": "com.apple.Terminal"})
        t[0] = 305.0  # past host_ttl -> idle host must expire
        self.assertEqual(b.host_target("claude"), {"agent": "claude", "active": False, "bundle_id": None})

    def test_admin_connect_blocks_ephemeral_bundle_with_409(self):
        eph_srv = server(0, app_bundle="/Volumes/OpenBotAvatar/OpenBotAvatar.app")
        t = threading.Thread(target=eph_srv.serve_forever, daemon=True)
        t.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", eph_srv.server_port, timeout=5)
            conn.request("GET", "/admin/status")
            res = conn.getresponse()
            st = json.loads(res.read())
            conn.close()
            self.assertEqual(res.status, 200)
            self.assertFalse(st["_meta"]["bundle_stable"])
            self.assertTrue(st["_meta"]["bundle_warning"])

            conn = http.client.HTTPConnection("127.0.0.1", eph_srv.server_port, timeout=5)
            conn.request("POST", "/admin/connect", json.dumps({"agent": "claude"}), {"Content-Type": "application/json"})
            res = conn.getresponse()
            body = json.loads(res.read())
            conn.close()
            self.assertEqual(res.status, 409)
            self.assertEqual(body.get("code"), "ephemeral_bundle")
            self.assertFalse((self.home / ".claude/settings.json").exists())
        finally:
            eph_srv.shutdown()
            eph_srv.server_close()
            t.join()


class HostResolution(unittest.TestCase):
    def test_outer_app_bundle_path(self):
        self.assertEqual(
            _outer_app_bundle_path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"),
            "/Applications/ChatGPT.app",
        )
        self.assertEqual(
            _outer_app_bundle_path("/Applications/T3 Code (Beta).app/Contents/Frameworks/Helper.app/Contents/MacOS/Helper"),
            "/Applications/T3 Code (Beta).app",
        )
        self.assertIsNone(_outer_app_bundle_path("/usr/local/bin/codex"))

    def test_bundle_id_gui_filtering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def make_app(name, info):
                p = root / name / "Contents" / "Info.plist"
                p.parent.mkdir(parents=True)
                p.write_bytes(plistlib.dumps(info))
                return str(root / name)

            gui = make_app("WorkBuddy.app", {"CFBundleIdentifier": "com.workbuddy.workbuddy"})
            self.assertEqual(_bundle_id_if_gui_app(gui), "com.workbuddy.workbuddy")

            non_allowlisted = make_app("Finder.app", {"CFBundleIdentifier": "com.apple.finder"})
            self.assertIsNone(_bundle_id_if_gui_app(non_allowlisted))

            agent_app = make_app("Helper.app", {"CFBundleIdentifier": "com.workbuddy.workbuddy", "LSUIElement": True})
            self.assertIsNone(_bundle_id_if_gui_app(agent_app))

            bg_app = make_app("Daemon.app", {"CFBundleIdentifier": "com.workbuddy.workbuddy", "LSBackgroundOnly": "1"})
            self.assertIsNone(_bundle_id_if_gui_app(bg_app))

            own_app = make_app("OpenBotAvatar.app", {"CFBundleIdentifier": "dev.openbotavatar.desktop"})
            self.assertIsNone(_bundle_id_if_gui_app(own_app))

    def test_env_host_fallback_and_headless_exclusions(self):
        self.assertEqual(_host_bundle_from_env({"TERM_PROGRAM": "Apple_Terminal"}), "com.apple.Terminal")
        self.assertEqual(_host_bundle_from_env({"TERM_PROGRAM": "iTerm.app"}), "com.googlecode.iterm2")
        self.assertEqual(_host_bundle_from_env({"__CFBundleIdentifier": "com.todesktop.230313mzl4w4u92"}), "com.todesktop.230313mzl4w4u92")
        self.assertIsNone(_host_bundle_from_env({"__CFBundleIdentifier": "com.apple.finder"}))
        self.assertIsNone(_host_bundle_from_env({"TERM_PROGRAM": "Apple_Terminal", "TMUX": "/tmp/tmux-501/default,1,0"}))
        self.assertIsNone(_host_bundle_from_env({"TERM_PROGRAM": "Apple_Terminal", "SSH_CONNECTION": "1.2.3.4 1234 5.6.7.8 22"}))

    def test_resolve_invalid_pids_never_raise(self):
        for pid in (0, -1, 1, 99999999):
            self.assertIsNone(resolve_host_bundle_id(pid))

    def test_swift_and_python_host_allowlist_in_sync(self):
        swift_src = (ROOT / "app" / "Companion.swift").read_text(encoding="utf-8")
        m = re.search(r"private static let allowedHostBundles: Set<String> = \[(.*?)\]", swift_src, re.S)
        self.assertIsNotNone(m, "allowedHostBundles not found in Companion.swift")
        swift_bundles = set(re.findall(r'"([^"]+)"', m.group(1)))
        self.assertEqual(swift_bundles, set(ALLOWED_HOST_BUNDLES))

    def test_reopen_safe_bundles_subset_without_terminals(self):
        swift_src = (ROOT / "app" / "Companion.swift").read_text(encoding="utf-8")
        m = re.search(r"private static let reopenSafeBundles: Set<String> = \[(.*?)\]", swift_src, re.S)
        self.assertIsNotNone(m, "reopenSafeBundles not found in Companion.swift")
        reopen_bundles = set(re.findall(r'"([^"]+)"', m.group(1)))
        self.assertTrue(reopen_bundles.issubset(set(ALLOWED_HOST_BUNDLES)))
        for terminal_bid in (
            "com.apple.Terminal",
            "com.googlecode.iterm2",
            "com.mitchellh.ghostty",
            "dev.warp.Warp-Stable",
            "net.kovidgoyal.kitty",
            "org.alacritty",
            "com.github.wez.wezterm",
        ):
            self.assertNotIn(terminal_bid, reopen_bundles)

    def test_third_party_notices_cover_bundled_runtime_libs(self):
        notices = (ROOT / "licenses" / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
        for token in (
            "OpenSSL 3.5.4",
            "SQLite 3.50.4",
            "Expat 2.6.3",
            "Copyright (c) 2001-2022 Expat maintainers",
            "libffi",
            "bzip2",
            "liblzma",
            "mpdecimal",
            "Copyright (c) 2008-2020 Stefan Krah. All rights reserved.",
            "libuuid",
            "Copyright (C) 1996, 1997 Theodore Ts'o.",
            "WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES\nOF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE, ALL OF\nWHICH ARE HEREBY DISCLAIMED.",
            "Copyright (c) 2016-2022 INRIA, CMU and Microsoft Corporation",
            "Copyright (c) 2022-2023 HACL* Contributors",
            "The author of this software is David M. Gay.",
            "Copyright (c) 1991, 2000, 2001 by Lucent Technologies.",
            "dynamically linked to macOS system /usr/lib/libz.1.dylib",
        ):
            self.assertIn(token, notices)
        self.assertNotIn("zlib 1.2.12 (statically linked", notices)
        self.assertNotIn("INCLUDING, BUT LIMITED TO", notices)


if __name__ == "__main__":
    unittest.main()
