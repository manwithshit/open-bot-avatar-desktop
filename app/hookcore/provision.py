"""Provision the stable hook helper in Application Support.

The helper is a tiny POSIX shell wrapper whose path never changes across app
updates or app relocations, so installed hook commands stay valid. It execs
the relocatable Python runtime bundled inside the app (found via a pointer
file refreshed on every launch) with our projection script. Consumers never
need Xcode, the Command Line Tools, or a system Python.
"""
import os
from pathlib import Path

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


def ensure_helper(app_bundle=None, allow_ephemeral=False):
    """Create/refresh helper + app pointer. Returns the stable helper path."""
    if app_bundle is None:
        app_bundle = default_app_bundle()
    if not allow_ephemeral:
        warning = bundle_location_warning(app_bundle)
        if warning:
            raise ValueError(warning)
    directory = support_dir()
    helper_dir = directory / "helper"
    helper_dir.mkdir(parents=True, exist_ok=True)
    helper = helper_dir / "avatar-hook"
    if helper.is_symlink():
        raise ValueError(f"保留现有符号链接，未覆盖 Hook 助手：{helper}")
    needs_write = (
        not helper.is_file()
        or helper.read_text() != HELPER_BODY
        or not os.access(helper, os.X_OK)
    )
    if needs_write:
        tmp = helper.with_suffix(".tmp")
        tmp.write_text(HELPER_BODY)
        tmp.chmod(0o755)
        os.replace(tmp, helper)
        os.chmod(helper, 0o755)
    if not os.access(helper, os.X_OK):
        raise OSError(f"Hook 助手缺少可执行权限：{helper}")
    pointer = directory / "app-path"
    value = str(app_bundle)
    if not pointer.exists() or pointer.read_text() != value:
        tmp = pointer.with_suffix(".tmp")
        tmp.write_text(value)
        os.replace(tmp, pointer)
    return str(helper)


def remove_helper():
    """Remove our helper and pointer on full uninstall (never other files)."""
    directory = support_dir()
    for rel in ("helper/avatar-hook", "app-path"):
        try:
            (directory / rel).unlink()
        except OSError:
            pass
    try:
        (directory / "helper").rmdir()
    except OSError:
        pass