"""Local, in-memory desktop avatar bridge.

Runs from the bundled relocatable Python runtime; no system Python needed.
- Listens on loopback only on an isolated ephemeral port (DEFAULT_PORT = 0)
  and publishes the actual port to runtime.json in Application Support so hooks
  always find the running instance without port conflicts.
- Admin endpoints let the in-app panel connect/disconnect each agent's neutral
  observer hooks, inspect configured-vs-receiving status, and uninstall.
- On exit (SIGTERM/SIGINT or parent death) the port file is removed.
"""
import argparse
import fcntl
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import signal
import stat
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hookcore.projection import (
    AGENTS, DEFAULT_PORT, EVENTS, PORT_FILE_NAME, TOOLS, is_allowed_host_bundle, support_dir,
)
from hookcore import manager
from hookcore.provision import (
    HELPER_BODY, atomic_write, bundle_location_warning, default_app_bundle, ensure_helper, is_stable_bundle_location,
)

WEB = Path(__file__).resolve().parent.parent / "web"
RANK = dict(idle=0, done=1, thinking=2, working=3, blocked=4, waiting=5)
BRIDGE_LOCK_NAME = "bridge.lock"


class Bridge:
    def __init__(self, clock=time.monotonic, dwell=1.8, done=8, stale=300, host_ttl=1800):
        self.clock, self.dwell, self.done, self.stale, self.host_ttl = clock, dwell, done, stale, host_ttl
        self.changed = threading.Condition()
        self.sessions = {}
        self.disconnected = set()
        self.legacy_events = deque(maxlen=36)
        self.seq = 0
        self.activity = {
            agent: {"count": 0, "last_ts": None, "last_host_bundle_id": None, "last_host_at": None}
            for agent in AGENTS
        }

    def _advance(self):
        now = self.clock()
        expired = []
        for sid, item in self.sessions.items():
            if now >= item["expires"]:
                expired.append(sid)
            elif item["pending"] and now >= item["hold"]:
                item.update(state="thinking", tool="", pending=False)
                self.seq += 1
        for sid in expired:
            del self.sessions[sid]
            self.seq += 1

    def _snapshot(self):
        self._advance()
        agents = {}
        for agent in AGENTS:
            active = [item for (owner, _), item in self.sessions.items() if owner == agent]
            item = max(active, key=lambda x: (RANK[x["state"]], x["order"]), default={})
            agents[agent] = dict(state=item.get("state", "idle"), tool=item.get("tool", ""), sessions=len(active))
        history = [dict(seq=e["seq"], timestamp=e["ts"]/1000, session=e["session_hash"],
                        event=e["event"], tool=e["tool_name"], error=e["is_error"])
                   for e in self.legacy_events]
        return dict(seq=self.seq, state=agents["workbuddy"]["state"], tool=agents["workbuddy"]["tool"],
                    events=history, agents=agents)

    def snapshot(self, after=None):
        with self.changed:
            if self.seq == after:
                self.changed.wait(0.12)
            return self._snapshot()

    def host_target(self, agent):
        with self.changed:
            self._advance()
            active = [item for (owner, _), item in self.sessions.items() if owner == agent]
            if active:
                top = max(active, key=lambda x: (RANK[x["state"]], x["order"]))
                return {"agent": agent, "active": True, "bundle_id": top.get("host_bundle_id")}
            act = self.activity[agent]
            bid = act["last_host_bundle_id"]
            last_at = act["last_host_at"]
            if bid is not None and last_at is not None and (self.clock() - last_at) > self.host_ttl:
                bid = None
                act["last_host_bundle_id"] = None
                act["last_host_at"] = None
            return {
                "agent": agent,
                "active": False,
                "bundle_id": bid,
            }

    def forget_sessions(self, agents):
        """Drop stale bubbles and window targets, keeping historical receipt counts."""
        with self.changed:
            self.disconnected.update(agents)
            for key in list(self.sessions):
                if key[0] in agents:
                    del self.sessions[key]
            for agent in agents:
                self.activity[agent].update(last_host_bundle_id=None, last_host_at=None)
            self.seq += 1
            self.changed.notify_all()

    def put(self, data, host_bundle_id=None):
        agent = data.get("agent", "workbuddy")
        event, sid = data.get("event"), data.get("session_hash", data.get("session"))
        allowed = EVENTS - {"PreInvocation", "PostInvocation"}
        if agent == "codex":
            allowed = allowed | {"agent-turn-complete"}
        elif agent == "antigravity":
            allowed = {"SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "PostInvocation", "PermissionRequest", "Stop"}
        if agent not in AGENTS or event not in allowed or not isinstance(sid, str) or not re.fullmatch("[a-f0-9]{12}", sid):
            raise ValueError("invalid hook")
        tool = data.get("tool_name", data.get("tool", ""))
        tool = tool if tool in TOOLS else ("Other" if tool else "")
        error = data.get("is_error", data.get("error")) is True or event in ("PostToolUseFailure", "StopFailure")
        valid_bundle = host_bundle_id if is_allowed_host_bundle(host_bundle_id) else None
        with self.changed:
            # Old client sessions can retain a cached command after disconnect.
            if agent in self.disconnected:
                return
            self._advance()
            now = self.clock()
            key = (agent, sid)
            if key not in self.sessions:
                owned = [k for k in self.sessions if k[0] == agent]
                if len(owned) >= 128:
                    del self.sessions[min(owned, key=lambda k: self.sessions[k]["order"])]
            item = self.sessions.setdefault(
                key,
                dict(state="idle", tool="", hold=0, pending=False, order=0, expires=now+self.stale, host_bundle_id=None),
            )
            self.seq += 1
            act = self.activity[agent]
            act["count"] += 1
            act["last_ts"] = int(time.time() * 1000)
            if valid_bundle:
                item["host_bundle_id"] = valid_bundle
                act["last_host_bundle_id"] = valid_bundle
                act["last_host_at"] = now
            elif event != "SessionStart" and item.get("host_bundle_id") is None:
                # Active session with unknown/headless origin clears stale idle fallback
                # so double-clicking won't silently focus an unrelated client.
                act["last_host_bundle_id"] = None
                act["last_host_at"] = None
            if agent == "workbuddy":
                self.legacy_events.append(dict(seq=self.seq, ts=int(time.time()*1000), session_hash=sid,
                                               event=event, tool_name=tool, is_error=error))
            if event == "PostInvocation" and not error:
                item["expires"] = now + self.stale
            elif event != "SessionStart":
                item.update(order=self.seq, pending=False, expires=now+self.stale)
                if error:
                    item.update(state="blocked", tool=tool)
                elif event == "PreToolUse":
                    item.update(state="working", tool=tool, hold=now+self.dwell)
                elif event == "PostToolUse" and item["state"] == "working" and now < item["hold"]:
                    item["pending"] = True
                elif event in ("PostToolUse", "UserPromptSubmit", "PreInvocation"):
                    item.update(state="thinking", tool="")
                elif event in ("PermissionRequest", "Notification"):
                    item.update(state="waiting", tool=tool or item["tool"])
                elif event in ("Stop", "agent-turn-complete"):
                    item.update(state="done", tool="", expires=now+self.done)
                elif event == "SessionEnd" and item["state"] == "done":
                    item["expires"] = now+self.done
                else:
                    del self.sessions[key]
            self.changed.notify_all()


ADMIN_LOCK = threading.Lock()


def configured_status(bundle):
    configured = manager.status_all()
    for entry in configured.values():
        if entry.get("path"):
            entry["needs_directory"] = not Path(entry["path"]).parent.is_dir()
    if not is_stable_bundle_location(bundle) or not any(c.get("any_installed") for c in configured.values()):
        return configured
    # A matching entry alone is not a working installation if the helper or
    # app pointer was removed, or if recovery at launch failed.
    try:
        helper = Path(manager.helper_path())
        ready = helper.is_file() and os.access(helper, os.X_OK)
        if helper == support_dir() / "helper" / "avatar-hook":
            pointer = support_dir() / "app-path"
            ready = (ready and not helper.is_symlink() and not helper.parent.is_symlink()
                     and helper.stat().st_size == len(HELPER_BODY.encode())
                     and helper.read_bytes() == HELPER_BODY.encode()
                     and not pointer.is_symlink() and pointer.is_file() and pointer.stat().st_size < 4096
                     and pointer.read_bytes() == str(bundle or default_app_bundle()).encode())
    except (OSError, ValueError):
        ready = False
    if not ready:
        for entry in configured.values():
            if entry.get("any_installed") and not entry.get("error"):
                entry.update(installed=False, partial=True, repairable=True, error="Hook 入口不可用，请重试连接或断开已接入的配置。")
    return configured


def config_revision(configured):
    """Bind actions to the displayed targets, excluding changing event counters."""
    # The displayed path may be a stable alias to a different active profile.
    targets = [os.path.realpath(p) for agent in AGENTS for p in configured[agent].get("paths", [])]
    return hashlib.sha256(json.dumps([configured, targets], sort_keys=True).encode()).hexdigest()


def change_config(httpd, path, data):
    warning = bundle_location_warning(httpd.app_bundle)
    if warning:
        return 409, {"error": warning, "code": "ephemeral_bundle"}
    current = configured_status(httpd.app_bundle)
    if data.get("revision") != config_revision(current):
        return 409, {"error": "接入目标已变化，请核对最新路径后再操作。", "code": "targets_changed"}
    if path == "/admin/uninstall":
        if data.get("confirm") is not True:
            return 409, {"error": "请先确认卸载全部接入。"}
        result = manager.uninstall_all()
        httpd.bridge.forget_sessions(AGENTS)
        return 200, result
    agent = data.get("agent")
    if agent not in AGENTS:
        return 400, {"error": "请选择有效的 AI 工具。"}
    if path == "/admin/connect":
        status = current[agent]
        if status.get("error") and not status.get("repairable"):
            return 409, {"error": status["error"]}
        if status.get("needs_directory") and data.get("confirm_missing") is not True:
            return 409, {"error": "未检测到配置目录，请核对路径后确认创建。"}
        custom = manager.load_config().get("helperPath")
        if custom and not (Path(custom).is_file() and os.access(custom, os.X_OK)):
            return 409, {"error": "自定义 Hook 入口不存在或不可执行，请检查 helperPath。"}
        ensure_helper(app_bundle=httpd.app_bundle)
        result = manager.install(agent)
        with httpd.bridge.changed:
            httpd.bridge.disconnected.discard(agent)
        return 200, result
    result = manager.uninstall(agent, skip_invalid=data.get("skip_invalid") is True)
    httpd.bridge.forget_sessions((agent,))
    return 200, result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def local_request(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin", "http://"+host) == "http://"+host

    def reply(self, code, body=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _read_json_body(self):
        n = int(self.headers["Content-Length"])
        if not 0 < n <= 4096 or self.headers.get_content_type() != "application/json":
            raise ValueError("bad body")
        self.connection.settimeout(2)
        data = json.loads(self.rfile.read(n))
        if not isinstance(data, dict):
            raise ValueError("bad body")
        return data

    def do_POST(self):
        if not self.local_request():
            return self.reply(403)
        if self.path == "/hook":
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n <= 1024 or self.headers.get_content_type() != "application/json":
                    return self.reply(400)
                self.connection.settimeout(1)
                host_bundle = self.headers.get("X-Hook-Host-Bundle")
                self.server.bridge.put(json.loads(self.rfile.read(n)), host_bundle_id=host_bundle)
            except (ValueError, TypeError, AttributeError, OSError, RecursionError):
                return self.reply(400)
            return self.reply(204)
        if self.path in ("/admin/connect", "/admin/disconnect", "/admin/uninstall"):
            try:
                data = self._read_json_body()
            except (ValueError, TypeError, OSError, RecursionError):
                return self.reply(400)
            try:
                with ADMIN_LOCK:
                    code, out = change_config(self.server, self.path, data)
            except ValueError as exc:
                code, out = 409, {"error": str(exc)}
            except Exception as exc:
                code, out = 500, {"error": str(exc)}
            return self.reply(code, json.dumps(out).encode())
        return self.reply(404)

    def do_GET(self):
        if not self.local_request():
            return self.reply(403)
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/state":
            return self.reply(200, json.dumps(self.server.bridge.snapshot()).encode())
        if path == "/admin/host":
            agent = (parse_qs(parsed.query).get("agent") or [""])[0]
            if agent not in AGENTS:
                return self.reply(400)
            return self.reply(200, json.dumps(self.server.bridge.host_target(agent)).encode())
        if path == "/admin/status":
            try:
                with ADMIN_LOCK:
                    configured = configured_status(self.server.app_bundle)
                    revision = config_revision(configured)
            except Exception as exc:
                return self.reply(500, json.dumps({"error": str(exc)}).encode())
            now_ms = int(time.time() * 1000)
            out = {}
            with self.server.bridge.changed:
                activity = {a: entry.copy() for a, entry in self.server.bridge.activity.items()}
            for agent, act in activity.items():
                out[agent] = {
                    "configured": configured.get(agent, {}),
                    "events_received": act["count"],
                    "last_event_ts": act["last_ts"],
                    "last_event_age_ms": (now_ms - act["last_ts"]) if act["last_ts"] else None,
                }
            bundle = getattr(self.server, "app_bundle", None)
            warning = bundle_location_warning(bundle)
            out["_meta"] = {
                "revision": revision,
                "bundle_path": str(bundle or default_app_bundle()),
                "bundle_stable": warning is None,
                "bundle_warning": warning,
                "home": str(Path.home()),
            }
            return self.reply(200, json.dumps(out).encode())
        if path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seq, heartbeat = None, time.monotonic()
            try:
                while True:
                    snap = self.server.bridge.snapshot(seq)
                    if snap["seq"] != seq:
                        seq = snap["seq"]
                        self.wfile.write(f"id: {seq}\ndata: {json.dumps(snap)}\n\n".encode())
                    elif time.monotonic()-heartbeat > 8:
                        self.wfile.write(b": keepalive\n\n")
                        heartbeat = time.monotonic()
                    self.wfile.flush()
            except OSError:
                return
        name = path.lstrip("/") or "index.html"
        if name not in {"index.html", "avatar.js", "style.css"}:
            return self.reply(404)
        file = WEB / name
        try:
            body = file.read_bytes()
        except OSError:
            return self.reply(404)
        self.reply(200, body, mimetypes.guess_type(str(file))[0] or "text/plain")


def acquire_bridge_lock():
    directory = support_dir()
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / BRIDGE_LOCK_NAME
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        raise ValueError("桥接锁文件异常，请检查 bridge.lock")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    try:
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
    except OSError:
        pass
    return fd


def publish_port_file(port):
    directory = support_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / PORT_FILE_NAME
    atomic_write(target, json.dumps({"port": port, "pid": os.getpid()}).encode(), 0o600)
    return target


def remove_port_file():
    try:
        target = support_dir() / PORT_FILE_NAME
        if json.loads(target.read_bytes()).get("pid") == os.getpid():
            target.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def server(port, app_bundle=None):
    """Bind the preferred port, or fall back to an isolated ephemeral port."""
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        if port == 0:
            raise
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.bridge = Bridge()
    httpd.app_bundle = app_bundle
    return httpd


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-port-file", action="store_true")
    args = parser.parse_args()
    parent = os.getppid()
    if os.environ.get("OPEN_BOT_AVATAR_PARENT_PID", str(parent)) != str(parent):
        sys.exit("桌宠已退出，取消启动本地桥接。")
    lock_fd = None
    if not args.no_port_file:
        lock_fd = acquire_bridge_lock()
        if lock_fd is None:
            sys.stderr.write("OpenBotAvatar bridge is already running for this support directory.\n")
            sys.stderr.flush()
            sys.exit(17)
    httpd = server(args.port)
    port = httpd.server_port
    if not args.no_port_file:
        publish_port_file(port)
        try:
            if (support_dir() / "helper" / "avatar-hook").is_file() and is_stable_bundle_location():
                ensure_helper()
        except (OSError, ValueError, RuntimeError):
            # Keep the recovery panel reachable even with a broken helper.
            sys.stderr.write("Hook 入口更新失败，请在接入面板检查配置。\n")

    def watch_parent():
        while True:
            time.sleep(1.0)
            if os.getppid() != parent:
                os.kill(os.getpid(), signal.SIGTERM)
                return

    def on_signal(signum, frame):
        # Signal handlers run on the serving thread. Let any in-flight config
        # transaction finish before the daemon request threads disappear.
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    threading.Thread(target=watch_parent, daemon=True).start()
    print(port, flush=True)
    try:
        httpd.serve_forever()
    finally:
        with ADMIN_LOCK:
            if not args.no_port_file:
                remove_port_file()
        if lock_fd is not None:
            try:
                os.close(lock_fd)
            except OSError:
                pass
        httpd.server_close()


if __name__ == "__main__":
    main()