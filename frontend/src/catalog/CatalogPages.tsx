export { ProgramDiscovery as ProgramsCatalog } from '../features/discovery/ProgramDiscovery';
import { EmptyMessage, PageTitle, Pill } from '../shared/UI';
import { CatalogCard, Pagination, ResourceState } from './parts';
import { useCatalog, useCatalogFilters, useDebounced } from './state';
import { universityResults } from './decode';
import { SortField } from './fields';

export { SortField, YearField } from './fields';

export function UniversityCatalog() {
  const { params, update } = useCatalogFilters();
  const search = params.get('q') ?? '';
  const region = params.get('region') ?? '';
  const sort = params.get('sort') ?? 'name';
  const offset = Number(params.get('offset') ?? 0);
  const query = new URLSearchParams({ q: search, region, sort, offset: String(offset) });
  const requestKey = useDebounced(query.toString());
  const resource = useCatalog(`universities?${requestKey}`, universityResults);
  return <section className="af-university-catalog">
    <PageTitle kicker="КАТАЛОГ ВУЗОВ" title="Университеты по твоему запросу" description="Вузы и подтверждённые конкурсные программы — на одном экране."
      action={resource.data && <span className="af-university-count" aria-live="polite"><Pill tone="lime">{resource.data.total} вузов</Pill></span>} />
    <div className="af-search-panel af-catalog-controls">
      <label className="af-field af-field--grow"><span>НАЙТИ ВУЗ ИЛИ НАПРАВЛЕНИЕ</span>
        <input value={search} maxLength={120} onChange={e => update('q', e.target.value)} placeholder="Например, программная инженерия" />
      </label>
      <label className="af-field"><span>РЕГИОН</span><select aria-label="РЕГИОН" value={region} onChange={e => update('region', e.target.value)}>
        <option value="">Все регионы</option>
        {(resource.data?.regions ?? (region ? [region] : [])).map(name => <option key={name}>{name}</option>)}
      </select></label>
      <SortField value={sort} onChange={value => update('sort', value)} />
    </div>
    <ResourceState {...resource} loading={resource.loading || requestKey !== query.toString()}>
      {resource.data && <>
        {resource.data.items.length ? <div className="af-program-grid af-university-grid">{resource.data.items.map(item => <CatalogCard key={item.id} university={item} />)}</div>
          : <EmptyMessage title="Ничего не нашлось" description="Измени поисковый запрос или выбери другой регион." />}
        <Pagination page={resource.data} offset={offset} onOffset={value => update('offset', String(value))} />
      </>}
    </ResourceState>
  </section>;
}
