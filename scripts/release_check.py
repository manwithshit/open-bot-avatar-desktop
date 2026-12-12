"""Local-only release gate for Apple Silicon, with disposable homes and an ejected install."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import select
import shlex
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("workbuddy", "claude", "codex", "antigravity")
NODE = ROOT / "vendor/node-v22.22.2-darwin-arm64/bin"
RUN_ID = time.strftime("rc-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
OUT = ROOT / "build/candidates" / RUN_ID
REPORT = {"run": RUN_ID, "passed": False, "checks": []}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_manifest():
    # Include new files that have not yet been committed. app/web is rebuilt,
    # then checked byte-for-byte against the copy on the disk image.
    files = run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                 "app", "frontend", "upstream", "assets/installer", "scripts", "tests",
                 "licenses", "LICENSE", "package.json", "package-lock.json"])
    return {name: digest(ROOT / name) for name in files.split(chr(0))
            if name and not name.startswith("app/web/")}


def record(label, **details):
    REPORT["checks"].append(dict(check=label, **details))
    print("PASS", label, details, flush=True)


def run(args, *, env=None, timeout=120):
    proc = subprocess.run(args, cwd=ROOT, env=env, timeout=timeout,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if proc.returncode:
        print(proc.stdout, file=sys.stderr)
        proc.check_returncode()
    return proc.stdout


def sandbox(home):
    home.mkdir()
    (home / ".oba-fixture").touch()
    env = dict(os.environ, HOME=str(home), CFFIXED_USER_HOME=str(home), OBA_TEST_HOME=str(home),
               OPEN_BOT_AVATAR_HOME=str(home / "Observer Support"), PYTHONDONTWRITEBYTECODE="1")
    for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "OPEN_BOT_AVATAR_PORT", "OPEN_BOT_AVATAR_PARENT_PID",
                "PYTHONPATH", "PYTHONHOME", "NODE_OPTIONS"):
        env.pop(key, None)
    env["PATH"] = str(NODE) + os.pathsep + env["PATH"]
    return env


def verify_bundle(app, dmg):
    resources = app / "Contents/Resources"
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    version = info["CFBundleShortVersionString"]
    require(dmg.name == f"OpenBotAvatar-{version}-rc.1-arm64.dmg", "Incorrect bundle version or asset name")
    require(info["LSMinimumSystemVersion"] == "13.0", "Minimum version changed")
    run(["codesign", "--verify", "--deep", "--strict", app])
    binary = app / "Contents/MacOS/OpenBotAvatar"
    require(run(["lipo", "-archs", binary]).strip() == "arm64", "Unexpected CPU architecture")
    licenses = {p.name: p for p in (ROOT / "licenses").glob("*") if p.is_file()}
    licenses.update({"LICENSE": ROOT / "LICENSE", "UPSTREAM-CORE-MIT-LICENSE": ROOT / "upstream/packages/core/LICENSE"})
    require(len(licenses) >= 5, "Missing source licenses")
    for name, source in licenses.items():
        require(digest(resources / "licenses" / name) == digest(source), f"License mismatch: {name}")
    for folder, glob in (("web", "*"), ("bridge", "*.py"), ("hookcore", "*.py")):
        src = {p.name: digest(p) for p in (ROOT / "app" / folder).glob(glob) if p.is_file() and not p.name.startswith(".")}
        dest = {p.name: digest(p) for p in (resources / folder).iterdir() if p.is_file()}
        require(src == dest and src, f"Packaged files differ from source: {folder}")
    record("ejected copy, arm64, strict signature, resources and licenses", version=version, licenses=len(licenses))


def check_targets(status, home):
    require(Path(status["_meta"]["home"]).resolve() == home, "Bridge HOME changed")
    for agent in AGENTS:
        cfg = status[agent]["configured"]
        paths = [Path(p).resolve() for p in cfg["paths"]]
        require(paths and Path(cfg["path"]).resolve() in paths
                and all(home in p.parents for p in paths) and not cfg.get("error"),
                f"Refusing non-fixture or damaged configuration for {agent}")


def request(port, path, payload=None, expected=200, *, home=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        if payload is None:
            conn.request("GET", path)
        else:
            status = request(port, "/admin/status")
            check_targets(status, home)
            payload = dict(payload, revision=status["_meta"]["revision"])
            conn.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
        resp = conn.getresponse()
        body = json.loads(resp.read())
        require(resp.status == expected, f"{path}: {resp.status} {body}")
        return body
    finally:
        conn.close()


@contextmanager
def service(resources, env, *, clean=True):
    py = resources / "runtime/bin/python3"
    with subprocess.Popen([py, "-IB", resources / "bridge/bridge.py"], env=env, cwd=ROOT,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            require(select.select([proc.stdout], [], [], 8)[0], "Bridge launch timeout")
            port = int(proc.stdout.readline())
            status = request(port, "/admin/status")
            meta = status["_meta"]
            check_targets(status, Path(env["HOME"]))
            if clean:
                require(not any(status[a]["configured"]["any_installed"] for a in AGENTS),
                        "Unexpected pre-existing hook")
            require(meta["home"] == env["HOME"] and meta["bundle_stable"], "Test home mismatch")
            require(Path(meta["bundle_path"]).resolve() == resources.parents[1].resolve(), "Other bridge")
            yield port
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
    require(not (Path(env["OPEN_BOT_AVATAR_HOME"]) / "runtime.json").exists(), "Stale port after quit")


def check_clients(port, env):
    # Real installed commands and local HTTP. Host events are synthetic.
    home = Path(env["HOME"])
    helper = Path(env["OPEN_BOT_AVATAR_HOME"]) / "helper/avatar-hook"
    for agent in AGENTS:
        request(port, "/admin/connect", {"agent": agent, "confirm_missing": True}, home=home)
    initial = request(port, "/admin/status")
    counts = {}
    for agent in AGENTS:
        cfg = initial[agent]["configured"]
        path = Path(cfg["path"])
        require(cfg["installed"] and home in path.resolve().parents, f"Bad target for {agent}")
        settings = json.loads(path.read_bytes())
        hooks = settings["open-bot-avatar" if agent == "antigravity" else "hooks"]
        for event, wanted in (("PreToolUse", "waiting"), ("PostToolUse", "thinking"), ("Stop", "done")):
            entry = hooks[event][0]
            if "hooks" in entry:
                entry = entry["hooks"][0]
            cmd = shlex.split(entry["command"])
            require(cmd[:3] == [str(helper), "--agent", agent], f"Unexpected command for {agent}")
            raw = dict(session_id="fixture-private", hook_event_name=event, prompt="SECRET-FIXTURE",
                       tool_name="request_user_input" if agent == "codex" else "AskUserQuestion")
            if agent == "antigravity":
                raw = dict(conversationId="fixture-private", toolCall={"name": "ask_question"})
            proc = subprocess.run(cmd, input=json.dumps(raw), capture_output=True, text=True, env=env, timeout=3)
            require((proc.returncode, proc.stdout, proc.stderr) == (0, "", ""), f"Non-neutral {agent} hook")
            deadline = time.monotonic() + 2
            while True:
                state = request(port, "/state")
                if state["agents"][agent]["state"] == wanted:
                    break
                require(time.monotonic() < deadline, f"{agent} {event} did not reach {wanted}: {state['agents']}")
                time.sleep(.025)
            require("fixture-private" not in str(state) and "SECRET-FIXTURE" not in str(state), "Private payload in state")
        counts[agent] = request(port, "/admin/status")[agent]["events_received"] - initial[agent]["events_received"]
        require(counts[agent] == 3, f"Missing or duplicate events from {agent}")
    request(port, "/admin/uninstall", {}, 409, home=home)
    require(helper.exists(), "Unconfirmed removal")
    request(port, "/admin/uninstall", {"confirm": True}, home=home)
    final = request(port, "/admin/status")
    require(not helper.exists() and all(not final[a]["configured"]["any_installed"] for a in AGENTS),
            "Incomplete uninstall")
    record("packaged helper, synthetic questions, resume, stop, full removal", events=counts)


def check_relaunch(resources, work):
    home = work / "Relaunch fixture"
    env = sandbox(home)
    override = dict(env, CODEX_HOME=str(home / "Custom Codex"))
    helper = Path(env["OPEN_BOT_AVATAR_HOME"]) / "helper/avatar-hook"
    with service(resources, override) as port:
        request(port, "/admin/connect", {"agent": "codex", "confirm_missing": True}, home=home)
    target = home / "Custom Codex/hooks.json"
    before = target.read_bytes()
    with service(resources, env) as port:
        error = request(port, "/admin/uninstall", {"confirm": True}, 409, home=home)
        require("CODEX_HOME" in error["error"] and helper.is_file() and target.read_bytes() == before,
                "A changed environment must not strand a hook")
    with service(resources, override, clean=False) as port:
        request(port, "/admin/uninstall", {"confirm": True}, home=home)
        require(not helper.exists() and not target.exists(), "Uninstall after path restoration failed")
    record("three isolated launches, lost custom path blocked, restored path removed")


def check_copy(app, work):
    res = app / "Contents/Resources"
    env = sandbox(work / "Disposable home")
    py = res / "runtime/bin/python3"
    tests = run([py, "-IB", "-m", "unittest", "discover", "-s", "tests"], env=env)
    record("Python regression (packaged interpreter)", summary=re.search(r"Ran [1-9]\d* tests", tests)[0])
    text = run([app / "Contents/MacOS/OpenBotAvatar", "--self-check"], env=env, timeout=25)
    line = next(s for s in text.splitlines() if " page=" in s)
    meta, page = line.split(" page=", 1)
    page = json.loads(page)
    flags = dict(kv.split("=", 1) for kv in meta.split())
    require(all(flags[k] == "true" for k in ("transparent", "spaces", "floating", "visible", "unobscured")),
            f"Window failed: {flags}")
    require(int(flags["hitRects"]) >= 4 and page["bridge"] == "true" and page["canvas"], "Missing UI")
    require(set(page["agents"]) == set(AGENTS) and all(page["graphics"]["pets"].get(a, 0) > 0 for a in AGENTS),
            "All four avatars must render")
    require(page["frames"]["samples"] > 0 and page["graphics"]["calls"] > 0, "No frames")
    record("isolated native self-check", window=flags, page=page)
    probe = work / "WebViewProbe"
    run(["swiftc", "-target", "arm64-apple-macos13.0", "-warnings-as-errors",
         "tests/packaged_webview.swift", "-o", probe])
    with service(res, env) as port:
        view = run([probe, f"http://127.0.0.1:{port}/"], env=env, timeout=32)
        record("packaged WebKit panels and confirmation controls",
               summary=next(s for s in view.splitlines() if s.startswith("WKWebView steps=")))
        check_clients(port, env)
    check_relaunch(res, work)
    run(["codesign", "--verify", "--deep", "--strict", app])
    record("bridge exit cleanup and post-run signature")


def main():
    require(platform.system() == "Darwin" and platform.machine() == "arm64", "Use an Apple Silicon Mac")
    REPORT["base_commit"] = run(["git", "rev-parse", "HEAD"]).strip()
    REPORT["macOS"] = platform.mac_ver()[0]
    REPORT["scope"] = "Local tests only. No notarization, clean OS, live agent chats or multi-display sign-off."
    print("Candidate directory:", OUT, flush=True)
    with tempfile.TemporaryDirectory(prefix="oba-verify-") as tmp:
        work = Path(tmp).resolve()
        env = sandbox(work / "Tests")
        run(["git", "diff", "--check"])
        version = run(["node", "-p", "process.versions.node"], env=env).strip()
        node = tuple(map(int, version.split(".")))
        require((node[0] == 22 and node >= (22, 22, 2)) or (node[0] == 24 and node >= (24, 15, 0))
                or node[0] >= 26, "jsdom requires Node ^22.22.2, ^24.15.0 or >=26.0.0")
        REPORT["node"] = version
        inputs = input_manifest()
        REPORT["inputs_sha256"] = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
        js = run(["node", "--test", "tests/connection.test.mjs"], env=env)
        record("frontend", summary=re.search(r"pass [1-9]\d*", js)[0])
        upstream = run(["npm", "run", "test:upstream"], env=dict(env, NO_COLOR="1"))
        record("renderer", summary=re.search(r"Tests\s+[1-9]\d* passed", upstream)[0])
        native = run([sys.executable, "-B", "tests/native_recovery.py"], env=env)
        record("native failure injection", summary=re.search(r"Ran [1-9]\d* tests", native)[0])
        build_env = dict(os.environ, PATH=env["PATH"])
        run(["bash", "scripts/package-dmg.sh", "--candidate", RUN_ID], env=build_env, timeout=300)
        dmg, = OUT.glob("*.dmg")
        REPORT.update(file=dmg.name, sha256=digest(dmg), bytes=dmg.stat().st_size)
        run(["hdiutil", "verify", dmg])
        mount = work / "mount"
        mount.mkdir()
        app = work / "Applications with spaces/OpenBotAvatar.app"
        app.parent.mkdir()
        run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, dmg])
        try:
            require((mount / "Applications").resolve() == Path("/Applications"), "Installer alias invalid")
            run(["ditto", mount / "OpenBotAvatar.app", app])
        finally:
            run(["hdiutil", "detach", mount])
        verify_bundle(app, dmg)
        check_copy(app, work)
        require(not any(OUT.glob("*.app")), "Duplicate application left in build folder")
        require(input_manifest() == inputs, "Source or tests changed during verification. Re-run the gate.")
        require(digest(dmg) == REPORT["sha256"], "Disk image changed during verification")
        (OUT / "inputs.json").write_text(json.dumps(inputs, indent=2, sort_keys=True) + "\n")
        record("unchanged inputs and DMG", files=len(inputs))
        REPORT["passed"] = True


if __name__ == "__main__":
    try:
        main()
    finally:
        if OUT.is_dir():
            (OUT / "verification.json").write_text(json.dumps(REPORT, indent=2, ensure_ascii=False) + "\n")
    print("PASS", OUT / REPORT["file"], REPORT["sha256"])
