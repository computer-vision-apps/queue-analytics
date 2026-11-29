import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

// docs/test-scenarios.md is the list of user scenarios; tests name the scenario they prove ("[RUN-01]"). This keeps
// the two in step: a scenario without a test, or a test that cites a scenario nobody wrote down, fails here.
const CATALOGUE = 'docs/test-scenarios.md';
const ROW = /^\| ([A-Z0-9]+-\d{2}) \|.*\| (P[123]) \| (.+) \|$/;
const TAG = /\[([A-Z0-9]+-\d{2})\]/g;
const TEST_FILE = /(\.test\.tsx?|\.spec\.ts|[\\/]test_[a-z0-9_]+\.py)$/;

interface Scenario {
  readonly id: string;
  readonly manualOnly: boolean;
}

function catalogue(): Scenario[] {
  return readFileSync(CATALOGUE, 'utf8')
    .split(/\r?\n/)
    .map((line) => ROW.exec(line))
    .filter((match): match is RegExpExecArray => match !== null)
    .map((match) => ({ id: match[1] ?? '', manualOnly: (match[3] ?? '').trim() === '**manual**' }));
}

function testFiles(): string[] {
  return ['src', 'tests', 'backend/tests'].flatMap((root) =>
    readdirSync(root, { recursive: true, encoding: 'utf8' })
      .map((name) => join(root, name))
      .filter((path) => TEST_FILE.test(path) && !path.endsWith(join('unit', 'scenarios.test.ts'))),
  );
}

function tagsByFile(): Map<string, Set<string>> {
  const found = new Map<string, Set<string>>();
  for (const file of testFiles()) {
    for (const match of readFileSync(file, 'utf8').matchAll(TAG)) {
      const id = match[1] ?? '';
      found.set(id, (found.get(id) ?? new Set<string>()).add(file));
    }
  }
  return found;
}

describe('the scenario catalogue and the tests agree', () => {
  const scenarios = catalogue();
  const tags = tagsByFile();

  it('reads the catalogue (a check that finds nothing proves nothing)', () => {
    expect(scenarios.length).toBeGreaterThanOrEqual(37);
    expect(new Set(scenarios.map((s) => s.id)).size).toBe(scenarios.length); // no ID written twice
    expect(tags.size).toBeGreaterThanOrEqual(36);
  });

  it('has at least one test for every scenario that is not marked manual', () => {
    const untested = scenarios.filter((s) => !s.manualOnly && !tags.has(s.id)).map((s) => s.id);
    expect(untested).toEqual([]);
  });

  it('has no test that cites a scenario missing from the catalogue', () => {
    const known = new Set(scenarios.map((s) => s.id));
    const unknown = [...tags.keys()].filter((id) => !known.has(id));
    expect(unknown).toEqual([]);
  });

  it('proves the checker can fail: an untagged scenario would be reported', () => {
    const pretend = [...scenarios, { id: 'ZZZ-99', manualOnly: false }];
    expect(pretend.filter((s) => !s.manualOnly && !tags.has(s.id)).map((s) => s.id)).toEqual(['ZZZ-99']);
  });
});
