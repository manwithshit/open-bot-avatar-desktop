"""Failure injection for connection, disconnection and observer provisioning."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from hookcore import manager, provision


class HookSafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.support = self.home / "Observer Support"
        env = mock.patch.dict(os.environ, HOME=str(self.home), CODEX_HOME="", CLAUDE_CONFIG_DIR="",
                              OPEN_BOT_AVATAR_HOME=str(self.support))
        env.start()
        self.addCleanup(env.stop)
        self.app = self.home / "Applications" / "OpenBotAvatar.app"
        self.paths = {a: spec["path"] for a, spec in manager.default_targets().items()}
        for path in self.paths.values():
            path.parent.mkdir(parents=True)
        self.helper = self.support / "helper/avatar-hook"
        self.pointer = self.support / "app-path"
        self.record = self.support / manager.TARGET_FILE

    def connect_all(self):
        provision.ensure_helper(self.app)
        for agent in manager.AGENTS:
            manager.install(agent)

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_mode & 0o777)
                for p in (*self.paths.values(), self.helper, self.pointer, self.record) if p.exists()}

    def install_at_override(self, agent="codex", env="CODEX_HOME"):
        provision.ensure_helper(self.app)
        directory = self.home / f"previous {agent}"
        directory.mkdir()
        with mock.patch.dict(os.environ, {env: str(directory)}):
            target = manager.default_targets()[agent]["path"]
            target.write_text('{"other":"do-not-record-content"}')
            manager.install(agent)
        return target

    def test_finder_restart_does_not_strand_a_custom_hook(self):
        for agent, key in (("codex", "CODEX_HOME"), ("claude", "CLAUDE_CONFIG_DIR")):
            with self.subTest(agent=agent):
                old = self.install_at_override(agent, key)
                self.assertEqual(self.record.stat().st_mode & 0o777, 0o600)
                self.assertNotIn("do-not-record-content", self.record.read_text())
                manager.install(agent)
                before = self.snapshot()
                original = old.read_bytes()
                with self.assertRaisesRegex(ValueError, key):
                    manager.uninstall_all()
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(old.read_bytes(), original)
                with mock.patch.dict(os.environ, {key: str(old.parent)}):
                    manager.uninstall(agent)
                self.assertEqual(json.loads(old.read_text()), {"other": "do-not-record-content"})
                manager.uninstall_all()
                self.assertFalse(self.record.exists())
                self.assertFalse(self.helper.exists())

    def test_missing_old_file_is_distinct_from_an_inaccessible_directory(self):
        old = self.install_at_override()
        moved = self.home / "offline"
        old.parent.rename(moved)
        with self.assertRaisesRegex(ValueError, "无法确认旧接入"):
            manager.uninstall_all()
        self.assertTrue(self.helper.exists())
        moved.rename(old.parent)
        old.unlink()
        manager.uninstall_all()
        self.assertFalse(old.exists())
        self.assertFalse(self.helper.exists())
        self.assertFalse(self.record.exists())

    def test_shared_path_still_checks_previous_agent_and_original_helper(self):
        provision.ensure_helper(self.app)
        config = self.support / "config.json"
        config.write_text('{"helperPath":"~/bin/previous"}')
        shared = self.paths["workbuddy"]
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(shared.parent)):
            manager.install("claude")
        config.unlink()
        manager.install("workbuddy")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "helperPath"):
            manager.uninstall_all()
        self.assertEqual(self.snapshot(), before)
        config.write_text('{"helperPath":"~/bin/previous"}')
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(shared.parent)):
            manager.uninstall("claude")
        config.unlink()
        manager.uninstall_all()
        self.assertEqual(json.loads(shared.read_text()), {})

    def test_bad_history_preserves_helper_and_failed_record_write_prevents_install(self):
        provision.ensure_helper(self.app)
        with mock.patch.object(manager, "atomic_write", side_effect=PermissionError("read-only")):
            with self.assertRaises(PermissionError):
                manager.install("codex")
        self.assertFalse(self.paths["codex"].exists())
        self.record.write_text("{bad")
        with self.assertRaisesRegex(ValueError, manager.TARGET_FILE):
            manager.uninstall_all()
        self.assertTrue(self.helper.exists())

    def test_uninstall_preflights_the_last_agent(self):
        self.connect_all()
        self.paths["antigravity"].write_text("{bad")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "hooks.json"):
            manager.uninstall_all()
        self.assertEqual(self.snapshot(), before)

    def test_uninstall_rolls_back_after_config_delete_failure(self):
        self.connect_all()
        before = self.snapshot()
        unlink = Path.unlink

        def fail_last(path, **kwargs):
            if path == self.paths["antigravity"]:
                raise PermissionError("read-only")
            unlink(path, **kwargs)

        with mock.patch.object(Path, "unlink", fail_last):
            with self.assertRaises(PermissionError):
                manager.uninstall_all()
        self.assertEqual(self.snapshot(), before)

    def test_uninstall_rolls_back_if_helper_pointer_cannot_be_removed(self):
        self.connect_all()
        before = self.snapshot()
        unlink = Path.unlink

        def fail_pointer(path, **kwargs):
            if path == self.pointer:
                raise PermissionError("read-only")
            unlink(path, **kwargs)

        with mock.patch.object(Path, "unlink", fail_pointer):
            with self.assertRaisesRegex(RuntimeError, "Hook 助手"):
                manager.uninstall_all()
        self.assertEqual(self.snapshot(), before)
        result = manager.uninstall_all()
        self.assertEqual(set(result), set(manager.AGENTS))
        self.assertTrue(all(item["changed"] for item in result.values()))
        self.assertFalse(self.pointer.exists())
        self.assertFalse(self.helper.exists())
        self.assertFalse(any(item["changed"] for item in manager.uninstall_all().values()))

    def test_uninstall_rollback_never_overwrites_a_concurrent_recreation(self):
        self.connect_all()
        before = self.snapshot()
        external = self.paths["codex"]

        def late_failure():
            external.write_text('{"new":true}')
            raise OSError("helper failure")

        with mock.patch.object(manager, "remove_helper", side_effect=late_failure):
            with self.assertRaisesRegex(RuntimeError, "外部修改"):
                manager.uninstall_all()
        self.assertEqual(external.read_text(), '{"new":true}')
        before.pop(external)
        after = self.snapshot()
        after.pop(external)
        self.assertEqual(after, before)

    def test_install_rollback_never_overwrites_an_external_edit(self):
        wb = self.paths["workbuddy"]
        wb.write_text('{"user":true}')
        (self.home / ".codebuddy").mkdir()
        write = manager._atomic_write_json

        def fail_after_edit(path, data, default_mode):
            if path == wb:
                return write(path, data, default_mode)
            wb.write_text('{"external":true}')
            raise OSError("out of space")

        with mock.patch.object(manager, "_atomic_write_json", fail_after_edit):
            with self.assertRaisesRegex(RuntimeError, "备份保留"):
                manager.install("workbuddy")
        self.assertEqual(wb.read_text(), '{"external":true}')
        self.assertEqual(manager._find_backups(wb)[0].read_text(), '{"user":true}')

    def test_duplicate_keys_abort_without_reserializing_any_target(self):
        wb = self.paths["workbuddy"]
        wb.write_text("{}")
        cb = self.home / ".codebuddy/settings.json"
        cb.parent.mkdir()
        raw = '{"sandbox":{"policy":1,"policy":2}}'
        cb.write_text(raw)
        with self.assertRaisesRegex(ValueError, "重复字段"):
            manager.install("workbuddy")
        self.assertEqual(wb.read_text(), "{}")
        self.assertEqual(cb.read_text(), raw)
        self.assertIn("重复字段", manager.status("workbuddy")["error"])

    def test_bad_overrides_cannot_redirect_writes_to_the_default_path(self):
        self.support.mkdir()
        cfg = self.support / "config.json"
        for raw in ("{broken", '{"codexConfigDir":"./relative"}', '{"claudeConfigDir":42}'):
            with self.subTest(raw=raw):
                cfg.write_text(raw)
                with self.assertRaises(ValueError):
                    manager.install("codex")
                failed = manager.status_all()["codex"]
                self.assertIn("error", failed)
                for field in ("installed", "any_installed", "partial", "detected"):
                    self.assertIs(failed[field], False)
                self.assertFalse(self.paths["codex"].exists())

    def test_shared_configuration_paths_are_written_once_without_stale_snapshots(self):
        self.support.mkdir()
        (self.support / "config.json").write_text(json.dumps({
            "t3AntigravityConfigDirs": [str(self.paths["antigravity"].parent)],
            "claudeConfigDir": str(self.paths["workbuddy"].parent),
        }))
        self.paths["workbuddy"].write_text('{"keep":true}')
        self.connect_all()
        self.assertTrue(all(row["installed"] for row in manager.status_all().values()))
        result = manager.uninstall_all()
        self.assertTrue(all(entry["changed"] for entry in result.values()))
        self.assertEqual(json.loads(self.paths["workbuddy"].read_text()), {"keep": True})
        self.assertFalse(self.paths["antigravity"].exists())

    def test_custom_helper_expands_home_before_validation_and_install(self):
        self.support.mkdir()
        (self.support / "config.json").write_text('{"helperPath":"~/bin/observer"}')
        expected = str(self.home / "bin/observer")
        self.assertEqual(manager.load_config()["helperPath"], expected)
        self.assertEqual(manager.helper_path(), expected)
        manager.install("claude")
        self.assertIn(expected, self.paths["claude"].read_text())

    def test_duplicate_managed_entries_collapsed_but_foreign_siblings_kept(self):
        manager.install("claude")
        path = self.paths["claude"]
        cfg = json.loads(path.read_text())
        group = cfg["hooks"]["Stop"][0]
        peer = {"type": "command", "command": "other-observer"}
        group["hooks"] *= 2
        group["hooks"].append(peer)
        path.write_text(json.dumps(cfg))
        manager.install("claude")
        stop = json.loads(path.read_text())["hooks"]["Stop"][0]["hooks"]
        self.assertEqual(len(stop), 2)
        self.assertIn(peer, stop)
        self.assertFalse(manager.install("claude")["changed"])

    def test_partial_single_file_is_still_disconnectable(self):
        for agent in manager.AGENTS:
            with self.subTest(agent=agent):
                path = self.paths[agent]
                manager.install(agent)
                cfg = json.loads(path.read_text())
                key = manager.HOOK_NAME if agent == "antigravity" else "hooks"
                del cfg[key]["Stop"]
                path.write_text(json.dumps(cfg))
                status = manager.status(agent)
                self.assertTrue(status["partial"])
                self.assertTrue(status["any_installed"])
                self.assertFalse(status["installed"])
                self.assertTrue(manager.uninstall(agent)["changed"])

    def test_disconnect_keeps_existing_empty_files_and_custom_groups(self):
        user_group = {"hooks": {"Stop": [{"userFlag": True, "hooks": []}]}}
        for agent, original in (("claude", user_group), ("codex", {}), ("antigravity", {})):
            with self.subTest(agent=agent):
                path = self.paths[agent]
                path.write_text(json.dumps(original))
                manager.install(agent)
                manager.uninstall(agent)
                self.assertEqual(json.loads(path.read_text()), original)

    def test_uninstall_keeps_disabled_flag_and_unrelated_empty_rules(self):
        for agent, old in (("claude", {"hooks": {"Unrelated": []}}),
                           ("antigravity", {manager.HOOK_NAME: {"enabled": False, "Unrelated": []}})):
            with self.subTest(agent=agent):
                path = self.paths[agent]
                path.write_text(json.dumps(old))
                manager.install(agent)
                manager.uninstall(agent)
                self.assertEqual(json.loads(path.read_text()), old)

    def test_external_symlink_with_active_commands_blocks_full_removal(self):
        self.connect_all()
        path = self.paths["claude"]
        foreign = self.home / "shared.json"
        path.rename(foreign)
        path.symlink_to(foreign)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "符号链接"):
            manager.uninstall_all()
        self.assertTrue(path.is_symlink())
        self.assertEqual(self.snapshot(), before)

    def test_pointer_symlink_preserved_and_corrupt_regular_files_repaired(self):
        provision.ensure_helper(self.app)
        self.helper.write_bytes(b"\xff")
        self.pointer.write_bytes(b"\xff")
        provision.ensure_helper(self.app)
        self.assertEqual(self.helper.read_text(), provision.HELPER_BODY)
        self.assertEqual(self.pointer.read_text(), str(self.app))
        self.pointer.unlink()
        sibling = self.home / "other"
        sibling.write_text("preserve")
        self.pointer.symlink_to(sibling)
        for operation in (lambda: provision.ensure_helper(self.app), provision.remove_helper):
            with self.assertRaisesRegex(ValueError, "符号链接"):
                operation()
            self.assertTrue(self.helper.exists())
            self.assertTrue(self.pointer.is_symlink())
            self.assertEqual(sibling.read_text(), "preserve")

    def test_failed_write_leaves_no_new_tempfile_or_backup(self):
        path = self.paths["claude"]
        path.write_text("{}")
        with mock.patch.object(os, "replace", side_effect=OSError("out of space")):
            with self.assertRaises(OSError):
                manager.install("claude")
        self.assertEqual(path.read_text(), "{}")
        self.assertEqual(list(path.parent.iterdir()), [path])
