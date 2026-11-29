import { readFileSync } from 'node:fs';
import mermaid from 'mermaid';
import { beforeAll, describe, expect, it } from 'vitest';

// The documentation draws its structure and its state machine in Mermaid. A diagram that does not parse renders as an
// error box on the page that explains the system, so every fenced block is parsed with Mermaid's own parser.
const DOCUMENTS = ['docs/architecture.md', 'README.md', 'docs/learning.md', 'docs/guide.md', 'docs/test-scenarios.md'];
const FENCE = /```mermaid\r?\n([\s\S]*?)```/g;

function diagramsIn(file: string): string[] {
  return [...readFileSync(file, 'utf8').matchAll(FENCE)].map((match) => match[1] ?? '');
}

describe('documentation diagrams', () => {
  beforeAll(() => {
    mermaid.initialize({ startOnLoad: false });
  });

  it('finds the diagrams (a check that finds nothing proves nothing)', () => {
    const found = DOCUMENTS.flatMap(diagramsIn);
    expect(found.length).toBeGreaterThanOrEqual(3);
    expect(found.join('\n')).toContain('sequenceDiagram');
    expect(found.join('\n')).toContain('stateDiagram-v2');
  });

  it('refuses a diagram that is not valid (positive control for the parser)', async () => {
    await expect(mermaid.parse('flowchart LR\n  A --> ')).rejects.toThrow();
    await expect(mermaid.parse('this is not a diagram')).rejects.toThrow();
  });

  for (const file of DOCUMENTS) {
    it(`parses every diagram in ${file}`, async () => {
      for (const [index, source] of diagramsIn(file).entries()) {
        const result = await mermaid.parse(source);
        expect(result, `diagram ${index + 1} in ${file}`).not.toBe(false);
      }
    });
  }
});
