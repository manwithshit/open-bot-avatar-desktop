"""Remove only this companion's exact hooks. Run with --apply after preview."""
import argparse
import json
import os
from pathlib import Path
import tempfile


def _remove_grouped_list(groups, targets):
    changed = False
    for group in list(groups):
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            continue
        kept = [h for h in group["hooks"] if h not in targets]
        if len(kept) != len(group["hooks"]):
            changed = True
            if kept:
                group["hooks"] = kept
            else:
                groups.remove(group)
    return changed


def _remove_antigravity_spec(cfg, snippet):
    changed = False
    for hook_name, spec in snippet.items():
        if hook_name not in cfg or not isinstance(cfg[hook_name], dict) or not isinstance(spec, dict):
            continue
        existing = cfg[hook_name]
        for event, rules in spec.items():
            if event == "enabled" or not isinstance(rules, list) or not isinstance(existing.get(event), list):
                continue
            event_list = existing[event]
            if rules and isinstance(rules[0], dict) and "hooks" in rules[0]:
                targets = [h for rule in rules for h in rule.get("hooks", [])]
                if _remove_grouped_list(event_list, targets):
                    changed = True
            else:
                kept = [h for h in event_list if h not in rules]
                if len(kept) != len(event_list):
                    changed = True
                    existing[event] = kept
            if not existing[event]:
                existing.pop(event, None)
        remaining_keys = [k for k in existing if k != "enabled"]
        if not remaining_keys:
            cfg.pop(hook_name, None)
    return changed


def remove(cfg, snippet):
    if not isinstance(cfg, dict) or not isinstance(snippet, dict):
        return False
    if "hooks" not in snippet:
        return _remove_antigravity_spec(cfg, snippet)
    changed = False
    for event, rules in snippet["hooks"].items():
        groups = cfg.get("hooks", {}).get(event, [])
        targets = [h for rule in rules for h in rule["hooks"]]
        removed = _remove_grouped_list(groups, targets)
        if removed:
            changed = True
        if removed and not groups:
            cfg["hooks"].pop(event, None)
    if changed and cfg.get("hooks") == {}:
        del cfg["hooks"]
    return changed


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    p.add_argument("--settings", type=Path, default=Path.home() / ".workbuddy/settings.json")
    p.add_argument("--snippet", type=Path, default=Path(__file__).with_name("settings_hooks_snippet.json"))
    args = p.parse_args()
    cfg = json.loads(args.settings.read_bytes())
    previous = json.dumps(cfg)
    snippet = json.loads(args.snippet.read_bytes())
    remove(cfg, snippet)
    if json.dumps(cfg) == previous:
        print("当前配置没有此伴侣的 Hook。")
    elif not args.apply:
        print("预览完成。--apply 将移除此伴侣的 Hook。")
    else:
        with tempfile.NamedTemporaryFile(dir=args.settings.parent, delete=False) as f:
            f.write((json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode())
            os.fchmod(f.fileno(), args.settings.stat().st_mode & 0o777)
        os.replace(f.name, args.settings)
        print("已移除此伴侣的 Hook。")
