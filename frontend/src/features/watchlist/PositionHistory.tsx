import { useState } from 'react';
import { EmptyMessage, PageTitle, Surface } from '../../shared/UI';
import { ResourceState } from '../../shared/ResourceState';
import { useResource } from '../../shared/resource';
import { day } from '../competitions/format';
import { positionHistory, subscriptions } from './decode';

function Positions({ subscriptionId, groupId }: { subscriptionId: string; groupId: string }) {
    const [cursors, setCursors] = useState<string[]>([]);
    const cursor = cursors.at(-1);
    const query = cursor ? `?before=${encodeURIComponent(cursor)}` : '';
    const resource = useResource(`subscriptions/${encodeURIComponent(subscriptionId)}/history${query}`, positionHistory);
    const page = resource.data;
    const items = page?.items.filter(item => item.groupId === groupId) ?? [];
    return <ResourceState {...resource} hasData={!!page}>
        {page && (items.length ? <Surface title="Позиции по снимкам">
            {items.map((item, index) => {
                const previous = items[index + 1];
                const delta = item.rank !== null && previous?.rank != null && item.kind === previous.kind &&
                    item.sourceId === previous.sourceId && Date.parse(item.fetchedAt) > Date.parse(previous.fetchedAt)
                    ? previous.rank - item.rank : null;
                return <div key={item.id} className="af-info-row">
                    <span><time dateTime={item.fetchedAt}>{day(item.fetchedAt)}</time>{item.kind === 'archive' && ' · Архив'}<br/>
                        <small>Версия записи {item.model}</small></span>
                    <b>{item.rank === null ? 'Позиция неизвестна' : `Место ${item.rank}`}
                        {delta !== null && (delta === 0 ? ' · без изменений' : delta > 0 ? ` · выше на ${delta}` : ` · ниже на ${-delta}`)}</b>
                </div>;
            })}
            <button type="button" className="af-action af-action--outline" disabled={!cursor || resource.loading}
                onClick={() => setCursors(items => items.slice(0, -1))}>Назад</button>
            <button type="button" className="af-action af-action--outline" disabled={!page.nextCursor || resource.loading}
                onClick={() => { if (page.nextCursor) setCursors(items => [...items, page.nextCursor!]); }}>Далее</button>
        </Surface> : <EmptyMessage title="Снимков пока нет" description="Здесь появятся позиции из сохранённых снимков конкурса." />)}
    </ResourceState>;
}

export function PositionHistory() {
    const resource = useResource('subscriptions', subscriptions);
    const [selected, setSelected] = useState('');
    const items = resource.data ?? [];
    const group = new URLSearchParams(location.search).get('group');
    const current = items.find(item => item.id === selected) ??
        (group ? items.find(item => item.group.id === group) : items[0]);
    return <>
        <PageTitle title="История конкурсных позиций" />
        <ResourceState {...resource} hasData={!!resource.data}>
            {items.length ? <>
                <label>Сохранённый конкурс <select value={current?.id ?? ''} onChange={event => setSelected(event.target.value)}>
                    {!current && <option value="" disabled>Выберите сохранённый конкурс</option>}
                    {items.map(item => <option key={item.id} value={item.id}>{item.group.title} · {item.group.universityName} · {item.group.year}</option>)}
                </select></label>
                {current ? <Positions key={current.id} subscriptionId={current.id} groupId={current.group.id} /> :
                    <EmptyMessage title="Этот конкурс не сохранён" description="Можно посмотреть историю другого сохранённого конкурса." />}
            </> : resource.data && <EmptyMessage title="Нет сохранённых конкурсов" description="Сохраните свою позицию, чтобы увидеть историю конкурса." />}
        </ResourceState>
    </>;
}
