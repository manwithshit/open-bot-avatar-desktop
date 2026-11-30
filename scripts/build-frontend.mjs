// Reproducible frontend build: bundles the colony UI + vendored upstream core
// (pinned commit e10afe49) into app/web/avatar.js. Dev-only tooling; consumers
// of the DMG never need Node.
import { build } from 'esbuild';
import { copyFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const out = join(root, 'app', 'web');
mkdirSync(out, { recursive: true });

await build({
  entryPoints: [join(root, 'frontend', 'src', 'colony.js')],
  bundle: true,
  minify: true,
  format: 'iife',
  target: ['safari16'],
  outfile: join(out, 'avatar.js'),
  legalComments: 'inline',
  logLevel: 'info',
});

copyFileSync(join(root, 'frontend', 'src', 'index.html'), join(out, 'index.html'));
copyFileSync(join(root, 'frontend', 'src', 'style.css'), join(out, 'style.css'));
copyFileSync(join(root, 'licenses', 'UPSTREAM-MIT-LICENSE'), join(out, 'LICENSE'));
console.log('frontend bundled into app/web/');