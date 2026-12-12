"""Hook projection core + stable helper CLI.

The loopback wire format has six allowlisted fields; prompts, tool arguments,
outputs, paths and raw session ids never leave this process. The hook is a
strictly neutral observer: it emits empty stdout with exit code 0 for all
agents (including Antigravity PreToolUse/Stop) and never approves, modifies,
or blocks any command or permission request on the user's behalf.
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
SELF_BUNDLE_ID = "dev.openbotavatar.desktop"
BUNDLE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
ALLOWED_HOST_BUNDLES = frozenset({
    # Dedicated AI clients & IDEs
    "com.tencent.workbuddy.mac",
    "com.workbuddy.workbuddy",
    "com.anthropic.claudefordesktop",
    "com.openai.codex",
    "com.t3tools.t3code",
    "com.google.antigravity-ide",
    "com.todesktop.230313mzl4w4u92",  # Cursor
    "com.microsoft.VSCode",
    "com.microsoft.VSCodeInsiders",
    "dev.zed.Zed",
    "com.jetbrains.intellij",
    "com.jetbrains.pycharm",
    "com.jetbrains.WebStorm",
    "com.jetbrains.goland",
    # macOS Terminals
    "com.apple.Terminal",
    "com.googlecode.iterm2",
    "com.mitchellh.ghostty",
    "dev.warp.Warp-Stable",
    "net.kovidgoyal.kitty",
    "org.alacritty",
    "com.github.wez.wezterm",
    "org.tabby",
    "co.zeit.hyper",
})
TERM_PROGRAM_BUNDLES = {
    "Apple_Terminal": "com.apple.Terminal",
    "iTerm.app": "com.googlecode.iterm2",
    "ghostty": "com.mitchellh.ghostty",
    "WarpTerminal": "dev.warp.Warp-Stable",
    "WezTerm": "com.github.wez.wezterm",
    "Hyper": "co.zeit.hyper",
    "Tabby": "org.tabby",
}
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
# Only explicit tool events indicate an interactive question. A quiet session
# or an idle notification is not evidence of a pending choice.
QUESTION_TOOLS = {
    "workbuddy": {"AskUserQuestion", "ask_user_question", "AskFollowupQuestion",
                  "ask_followup_question", "AskUserForStructuredInput"},
    "claude": {"AskUserQuestion"},
    "codex": {"request_user_input"},
}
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
    # Strictly silent neutral observer: empty stdout with exit code 0 leaves
    # Antigravity's own permission review untouched (verified against both agy
    # CLI and T3 antigravity-acp; whereas "{}" on PreToolUse causes deny and
    # '{"decision":"allow"}' explicitly signals allow).
    return ""


def project(agent, raw, event_override=None):
    if agent not in AGENTS or not isinstance(raw, dict):
        return None
    if agent == "antigravity":
        event = event_override or raw.get("hookEventName") or raw.get("hook_event_name")
        sid = raw.get("conversationId") or raw.get("session_id")
        if not isinstance(event, str) or event not in EVENTS or not isinstance(sid, str) or not sid:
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
    elif not isinstance(event, str) or event not in EVENTS:
        return None
    if not isinstance(sid, str) or not sid:
        return None
    if event == "Notification" and raw.get("notification_type") not in ("permission_prompt", "elicitation_dialog"):
        return None
    error = event in ("PostToolUseFailure", "StopFailure") or raw.get("is_error") is True
    response = raw.get("tool_response")
    if isinstance(response, dict):
        error |= (response.get("is_error") is True or response.get("isError") is True
                  or any(type(response.get(k)) is int and response[k] != 0 for k in ("exit_code", "exitCode")))
    tool = raw.get("tool_name")
    if not isinstance(tool, str):
        tool = ""
    if tool in QUESTION_TOOLS.get(agent, ()):
        tool = "Ask"
        if event == "PreToolUse":
            event = "PermissionRequest"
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


def is_allowed_host_bundle(bundle_id):
    return (
        isinstance(bundle_id, str)
        and bool(BUNDLE_ID_RE.fullmatch(bundle_id))
        and bundle_id != SELF_BUNDLE_ID
        and bundle_id in ALLOWED_HOST_BUNDLES
    )


def _outer_app_bundle_path(exec_path):
    idx = exec_path.find(".app/Contents/")
    return exec_path[: idx + 4] if idx != -1 else None


def _bundle_id_if_gui_app(app_path):
    plist_path = Path(app_path) / "Contents" / "Info.plist"
    if not plist_path.is_file():
        return None
    try:
        import plistlib
        info = plistlib.loads(plist_path.read_bytes())
    except Exception:
        return None
    if not isinstance(info, dict):
        return None
    if info.get("LSBackgroundOnly") in (True, "1", 1) or info.get("LSUIElement") in (True, "1", 1):
        return None
    bid = info.get("CFBundleIdentifier")
    if is_allowed_host_bundle(bid):
        return bid
    return None


def _host_bundle_from_env(environ=None):
    """Fallback for terminal login shells where setuid /usr/bin/login breaks ppid walking."""
    env = os.environ if environ is None else environ
    # SSH / tmux sessions cannot be reliably mapped to a local frontmost window.
    if env.get("SSH_CONNECTION") or env.get("SSH_TTY") or env.get("TMUX"):
        return None
    cf_bid = env.get("__CFBundleIdentifier")
    if is_allowed_host_bundle(cf_bid):
        return cf_bid
    term_prog = env.get("TERM_PROGRAM")
    if isinstance(term_prog, str):
        mapped = TERM_PROGRAM_BUNDLES.get(term_prog)
        if is_allowed_host_bundle(mapped):
            return mapped
    return None


def resolve_host_bundle_id(start_pid=None, environ=None):
    """Identify the enclosing GUI host app bundle ID on macOS (allowlisted)."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        import struct

        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        # Verified against <sys/proc_info.h> on macOS arm64:
        # PROC_PIDTBSDINFO = 3, sizeof(struct proc_bsdinfo) = 136, offsetof(pbi_ppid) = 16.
        PROC_PIDTBSDINFO = 3
        BSDINFO_SIZE = 136
        PPID_OFFSET = 16
        PATH_MAX = 4096

        libc.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        libc.proc_pidinfo.restype = ctypes.c_int
        libc.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        libc.proc_pidpath.restype = ctypes.c_int

        pid = os.getppid() if start_pid is None else int(start_pid)
        if pid <= 1:
            return None
        seen = set()
        info_buf = ctypes.create_string_buffer(BSDINFO_SIZE)
        path_buf = ctypes.create_string_buffer(PATH_MAX)
        for _ in range(20):
            if pid <= 1 or pid in seen:
                break
            seen.add(pid)
            if libc.proc_pidpath(pid, path_buf, PATH_MAX) > 0:
                exec_path = path_buf.value.decode("utf-8", errors="replace")
                app_path = _outer_app_bundle_path(exec_path)
                if app_path:
                    bid = _bundle_id_if_gui_app(app_path)
                    if bid:
                        return bid
            if libc.proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, info_buf, BSDINFO_SIZE) != BSDINFO_SIZE:
                break
            pid = struct.unpack_from("<I", info_buf, PPID_OFFSET)[0]
    except Exception:
        return None
    # Only fall back to process environment when inspecting the live caller chain (start_pid is None).
    if start_pid is None:
        return _host_bundle_from_env(environ)
    return None


_UNSET = object()


STDIN_TIMEOUT_SEC = 0.20
SOCKET_TIMEOUT_SEC = 0.05


def send(msg, port=None, host_bundle_id=_UNSET):
    port = resolve_port() if port is None else port
    if port is None:
        return
    if host_bundle_id is _UNSET:
        host_bundle_id = resolve_host_bundle_id()
    extra = ""
    if is_allowed_host_bundle(host_bundle_id):
        extra = f"X-Hook-Host-Bundle: {host_bundle_id}\r\n"
    body = json.dumps(msg).encode("ascii")
    head = (f"POST /hook HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n{extra}Connection: close\r\n\r\n")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(SOCKET_TIMEOUT_SEC)
        sock.connect(("127.0.0.1", port))
        sock.sendall(head.encode("ascii")+body)


def run(agent, payload=None, event_override=None):
    if payload is None:
        limit = 4 * 1024 * 1024
        fd = sys.stdin.fileno()
        deadline = STARTED + STDIN_TIMEOUT_SEC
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
            resp = antigravity_response(event_override)
            if resp:
                sys.stdout.write(resp)
                sys.stdout.flush()


if __name__ == "__main__":
    main()
