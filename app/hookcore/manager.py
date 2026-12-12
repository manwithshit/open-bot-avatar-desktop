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
import stat
import time
try:
    import tomllib
except ImportError:  # pragma: no cover - Python <3.11 fallback
    tomllib = None

from .projection import AGENTS, support_dir
from .provision import atomic_write, remove_helper

HOOK_NAME = "open-bot-avatar"
CONFIG_FILE = "config.json"
TARGET_FILE = "managed-targets.json"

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
    path = support_dir() / CONFIG_FILE
    raw = _read_config_bytes(path)
    if raw is not None and not raw.strip():
        raise ValueError(f"请检查空配置文件：{path}")
    cfg = _parse_json(path, raw)
    for key in ("helperPath", "workbuddyConfigDir", "claudeConfigDir", "codexConfigDir", "antigravityConfigDir"):
        if key in cfg:
            _check_path(cfg[key], key)
            cfg[key] = str(Path(cfg[key]).expanduser())
    if "t3AntigravityConfigDirs" in cfg:
        dirs = cfg["t3AntigravityConfigDirs"]
        if not isinstance(dirs, list):
            raise ValueError(f"请检查 {path} 中的 t3AntigravityConfigDirs，应为路径列表")
        for entry in dirs:
            _check_path(entry, "t3AntigravityConfigDirs")
    return cfg


def _check_path(value, key):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError(f"请检查 {key} 的路径设置")
    try:
        absolute = Path(value).expanduser().is_absolute()
    except RuntimeError:
        absolute = False
    if not absolute:
        raise ValueError(f"请为 {key} 指定绝对路径")


def helper_path(home=None):
    cfg = load_config(home)
    p = cfg.get("helperPath")
    if isinstance(p, str) and p:
        return p
    return str(support_dir() / "helper" / "avatar-hook")


def is_ours(handler, agent, helper=None):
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
    if args[:3] != [helper or helper_path(), "--agent", agent]:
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
    if val:
        _check_path(val, name)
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
    for provider in sorted(root.iterdir()):
        cfg_dir = provider / "config"
        if cfg_dir.is_dir():
            found.append(cfg_dir / "hooks.json")
    return found


def _serialized_config(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _atomic_write_json(path, data, default_mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, _serialized_config(data), default_mode)


def _find_backups(path):
    if not path.parent.exists():
        return []
    return sorted(p for p in path.parent.glob(f"{path.name}.bak-avatar-*")
                  if p.is_file() and not p.is_symlink())


def _ensure_backup(item):
    path = item["path"]
    if not item["existed"]:
        return None
    existing = _find_backups(path)
    if existing:
        return existing[0]
    stamp = time.strftime("%y%m%d")
    backup = path.parent / f"{path.name}.bak-avatar-{stamp}"
    atomic_write(backup, item["orig_bytes"], item["orig_mode"], create_only=True)
    return backup


def _unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("存在重复字段，覆盖会造成配置丢失")
    return obj


def _parse_json(path, raw):
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw, object_pairs_hook=_unique_keys)
        if not isinstance(data, dict):
            raise ValueError("顶层必须为 JSON 对象")
        return data
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"请检查配置文件 {path}（{exc}）") from exc


def _read_config_bytes(path):
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(f"配置路径不是普通文件：{path}")
    return path.read_bytes()


def _load_json_or_empty(path):
    return _parse_json(path, _read_config_bytes(path))


def _iter_handlers(container):
    """Yield (list, index, handler) for grouped or flat handler lists."""
    if not isinstance(container, list):
        return
    for item_index, item in enumerate(container):
        if isinstance(item, dict) and isinstance(item.get("hooks"), list):
            for idx, h in enumerate(item["hooks"]):
                yield item["hooks"], idx, h
        elif isinstance(item, dict):
            yield container, item_index, item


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
                for extra_lst, extra_i, _ in reversed(ours[1:]):
                    extra_lst.pop(extra_i)
                    changed = True
                for grp in same_event_scope:
                    if not grp["hooks"] and any(lst is grp["hooks"] for lst, _, _ in ours):
                        existing_groups.remove(grp)
                continue
            # A user group may carry additional filters or be deliberately empty.
            # Keep our command in a separate group so disconnect preserves theirs.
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
    if HOOK_NAME not in cfg:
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
    """Remove only our handlers, retaining unrelated rules and user flags."""
    key = "hooks" if fmt == "hooks" else HOOK_NAME
    spec = cfg.get(key)
    if not isinstance(spec, dict):
        return False
    changed = False
    for event, rules in list(spec.items()):
        if not isinstance(rules, list) or not rules:
            continue
        for index in reversed(range(len(rules))):
            rule = rules[index]
            if isinstance(rule, dict) and isinstance(rule.get("hooks"), list):
                kept = [h for h in rule["hooks"] if not is_ours(h, agent)]
                if len(kept) == len(rule["hooks"]):
                    continue
                if kept:
                    rule["hooks"] = kept
                else:
                    rules.pop(index)
                changed = True
            elif is_ours(rule, agent):
                rules.pop(index)
                changed = True
        if not rules:
            del spec[event]
    if changed and not spec:
        del cfg[key]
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
        if (_read_config_bytes(path) != item["orig_bytes"]
                or (path.stat().st_mode & 0o777) != item["orig_mode"]):
            raise RuntimeError(f"配置文件在提交前已被外部修改，已中止操作：{path}")
    else:
        if path.exists():
            raise RuntimeError(f"配置文件在提交前已被外部创建，已中止操作：{path}")


def _verify_applied(item):
    path = item["path"]
    expected = None if item.get("remove_file") else _serialized_config(item["cfg"])
    if path.is_symlink() or _read_config_bytes(path) != expected or (
            expected is not None and path.stat().st_mode & 0o777 != item["orig_mode"]):
        raise OSError(f"配置文件已被外部修改，保留当前文件：{path}")


def _restore_item(item):
    _verify_applied(item)
    path = item["path"]
    if item["existed"]:
        atomic_write(path, item["orig_bytes"], item["orig_mode"], create_only=item.get("remove_file", False))
    else:
        path.unlink(missing_ok=True)


def _prepare_install_target(path, agent, fmt, snippet):
    if path.is_symlink():
        raise ValueError(f"保留现有符号链接，未修改 {path}")
    existed = path.exists()
    orig_bytes = _read_config_bytes(path) if existed else None
    orig_mode = (path.stat().st_mode & 0o777) if existed else 0o600
    cfg = _parse_json(path, orig_bytes)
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
            backup = _ensure_backup(item) if item["changed"] else None
            if backup and not had_backup:
                created_backups[path] = backup
            if item["changed"] or not item["existed"]:
                _verify_unchanged_snapshot(item)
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
            except (OSError, ValueError) as rb_err:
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
            "orig_mode": 0o600,
            "cfg": {},
            "changed": False,
            "remove_file": False,
        }
    orig_bytes = _read_config_bytes(path)
    orig_mode = path.stat().st_mode & 0o777
    cfg = _parse_json(path, orig_bytes)
    changed = _remove_ours(cfg, fmt, agent)
    remove_file = bool(changed and remove_if_empty and not cfg and not _find_backups(path))
    return {
        "path": path,
        "existed": True,
        "orig_bytes": orig_bytes,
        "orig_mode": orig_mode,
        "cfg": cfg,
        "changed": changed,
        "remove_file": remove_file,
    }


def _commit_prepared_uninstalls(prepared, *, full=False):
    """Commit a single agent or all agents as one rollback group."""
    written = []
    try:
        for item in prepared:
            path = item["path"]
            _verify_unchanged_snapshot(item)
            if item["changed"]:
                if item["remove_file"]:
                    path.unlink()
                else:
                    _atomic_write_json(path, item["cfg"], default_mode=item["orig_mode"])
                written.append(item)
        if full:
            # Never remove the stable entry point while a newly edited target
            # might still refer to it.
            for item in prepared:
                if item["changed"]:
                    _verify_applied(item)
                else:
                    _verify_unchanged_snapshot(item)
            remove_helper()
    except Exception as exc:
        rollback_failed = []
        for item in reversed(written):
            try:
                _restore_item(item)
            except (OSError, ValueError) as rb_err:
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

    # Multiple providers can share a configuration directory. Prepare
    # each physical file once; capture symlink metadata before committing.
    prepared = [_prepare_install_target(spec["path"], agent, spec["format"], snippet)]
    indexes = {spec["path"].resolve(): 0}
    plans = {}
    for key, paths in (("extra", spec.get("extra_paths", [])),
                       ("t3", discover_t3_hook_paths(home) if spec.get("t3") else None)):
        if paths is None or (key == "extra" and not paths):
            continue
        plans[key] = []
        for path in paths:
            if path.is_symlink():
                plans[key].append((path, None, os.readlink(path)))
            elif path.parent.is_dir():
                target = path.resolve()
                if target not in indexes:
                    indexes[target] = len(prepared)
                    prepared.append(_prepare_install_target(path, agent, spec["format"], snippet))
                plans[key].append((path, indexes[target], None))

    _remember_targets(agent, indexes, helper)
    committed = _commit_prepared_targets(prepared)
    result = dict(committed[0])
    for key, plan in plans.items():
        result[key] = []
        for path, index, link in plan:
            if index is None:
                entry = {"path": str(path), "action": f"kept symlink -> {link}"}
            else:
                entry = dict(committed[index], path=str(path))
                entry["action"] = "merged" if entry["changed"] else "already current"
            result[key].append(entry)
    return result


def _has_ours(cfg, fmt, agent, helper=None):
    spec = cfg.get("hooks" if fmt == "hooks" else HOOK_NAME)
    return isinstance(spec, dict) and any(
        is_ours(handler, agent, helper)
        for rules in spec.values() for _, _, handler in _iter_handlers(rules)
    )


def _recorded_targets():
    path = support_dir() / TARGET_FILE
    if path.is_symlink():
        raise ValueError(f"请检查接入记录的符号链接：{path}")
    raw = _read_config_bytes(path)
    if raw is None:
        return path, raw, set()
    rows = _parse_json(path, raw).get("targets")
    if not isinstance(rows, list) or not all(
        isinstance(row, list) and len(row) == 3 and all(isinstance(s, str) and "\x00" not in s for s in row)
        and row[0] in AGENTS and Path(row[1]).is_absolute() and Path(row[2]).is_absolute()
        and Path(row[1]).name == ("settings.json" if row[0] in ("claude", "workbuddy") else "hooks.json")
        for row in rows
    ):
        raise ValueError(f"接入记录异常，请检查 {path}")
    return path, raw, {tuple(row) for row in rows}


def _remember_targets(agent, targets, helper):
    # Record intent before modifying a client. A failed write can leave a
    # harmless extra record; a missing record could strand a live command.
    path, raw, prior = _recorded_targets()
    updated = prior | {(agent, str(target), helper) for target in targets}
    if updated != prior:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic_write(path, _serialized_config({"targets": sorted(updated)}), 0o600,
                     create_only=raw is None)


def _plan_target_cleanup(prepared, disconnect=None):
    # History never authorizes a write. Old paths are read-only, even if a
    # different client now uses that same directory. Check the post-plan JSON
    # for shared files before removing the stable helper.
    path, raw, records = _recorded_targets()
    if raw is None:
        return
    remaining = set(records)
    for agent, filename, helper in sorted(records):
        target = Path(filename)
        item = prepared.get(target)
        fmt = "antigravity" if agent == "antigravity" else "hooks"
        if disconnect is not None:
            if (agent == disconnect and item and item["changed"]
                    and not _has_ours(item["cfg"], fmt, agent, helper)):
                remaining.discard((agent, filename, helper))
            continue

        hint = {"codex": "CODEX_HOME", "claude": "CLAUDE_CONFIG_DIR"}.get(agent, "原配置目录")
        recover = f"请恢复 {hint} 和原 Hook 入口后断开：{target}"
        if helper != helper_path():
            recover += f"（原 helperPath：{helper}）"
        try:
            target.parent.stat()
            if target.is_symlink():
                raise ValueError("历史路径已变为符号链接")
            if item is None:
                old = _read_config_bytes(target)
                item = {"path": target, "existed": old is not None, "orig_bytes": old,
                        "orig_mode": target.stat().st_mode & 0o777 if old is not None else 0o600,
                        "cfg": _parse_json(target, old), "changed": False}
                prepared[target] = item
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法确认旧接入，已保留 Hook 入口。{recover}") from exc
        if _has_ours(item["cfg"], fmt, agent, helper):
            raise ValueError(f"旧配置仍有桌宠 Hook，已保留入口。{recover}")
        remaining.discard((agent, filename, helper))

    # Removing the record belongs to the same rollback group as the configs.
    if remaining != records:
        prepared[path] = {"path": path, "existed": True, "orig_bytes": raw,
                          "orig_mode": path.stat().st_mode & 0o777, "changed": True,
                          "cfg": {"targets": sorted(remaining)}, "remove_file": not remaining}


def _plan_uninstall(agent, home, prepared, skip_invalid=False):
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    spec = default_targets(home)[agent]
    skipped = []
    linked = []

    def plan_one(path, remove_if_empty):
        result = {"path": str(path), "changed": False, "removed_file": False}
        try:
            if path.is_symlink():
                if _has_ours(_load_json_or_empty(path), spec["format"], agent):
                    linked.append(path)
                result["action"] = "kept existing symlink"
                return result
            target = path.resolve()
            if target not in prepared:
                item = _prepare_uninstall_target(path, agent, spec["format"], remove_if_empty)
                item["remove_if_empty"] = remove_if_empty
                prepared[target] = item
                changed = item["changed"]
            else:
                item = prepared[target]
                changed = _remove_ours(item["cfg"], spec["format"], agent)
                item["changed"] |= changed
                item["remove_if_empty"] &= remove_if_empty
                item["remove_file"] = (item["changed"] and item["remove_if_empty"] and not item["cfg"]
                                       and not _find_backups(path))
            result.update(changed=changed, removed_file=item["remove_file"])
        except ValueError as exc:
            if not skip_invalid:
                raise
            skipped.append({"path": str(path), "error": str(exc)})
            result.update(action="skipped invalid json", error=str(exc), skipped_error=str(exc))
        return result

    result = plan_one(spec["path"], spec["remove_if_empty"])
    for key, paths in (("extra", spec.get("extra_paths", [])),
                       ("t3", discover_t3_hook_paths(home) if spec.get("t3") else None)):
        if paths is None or (key == "extra" and not paths):
            continue
        result[key] = []
        for path in paths:
            if path.exists() or path.is_symlink():
                entry = plan_one(path, True)
                entry.setdefault("action", "cleaned" if entry["changed"] else "unchanged")
                result[key].append(entry)

    # A link to an already planned primary is safe. A link to an external
    # config is user-managed: neither rewrite it nor leave broken commands.
    for path in linked:
        item = prepared.get(path.resolve())
        if not item or _has_ours(item["cfg"], spec["format"], agent):
            raise ValueError(f"符号链接指向的配置仍有桌宠 Hook，请手动断开后重试：{path}")
    if skipped:
        result["skipped"] = skipped
    return result


def uninstall(agent, home=None, skip_invalid=False):
    prepared = {}
    result = _plan_uninstall(agent, home, prepared, skip_invalid)
    _plan_target_cleanup(prepared, disconnect=agent)
    _commit_prepared_uninstalls(prepared.values())
    return result


def uninstall_all(home=None):
    prepared = {}
    result = {agent: _plan_uninstall(agent, home, prepared) for agent in AGENTS}
    _plan_target_cleanup(prepared)
    _commit_prepared_uninstalls(prepared.values(), full=True)
    return result


def _inspect_target(path, snippet, fmt, agent):
    is_link = path.is_symlink()
    exists = path.exists() or is_link
    installed = False
    any_installed = False
    parse_error = None
    disabled = []
    if path.exists():
        try:
            cfg = _load_json_or_empty(path)
            installed = _is_installed(cfg, snippet, fmt, agent)
            any_installed = installed or _has_ours(cfg, fmt, agent)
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
        "any_installed": any_installed,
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
    any_installed = any(t["any_installed"] for t in managed_targets)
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
    result = {}
    for agent in AGENTS:
        try:
            result[agent] = status(agent, home)
        except (OSError, ValueError, RuntimeError) as exc:
            result[agent] = {
                "installed": False, "any_installed": False, "detected": False,
                "partial": False, "disabled_by_config": False, "error": str(exc),
                "path": "", "paths": [], "warnings": [], "backups": [], "exists": False,
            }
    return result
