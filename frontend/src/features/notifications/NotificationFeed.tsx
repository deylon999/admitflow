import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { navigate } from '../../app/navigation';
import { RouteLink } from '../../app/RouteLink';
import { program } from '../../catalog/decode';
import { programPath } from '../../catalog/parts';
import { useSubmission } from '../auth/useSubmission';
import { competition } from '../competitions/decode';
import { subscriptions as guestSubscriptions } from '../watchlist/decode';
import { retryAccount } from '../../shared/account';
import { ApiError } from '../../shared/api';
import { useResource } from '../../shared/resource';
import { ResourceState } from '../../shared/ResourceState';
import { Action, EmptyMessage, PageTitle, Pill, Surface } from '../../shared/UI';
import { useAccount } from '../../shared/useAccount';
import { decodeFilters, encodeFilters, type Filters } from './notificationFilters';
import { clearHistory, collectGuestFeed, eventLabels, eventTypes, feedPath, guestSession, page, readAll, readOne, stableId,
    subscriptions, subscriptionsPath, unreadCount, type Notice } from './notificationApi';

type Owner = { kind: 'guest' | 'account'; key: string };
const guestReadKey = 'admitflow-notification-read-v1';
const button = 'af-action af-action--outline';

function GuestScope({ children, summary }: { children: (owner: Owner) => ReactNode; summary: boolean }) {
    const resource = useResource('session', guestSession);
    if (summary && resource.error instanceof ApiError && resource.error.requiresSession)
        return <p>Начните гостевую сессию, чтобы увидеть уведомления.</p>;
    return <ResourceState {...resource}>{resource.data && children({ kind: 'guest', key: resource.data })}</ResourceState>;
}

function NotificationOwner({ children, summary = false }: { children: (owner: Owner) => ReactNode; summary?: boolean }) {
    const account = useAccount();
    if (account.status === 'authenticated') return children({ kind: 'account', key: account.session.account.id });
    if (account.status === 'anonymous' || (account.status === 'error' && account.error instanceof ApiError
        && account.error.code === 'auth_unavailable')) return <GuestScope summary={summary}>{children}</GuestScope>;
    if (account.status === 'error') return <ResourceState error={account.error} loading={false} retry={retryAccount}>{null}</ResourceState>;
    return <p role="status">Проверяем доступ к уведомлениям…</p>;
}

function readGuestState(scope: string): Set<string> {
    try {
        const saved = JSON.parse(localStorage.getItem(guestReadKey) ?? 'null');
        if (saved?.scope === scope && Array.isArray(saved.read)) {
            return new Set(saved.read.filter((value: unknown) => typeof value === 'string' && stableId.test(value)));
        }
    } catch { /* The current session starts with unread events. */ }
    return new Set();
}

function useGuestRead(owner: Owner) {
    const [read, setRead] = useState(() => owner.kind === 'guest' ? readGuestState(owner.key) : new Set<string>());
    useEffect(() => {
        if (owner.kind !== 'guest') return;
        function onStorage(event: StorageEvent) {
            if (event.key === guestReadKey || event.key === null) setRead(readGuestState(owner.key));
        }
        window.addEventListener('storage', onStorage);
        return () => window.removeEventListener('storage', onStorage);
    }, [owner.kind, owner.key]);
    function mark(ids: string[]) {
        const next = new Set([...readGuestState(owner.key), ...read, ...ids.filter(id => stableId.test(id))]);
        try { localStorage.setItem(guestReadKey, JSON.stringify({ scope: owner.key, read: [...next] })); }
        catch { /* Reads still work in memory. */ }
        setRead(next);
    }
    return { read, mark };
}

const stamp = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' });
function NoticeObject({ notice }: { notice: Notice }) {
    const isProgram = notice.objectType === 'program';
    const id = encodeURIComponent(notice.objectId);
    const programInfo = useResource('catalog/programs/' + id, program, isProgram ? notice.objectId : null);
    const groupInfo = useResource('competitions/' + id, competition, isProgram ? null : notice.objectId);
    if (isProgram && programInfo.data?.id === notice.objectId) return <RouteLink to={programPath(notice.objectId)}>{programInfo.data.title}</RouteLink>;
    if (!isProgram && groupInfo.data?.groupId === notice.objectId) return <RouteLink to={'/app/competitions/' + id}>{groupInfo.data.title}</RouteLink>;
    const resource = isProgram ? programInfo : groupInfo;
    return <span>{isProgram ? 'Программа' : 'Конкурсная группа'} · {notice.objectId}{resource.error ? ' · сейчас недоступна' : ''}</span>;
}

const facts = [
    ['rowCount', 'Число записей'], ['seats', 'Количество мест'], ['budgetSeats', 'Бюджетные места'],
    ['rank', 'Место'], ['score', 'Баллы'], ['consent', 'Конкурсное согласие'],
] as const;
const display = (value: string | number | boolean) => typeof value === 'boolean' ? value ? 'Да' : 'Нет' : value;
const sourceKinds = { archive: 'Архив', live: 'Опубликованный список', admissions: 'Документ о приёме' };

function NoticeCard({ notice, read, busy, onRead }: { notice: Notice; read: boolean; busy?: boolean; onRead?: () => void }) {
    return <Surface className="af-notice-card" title={eventLabels[notice.eventType]}>
        <div className="af-notice-meta"><time dateTime={notice.createdAt}>{stamp.format(new Date(notice.createdAt))}</time>
            {!read && <Pill>Непрочитано</Pill>}</div>
        <p><NoticeObject notice={notice} /></p>
        <p>{sourceKinds[notice.provenance.kind]} · {notice.provenance.url
            ? <a href={notice.provenance.url} target="_blank" rel="noreferrer">Источник {notice.source} ↗</a>
            : <>Источник {notice.source}</>}</p>
        {notice.after.title && <p>{notice.after.title}</p>}
        {notice.after.errorCode && <p>Код проверки <code>{notice.after.errorCode}</code></p>}
        {facts.map(([key, label]) => {
            const before = notice.before[key], after = notice.after[key];
            return after === undefined ? null : <p key={key}>{label} · {before === undefined ? display(after) : <>{display(before)} → {display(after)}</>}</p>;
        })}
        <details><summary>Происхождение данных</summary>
            <p>Проверено <time dateTime={notice.provenance.checkedAt}>{stamp.format(new Date(notice.provenance.checkedAt))}</time></p>
            {notice.provenance.sha256 && <p>SHA-256 <code>{notice.provenance.sha256}</code></p>}
        </details>
        {!read && onRead && <button className={button} type="button" disabled={busy} onClick={onRead}>Отметить прочитанным</button>}
    </Surface>;
}

function FilterForm({ owner, filters }: { owner: Owner; filters: Filters }) {
    const accountObjects = useResource(subscriptionsPath, subscriptions, owner.kind === 'account' ? owner.key : null);
    const guestObjects = useResource('subscriptions', guestSubscriptions, owner.kind === 'guest' ? owner.key : null);
    const [error, setError] = useState('');
    const known = new Map<string, string>();
    for (const sub of accountObjects.data ?? []) known.set(sub.objectType + ':' + sub.objectId, sub.objectId);
    for (const sub of guestObjects.data ?? []) known.set('competition_group:' + sub.group.id, sub.group.title);
    const selected = filters.objectId ? filters.objectType + ':' + filters.objectId : '';
    if (selected && !known.has(selected)) known.set(selected, filters.objectId);
    function apply(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const object = String(values.get('object') ?? '');
        const params = new URLSearchParams();
        for (const field of ['eventType', 'createdFrom', 'createdThrough', 'unread', 'objectType']) {
            const value = values.get(field);
            if (typeof value === 'string' && value) params.set(field, value);
        }
        if (known.has(object)) {
            const [type, id] = object.split(':');
            if (!params.has('objectType') || params.get('objectType') === type) {
                params.set('objectType', type);
                params.set('objectId', id);
            }
        }
        const next = decodeFilters(params.toString());
        if (next.createdFrom && next.createdThrough && next.createdFrom > next.createdThrough) {
            setError('Дата окончания должна быть не раньше даты начала.');
            return;
        }
        setError('');
        const query = encodeFilters(next).toString();
        navigate('/app/notifications' + (query ? '?' + query : ''), { scroll: false });
    }
    return <Surface title="Фильтры"><form className="af-notice-filters" onSubmit={apply}>
        <label className="af-field"><span>Тип события</span><select name="eventType" defaultValue={filters.eventType}>
            <option value="">Все события</option>{eventTypes.map(type => <option value={type} key={type}>{eventLabels[type]}</option>)}
        </select></label>
        <label className="af-field"><span>Тип объекта</span><select name="objectType" defaultValue={filters.objectType}>
            <option value="">Все объекты</option><option value="program">Программы</option><option value="competition_group">Конкурсные группы</option>
        </select></label>
        <label className="af-field"><span>Объект</span><select name="object" defaultValue={selected}>
            <option value="">Любой из подписок</option>{[...known].map(([value, name]) => <option value={value} key={value}>{name}</option>)}
        </select></label>
        <label className="af-field"><span>С даты UTC</span><input name="createdFrom" type="date" defaultValue={filters.createdFrom} /></label>
        <label className="af-field"><span>По дату UTC</span><input name="createdThrough" type="date" defaultValue={filters.createdThrough} /></label>
        <label className="af-check"><input name="unread" value="1" type="checkbox" defaultChecked={filters.unread} />Только непрочитанные</label>
        {error && <p role="alert">{error}</p>}
        <div className="af-notice-actions"><button type="submit" className={button}>Применить фильтры</button>
            <Action to="/app/notifications" variant="outline">Сбросить фильтры</Action></div>
    </form></Surface>;
}

function Feed({ owner, filters }: { owner: Owner; filters: Filters }) {
    const account = owner.kind === 'account';
    const state = useGuestRead(owner);
    const [cursorStack, setCursors] = useState<string[]>([]);
    const [guestPage, setGuestPage] = useState(1);
    const [clearing, setClearing] = useState(false);
    const submission = useSubmission();
    const params = encodeFilters(filters);
    if (cursorStack.length) params.set('before', cursorStack.at(-1)!);
    const resource = useResource((account ? feedPath : 'notifications') + '?' + params, page, owner.key, account ? undefined : collectGuestFeed);
    const guestAll = useResource('notifications', page, account || !filters.unread && params.size === 0 ? null : owner.key, collectGuestFeed);
    const counter = useResource(feedPath + '/unread-count', unreadCount, account ? owner.key : null);
    const visible = resource.data?.items.filter(item => account || !filters.unread || !state.read.has(item.id));
    const guestEvents = (params.size ? guestAll : resource).data?.items;
    const unread = account ? counter.loading ? undefined : counter.data : guestEvents?.filter(item => !state.read.has(item.id)).length;
    const countError = account ? counter.error : (params.size ? guestAll : resource).error;
    const shown = account ? visible : visible?.slice(0, guestPage * 20);
    const more = account ? !!resource.data?.nextCursor : !!visible && visible.length > guestPage * 20;
    function change(action: (signal: AbortSignal) => Promise<unknown>, message: string, reset = false) {
        void submission.run(async signal => {
            await action(signal);
            signal.throwIfAborted();
            if (reset) setCursors([]);
            resource.retry();
            counter.retry();
        }, message);
    }
    return <>
        <FilterForm owner={owner} filters={filters} />
        {countError ? <p role="alert">Не удалось загрузить счётчик. <button className={button} type="button" onClick={account ? counter.retry : params.size ? guestAll.retry : resource.retry}>Повторить</button></p>
            : unread === undefined ? <p role="status">Загружаем счётчик…</p> : <p>Непрочитанных <b>{unread}</b></p>}
        <div className="af-notice-actions">
            <button type="button" className={button} disabled={!unread || submission.busy || resource.loading} onClick={() =>
                account ? change(readAll, 'Все уведомления отмечены прочитанными.', true) : state.mark(guestEvents?.map(item => item.id) ?? [])}>Отметить все прочитанными</button>
            {account && <button type="button" className={button} disabled={submission.busy || resource.loading} onClick={() => setClearing(true)}>Очистить историю</button>}
        </div>
        {clearing && <div role="group" aria-label="Подтверждение очистки истории">
            <p>Удалить уведомления из вашей истории?</p>
            <button type="button" className={button} autoFocus onClick={() => setClearing(false)}>Отмена</button>
            <button type="button" className={button} onClick={() => { setClearing(false); change(clearHistory, 'История очищена.', true); }}>Подтвердить очистку</button>
        </div>}
        {submission.notices}
        <ResourceState {...resource} hasData={!!resource.data && !resource.error}>
            {resource.loading && !resource.data ? null : shown?.length ? <div className="af-notice-list">{shown.map(notice =>
                <NoticeCard key={notice.id} notice={notice} busy={submission.busy || resource.loading}
                    read={account ? notice.readAt !== null : state.read.has(notice.id)}
                    onRead={() => account ? change(signal => readOne(notice.id, signal), 'Уведомление прочитано.') : state.mark([notice.id])} />)}</div>
                : <EmptyMessage title="Уведомлений пока нет" description="По выбранным условиям событий нет." />}
            <div className="af-notice-actions">
                {account && cursorStack.length > 0 && <button type="button" className={button} disabled={resource.loading}
                    onClick={() => setCursors(items => items.slice(0, -1))}>Предыдущая страница</button>}
                {more && <button type="button" className={button} disabled={resource.loading || submission.busy} onClick={() =>
                    account ? setCursors(items => [...items, resource.data!.nextCursor!]) : setGuestPage(n => n + 1)}>
                    {account ? 'Следующая страница' : 'Загрузить ещё'}</button>}
            </div>
        </ResourceState>
    </>;
}

export function NotificationCenter({ search }: { search: string }) {
    const filters = decodeFilters(search);
    return <><PageTitle title="Уведомления" action={<Action to="/app/settings" variant="outline">Настройки</Action>} />
        <NotificationOwner>{owner => <Feed owner={owner} filters={filters} key={owner.kind + ':' + owner.key + ':' + encodeFilters(filters)} />}</NotificationOwner>
    </>;
}

function Summary({ owner }: { owner: Owner }) {
    const account = owner.kind === 'account';
    const state = useGuestRead(owner);
    const list = useResource(account ? feedPath + '?limit=3' : 'notifications', page, owner.key, account ? undefined : collectGuestFeed);
    const count = useResource(feedPath + '/unread-count', unreadCount, account ? owner.key : null);
    const error = list.error ?? count.error;
    const unread = account ? count.data : list.data?.items.filter(item => !state.read.has(item.id)).length;
    return <ResourceState error={error} loading={list.loading || count.loading} retry={() => { list.retry(); count.retry(); }}>
        {unread !== undefined && list.data && <><p>Непрочитанных <b>{unread}</b></p>
            {list.data.items.length ? <ul>{list.data.items.slice(0, 3).map(item =>
                <li key={item.id}><time dateTime={item.createdAt}>{stamp.format(new Date(item.createdAt))}</time> · {eventLabels[item.eventType]}</li>)}</ul>
                : <p>Уведомлений пока нет.</p>}</>}
    </ResourceState>;
}

export function NotificationSummary() {
    return <Surface title="Уведомления" className="af-notice-summary">
        <NotificationOwner summary>{owner => <Summary key={owner.kind + ':' + owner.key} owner={owner} />}</NotificationOwner>
        <Action to="/app/notifications" variant="outline">Центр уведомлений ↗</Action>
    </Surface>;
}
