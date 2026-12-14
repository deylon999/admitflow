import { Action, EmptyMessage, Metric, PageTitle } from '../../shared/UI';
import { programs } from '../../data/demo';
import { RouteLink } from '../../app/RouteLink';
import { SectionHeader } from './SectionHeader';
import type { AppPageProps } from './types';
import { ProgramCard } from './ProgramCard';

export function Dashboard({ tracked }: Pick<AppPageProps, 'tracked'>) {
  const saved = programs.filter(p => tracked.includes(p.id));
  return (
    <>
      <PageTitle kicker="КАМПАНИЯ 2027" title="Твои варианты поступления." description="Все направления, прогнозы и изменения — на одном экране." action={<Action to="/app/forecast">Новый прогноз ↗</Action>} />
      <div className="af-grid-metrics">
        <Metric label="Сохранено программ" value={saved.length} hint="в твоём списке" />
        <Metric label="Высокие шансы" value={saved.filter(p => p.chance >= 70).length} hint="из сохранённых направлений" tone="lime" />
        <Metric label="Приёмная кампания" value="2027" hint="год сценария" />
      </div>
      <SectionHeader action={<RouteLink to="/app/watchlist" className="af-text-link">Все направления ↗</RouteLink>}>Твои направления</SectionHeader>
      <div className="af-stack">
        {saved.length ? saved.slice(0, 3).map(item => <ProgramCard key={item.id} item={item} />) : <EmptyMessage title="Список пуст" description="Добавь первое направление, чтобы видеть его здесь." action={<Action to="/app/watchlist/add">Добавить ↗</Action>} />}
      </div>

    </>
  );
}
