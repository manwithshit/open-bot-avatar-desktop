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
import re
import shlex
import shutil
import tempfile
import time
try:
    import tomllib
except ImportError:  # pragma: no cover - Python <3.11 fallback
    tomllib = None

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


def _nonempty_env(name):
    val = os.environ.get(name, "").strip()
    return val or None


def default_targets(home=None):
    home = Path(home) if home else Path.home()
    cfg = load_config(home)

    # WorkBuddy Desktop (~/.workbuddy/settings.json) + standalone CodeBuddy/WorkBuddy CLI (~/.codebuddy/settings.json)
    wb_override = cfg.get("workbuddyConfigDir")
    if isinstance(wb_override, str) and wb_override.strip():
        wb_path = Path(wb_override).expanduser() / "settings.json"
        wb_extra = []
    else:
        wb_dir = home / ".workbuddy"
        cb_dir = home / ".codebuddy"
        if cb_dir.is_dir() and not wb_dir.is_dir():
            wb_path = cb_dir / "settings.json"
            wb_extra = []
        else:
            wb_path = wb_dir / "settings.json"
            wb_extra = [cb_dir / "settings.json"] if cb_dir.is_dir() else []

    # Claude Code: config override -> CLAUDE_CONFIG_DIR -> ~/.claude
    cl_dir = cfg.get("claudeConfigDir") or _nonempty_env("CLAUDE_CONFIG_DIR")
    cl_path = Path(cl_dir).expanduser() / "settings.json" if isinstance(cl_dir, str) and cl_dir \
        else home / ".claude" / "settings.json"

    # Codex: config override -> CODEX_HOME -> ~/.codex
    cx_dir = cfg.get("codexConfigDir") or _nonempty_env("CODEX_HOME")
    cx_path = Path(cx_dir).expanduser() / "hooks.json" if isinstance(cx_dir, str) and cx_dir \
        else home / ".codex" / "hooks.json"

    # Antigravity: config override -> ~/.gemini/config
    agy_dir = cfg.get("antigravityConfigDir")
    agy_path = Path(agy_dir).expanduser() / "hooks.json" if isinstance(agy_dir, str) and agy_dir \
        else home / ".gemini" / "config" / "hooks.json"

    return {
        "workbuddy": {"path": wb_path, "extra_paths": wb_extra, "format": "hooks", "remove_if_empty": False},
        "claude": {"path": cl_path, "extra_paths": [], "format": "hooks", "remove_if_empty": False},
        "codex": {"path": cx_path, "extra_paths": [], "format": "hooks", "remove_if_empty": True},
        "antigravity": {"path": agy_path, "extra_paths": [], "format": "antigravity", "remove_if_empty": True, "t3": True},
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


def _codex_hooks_disabled(toml_path):
    """Detect Codex hook disablement via tomllib ([features].hooks / codex_hooks = false)."""
    try:
        if not toml_path.is_file() or toml_path.stat().st_size > 512 * 1024:
            return False
        raw = toml_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if tomllib is not None:
        try:
            doc = tomllib.loads(raw)
            if isinstance(doc, dict):
                if doc.get("codex_hooks") is False or doc.get("hooks") is False:
                    return True
                features = doc.get("features")
                if isinstance(features, dict) and (
                    features.get("hooks") is False or features.get("codex_hooks") is False
                ):
                    return True
                return False
        except Exception:
            pass
    in_features = False
    for raw_line in raw.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            in_features = line[1:-1].strip() == "features"
            continue
        if re.match(r"^codex_hooks\s*=\s*false\b", line):
            return True
        if in_features and re.match(r"^hooks\s*=\s*false\b", line):
            return True
    return False


def _detect_disabled_reasons(path, cfg, fmt, agent):
    reasons = []
    if isinstance(cfg, dict):
        if agent in ("claude", "workbuddy") and cfg.get("disableAllHooks") is True:
            reasons.append("配置中 disableAllHooks 为 true，Hook 不会触发")
        elif fmt == "antigravity":
            existing = cfg.get(HOOK_NAME)
            if cfg.get("enabled") is False or (isinstance(existing, dict) and existing.get("enabled") is False):
                reasons.append("配置中 enabled 为 false，Hook 处于停用状态")
    if agent == "codex" and _codex_hooks_disabled(path.parent / "config.toml"):
        reasons.append("config.toml 中已禁用 Hooks（[features] hooks / codex_hooks = false）")
    return reasons


def _verify_unchanged_snapshot(item):
    path = item["path"]
    if path.is_symlink():
        raise ValueError(f"配置文件变为符号链接，已中止写入：{path}")
    if item["existed"]:
        if not path.exists() or path.read_bytes() != item["orig_bytes"]:
            raise RuntimeError(f"配置文件在提交前已被外部修改，已中止操作：{path}")
    else:
        if path.exists():
            raise RuntimeError(f"配置文件在提交前已被外部创建，已中止操作：{path}")


def _restore_item(item):
    path = item["path"]
    if item["existed"] and item["orig_bytes"] is not None:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(item["orig_bytes"])
            os.fchmod(tmp.fileno(), item["orig_mode"])
            tmp_path = Path(tmp.name)
        os.replace(tmp_path, path)
    else:
        path.unlink(missing_ok=True)


def _prepare_install_target(path, agent, fmt, snippet):
    if path.is_symlink():
        raise ValueError(f"保留现有符号链接，未修改 {path}")
    existed = path.exists()
    orig_bytes = path.read_bytes() if existed else None
    orig_mode = (path.stat().st_mode & 0o777) if existed else 0o644
    cfg = _load_json_or_empty(path)
    changed = _merge_snippet(cfg, snippet, fmt, agent)
    return {
        "path": path,
        "existed": existed,
        "orig_bytes": orig_bytes,
        "orig_mode": orig_mode,
        "cfg": cfg,
        "changed": changed,
    }


def _commit_prepared_targets(prepared):
    """Write all pre-validated targets atomically; preserve backups if any rollback fails."""
    written = []
    created_backups = {}
    results = []
    try:
        for item in prepared:
            path = item["path"]
            _verify_unchanged_snapshot(item)
            had_backup = bool(_find_backups(path))
            backup = _ensure_backup(path)
            if backup and not had_backup:
                created_backups[path] = backup
            if item["changed"] or not item["existed"]:
                _atomic_write_json(path, item["cfg"], default_mode=item["orig_mode"])
                written.append(item)
            results.append({
                "path": str(path),
                "installed": True,
                "changed": item["changed"],
                "backup": str(backup) if backup else None,
            })
        return results
    except Exception as exc:
        rollback_ok = set()
        rollback_failed = []
        for item in reversed(written):
            path = item["path"]
            try:
                _restore_item(item)
                rollback_ok.add(path)
            except OSError as rb_err:
                bak = created_backups.get(path) or (_find_backups(path)[0] if _find_backups(path) else None)
                rollback_failed.append((str(path), str(bak) if bak else None, str(rb_err)))
        # Only delete backups created in this batch for files that were never written or rolled back cleanly.
        written_paths = {item["path"] for item in written}
        for path, bak in list(created_backups.items()):
            if path not in written_paths or path in rollback_ok:
                try:
                    bak.unlink(missing_ok=True)
                except OSError:
                    pass
        if rollback_failed:
            details = "; ".join(
                f"{p}（备份保留在 {b}）" if b else f"{p}（回滚失败：{e}）"
                for p, b, e in rollback_failed
            )
            raise RuntimeError(f"写入失败且部分文件未能自动回滚：{details}；原始错误：{exc}") from exc
        raise


def _prepare_uninstall_target(path, agent, fmt, remove_if_empty):
    existed = path.exists() and not path.is_symlink()
    if not existed:
        return {
            "path": path,
            "existed": False,
            "orig_bytes": None,
            "orig_mode": 0o644,
            "cfg": {},
            "changed": False,
            "remove_file": False,
        }
    orig_bytes = path.read_bytes()
    orig_mode = path.stat().st_mode & 0o777
    cfg = _load_json_or_empty(path)
    changed = _remove_ours(cfg, fmt, agent)
    remove_file = bool(changed and remove_if_empty and cfg == {})
    return {
        "path": path,
        "existed": True,
        "orig_bytes": orig_bytes,
        "orig_mode": orig_mode,
        "cfg": cfg,
        "changed": changed,
        "remove_file": remove_file,
    }


def _commit_prepared_uninstalls(prepared):
    """Apply pre-validated uninstalls atomically; roll back prior changes on failure."""
    written = []
    results = []
    try:
        for item in prepared:
            path = item["path"]
            if item["changed"]:
                _verify_unchanged_snapshot(item)
                if item["remove_file"]:
                    path.unlink()
                else:
                    _atomic_write_json(path, item["cfg"], default_mode=item["orig_mode"])
                written.append(item)
            results.append({
                "path": str(path),
                "changed": item["changed"],
                "removed_file": item["remove_file"],
            })
        return results
    except Exception as exc:
        rollback_failed = []
        for item in reversed(written):
            try:
                _restore_item(item)
            except OSError as rb_err:
                rollback_failed.append(f"{item['path']}（{rb_err}）")
        if rollback_failed:
            raise RuntimeError(f"断开失败且未能自动回滚：{'; '.join(rollback_failed)}；原始错误：{exc}") from exc
        raise


def install(agent, home=None):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]
    helper = helper_path(home)
    snippet = build_snippet(agent, helper)

    # Phase 1: pre-validate primary + all extra/T3 writable targets in memory before writing anything.
    prepared = [_prepare_install_target(spec["path"], agent, spec["format"], snippet)]
    extra_plan = []
    for extra_path in spec.get("extra_paths", []):
        if extra_path.is_symlink():
            extra_plan.append(("symlink", extra_path))
            continue
        if not extra_path.parent.exists():
            continue
        prepared.append(_prepare_install_target(extra_path, agent, spec["format"], snippet))
        extra_plan.append(("write", len(prepared) - 1))

    t3_plan = []
    if spec.get("t3"):
        for t3_path in discover_t3_hook_paths(home):
            if t3_path.is_symlink():
                t3_plan.append(("symlink", t3_path))
                continue
            if not t3_path.parent.exists():
                continue
            prepared.append(_prepare_install_target(t3_path, agent, spec["format"], snippet))
            t3_plan.append(("write", len(prepared) - 1))

    # Phase 2: commit atomically with rollback if any write fails.
    committed = _commit_prepared_targets(prepared)
    result = committed[0]
    if extra_plan:
        result["extra"] = []
        for kind, ref in extra_plan:
            if kind == "symlink":
                result["extra"].append({"path": str(ref), "action": f"kept symlink -> {os.readlink(ref)}"})
            else:
                entry = committed[ref]
                entry["action"] = "merged" if entry["changed"] else "already current"
                result["extra"].append(entry)
    if spec.get("t3"):
        result["t3"] = []
        for kind, ref in t3_plan:
            if kind == "symlink":
                result["t3"].append({"path": str(ref), "action": f"kept symlink -> {os.readlink(ref)}"})
            else:
                entry = committed[ref]
                entry["action"] = "merged" if entry["changed"] else "already current"
                result["t3"].append(entry)
    return result


def uninstall(agent, home=None, skip_invalid=False):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]

    prepared = []
    skipped = []

    def plan_one(target_path, remove_if_empty):
        try:
            prepared.append(_prepare_uninstall_target(target_path, agent, spec["format"], remove_if_empty))
            return ("write", len(prepared) - 1)
        except ValueError as exc:
            if not skip_invalid:
                raise
            skipped.append({"path": str(target_path), "error": str(exc)})
            return ("skipped", (target_path, str(exc)))

    primary_ref = plan_one(spec["path"], spec["remove_if_empty"])

    extra_plan = []
    if spec.get("extra_paths"):
        for extra_path in spec["extra_paths"]:
            if extra_path.is_symlink():
                extra_plan.append(("symlink", extra_path))
                continue
            if extra_path.exists():
                remove_empty = not _find_backups(extra_path)
                extra_plan.append(plan_one(extra_path, remove_empty))

    t3_plan = []
    if spec.get("t3"):
        for t3_path in discover_t3_hook_paths(home):
            if t3_path.is_symlink():
                # Installation never creates T3 symlinks; their owner manages them.
                t3_plan.append(("symlink", t3_path))
                continue
            if t3_path.exists():
                t3_plan.append(plan_one(t3_path, True))

    committed = _commit_prepared_uninstalls(prepared)
    if primary_ref[0] == "write":
        result = committed[primary_ref[1]]
    else:
        result = {"path": str(spec["path"]), "changed": False, "removed_file": False, "skipped_error": primary_ref[1][1]}

    if spec.get("extra_paths"):
        result["extra"] = []
        for kind, ref in extra_plan:
            if kind == "symlink":
                result["extra"].append({"path": str(ref), "action": "kept existing symlink"})
            elif kind == "skipped":
                result["extra"].append({"path": str(ref[0]), "action": "skipped invalid json", "error": ref[1]})
            else:
                entry = committed[ref]
                entry["action"] = "cleaned" if entry["changed"] else "unchanged"
                result["extra"].append(entry)
    if spec.get("t3"):
        result["t3"] = []
        for kind, ref in t3_plan:
            if kind == "symlink":
                result["t3"].append({"path": str(ref), "action": "kept existing symlink"})
            elif kind == "skipped":
                result["t3"].append({"path": str(ref[0]), "action": "skipped invalid json", "error": ref[1]})
            else:
                entry = committed[ref]
                entry["action"] = "cleaned" if entry["changed"] else "unchanged"
                result["t3"].append(entry)
    if skipped:
        result["skipped"] = skipped
    return result


def _inspect_target(path, snippet, fmt, agent):
    is_link = path.is_symlink()
    exists = path.exists() or is_link
    installed = False
    parse_error = None
    disabled = []
    if path.exists():
        try:
            cfg = _load_json_or_empty(path)
            installed = _is_installed(cfg, snippet, fmt, agent)
            disabled = _detect_disabled_reasons(path, cfg, fmt, agent)
        except (ValueError, OSError) as exc:
            parse_error = str(exc)
    else:
        disabled = _detect_disabled_reasons(path, None, fmt, agent)
    return {
        "path": str(path),
        "exists": exists,
        "symlink": os.readlink(path) if is_link else None,
        "installed": installed,
        "disabled": disabled,
        "error": parse_error,
    }


def status(agent, home=None):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]
    path = spec["path"]
    snippet = build_snippet(agent, helper_path(home))
    primary = _inspect_target(path, snippet, spec["format"], agent)

    extra_paths = list(spec.get("extra_paths", []))
    extra_infos = [_inspect_target(p, snippet, spec["format"], agent) for p in extra_paths]
    t3_paths = discover_t3_hook_paths(home) if spec.get("t3") else []
    t3_infos = [_inspect_target(p, snippet, spec["format"], agent) for p in t3_paths]

    # Include all targets whose parent dirs exist (including symlinks) so unhooked symlinks never report false-positive installed=True.
    managed_targets = [primary]
    for p, info in zip(extra_paths, extra_infos):
        if p.parent.is_dir() or info["exists"]:
            managed_targets.append(info)
    for p, info in zip(t3_paths, t3_infos):
        if p.parent.is_dir() or info["exists"]:
            managed_targets.append(info)

    all_installed = all(t["installed"] for t in managed_targets)
    any_installed = any(t["installed"] for t in managed_targets)
    disabled_reasons = []
    warnings = []
    first_error = primary["error"]
    for info in [primary, *extra_infos, *t3_infos]:
        for reason in info["disabled"]:
            if reason not in disabled_reasons:
                disabled_reasons.append(reason)
            if reason not in warnings:
                warnings.append(reason)
        if info["symlink"] is not None and not info["installed"]:
            msg = f"软链接指向的配置尚未接入（已保留软链未改写）：{info['path']}"
            if msg not in warnings:
                warnings.append(msg)
        if info["error"] and not first_error:
            first_error = info["error"]
    disabled_by_config = bool(disabled_reasons)
    detected = (
        path.parent.is_dir()
        or path.exists()
        or any(p.parent.is_dir() or p.exists() for p in (*extra_paths, *t3_paths))
    )

    entry = {
        "path": str(path),
        "paths": [str(path), *[str(p) for p in extra_paths], *[str(p) for p in t3_paths]],
        "exists": path.exists(),
        "detected": detected,
        "installed": all_installed,
        "any_installed": any_installed,
        "partial": any_installed and not all_installed,
        "disabled_by_config": disabled_by_config,
        "warnings": warnings,
        "backups": [str(p) for p in _find_backups(path)],
    }
    if first_error:
        entry["error"] = first_error
    if extra_infos:
        entry["extra"] = extra_infos
    if spec.get("t3"):
        entry["t3"] = t3_infos
    return entry


def status_all(home=None):
    return {agent: status(agent, home) for agent in AGENTS}