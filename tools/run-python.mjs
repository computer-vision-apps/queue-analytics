// Runs the repo's virtual-environment Python with the given arguments.
// Arguments are passed as an array (no shell), so nothing is interpolated into shell code.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const candidates = [join(root, '.venv', 'Scripts', 'python.exe'), join(root, '.venv', 'bin', 'python')];
const python = candidates.find((path) => existsSync(path));

if (!python) {
  console.error('No .venv found. Create it first: python -m venv .venv && .venv/Scripts/python -m pip install -e "backend[dev]"');
  process.exit(2);
}

// Optional first argument `--cwd=<folder under the repo>` runs there (the Python tool config lives in backend/).
const args = process.argv.slice(2);
const cwdFlag = args[0]?.startsWith('--cwd=') ? args.shift()?.slice('--cwd='.length) : undefined;
const cwd = cwdFlag ? resolve(root, cwdFlag) : root;
const inside = relative(root, cwd);
if (inside.startsWith('..') || isAbsolute(inside)) {
  console.error('--cwd must stay inside the repository');
  process.exit(2);
}

const child = spawn(python, args, { cwd, env: { ...process.env, PYTHONPATH: join(root, 'backend', 'src') }, stdio: 'inherit' });
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => child.kill(signal));
}
child.on('exit', (code, signal) => process.exit(code ?? (signal ? 1 : 0)));
