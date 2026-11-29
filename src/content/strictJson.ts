/**
 * A small JSON parser that is stricter than JSON.parse: it rejects duplicate object keys, the
 * `__proto__` key, control characters inside strings and excessive nesting. JSON.parse silently keeps
 * the last duplicate, which would let a mistyped content key quietly shadow the intended one.
 */
export class StrictJsonError extends Error {}

const MAX_DEPTH = 32;
const MAX_CHARS = 2_000_000;
const NUMBER = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;
const ESCAPES: Record<string, string> = { '"': '"', '\\': '\\', '/': '/', b: '\b', f: '\f', n: '\n', r: '\r', t: '\t' };

class Reader {
  private pos = 0;

  constructor(private readonly text: string) {}

  fail(message: string): never {
    throw new StrictJsonError(`${message} at character ${this.pos}`);
  }

  private skipSpace(): void {
    while (this.pos < this.text.length && ' \t\n\r'.includes(this.text.charAt(this.pos))) this.pos += 1;
  }

  private expect(char: string): void {
    this.skipSpace();
    if (this.text.charAt(this.pos) !== char) this.fail(`expected "${char}"`);
    this.pos += 1;
  }

  private literal(word: string, value: unknown): unknown {
    if (!this.text.startsWith(word, this.pos)) this.fail('unexpected token');
    this.pos += word.length;
    return value;
  }

  private string(): string {
    this.expect('"');
    let out = '';
    for (;;) {
      const char = this.text.charAt(this.pos);
      if (char === '') this.fail('unterminated string');
      this.pos += 1;
      if (char === '"') return out;
      if (char < ' ') this.fail('control character in string');
      out += char === '\\' ? this.escape() : char;
    }
  }

  private escape(): string {
    const code = this.text.charAt(this.pos);
    this.pos += 1;
    if (code === 'u') {
      const hex = this.text.slice(this.pos, this.pos + 4);
      if (!/^[0-9a-fA-F]{4}$/.test(hex)) this.fail('bad unicode escape');
      this.pos += 4;
      return String.fromCharCode(parseInt(hex, 16));
    }
    const mapped = ESCAPES[code];
    return mapped ?? this.fail('bad escape');
  }

  private number(): number {
    NUMBER.lastIndex = this.pos;
    const match = NUMBER.exec(this.text);
    if (!match) this.fail('bad number');
    this.pos += match[0].length;
    return Number(match[0]);
  }

  private array(depth: number): unknown[] {
    this.expect('[');
    const items: unknown[] = [];
    this.skipSpace();
    if (this.text.charAt(this.pos) === ']') {
      this.pos += 1;
      return items;
    }
    for (;;) {
      items.push(this.value(depth + 1));
      this.skipSpace();
      const next = this.text.charAt(this.pos);
      this.pos += 1;
      if (next === ']') return items;
      if (next !== ',') this.fail('expected "," or "]"');
    }
  }

  private object(depth: number): Record<string, unknown> {
    this.expect('{');
    const entries = new Map<string, unknown>();
    this.skipSpace();
    if (this.text.charAt(this.pos) === '}') {
      this.pos += 1;
      return {};
    }
    for (;;) {
      this.skipSpace();
      const key = this.string();
      if (key === '__proto__') this.fail('forbidden key "__proto__"');
      if (entries.has(key)) this.fail(`duplicate key "${key.slice(0, 60)}"`);
      this.expect(':');
      entries.set(key, this.value(depth + 1));
      this.skipSpace();
      const next = this.text.charAt(this.pos);
      this.pos += 1;
      if (next === '}') return Object.fromEntries(entries);
      if (next !== ',') this.fail('expected "," or "}"');
    }
  }

  value(depth: number): unknown {
    if (depth > MAX_DEPTH) this.fail('nesting too deep');
    this.skipSpace();
    const char = this.text.charAt(this.pos);
    if (char === '{') return this.object(depth);
    if (char === '[') return this.array(depth);
    if (char === '"') return this.string();
    if (char === 't') return this.literal('true', true);
    if (char === 'f') return this.literal('false', false);
    if (char === 'n') return this.literal('null', null);
    return this.number();
  }

  finish(): void {
    this.skipSpace();
    if (this.pos !== this.text.length) this.fail('unexpected trailing content');
  }
}

export function parseStrictJson(text: string): unknown {
  if (text.length > MAX_CHARS) throw new StrictJsonError('document too large');
  const reader = new Reader(text.charCodeAt(0) === 0xfeff ? text.slice(1) : text);
  const result = reader.value(0);
  reader.finish();
  return result;
}
