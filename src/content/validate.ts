import { parse, TYPE, type MessageFormatElement } from '@formatjs/icu-messageformat-parser';
import { z } from 'zod';
import type { ContentModel } from './types';

const localeSchema = z
  .object({
    name: z.string().min(1),
    dir: z.enum(['ltr', 'rtl']),
    messages: z.record(z.string().min(1), z.string()),
  })
  .strict();

const contentSchema = z
  .object({
    schemaVersion: z.literal(1),
    app: z.literal('queue-analytics'),
    defaultLocale: z.string().min(2),
    locales: z.record(z.string().min(2), localeSchema),
  })
  .strict();

export class ContentError extends Error {
  constructor(readonly problems: readonly string[]) {
    super(`Invalid content: ${problems.slice(0, 5).join('; ')}`);
  }
}

/** Names of the arguments a message uses, e.g. "{count, plural, one {# frame} other {# frames}}" -> ["count"]. */
export function argumentNames(elements: readonly MessageFormatElement[], into = new Set<string>()): Set<string> {
  for (const element of elements) {
    if (element.type === TYPE.literal || element.type === TYPE.pound) continue;
    if (element.type === TYPE.tag) {
      argumentNames(element.children, into);
      continue;
    }
    into.add(element.value);
    if (element.type === TYPE.plural || element.type === TYPE.select) {
      for (const option of Object.values(element.options)) argumentNames(option.value, into);
    }
  }
  return into;
}

function messageArguments(message: string, problems: string[], where: string): Set<string> {
  if (message.includes('<')) problems.push(`${where}: markup is not allowed`);
  try {
    return argumentNames(parse(message, { requiresOtherClause: true }));
  } catch {
    problems.push(`${where}: not valid message syntax`);
    return new Set();
  }
}

function sameSet(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  return a.size === b.size && [...a].every((name) => b.has(name));
}

function checkLocale(
  code: string,
  model: ContentModel,
  baseArguments: ReadonlyMap<string, ReadonlySet<string>>,
  problems: string[],
): void {
  const base = model.locales[model.defaultLocale];
  const block = model.locales[code];
  if (!base || !block || code === model.defaultLocale) return;
  for (const key of Object.keys(base.messages)) {
    const message = block.messages[key];
    if (message === undefined) {
      problems.push(`${code}: missing key ${key}`);
      continue;
    }
    const expected = baseArguments.get(key) ?? new Set<string>();
    if (!sameSet(expected, messageArguments(message, problems, `${code}:${key}`))) {
      problems.push(`${code}:${key}: placeholders differ from ${model.defaultLocale}`);
    }
  }
  for (const key of Object.keys(block.messages)) {
    if (!(key in base.messages)) problems.push(`${code}: extra key ${key}`);
  }
}

/** Validate the structure, locale parity and placeholder parity of an already-parsed content document. */
export function validateContent(raw: unknown): ContentModel {
  const parsed = contentSchema.safeParse(raw);
  if (!parsed.success) {
    throw new ContentError(parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`));
  }
  const model = parsed.data as ContentModel;
  const problems: string[] = [];
  if (!(model.defaultLocale in model.locales)) problems.push(`default locale ${model.defaultLocale} is not defined`);
  const base = model.locales[model.defaultLocale];
  const baseArguments = new Map<string, Set<string>>();
  for (const [key, message] of Object.entries(base?.messages ?? {})) {
    if (message.trim() === '') problems.push(`${model.defaultLocale}:${key}: empty message`);
    baseArguments.set(key, messageArguments(message, problems, `${model.defaultLocale}:${key}`));
  }
  for (const code of Object.keys(model.locales)) checkLocale(code, model, baseArguments, problems);
  if (problems.length > 0) throw new ContentError(problems);
  return model;
}
