"""Provision the stable hook helper in Application Support.

The helper is a tiny POSIX shell wrapper whose path never changes across app
updates or app relocations, so installed hook commands stay valid. It execs
the relocatable Python runtime bundled inside the app (found via a pointer
file refreshed on every launch) with our projection script. Consumers never
need Xcode, the Command Line Tools, or a system Python.
"""
import json
import os
from pathlib import Path
import stat
import tempfile

from .projection import support_dir

HELPER_BODY = """#!/bin/sh
# Open Bot Avatar — stable hook entry. Managed by the app; safe to inspect.
# Resolves the app bundle recorded at launch, then runs the bundled runtime.
DIR="$HOME/Library/Application Support/OpenBotAvatar"
[ -n "$OPEN_BOT_AVATAR_HOME" ] && DIR="$OPEN_BOT_AVATAR_HOME"
APP=$(cat "$DIR/app-path" 2>/dev/null) || exit 0
PY="$APP/Contents/Resources/runtime/bin/python3"
SRC="$APP/Contents/Resources/hookcore/projection.py"
[ -x "$PY" ] && [ -f "$SRC" ] || exit 0
exec "$PY" -I -B -S "$SRC" "$@"
"""


def ensure_helper(app_bundle=None):
    """Create/refresh helper + app pointer. Returns the stable helper path."""
    directory = support_dir()
    helper_dir = directory / "helper"
    helper_dir.mkdir(parents=True, exist_ok=True)
    helper = helper_dir / "avatar-hook"
    if not helper.exists() or helper.read_text() != HELPER_BODY:
        tmp = helper.with_suffix(".tmp")
        tmp.write_text(HELPER_BODY)
        tmp.chmod(0o755)
        os.replace(tmp, helper)
    if app_bundle is None:
        # Resources layout: <App>.app/Contents/Resources/{runtime,hookcore,bridge}
        resources = Path(__file__).resolve().parent.parent
        app_bundle = resources.parent.parent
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