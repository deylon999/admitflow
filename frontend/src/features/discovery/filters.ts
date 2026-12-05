import { EXAM_SUBJECTS } from '../../shared/examSubjects';

export const choices = {
  studyForm: [['full-time', 'Очная'], ['part-time', 'Очно-заочная'], ['extramural', 'Заочная'], ['mixed', 'Смешанная']],
  funding: [['budget', 'Бюджет'], ['paid', 'Платно'], ['target', 'Целевое']],
  level: [['bachelor', 'Бакалавриат'], ['specialist', 'Специалитет'], ['master', 'Магистратура']],
  hasBudgetSeats: [['true', 'Есть бюджетные места'], ['false', 'Подтверждён нулевой бюджет']],
  sourceKind: [['admissions', 'Опубликованные программы'], ['archive', 'Архив конкурса']],
  sort: [['relevance', 'По соответствию'], ['name', 'По названию А–Я'], ['name-desc', 'По названию Я–А']],
} as const;

export const publicKeys = [
  'q', 'year', 'region', 'studyForm', 'funding', 'level', 'hasBudgetSeats', 'minBudgetSeats',
  'universityId', 'subjects', 'sourceKind', 'excludeIneligible', 'sort', 'offset',
] as const;

const integer = (value: string, min: number, max: number) =>
  /^\d+$/.test(value) && Number(value) >= min && Number(value) <= max;

export function safeSearch(value: string) {
  const scoreLike = /^[\d .,+-]+$/.test(value) && !/^\d{2}\.\d{2}\.\d{2}$/.test(value);
  return value.length <= 120 && !scoreLike && !/[a-z0-9_-]{20,}/i.test(value)
    && /^[\p{L}\d_ .,&+()'«»-]*$/u.test(value);
}

export function publicFilters(raw: URLSearchParams) {
  const result = new URLSearchParams();
  for (const [key, values] of Object.entries(choices)) {
    const value = raw.get(key);
    const canonical = key === 'funding' && value === 'contract' ? 'paid' : value;
    if (key === 'sort' && canonical === 'relevance') continue;
    if (canonical && values.some(([id]) => id === canonical)) result.set(key, canonical);
  }
  const q = (raw.get('q') ?? '').trim().replace(/\s+/g, ' ');
  if (q && safeSearch(q)) result.set('q', q);
  const region = raw.get('region') ?? '';
  if (/^[\p{L} .()—-]{1,120}$/u.test(region)) result.set('region', region);
  const university = raw.get('universityId') ?? '';
  if (/^(?:miccedu-\d{1,12}|raoo-\d{13}|sgu-saratov|sgups-novosibirsk|guap-spb)$/.test(university)) result.set('universityId', university);
  for (const [name, min, max] of [['year', 2000, 2100], ['minBudgetSeats', 1, 100000], ['offset', 1, 100000]] as const) {
    const value = raw.get(name);
    if (value && integer(value, min, max)) result.set(name, String(Number(value)));
  }
  if (raw.get('excludeIneligible') === 'true') result.set('excludeIneligible', 'true');
  const subjects = [...raw.getAll('subject'), ...raw.getAll('subjects')];
  for (const [code, label] of EXAM_SUBJECTS) {
    if (subjects.includes(code) || subjects.includes(label)) result.append('subjects', code);
  }
  const ordered = new URLSearchParams();
  for (const key of publicKeys) {
    for (const value of result.getAll(key)) ordered.append(key, value);
  }
  return ordered;
}

export function preferencePayload(params: URLSearchParams) {
  const filters = publicFilters(params);
  const payload: Record<string, string | boolean | number | string[]> = {};
  for (const [name, value] of filters) {
    if (name === 'offset') continue;
    if (name === 'subjects') payload.subjects = filters.getAll(name);
    else if (name === 'year' || name === 'minBudgetSeats') payload[name] = Number(value);
    else if (name === 'hasBudgetSeats' || name === 'excludeIneligible') payload[name] = value === 'true';
    else payload[name] = value;
  }
  return payload;
}

export function catalogHref(params: URLSearchParams) {
  const search = publicFilters(params).toString();
  return '/programs' + (search ? '?' + search : '');
}
