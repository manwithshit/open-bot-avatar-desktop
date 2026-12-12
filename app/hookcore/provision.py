"""Provision the stable hook helper in Application Support.

The helper is a tiny POSIX shell wrapper whose path never changes across app
updates or app relocations, so installed hook commands stay valid. It execs
the relocatable Python runtime bundled inside the app (found via a pointer
file refreshed on every launch) with our projection script. Consumers never
need Xcode, the Command Line Tools, or a system Python.
"""
import os
from pathlib import Path
import stat
import tempfile

from .projection import support_dir

HELPER_BODY = """#!/bin/sh
# Open Bot Avatar — stable hook entry. Managed by the app; safe to inspect.
# Resolves the app bundle recorded at launch, then runs the bundled runtime.
if [ -n "$OPEN_BOT_AVATAR_HOME" ]; then
  DIR="$OPEN_BOT_AVATAR_HOME"
else
  SELF="$0"
  case "$SELF" in
    /*) ;;
    *) SELF="$PWD/$SELF" ;;
  esac
  HELPER_DIR=${SELF%/*}
  DIR=${HELPER_DIR%/*}
  [ -f "$DIR/app-path" ] || DIR="$HOME/Library/Application Support/OpenBotAvatar"
fi
APP=$(/bin/cat "$DIR/app-path" 2>/dev/null) || exit 0
PY="$APP/Contents/Resources/runtime/bin/python3"
SRC="$APP/Contents/Resources/hookcore/projection.py"
[ -x "$PY" ] && [ -f "$SRC" ] || exit 0
export OPEN_BOT_AVATAR_HOME="$DIR"
exec "$PY" -I -B -S "$SRC" "$@"
"""


def default_app_bundle():
    # Resources layout: <App>.app/Contents/Resources/{runtime,hookcore,bridge}
    resources = Path(__file__).resolve().parent.parent
    return resources.parent.parent


def bundle_location_warning(app_bundle=None):
    """Return a user-facing warning if app_bundle is on an ephemeral mount (DMG or AppTranslocation)."""
    candidate = Path(app_bundle) if app_bundle is not None else default_app_bundle()
    raw_str = str(candidate)
    try:
        resolved_str = str(candidate.resolve())
    except OSError:
        resolved_str = raw_str
    for p in (raw_str, resolved_str):
        if "/AppTranslocation/" in p:
            return "当前正从 macOS 临时隔离路径运行，请先将 OpenBotAvatar.app 移入「应用程序」文件夹并重新打开后再接入。"
        if p.startswith("/Volumes/"):
            return "当前正从磁盘映像（DMG）或外部卷运行，推出映像后 Hook 会失效。请先拖入「应用程序」文件夹并从「应用程序」重新打开。"
    return None


def is_stable_bundle_location(app_bundle=None):
    return bundle_location_warning(app_bundle) is None


def atomic_write(path, content, mode, *, create_only=False):
    """Publish a complete file, removing the private temporary file on failure."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp_path = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            tmp.close()
            if create_only:
                os.link(tmp_path, path)
            else:
                os.replace(tmp_path, path)
        finally:
            tmp_path.unlink(missing_ok=True)


def _helper_snapshot(path):
    if path.parent.is_symlink():
        raise ValueError(f"请先检查 Hook 助手目录的符号链接：{path.parent}")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"保留符号链接或非常规文件，请先检查 Hook 助手：{path}")
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def _update_helper_files(updates):
    # Validate both files first. Roll back the first if the second cannot be
    # changed, but never restore over a later edit made by another process.
    before = {path: _helper_snapshot(path) for path in updates}
    changed = []
    try:
        for path, desired in updates.items():
            if before[path] == desired:
                continue
            if _helper_snapshot(path) != before[path]:
                raise RuntimeError(f"Hook 助手已被其他程序修改：{path}")
            if desired is None:
                path.unlink()
            else:
                atomic_write(path, *desired, create_only=before[path] is None)
            changed.append(path)
    except Exception as exc:
        for path in reversed(changed):
            try:
                if _helper_snapshot(path) != updates[path]:
                    raise RuntimeError("文件已被其他程序修改")
                if before[path] is None:
                    path.unlink()
                else:
                    atomic_write(path, *before[path], create_only=updates[path] is None)
            except (OSError, ValueError, RuntimeError) as err:
                raise RuntimeError(f"Hook 助手恢复失败，请检查 {path}（{err}）") from exc
        raise RuntimeError(f"无法更新 Hook 助手，请检查访问权限后重试（{exc}）") from exc


def ensure_helper(app_bundle=None, allow_ephemeral=False):
    """Create/refresh helper + app pointer. Returns the stable helper path."""
    if app_bundle is None:
        app_bundle = default_app_bundle()
    if not allow_ephemeral:
        warning = bundle_location_warning(app_bundle)
        if warning:
            raise ValueError(warning)
    directory = support_dir()
    helper = directory / "helper" / "avatar-hook"
    helper.parent.mkdir(parents=True, exist_ok=True)
    _update_helper_files({
        helper: (HELPER_BODY.encode(), 0o700),
        directory / "app-path": (str(app_bundle).encode(), 0o600),
    })
    if not os.access(helper, os.X_OK):
        raise OSError(f"Hook 助手缺少可执行权限：{helper}")
    return str(helper)


def remove_helper():
    """Delete only the managed files, reporting failures to the caller."""
    directory = support_dir()
    _update_helper_files({
        directory / "helper" / "avatar-hook": None,
        directory / "app-path": None,
    })
    try:
        (directory / "helper").rmdir()
    except OSError:
        # Other files may live here. Leaving the directory is harmless.
        pass
