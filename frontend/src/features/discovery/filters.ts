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
  'universityId', 'subjects', 'sourceKind', 'excludeIneligible', 'includeUnverified', 'sort', 'offset',
] as const;

const integer = (value: string, min: number, max: number) =>
  /^\d+$/.test(value) && Number(value) >= min && Number(value) <= max;

export const normalizeSearch = (value: string) => value.normalize('NFC').trim().replace(/\s+/gu, ' ');

export function safeSearch(input: string) {
  const publicValue = normalizeSearch(input);
  if (!publicValue) return true;
  const value = publicValue.replaceAll('№', ' ').normalize('NFKC');
  const withoutCodes = value.replace(/(?<![\p{Nd}.])[0-9]{2}\.[0-9]{2}\.[0-9]{2}(?![\p{Nd}.])/gu, 'x');
  const numberText = withoutCodes.replace(/(?<![\p{L}\p{N}_])(?:серия|номер|series|number)(?![\p{L}\p{N}_])/giu, ' ');
  const tokenLike = [...value.matchAll(/[a-z0-9_-]{20,}/gi)].some(([part]) => part === value || /[0-9_]/.test(part));
  const tokenLabel = /(?<![\p{L}\p{N}_])(?:токен|token|key|ключ|bearer)\s+[a-z0-9_-]{16,}(?![a-z0-9_-])/iu;
  const uuid = /(?<![0-9a-f])[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}(?![0-9a-f])/i;
  const numeric = /^[\p{Nd} .,+()№\u2010-\u2015-]+$/u;
  const identifier = /\p{Nd}(?:[ .,+()№\u2010-\u2015-]*\p{Nd}){6,}/u;
  return Array.from(publicValue).length <= 120 && !tokenLike && !tokenLabel.test(value) && !uuid.test(value)
    && !numeric.test(withoutCodes) && !identifier.test(numberText)
    && /^[\p{L}\p{Nd}_ .,&+()'«»№\u2010-\u2015-]*$/u.test(value);
}

export function publicFilters(raw: URLSearchParams) {
  const result = new URLSearchParams();
  for (const [key, values] of Object.entries(choices)) {
    const value = raw.get(key);
    const canonical = key === 'funding' && value === 'contract' ? 'paid' : value;
    if (key === 'sort' && canonical === 'relevance') continue;
    if (canonical && values.some(([id]) => id === canonical)) result.set(key, canonical);
  }
  const q = normalizeSearch(raw.get('q') ?? '');
  if (q && safeSearch(q)) result.set('q', q);
  const region = raw.get('region') ?? '';
  if (/^[\p{L} .()—-]{1,120}$/u.test(region)) result.set('region', region);
  const university = raw.get('universityId') ?? '';
  if (/^(?:miccedu-\d{1,12}|raoo-\d{13}|sgu-saratov|sgups-novosibirsk|guap-spb|psh-[A-Za-z0-9_-]{1,76})$/.test(university)) result.set('universityId', university);
  for (const [name, min, max] of [['year', 2000, 2100], ['minBudgetSeats', 1, 100000], ['offset', 1, 100000]] as const) {
    const value = raw.get(name);
    if (value && integer(value, min, max)) result.set(name, String(Number(value)));
  }
  if (raw.get('excludeIneligible') === 'true') result.set('excludeIneligible', 'true');
  if (raw.get('includeUnverified') === 'true') result.set('includeUnverified', 'true');
  const subjects = [...raw.getAll('subject'), ...raw.getAll('subjects')].flatMap(value => value.split(',').map(part => part.trim().toLowerCase()));
  for (const [code, label] of EXAM_SUBJECTS) {
    if (subjects.includes(code) || subjects.includes(label.toLowerCase())) result.append('subjects', code);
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
    else if (name === 'hasBudgetSeats' || name === 'excludeIneligible' || name === 'includeUnverified') payload[name] = value === 'true';
    else payload[name] = value;
  }
  return payload;
}

export function catalogHref(params: URLSearchParams) {
  const search = publicFilters(params).toString();
  return '/programs' + (search ? '?' + search : '');
}
