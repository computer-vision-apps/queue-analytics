import { spawnSync } from 'node:child_process';
import { availableParallelism } from 'node:os';
import { fileURLToPath } from 'node:url';
import { isMainThread, Worker } from 'node:worker_threads';

if (isMainThread) {
  const workers = Math.min(8, Math.max(1, availableParallelism() - 2));
  const load = Array.from({ length: workers }, () => new Worker(new URL(import.meta.url)));
  console.log(`Running quality gates with ${workers} task-owned CPU workers.`);
  try {
    const check = fileURLToPath(new URL('./check.mjs', import.meta.url));
    const run = spawnSync(process.execPath, [check, '--e2e'], { stdio: 'inherit', timeout: 300_000, windowsHide: true });
    process.exitCode = run.status ?? 1;
  } finally {
    await Promise.all(load.map((worker) => worker.terminate()));
  }
} else {
  const values = new Float64Array(4096);
  setInterval(() => {
    const until = performance.now() + 40;
    while (performance.now() < until) {
      for (let i = 0; i < values.length; i += 1) values[i] = Math.sqrt(values[i] + i);
    }
  }, 50);
}
