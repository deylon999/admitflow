import { useState } from 'react';
import { EmptyMessage, PageTitle, Surface } from '../../shared/UI';
import { ResourceState } from '../../shared/ResourceState';
import { useResource } from '../../shared/resource';
import { consentName, day, participationName } from '../competitions/format';
import { positionHistory, subscriptions } from './decode';

type Position = ReturnType<typeof positionHistory>['items'][number];

function observedChanges(previous: Position, current: Position) {
    const changes: string[] = [];
    if (previous.seats !== null && current.seats !== null && previous.seats !== current.seats) {
        changes.push(`Число мест: ${previous.seats} → ${current.seats}`);
    }
    if (previous.score !== null && current.score !== null && previous.score !== current.score) {
        changes.push(`Баллы: ${previous.score} → ${current.score}`);
    }
    if (previous.consent !== null && current.consent !== null && previous.consent !== current.consent) {
        changes.push(`Согласие: ${consentName(previous.consent)} → ${consentName(current.consent)}`);
    }
    if (previous.participation && current.participation && previous.participation !== 'unknown' &&
        current.participation !== 'unknown' && previous.participation !== current.participation) {
        changes.push(`Статус: ${participationName[previous.participation]} → ${participationName[current.participation]}`);
    }
    if ((previous.rank === null) !== (current.rank === null)) {
        changes.push(current.rank === null ? 'Строка отсутствует в новом снимке' : 'Строка появилась в новом снимке');
    }
    return changes;
}

function Positions({ subscriptionId, groupId }: { subscriptionId: string; groupId: string }) {
    const [cursors, setCursors] = useState<string[]>([]);
    const cursor = cursors.at(-1);
    const query = cursor ? `?limit=21&before=${encodeURIComponent(cursor)}` : '?limit=21';
    const resource = useResource(`subscriptions/${encodeURIComponent(subscriptionId)}/history${query}`, positionHistory);
    const page = resource.data;
    const items = page?.items ?? [];
    const visible = items.slice(0, 20);
    const next = items.length === 21 ? visible[19].id : null;
    return <ResourceState {...resource} hasData={!!page}>
        {page && (visible.some(item => item.groupId === groupId) ? <Surface title="Позиции по снимкам">
            {visible.map((item, index) => {
                if (item.groupId !== groupId) return null;
                const previous = items[index + 1];
                const comparable = previous && item.groupId === previous.groupId && item.kind === previous.kind &&
                    item.sourceId === previous.sourceId && Date.parse(item.fetchedAt) > Date.parse(previous.fetchedAt);
                const delta = comparable && item.rank !== null && previous.rank !== null
                    ? previous.rank - item.rank : null;
                const evidence = comparable ? observedChanges(previous, item) : [];
                return <div key={item.id}>
                    <div className="af-info-row">
                        <span><time dateTime={item.fetchedAt}>{day(item.fetchedAt)}</time>{item.kind === 'archive' && ' · Архив'}<br/>
                            <small>Версия записи {item.model}</small></span>
                        <b>{item.rank === null ? 'Позиция неизвестна' : `Место ${item.rank}`}
                            {delta !== null && (delta === 0 ? ' · без изменений' : delta > 0 ? ` · выше на ${delta}` : ` · ниже на ${-delta}`)}</b>
                    </div>
                    {evidence.length > 0 && <p className="af-caption">{evidence.join(' · ')}</p>}
                </div>;
            })}
            <button type="button" className="af-action af-action--outline" disabled={!cursor || resource.loading}
                onClick={() => setCursors(items => items.slice(0, -1))}>Назад</button>
            <button type="button" className="af-action af-action--outline" disabled={!next || resource.loading}
                onClick={() => { if (next) setCursors(items => [...items, next]); }}>Далее</button>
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
