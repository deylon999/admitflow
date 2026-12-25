import { Icon } from '../../components/Icons';
import { displayText, compactTitle } from '../../catalog/display';
import { useEffect, useState } from 'react';
import { loginHref } from '../../app/access';
import { navigate } from '../../app/navigation';
import { FavoriteFeedback } from '../favorites/FavoriteButton';
import { CatalogCard, Pagination, SourceNote } from '../../catalog/parts';
import { useCatalog, useDebounced } from '../../catalog/state';
import { YearField } from '../../catalog/fields';
import { enableAccount } from '../../shared/account';
import { EXAM_SUBJECTS, subjectTitle } from '../../shared/examSubjects';
import { ResourceState } from '../../shared/ResourceState';
import { Action, EmptyMessage, PageTitle, Pill } from '../../shared/UI';
import { useAccount } from '../../shared/useAccount';
import { discoveryResults } from './discoveryApi';
import { catalogHref, choices, normalizeSearch, publicFilters, safeSearch } from './filters';
import { SavedFilters } from './SavedFilters';
import './discovery.css';

const labels: Record<string, string> = {
  q: 'Поиск', year: 'Год', region: 'Регион', studyForm: 'Форма', funding: 'Финансирование',
  level: 'Уровень', minBudgetSeats: 'Минимум бюджетных мест', universityId: 'Вуз', sourceKind: 'Источник',
};

const optionLabels: Record<string, string> = {
  studyForm: 'ФОРМА ОБУЧЕНИЯ', funding: 'ФИНАНСИРОВАНИЕ', level: 'УРОВЕНЬ ОБРАЗОВАНИЯ',
  hasBudgetSeats: 'БЮДЖЕТНЫЕ МЕСТА', sourceKind: 'ИСТОЧНИК', sort: 'СОРТИРОВКА',
};

function useDiscoveryFilters() {
  const [search, setSearch] = useState(() => window.location.search);
  const filters = publicFilters(new URLSearchParams(search));
  const canonical = catalogHref(filters);
  useEffect(() => {
    const changed = () => setSearch(window.location.search);
    window.addEventListener('popstate', changed);
    return () => window.removeEventListener('popstate', changed);
  }, []);
  useEffect(() => {
    if (canonical !== window.location.pathname + window.location.search + window.location.hash) {
      navigate(canonical, { replace: true, scroll: false });
    }
  }, [canonical, search]);

  function apply(next: URLSearchParams) {
    navigate(catalogHref(next), { scroll: false });
  }
  function update(key: string, value: string) {
    const current = publicFilters(new URLSearchParams(window.location.search));
    if (key !== 'offset') current.delete('offset');
    if (!value) current.delete(key);
    else if (key === 'subjects') current.append(key, value);
    else current.set(key, value);
    apply(current);
  }
  function remove(key: string, value: string) {
    const next = new URLSearchParams(filters);
    if (key === 'subjects') next.delete(key, value);
    else next.delete(key);
    next.delete('offset');
    apply(next);
  }
  return { filters, update, remove, apply, canonical };
}

type DiscoveryRank = ReturnType<typeof discoveryResults>['ranking'][number];
const statusLabel = { eligible: 'Соответствует требованиям ЕГЭ', unknown: 'Недостаточно данных для оценки', ineligible: 'Баллы ниже подтверждённых требований' };
const groupReasons = {
  'meets-minimums': 'Подтверждённые минимумы выполнены',
  'below-minimum': 'Есть подтверждённое несоответствие',
  'insufficient-data': 'Для проверки допуска нужны дополнительные сведения',
  'unverified-requirements': 'Требования конкурса не подтверждены',
};
const textLabel = { exact: 'Точное совпадение названия или кода', prefix: 'Название начинается с запроса', title: 'Совпадение в названии', other: 'Совпадение в данных каталога' };

function RankNote({ rank }: { rank: DiscoveryRank }) {
  const reasons = [
    rank.matchedRegion && 'Совпал регион',
    rank.matchedStudyForm && 'Совпала форма',
    rank.matchedFunding && 'Совпало финансирование',
    rank.budgetSeats !== null && 'Бюджетных мест · ' + rank.budgetSeats,
    rank.budgetSeatsMinimum !== null && 'Бюджетных мест в одном конкурсе · ' + rank.budgetSeatsMinimum,
    rank.hasBudgetSeats === null && 'Бюджетные места не подтверждены',
    rank.requirements === 'partial' && 'Требования ЕГЭ подтверждены частично',
    rank.requirements === 'complete' && 'Требования ЕГЭ подтверждены',
    rank.textMatch && textLabel[rank.textMatch],
    rank.sourceCompleteness === 'partial' && 'Опубликованы частичные данные',
    rank.sourceCompleteness === 'complete' && 'Опубликованы полные данные источника',
    rank.sourceCompleteness === null && 'Полнота источника не подтверждена',
  ].filter(Boolean);
  return <details>
    <summary><Pill tone={rank.status === 'eligible' ? 'lime' : rank.status === 'ineligible' ? 'red' : 'gray'}>{statusLabel[rank.status]}</Pill></summary>
    {rank.matchedGroupTitle && <p className="af-caption"><strong>Конкурсная группа · {compactTitle(rank.matchedGroupTitle)}</strong></p>}
    {rank.matchedGroupReason && <p className="af-caption">{groupReasons[rank.matchedGroupReason]}</p>}
    {rank.requirementsSource && <p className="af-caption">
      <a href={rank.requirementsSource.url} target="_blank" rel="noreferrer">Требования ЕГЭ ↗</a>
      {' · '}Проверено <time dateTime={rank.requirementsSource.checkedAt}>
        {new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(rank.requirementsSource.checkedAt))}
      </time>
    </p>}
    {reasons.length > 0 && <p className="af-caption">{reasons.join(' · ')}</p>}
  </details>;
}

function chipLabel(key: string, value: string, universityName?: string) {
  if (key === 'subjects') return subjectTitle(value);
  if (key === 'includeUnverified') return 'Показать программы с неподтверждёнными требованиями';
  if (key === 'excludeIneligible') return 'Исключить заведомо неподходящие';
  if (key === 'universityId') return displayText(universityName, value) ? 'Вуз · ' + universityName : 'Выбранный вуз';
  const options = choices[key as keyof typeof choices];
  return (options && [...options].find(([id]) => id === value)?.[1]) || (labels[key] + ' · ' + value);
}

function SearchField({ q, onChange }: { q: string; onChange: (value: string) => void }) {
  const [draft, setDraft] = useState(q);
  const normalized = normalizeSearch(draft);
  const valid = safeSearch(normalized);
  useEffect(() => setDraft(q), [q]);
  return <label className="af-field af-field--grow">
    <span>НАЗВАНИЕ, КОД ИЛИ ВУЗ</span>
    <input placeholder="Поиск по названию или коду" maxLength={120} value={draft} aria-invalid={!valid}
      onChange={event => {
        setDraft(event.target.value);
        const value = normalizeSearch(event.target.value);
        if (safeSearch(value)) onChange(value);
      }} />
    {!valid && <small role="alert">Введите публичное название или код программы.</small>}
  </label>;
}

export function ProgramDiscovery() {
  const { filters, update, remove, apply, canonical } = useDiscoveryFilters();
  const account = useAccount();
  const owner = account.status === 'authenticated' ? account.session.account.id : null;
  const query = new URLSearchParams(filters);
  query.set('discovery', 'true');
  if (!query.has('sort')) query.set('sort', 'relevance');
  const currentQuery = query.toString();
  const request = useDebounced(currentQuery);
  const resource = useCatalog((owner ? 'program-discovery' : 'programs') + '?' + request,
    discoveryResults, owner ?? undefined);
  const personalizationAvailable = resource.data?.personalizationAvailable === true;
  useEffect(() => { if (personalizationAvailable) enableAccount(true); }, [personalizationAvailable]);
  const region = filters.get('region') ?? '';
  const regions = new Set([...(region ? [region] : []), ...(resource.data?.regions ?? [])]);
  const subjects = new Set(filters.getAll('subjects'));
  const subjectCounts = new Map(resource.data?.subjectFacets.map(facet => [facet.subject, facet.count]));
  const hidden = request === currentQuery && subjects.size > 0 ? resource.data?.hiddenWithoutRequirements ?? 0 : 0;
  const offset = Number(filters.get('offset') ?? 0);
  const chips = [...filters].filter(([key]) => key !== 'offset');
  const [expanded, setExpanded] = useState(false);
  const extra = ['studyForm', 'level', 'hasBudgetSeats', 'sourceKind'] as const;
  const count = [...extra, 'minBudgetSeats'].filter(key => filters.has(key)).length;
  const [share, setShare] = useState(false);
  const shareable = !region || resource.data?.regions.includes(region) === true;
  const selectedUniversityName = filters.has('universityId') ? resource.data?.items.find(item => item.universityId === filters.get('universityId'))?.universityName : undefined;

  function selectField(key: keyof typeof choices) {
    return <label key={key} className="af-field"><span>{optionLabels[key]}</span>
      <select aria-label={optionLabels[key]} value={filters.get(key) ?? (key === 'sort' ? 'relevance' : '')} onChange={e => update(key, e.target.value)}>
        {key !== 'sort' && <option value="">Любой вариант</option>}
        {choices[key].map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select>
    </label>;
  }

  return <section className="af-program-discovery">
    <PageTitle title="Направления" action={<button type="button" className="af-action af-action--outline" disabled={!shareable}
      onClick={() => setShare(!share)} aria-expanded={share}>Ссылка на подборку</button>} />
    {resource.data?.items.some(item => item.provenance.kind === 'admissions') && <FavoriteFeedback />}
    <div className="af-search-panel af-catalog-controls">
      <SearchField q={filters.get('q') ?? ''} onChange={value => update('q', value)} />
      <label className="af-field"><span>РЕГИОН</span><select aria-label="РЕГИОН" value={region} onChange={e => update('region', e.target.value)}>
        <option value="">Все регионы</option>
        {[...regions].map(value => <option key={value}>{value}</option>)}
      </select></label>
      <YearField value={filters.get('year') ?? ''} years={resource.data?.years ?? []} onChange={value => update('year', value)} />
      <label className="af-field"><span>ПРЕДМЕТ</span><select aria-label="ПРЕДМЕТ" value="" onChange={e => { if (e.target.value) update('subjects', e.target.value); }}>
        <option value="">Добавить предмет</option>
        {EXAM_SUBJECTS.map(([id, label]) => <option key={id} value={id} disabled={subjects.has(id)}>{label}{subjectCounts.has(id) && ' · ' + subjectCounts.get(id)}</option>)}
      </select></label>
      {selectField('funding')}
      {selectField('sort')}
      <button type="button" className="af-action af-action--outline af-filter-toggle"
        aria-controls="more-filters" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <Icon name="filters" size={17} />{expanded ? 'Свернуть' : 'Все фильтры'}{count > 0 && ' (' + count + ')'}
      </button>
      <div id="more-filters" className="af-filter-options" hidden={!expanded}>
        {extra.map(selectField)}
        <label className="af-field"><span>МИНИМУМ БЮДЖЕТНЫХ МЕСТ</span>
          <input type="number" min={1} max={100000} value={filters.get('minBudgetSeats') ?? ''}
            onChange={e => { if (e.target.validity.valid) update('minBudgetSeats', e.target.value); }} />
        </label>
      </div>
      {subjects.size > 0 && <label className="af-discovery-toggle"><input type="checkbox" checked={filters.has('includeUnverified')}
        onChange={e => update('includeUnverified', e.target.checked ? 'true' : '')} /> Показать программы с неподтверждёнными требованиями</label>}
      {owner && <label className="af-discovery-toggle"><input type="checkbox" checked={filters.has('excludeIneligible')}
        onChange={e => update('excludeIneligible', e.target.checked ? 'true' : '')} /> Исключить заведомо неподходящие</label>}
    </div>
    <div className="af-favorites-actions" aria-label="Выбранные фильтры">
      {chips.map(([key, value]) => <button key={key + value} type="button" className="af-action af-action--outline"
        aria-label={'Убрать фильтр ' + chipLabel(key, value, selectedUniversityName)} onClick={() => remove(key, value)}>{chipLabel(key, value, selectedUniversityName)} ×</button>)}
      {chips.length > 0 && <button type="button" className="af-action af-action--outline" onClick={() => apply(new URLSearchParams())}>Сбросить фильтры</button>}
    </div>
    {share && shareable && <label className="af-field"><span>ПУБЛИЧНАЯ ССЫЛКА</span>
      <input readOnly value={new URL(canonical, window.location.origin).href} onFocus={e => e.target.select()} />
    </label>}
    {owner ? <SavedFilters key={owner} owner={owner} filters={filters} apply={apply} onSaved={resource.retry} />
      : personalizationAvailable && account.status !== 'checking' && account.status !== 'idle' &&
        <Action to={loginHref('/programs', new URL(canonical, window.location.origin).search)} variant="outline">Войти, чтобы сохранить фильтры ↗</Action>}
    <ResourceState {...resource} loading={resource.loading || request !== currentQuery}>
      {resource.data && <>
        <h2 className="visually-hidden">Результаты подбора программ</h2>
        <div className="af-favorites-actions af-results-count">
          <p aria-live="polite">Найдено программ · <strong>{resource.data.total.toLocaleString('ru-RU')}</strong></p>
          <button type="button" className="af-action af-action--outline" onClick={resource.retry}
            disabled={resource.loading || request !== currentQuery} aria-label="Обновить результаты" title="Обновить результаты"><Icon name="refresh" size={16} /></button>
        </div>
        {hidden > 0 && <p role="status">{hidden.toLocaleString('ru-RU')} программ скрыто: требования не подтверждены.</p>}
        <div className="af-program-grid">{resource.data.items.map((item, index) => {
          const rank = resource.data!.ranking[index];
          return <div key={item.id} className="af-discovery-result">
            <CatalogCard program={item} favorites />
            <div className="af-discovery-meta">
              {rank && <RankNote rank={rank} />}
              <SourceNote source={item.provenance} compact />
            </div>
          </div>;
        })}</div>
        {!resource.data.items.length && request === currentQuery && (resource.data.total > 0
          ? <EmptyMessage title="На этой странице нет программ" description="Вернитесь к началу выдачи."
            action={<button type="button" className="af-action af-action--outline" onClick={() => update('offset', '')}>
              К первой странице
            </button>} />
          : <EmptyMessage title={hidden ? 'Подтверждённых совпадений пока нет' : 'Ничего не нашлось'}
            description={hidden ? 'Включите показ программ с неподтверждёнными требованиями.' : 'По выбранным условиям программ пока нет.'} />)}
        <Pagination page={resource.data} offset={offset} onOffset={value => update('offset', String(value))} />
      </>}
    </ResourceState>
  </section>;
}
