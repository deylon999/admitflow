import type { CatalogProgram } from './types';

export function displayText(value?: string | null, id?: string) {
  const clean = value?.trim().replace(/\s+/gu, ' ') ?? '';
  if (clean === id || /^(?:null|undefined|не указано?|не указана|нет данных|n\/a|[-—]+|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}|(?:psh|miccedu|raoo)-[\w-]+)$/iu.test(clean)) return '';
  return clean;
}

export function compactTitle(value: string) {
  // Some records repeat the direction before the official code and profile.
  const text = displayText(value);
  const [first, ...rest] = text.split(' — ');
  const tail = rest.join(' — ');
  const noCode = (part: string) => part.replace(/^\d{1,2}\.\d{1,2}\.\d{1,2} /u, '');
  const prefix = noCode(first);
  if (tail === first || (prefix && noCode(tail).startsWith(prefix + ' ') && (!/^\d/u.test(first) || tail.startsWith(first)))) return tail;
  return text;
}

export function programTitle(program: Pick<CatalogProgram, 'title' | 'id' | 'code'>) {
  return compactTitle(displayText(program.title, program.id)) || displayText(program.code) || 'Программа без названия';
}

const places = { one: 'место', few: 'места', many: 'мест', other: 'мест', zero: 'мест', two: 'места' };
const plural = new Intl.PluralRules('ru');
export const seatText = (value: number | null) => value === null ? 'Нет данных' : value + ' ' + places[plural.select(value)];
