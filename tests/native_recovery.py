"""Run on an Apple Silicon Mac in a logged-in GUI session. No live clients required."""
import fcntl
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]

# The fixture replaces only the child process in a throwaway application bundle.
# The real NSApplication, process lifecycle, script injection and WKWebView run.
BRIDGE = r'''
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, os, sys, time
from pathlib import Path

root = Path(__file__).parent
mode = (root / 'mode').read_text()
def log(**fields):
    with (root / 'events').open('a') as f:
        print(json.dumps(fields), file=f)

attempt = (root / 'events').exists()
log(start=True, parent_matches=os.environ.get('OPEN_BOT_AVATAR_PARENT_PID') == str(os.getppid()),
    home=os.environ['HOME'], support=os.environ['OPEN_BOT_AVATAR_HOME'],
    flags=sys.argv[1:], overrides=[k for k in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR') if k in os.environ])

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        body = b''
        if self.path == '/':
            self.server.loads += 1
            log(load=self.server.loads)
            body = b'<!doctype html><body></body>'
            if mode == 'recover' and self.server.loads > 1:
                body += b"""<script>fetch('/ready').then(() =>
                    window.webkit.messageHandlers.windowAction.postMessage({type:'close'}))</script>"""
        elif self.path == '/ready':
            log(ready=True)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
server.loads = 0
print(server.server_port, flush=True)
if mode == 'crash' or (mode == 'recover' and not attempt):
    time.sleep(0.25)
    sys.exit(19)
server.timeout = .1
parent = os.getppid()
while os.getppid() == parent:
    server.handle_request()
'''


class NativeRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix='oba-native-')
        cls.addClassCleanup(tmp.cleanup)
        work = Path(tmp.name)
        home = work / 'test home'
        home.mkdir()
        cls.support = home / 'test support'
        cls.support.mkdir()
        cls.env = dict(os.environ, HOME=str(home), CFFIXED_USER_HOME=str(home),
                       OPEN_BOT_AVATAR_HOME=str(cls.support))
        for k in ('CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'OPEN_BOT_AVATAR_PORT'):
            cls.env.pop(k, None)
        bundle = work / 'Probe.app' / 'Contents'
        cls.binary = bundle / 'MacOS' / 'Probe'
        cls.bridge = bundle / 'Resources' / 'bridge'
        runtime = bundle / 'Resources' / 'runtime' / 'bin'
        for folder in (cls.binary.parent, cls.bridge, runtime):
            folder.mkdir(parents=True)
        (bundle / 'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleExecutable': 'Probe', 'CFBundlePackageType': 'APPL',
            'CFBundleIdentifier': 'dev.openbotavatar.nativeprobe.' + uuid.uuid4().hex,
            'LSUIElement': True,
        }))
        (runtime / 'python3').symlink_to(sys.executable)
        (cls.bridge / 'bridge.py').write_text(BRIDGE)
        subprocess.run(['swiftc', '-target', 'arm64-apple-macos13.0', '-warnings-as-errors',
                        str(ROOT / 'app' / 'Companion.swift'), '-o', str(cls.binary)],
                       env=cls.env, check=True, timeout=120)

    def run_app(self, mode):
        events = self.bridge / 'events'
        events.unlink(missing_ok=True)
        (self.bridge / 'mode').write_text(mode)
        env = dict(self.env)
        args = [str(self.binary)]
        if mode != 'recover':
            env.update(CODEX_HOME=str(self.support / 'codex'),
                       CLAUDE_CONFIG_DIR=str(self.support / 'claude'))
            # NSArgumentDomain injects a preference without writing to disk.
            args += ['--self-check', '-open_bot_avatar_colony_prefs_v1', json.dumps('{"scale":1.25}')]
        result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=18)
        self.assertTrue(events.is_file(), result)
        return result, [json.loads(line) for line in events.read_text().splitlines()]

    def test_blank_page_fails_and_self_check_is_isolated(self):
        p, events = self.run_app('blank')
        self.assertNotEqual(p.returncode, 0, p)
        self.assertIn('self_check_failed', p.stderr, p)
        self.assertIn('hitRects=0', p.stdout, p)
        page = json.loads(p.stdout.split(' page=')[-1])
        self.assertEqual([page['width'], page['height']], [547, 230])
        self.assertFalse(page['canvas'])
        first = events[0]
        self.assertTrue(first['parent_matches'])
        self.assertNotEqual(first['home'], self.env['HOME'])
        self.assertNotEqual(first['support'], self.env['OPEN_BOT_AVATAR_HOME'])
        self.assertFalse(first['overrides'])
        self.assertEqual(first['flags'], ['--port', '0'])
        self.assertFalse(Path(first['home']).exists())

    def test_early_bridge_exit_fails_self_check(self):
        p, events = self.run_app('crash')
        self.assertNotEqual(p.returncode, 0, p)
        self.assertIn('bridge_exited', p.stderr, p)
        self.assertFalse(Path(events[0]['home']).exists())

    def test_duplicate_launch_does_not_replace_lock_or_spawn_bridge(self):
        events = self.bridge / 'events'
        events.unlink(missing_ok=True)
        with (self.support / 'app.lock').open('w+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock.write('current-owner\n')
            lock.flush()
            result = subprocess.run([str(self.binary)], env=self.env, capture_output=True, timeout=8)
            self.assertEqual(result.returncode, 0, result)
            lock.seek(0)
            self.assertEqual(lock.read(), 'current-owner\n')
            self.assertFalse(events.exists())

    def test_normal_relaunches_crashed_bridge_then_retries_blank_page(self):
        p, events = self.run_app('recover')
        self.assertEqual(p.returncode, 0, p)
        self.assertEqual(sum('start' in e for e in events), 2, events)
        self.assertIn({'load': 2}, events)
        self.assertIn({'ready': True}, events)


if __name__ == '__main__':
    unittest.main(verbosity=2)
