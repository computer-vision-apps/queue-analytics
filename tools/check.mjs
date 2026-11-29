// Runs every quality gate in order and prints a PASS/FAIL table. Stops nothing early so one run shows everything.
// Arguments are passed as arrays (no shell), so nothing is interpolated into shell code.
import { spawnSync } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const browser = process.argv.includes('--e2e');
const npm = process.platform === 'win32' ? 'npm.cmd' : 'npm';
const gates = [
  ['frontend lint', ['run', 'lint']],
  ['frontend types', ['run', 'typecheck']],
  ['frontend tests + coverage', ['run', 'test:coverage']],
  ['frontend build', ['run', 'build']],
  ['backend lint', ['run', 'lint:backend']],
  ['backend types', ['run', 'types:backend']],
  ['backend tests + coverage', ['run', 'test:backend']],
  ['Python coverage by metric', ['run', 'coverage:backend']],
  ['secret scan', ['run', 'scan:secrets']],
  ['guard mutations', ['run', 'test:mutations']],
  ...(browser ? [['Edge browser scenarios', ['run', 'test:e2e']]] : []),
];

const results = gates.map(([name, args]) => {
  console.log(`\n=== ${name}`);
  const run = spawnSync(npm, args, { cwd: root, stdio: 'inherit', shell: process.platform === 'win32' });
  return [name, run.status === 0 ? 'PASS' : 'FAIL'];
});

console.log('\nSummary');
for (const [name, status] of results) console.log(`${status.padEnd(5)} ${name}`);
if (!browser) console.log('Edge scenarios can be included with npm run check -- --e2e.');
process.exit(results.every(([, status]) => status === 'PASS') ? 0 : 1);