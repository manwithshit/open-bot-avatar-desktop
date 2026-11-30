"""Semantic install / status / uninstall of the colony's neutral observer hooks.

Guarantees:
- Only handlers whose command is *our* stable helper with *our* --agent flag
  are ever touched. Third-party hooks and the legacy demo's absolute-path
  hooks are preserved verbatim, in both install and uninstall.
- Installing is idempotent at the semantic level: an existing entry for our stable helper is reused.
- Every touched file is backed up once (settings.json.bak-avatar-YYMMDD)
  before the first modification, and written atomically with its original
  permissions.
- The T3 Antigravity provider directory is discovered by scanning, never by
  a hardcoded account hash, and can be overridden in the app config.
"""
import copy
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile
import time

from .projection import AGENTS, support_dir

HOOK_NAME = "open-bot-avatar"
CONFIG_FILE = "config.json"

# Events subscribed per agent (subset of the host's supported events).
AGENT_EVENTS = {
    "workbuddy": ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
                  "Stop", "SessionEnd", "PermissionRequest", "Notification", "PostToolUseFailure"],
    "claude": ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
               "Stop", "SessionEnd", "PermissionRequest", "Notification",
               "PostToolUseFailure", "StopFailure"],
    "codex": ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse",
              "PermissionRequest", "Stop", "SessionEnd"],
    "antigravity": ["SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop"],
}
ANTIGRAVITY_MATCHER_EVENTS = {"PreToolUse", "PostToolUse"}
AGENT_TIMEOUT = {"workbuddy": 5, "claude": 5, "codex": 3, "antigravity": 10}


def load_config(home=None):
    base = Path(home) if home else Path.home()
    try:
        raw = (support_dir() / CONFIG_FILE).read_bytes()
        cfg = json.loads(raw)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def helper_path(home=None):
    cfg = load_config(home)
    p = cfg.get("helperPath")
    if isinstance(p, str) and p:
        return p
    return str(support_dir() / "helper" / "avatar-hook")


def is_ours(handler, agent):
    """A handler belongs to us iff it runs the stable helper for this agent."""
    if not isinstance(handler, dict) or handler.get("type") != "command":
        return False
    cmd = handler.get("command")
    if not isinstance(cmd, str):
        return False
    try:
        args = shlex.split(cmd)
    except ValueError:
        return False
    if args[:3] != [helper_path(), "--agent", agent]:
        return False
    return len(args) == 3 or (agent == "antigravity" and len(args) == 5
                              and args[3] == "--event" and args[4] in AGENT_EVENTS[agent])



def make_handler(agent, helper, event=None):
    command = f"{shlex.quote(helper)} --agent {agent}"
    if agent == "antigravity" and event:
        command += f" --event {event}"
    return {"type": "command", "command": command, "timeout": AGENT_TIMEOUT[agent]}


def build_snippet(agent, helper):
    """The exact desired rule set for one agent (also used as removal target)."""
    if agent == "antigravity":
        spec = {}
        for event in AGENT_EVENTS[agent]:
            handler = make_handler(agent, helper, event)
            if event in ANTIGRAVITY_MATCHER_EVENTS:
                spec[event] = [{"matcher": "*", "hooks": [handler]}]
            else:
                spec[event] = [handler]
        return {HOOK_NAME: spec}
    rules = {}
    for event in AGENT_EVENTS[agent]:
        rules[event] = [{"hooks": [make_handler(agent, helper)]}]
    return {"hooks": rules}


def default_targets(home=None):
    home = Path(home) if home else Path.home()
    cfg = load_config(home)
    agy_dir = cfg.get("antigravityConfigDir")
    agy_path = Path(agy_dir).expanduser() / "hooks.json" if isinstance(agy_dir, str) and agy_dir \
        else home / ".gemini" / "config" / "hooks.json"
    return {
        "workbuddy": {"path": home / ".workbuddy/settings.json", "format": "hooks", "remove_if_empty": False},
        "claude": {"path": home / ".claude/settings.json", "format": "hooks", "remove_if_empty": False},
        "codex": {"path": home / ".codex/hooks.json", "format": "hooks", "remove_if_empty": True},
        "antigravity": {"path": agy_path, "format": "antigravity", "remove_if_empty": True, "t3": True},
    }


def discover_t3_hook_paths(home=None):
    """Scan T3 provider config dirs; the account hash differs per machine."""
    home = Path(home) if home else Path.home()
    cfg = load_config(home)
    override = cfg.get("t3AntigravityConfigDirs")
    if isinstance(override, list):
        return [Path(p).expanduser() / "hooks.json" for p in override if isinstance(p, str) and p]
    root = home / ".t3" / "userdata" / "providers" / "antigravity"
    if not root.is_dir():
        return []
    found = []
    try:
        for provider in sorted(root.iterdir()):
            cfg_dir = provider / "config"
            if cfg_dir.is_dir():
                found.append(cfg_dir / "hooks.json")
    except OSError:
        pass
    return found


def _atomic_write_json(path, data, default_mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = (path.stat().st_mode & 0o777) if path.exists() else default_mode
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(payload)
        os.fchmod(tmp.fileno(), mode)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


def _find_backups(path):
    if not path.parent.exists():
        return []
    return sorted(path.parent.glob(f"{path.name}.bak-avatar-*"))


def _ensure_backup(path):
    if not path.exists() or path.is_symlink():
        return None
    existing = _find_backups(path)
    if existing:
        return existing[0]
    stamp = time.strftime("%y%m%d")
    backup = path.parent / f"{path.name}.bak-avatar-{stamp}"
    shutil.copy2(path, backup)
    return backup


def _load_json_or_empty(path):
    if not path.exists():
        return {}
    raw = path.read_bytes().strip()
    if not raw:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{path} root must be a JSON object")
    return data


def _iter_handlers(container):
    """Yield (list, index, handler) for grouped or flat handler lists."""
    if not isinstance(container, list):
        return
    for item in container:
        if isinstance(item, dict) and isinstance(item.get("hooks"), list):
            for idx, h in enumerate(item["hooks"]):
                yield item["hooks"], idx, h
        elif isinstance(item, dict):
            yield container, container.index(item), item


def _merge_grouped_rules(existing_groups, snippet_rules, agent):
    changed = False
    for rule in snippet_rules:
        matcher = rule.get("matcher")
        for handler in rule.get("hooks", []):
            same_event_scope = [
                grp for grp in existing_groups
                if isinstance(grp, dict) and grp.get("matcher") == matcher and isinstance(grp.get("hooks"), list)
            ]
            ours = [(lst, i, h) for grp in same_event_scope for lst, i, h in _iter_handlers([grp]) if is_ours(h, agent)]
            if ours:
                lst, i, h = ours[0]
                if h != handler:
                    lst[i] = copy.deepcopy(handler)
                    changed = True
                # Remove any duplicate entries of ours in this scope.
                for grp in same_event_scope:
                    keep = [h for h in grp["hooks"] if not (is_ours(h, agent) and h != handler)]
                    if len(keep) != len(grp["hooks"]):
                        grp["hooks"] = keep
                        changed = True
                continue
            if same_event_scope:
                same_event_scope[0]["hooks"].append(copy.deepcopy(handler))
            else:
                existing_groups.append(copy.deepcopy(rule))
            changed = True
    return changed


def _merge_snippet(cfg, snippet, fmt, agent):
    changed = False
    if fmt == "hooks":
        if "hooks" not in cfg:
            cfg["hooks"] = {}
            changed = True
        elif not isinstance(cfg["hooks"], dict):
            raise ValueError("Existing 'hooks' field is not a JSON object")
        for event, rules in snippet["hooks"].items():
            groups = cfg["hooks"].setdefault(event, [])
            if not isinstance(groups, list):
                raise ValueError(f"Existing hooks.{event} is not a list")
            if _merge_grouped_rules(groups, rules, agent):
                changed = True
        return changed

    spec = snippet[HOOK_NAME]
    existing = cfg.get(HOOK_NAME)
    if existing is None:
        cfg[HOOK_NAME] = copy.deepcopy(spec)
        return True
    if not isinstance(existing, dict):
        raise ValueError(f"Existing hook '{HOOK_NAME}' is not a JSON object")
    for event, items in spec.items():
        event_list = existing.setdefault(event, [])
        if not isinstance(event_list, list):
            raise ValueError(f"Existing {HOOK_NAME}.{event} is not a list")
        if items and isinstance(items[0], dict) and "hooks" in items[0]:
            if _merge_grouped_rules(event_list, items, agent):
                changed = True
        else:
            ours = [(lst, i, h) for lst, i, h in _iter_handlers(event_list) if is_ours(h, agent)]
            want = items[0]
            if ours:
                lst, i, h = ours[0]
                if h != want:
                    lst[i] = copy.deepcopy(want)
                    changed = True
                for extra_lst, extra_i, extra_h in reversed(ours[1:]):
                    extra_lst.pop(extra_i)
                    changed = True
            else:
                event_list.append(copy.deepcopy(want))
                changed = True
    return changed


def _remove_ours(cfg, fmt, agent):
    """Remove only our handlers; prune empty containers we created."""
    changed = False
    if fmt == "hooks":
        hooks = cfg.get("hooks")
        if not isinstance(hooks, dict):
            return False
        for event in list(hooks.keys()):
            groups = hooks[event]
            if not isinstance(groups, list):
                continue
            for group in list(groups):
                if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                    kept = [h for h in group["hooks"] if not is_ours(h, agent)]
                    if len(kept) != len(group["hooks"]):
                        changed = True
                        if kept:
                            group["hooks"] = kept
                        else:
                            groups.remove(group)
            if not groups:
                del hooks[event]
        if not hooks:
            del cfg["hooks"]
        return changed

    existing = cfg.get(HOOK_NAME)
    if not isinstance(existing, dict):
        return False
    for event in list(existing.keys()):
        if event == "enabled":
            continue
        items = existing[event]
        if not isinstance(items, list):
            continue
        for item in list(items):
            if isinstance(item, dict) and isinstance(item.get("hooks"), list):
                kept = [h for h in item["hooks"] if not is_ours(h, agent)]
                if len(kept) != len(item["hooks"]):
                    changed = True
                    if kept:
                        item["hooks"] = kept
                    else:
                        items.remove(item)
            elif is_ours(item, agent):
                items.remove(item)
                changed = True
        if not items:
            del existing[event]
    if not [k for k in existing if k != "enabled"]:
        del cfg[HOOK_NAME]
    return changed


def _is_installed(cfg, snippet, fmt, agent):
    if not isinstance(cfg, dict):
        return False
    if fmt == "hooks":
        hooks = cfg.get("hooks")
        if not isinstance(hooks, dict):
            return False
        for event, rules in snippet["hooks"].items():
            groups = hooks.get(event)
            if not isinstance(groups, list):
                return False
            for rule in rules:
                matcher = rule.get("matcher")
                for handler in rule.get("hooks", []):
                    if not any(
                        isinstance(grp, dict) and grp.get("matcher") == matcher
                        and isinstance(grp.get("hooks"), list) and handler in grp["hooks"]
                        for grp in groups
                    ):
                        return False
        return True

    existing = cfg.get(HOOK_NAME)
    if not isinstance(existing, dict):
        return False
    for event, items in snippet[HOOK_NAME].items():
        event_list = existing.get(event)
        if not isinstance(event_list, list):
            return False
        if items and isinstance(items[0], dict) and "hooks" in items[0]:
            for rule in items:
                matcher = rule.get("matcher")
                for handler in rule.get("hooks", []):
                    if not any(
                        isinstance(grp, dict) and grp.get("matcher") == matcher
                        and isinstance(grp.get("hooks"), list) and handler in grp["hooks"]
                        for grp in event_list
                    ):
                        return False
        else:
            if items[0] not in event_list:
                return False
    return True


def _install_one(path, agent, fmt, remove_if_empty, helper):
    if path.is_symlink():
        raise ValueError(f"保留现有符号链接，未修改 {path}")
    snippet = build_snippet(agent, helper)
    backup = _ensure_backup(path)
    cfg = _load_json_or_empty(path)
    changed = _merge_snippet(cfg, snippet, fmt, agent)
    if changed or not path.exists():
        _atomic_write_json(path, cfg)
    return {"path": str(path), "installed": True, "changed": changed,
            "backup": str(backup) if backup else None}


def _uninstall_one(path, agent, fmt, remove_if_empty):
    changed = False
    removed_file = False
    if path.exists() and not path.is_symlink():
        cfg = _load_json_or_empty(path)
        if _remove_ours(cfg, fmt, agent):
            changed = True
            if remove_if_empty and cfg == {}:
                path.unlink()
                removed_file = True
            else:
                _atomic_write_json(path, cfg)
    return {"path": str(path), "changed": changed, "removed_file": removed_file}


def install(agent, home=None):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]
    helper = helper_path(home)
    result = _install_one(spec["path"], agent, spec["format"], spec["remove_if_empty"], helper)
    if spec.get("t3"):
        result["t3"] = []
        for t3_path in discover_t3_hook_paths(home):
            if t3_path.is_symlink():
                result["t3"].append({"path": str(t3_path), "action": f"kept symlink -> {os.readlink(t3_path)}"})
                continue
            if not t3_path.parent.exists():
                continue
            entry = _install_one(t3_path, agent, spec["format"], spec["remove_if_empty"], helper)
            entry["action"] = "merged" if entry["changed"] else "already current"
            result["t3"].append(entry)
    return result


def uninstall(agent, home=None):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]
    result = _uninstall_one(spec["path"], agent, spec["format"], spec["remove_if_empty"])
    if spec.get("t3"):
        result["t3"] = []
        for t3_path in discover_t3_hook_paths(home):
            if t3_path.is_symlink():
                # Installation never creates T3 symlinks; their owner manages them.
                result["t3"].append({"path": str(t3_path), "action": "kept existing symlink"})
                continue
            if t3_path.exists():
                entry = _uninstall_one(t3_path, agent, spec["format"], True)
                entry["action"] = "cleaned" if entry["changed"] else "unchanged"
                result["t3"].append(entry)
    return result


def status(agent, home=None):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]
    path = spec["path"]
    snippet = build_snippet(agent, helper_path(home))
    installed = False
    parse_error = None
    if path.exists():
        try:
            installed = _is_installed(_load_json_or_empty(path), snippet, spec["format"], agent)
        except (ValueError, OSError) as exc:
            parse_error = str(exc)
    entry = {
        "path": str(path),
        "exists": path.exists(),
        "installed": installed,
        "backups": [str(p) for p in _find_backups(path)],
    }
    if parse_error:
        entry["error"] = parse_error
    if spec.get("t3"):
        entry["t3"] = [
            {"path": str(p), "exists": p.exists() or p.is_symlink(),
             "symlink": os.readlink(p) if p.is_symlink() else None}
            for p in discover_t3_hook_paths(home)
        ]
    return entry


def status_all(home=None):
    return {agent: status(agent, home) for agent in AGENTS}