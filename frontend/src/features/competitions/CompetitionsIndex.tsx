import { useUrlFilters } from '../../app/useUrlFilters';
import { RouteLink } from '../../app/RouteLink';
import { useResource } from '../../shared/resource';
import { ResourceState } from '../../shared/ResourceState';
import { Action, EmptyMessage, PageTitle } from '../../shared/UI';
import { competitionGroups } from './decode';
import { compactTitle, displayText } from '../../catalog/display';
import { Icon } from '../../components/Icons';

function ListTitle({ title }: { title: string }) {
  const [name, ...category] = title.split(' · ');
  return <>{name}{category.length > 0 && <span className="af-list-category">{category.join(' · ')}</span>}</>;
}

export function CompetitionsIndex() {
  const { params, update } = useUrlFilters();
  const cursor = params.get('after') ?? '';
  const r = useResource('groups?' + new URLSearchParams({ limit: '50', after: cursor, published: 'true' }), competitionGroups);
  const lists = r.data?.items.filter(g => g.coverage === 'archive' || g.coverage === 'automatic') ?? [];
  return <>
    <PageTitle title="Конкурсные списки"
      description="Чтобы увидеть свою позицию, подтверди запись в разделе «Мои направления»."
      action={<Action to="/app/watchlist" variant="outline">Мои направления</Action>} />
    <ResourceState {...r} hasData={!!r.data}>
      {r.data && <h2 className="visually-hidden">Импортированные конкурсные списки</h2>}
      {r.data && (lists.length ? <div className="af-list-results">{lists.map(g =>
        <article className="af-program-card af-catalog-card af-result af-list-row" key={g.id}>
          <div className="af-result-content">
            <div className="af-result-context">{displayText(g.universityName)}<span>{g.year}</span>
              <span>{g.coverage === 'archive' ? 'Архив' : 'Автообновление'}</span>
            </div>
            <h3><RouteLink to={'/app/competitions/' + encodeURIComponent(g.id)}>
              <ListTitle title={compactTitle(displayText(g.title, g.id)) || 'Конкурсная группа'} />
            </RouteLink></h3>
          </div>
          {g.seats !== null && <span className="af-places">Мест: <b>{g.seats}</b></span>}
          <Icon name="next" size={18} />
        </article>)}</div> : <EmptyMessage title="На этой странице списков нет" description="Здесь нет импортированных списков. Проверьте следующую страницу, если она доступна." />)}
      {r.data && (cursor || r.data.nextCursor) && <nav className="af-catalog-pagination" aria-label="Страницы конкурсов">
        <button type="button" className="af-action af-action--outline" disabled={!cursor || r.loading} onClick={() => update('after', '')}>В начало</button>
        <button type="button" className="af-action af-action--outline" disabled={!r.data.nextCursor || r.loading} onClick={() => update('after', r.data!.nextCursor!)}>Далее</button>
      </nav>}
    </ResourceState>
  </>;
}
