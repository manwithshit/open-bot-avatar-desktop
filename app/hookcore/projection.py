"""Hook projection core + stable helper CLI.

The loopback wire format has six allowlisted fields; prompts, tool arguments,
outputs, paths and raw session ids never leave this process. The hook is a
neutral observer: it never approves a command or permission on the user's
behalf. The only stdout it ever produces is the fixed Antigravity protocol
acknowledgement required to leave the host's own permission flow untouched.
"""
import os
import sys
import time

# Start the I/O budget before importing the parser and socket module. A hot pipe
# is always drained immediately, even after a scheduling delay during startup.
STARTED = time.monotonic()

import hashlib
import json
from pathlib import Path
import re
import select
import socket

APP_SUPPORT_NAME = "OpenBotAvatar"
DEFAULT_PORT = 0
PORT_FILE_NAME = "runtime.json"

AGENTS = ("workbuddy", "claude", "codex", "antigravity")
EVENTS = frozenset(
    "SessionStart UserPromptSubmit PreInvocation PostInvocation "
    "PreToolUse PostToolUse PostToolUseFailure Notification PermissionRequest "
    "Stop StopFailure SessionEnd".split()
)
TOOLS = frozenset(
    "Read Bash Edit Write Glob Grep Agent Skill WebFetch WebSearch "
    "Task TodoWrite NotebookEdit Ask Browser".split()
)
ANTIGRAVITY_TOOL_MAP = {
    "run_command": "Bash",
    "read_file": "Read",
    "view_file": "Read",
    "view_file_outline": "Read",
    "view_code_item": "Read",
    "edit_file": "Edit",
    "replace_file_content": "Edit",
    "multi_replace_file_content": "Edit",
    "write_file": "Write",
    "write_to_file": "Write",
    "grep_search": "Grep",
    "find_by_name": "Glob",
    "list_dir": "Glob",
    "search_web": "WebSearch",
    "read_url_content": "WebFetch",
    "invoke_subagent": "Agent",
    "send_message": "Agent",
    "define_subagent": "Agent",
    "manage_subagents": "Agent",
    "ask_question": "Ask",
    "ask_permission": "Ask",
}


def _map_antigravity_tool(raw_tool):
    if not isinstance(raw_tool, str) or not raw_tool:
        return ""
    if raw_tool in TOOLS:
        return raw_tool
    if raw_tool in ANTIGRAVITY_TOOL_MAP:
        return ANTIGRAVITY_TOOL_MAP[raw_tool]
    if raw_tool.startswith(("browser_", "preview_")):
        return "Browser"
    return "Other"


def antigravity_response(event_name):
    # Protocol acknowledgement only. "allow" here means "this observer hook has
    # no objection"; the host still runs its own permission review. The string
    # is constant and never derived from the payload.
    if event_name in ("PreToolUse", "Stop"):
        return '{"decision":"allow"}\n'
    return "{}\n"


def project(agent, raw, event_override=None):
    if agent not in AGENTS or not isinstance(raw, dict):
        return None
    if agent == "antigravity":
        event = event_override or raw.get("hookEventName") or raw.get("hook_event_name")
        sid = raw.get("conversationId") or raw.get("session_id")
        if event not in EVENTS or not isinstance(sid, str) or not sid:
            return None
        tool_call = raw.get("toolCall")
        raw_tool = tool_call.get("name") if isinstance(tool_call, dict) else raw.get("tool_name")
        raw_tool = raw_tool if isinstance(raw_tool, str) else ""
        if event == "PreToolUse" and raw_tool in ("ask_question", "ask_permission"):
            event = "PermissionRequest"
            tool = "Ask"
        else:
            tool = _map_antigravity_tool(raw_tool)
        err_val = raw.get("error")
        has_err = bool(err_val.strip()) if isinstance(err_val, str) else bool(err_val)
        error = (
            has_err
            or event in ("PostToolUseFailure", "StopFailure")
            or raw.get("is_error") is True
            or (event == "Stop" and str(raw.get("terminationReason", "")).lower() == "error")
        )
        return dict(
            agent=agent,
            event=event,
            tool_name=tool,
            session_hash=hashlib.sha256(sid.encode()).hexdigest()[:12],
            is_error=error,
            ts=time.time_ns() // 1_000_000,
        )

    event = event_override or raw.get("hook_event_name")
    sid = raw.get("session_id")
    if agent == "codex" and raw.get("type") == "agent-turn-complete":
        event, sid = "agent-turn-complete", raw.get("thread-id")
    elif event not in EVENTS:
        return None
    if not isinstance(sid, str) or not sid:
        return None
    if event == "Notification" and raw.get("notification_type") not in ("permission_prompt", "elicitation_dialog", "idle_prompt"):
        return None
    error = event in ("PostToolUseFailure", "StopFailure") or raw.get("is_error") is True
    response = raw.get("tool_response")
    if isinstance(response, dict):
        error |= (response.get("is_error") is True or response.get("isError") is True
                  or any(type(response.get(k)) is int and response[k] != 0 for k in ("exit_code", "exitCode")))
    tool = raw.get("tool_name")
    return dict(agent=agent, event=event, tool_name=tool if tool in TOOLS else ("Other" if tool else ""),
                session_hash=hashlib.sha256(sid.encode()).hexdigest()[:12], is_error=error, ts=time.time_ns()//1_000_000)


def support_dir():
    override = os.environ.get("OPEN_BOT_AVATAR_HOME")
    if override:
        return Path(override)
    return Path.home() / "Library" / "Application Support" / APP_SUPPORT_NAME


def resolve_port():
    """Env override first (tests), then the running app's published port file."""
    env = os.environ.get("OPEN_BOT_AVATAR_PORT")
    if env:
        try:
            port = int(env)
            return port if 0 < port < 65536 else None
        except ValueError:
            return None
    try:
        raw = (support_dir() / PORT_FILE_NAME).read_bytes()
        if len(raw) <= 4096:
            port = json.loads(raw).get("port")
            if type(port) is int and 0 < port < 65536:
                return port
    except (OSError, ValueError, AttributeError):
        pass
    return None


def send(msg, port=None):
    port = resolve_port() if port is None else port
    if port is None:
        return
    body = json.dumps(msg).encode("ascii")
    head = (f"POST /hook HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.015)
        sock.connect(("127.0.0.1", port))
        sock.sendall(head.encode("ascii")+body)


def run(agent, payload=None, event_override=None):
    if payload is None:
        limit = 4 * 1024 * 1024
        fd = sys.stdin.fileno()
        deadline = STARTED + 0.024
        chunks = bytearray()
        while len(chunks) <= limit:
            if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
                return
            chunk = os.read(fd, min(65536, limit+1-len(chunks)))
            if not chunk:
                break
            chunks.extend(chunk)
        data = chunks
    else:
        data = payload
    if len(data) <= 4*1024*1024:
        msg = project(agent, json.loads(data), event_override=event_override)
        if msg:
            send(msg)


def _parse_argv(argv):
    agent = payload = event_override = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--agent" and i + 1 < len(argv):
            agent = argv[i + 1]
            i += 2
        elif arg == "--event" and i + 1 < len(argv):
            event_override = argv[i + 1]
            i += 2
        elif arg == "--notify" and i + 1 < len(argv):
            payload = argv[i + 1]
            i += 2
        else:
            i += 1
    return agent, payload, event_override


def main(argv=None):
    agent, payload, event_override = _parse_argv(sys.argv[1:] if argv is None else argv)
    try:
        if agent:
            run(agent, payload, event_override=event_override)
    except Exception:
        pass
    finally:
        if agent == "antigravity":
            sys.stdout.write(antigravity_response(event_override))
            sys.stdout.flush()


if __name__ == "__main__":
    main()