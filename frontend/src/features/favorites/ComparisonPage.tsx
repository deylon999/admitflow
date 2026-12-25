import { programTitle, displayText } from '../../catalog/display';
import { useMemo, useState, type ReactNode } from 'react';
import { navigate } from '../../app/navigation';
import { RouteLink } from '../../app/RouteLink';
import { programResults } from '../../catalog/decode';
import { formName, fundingName, Pagination, programPath, SourceNote, unknown } from '../../catalog/parts';
import { useCatalog, useDebounced } from '../../catalog/state';
import { ResourceState } from '../../shared/ResourceState';
import { useResource } from '../../shared/resource';
import { EmptyMessage, PageTitle, Surface } from '../../shared/UI';
import { comparison } from './favoritesApi';
import { comparisonHref, comparisonLimit, readComparison } from './selection';

type Row = ReturnType<typeof comparison>[number];

const fields: [string, (item: Row) => ReactNode][] = [
  ['Университет', item => displayText(item.universityName) || unknown],
  ['Регион', item => displayText(item.region) || unknown],
  ['Кампания', item => item.year],
  ['Код направления', item => displayText(item.code) || unknown],
  ['Форма обучения', item => formName(item.studyForm)],
  ['Финансирование', item => fundingName(item.funding)],
  ['Количество мест', item => item.seats ?? unknown],
  ['Требования ЕГЭ', item => item.examRequirements ? <>
    <ul className="af-compare-exams">{item.examRequirements.tests.map(test =>
      <li key={test.position}>{test.options.map(option => `${option.title} (${option.minScore === null ? unknown : `от ${option.minScore}`})`).join(' или ')}</li>)}</ul>
    <a href={item.examRequirements.source.url} target="_blank" rel="noreferrer">Требования вуза ↗</a>
  </> : unknown],
  ['Источник и дата проверки', item => <SourceNote source={item.provenance} />],
  ['Статус данных', item => item.sourceCompleteness === 'complete' ? 'Проверено' : 'Проверено · частичные данные'],
];

function ShareComparison({ ids }: { ids: string[] }) {
  const url = new URL(comparisonHref(ids), window.location.origin).href;
  const [message, setMessage] = useState('');
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setMessage('Ссылка скопирована.');
    } catch {
      setMessage('Выдели адрес в поле и скопируй его.');
    }
  }
  return <Surface>
    <label className="af-field"><span>Ссылка на сравнение</span>
      <input value={url} readOnly onFocus={event => event.target.select()} />
    </label>
    <button type="button" className="af-action af-action--outline" onClick={() => void copy()}>Копировать ссылку</button>
    {message && <p role="status">{message}</p>}
  </Surface>;
}

function ComparisonResult({ ids, share }: { ids: string[]; share: boolean }) {
  const key = ids.join(',');
  const parameters = new URLSearchParams(ids.map(id => ['programId', id])).toString();
  const decode = useMemo(() => (value: unknown) => comparison(value, key.split(',')), [key]);
  const result = useResource('catalog/compare?' + parameters, decode);
  const items = result.data;
  return <ResourceState {...result}>
    {items && <>
      {share && !result.error && <ShareComparison key={key} ids={ids} />}
      <div className="af-compare-scroll" role="region" aria-label="Прокручиваемая таблица сравнения" tabIndex={0}>
        <table className="af-comparison-table">
          <caption>Сравнение программ</caption>
          <thead><tr><th scope="col">Параметр</th>{items.map(item =>
            <th key={item.id} scope="col"><RouteLink to={programPath(item.id)}>{programTitle(item)}</RouteLink></th>)}</tr></thead>
          <tbody>{fields.map(([label, render]) => <tr key={label}><th scope="row">{label}</th>
            {items.map(item => <td key={item.id}>{render(item)}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </>}
  </ResourceState>;
}

export function ComparisonPage({ search }: { search: string }) {
  const { ids, invalid } = readComparison(search);
  const [query, setQuery] = useState('');
  const [offset, setOffset] = useState(0);
  const request = useDebounced(new URLSearchParams({ q: query, offset: String(offset) }).toString());
  const catalog = useCatalog(`programs?${request}`, programResults);
  const candidates = catalog.data?.items.filter(item => item.provenance.kind === 'admissions' && item.programId) ?? [];
  const change = (selection: string[]) => navigate(comparisonHref(selection), { scroll: false });
  const toggle = (id: string) => {
    if (ids.includes(id)) change(ids.filter(value => value !== id));
    else if (ids.length < comparisonLimit) change([...ids, id]);
  };
  return <section className="af-favorites-page">
    <PageTitle title="Сравнение программ" />
    {invalid && <div role="alert"><p>Проверь ссылку. Для сравнения можно выбрать до четырёх разных программ.</p>
      <button type="button" className="af-action af-action--outline" onClick={() => change(ids)}>Исправить ссылку</button>
    </div>}
    <Surface title="Выбор программ">
      <label className="af-field"><span>Поиск по названию или коду</span>
        <input type="search" value={query} maxLength={120} onChange={event => { setOffset(0); setQuery(event.target.value); }} />
      </label>
      <p aria-live="polite">Выбрано {ids.length} из {comparisonLimit}</p>
      {ids.length > 0 && <div className="af-favorites-actions">
        <button type="button" className="af-action af-action--outline" onClick={() => change([])}>Сбросить выбор</button>
        {ids.filter(id => !candidates.some(item => item.id === id)).map((id, index) => <button key={id}
          type="button" className="af-action af-action--outline" onClick={() => toggle(id)}>Убрать из выбора ({index + 1})</button>)}
      </div>}
      <ResourceState {...catalog}>
        {catalog.data && <>
          {candidates.length ? <fieldset className="af-choice-row af-published-choices">
            <legend>Опубликованные программы</legend>
            {candidates.map(item => <label key={item.id}><input type="checkbox" value={item.id} checked={ids.includes(item.id)}
              disabled={ids.length === comparisonLimit && !ids.includes(item.id)} onChange={() => toggle(item.id)} />
              <span>{programTitle(item)} · {item.year}<small>{displayText(item.universityName, item.universityId) || 'Вуз'}</small></span></label>)}
          </fieldset> : <p>На этой странице нет опубликованных программ.</p>}
          <Pagination page={catalog.data} offset={offset} onOffset={setOffset} />
        </>}
      </ResourceState>
    </Surface>
    {ids.length < 2 ? <EmptyMessage title="Выбери минимум 2 программы" description="Можно сравнить до четырёх." /> : <>
      <ComparisonResult ids={ids} share={!invalid} />
    </>}
  </section>;
}
