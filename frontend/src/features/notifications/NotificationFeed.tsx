import { publicSourceUrl } from '../../shared/sourceLinks';
import { displayText } from '../../catalog/display';
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { navigate } from '../../app/navigation';
import { localDemo } from '../../app/localDemo';
import { RouteLink } from '../../app/RouteLink';
import { programPath } from '../../catalog/parts';
import { useSubmission } from '../auth/useSubmission';
import { subscriptions as guestSubscriptions } from '../watchlist/decode';
import { retryAccount } from '../../shared/account';
import { ApiError } from '../../shared/api';
import { useResource } from '../../shared/resource';
import { accountProfile } from '../../shared/profileDto';
import { ResourceState } from '../../shared/ResourceState';
import { Action, EmptyMessage, PageTitle, Pill, Surface } from '../../shared/UI';
import { useAccount } from '../../shared/useAccount';
import { decodeFilters, encodeFilters, type Filters } from './notificationFilters';
import { clearHistory, eventLabels, eventTypes, feedPath, GUEST_QUERY_LIMIT, guestFeedPath, guestPage, guestSession, page, publicTypes,
    queryGuestPage, readAll, readOne, stableId, subscriptions, subscriptionsPath, unreadCount, type GuestRead, type Notice } from './notificationApi';

type Owner = { kind: 'guest' | 'account'; key: string };
const guestReadKey = 'admitflow-notification-read-v1';
const button = 'af-action af-action--outline';

function useNotificationRefresh(owner: Owner, reloadList: () => void, reloadCount: () => void) {
    const { data } = useResource('account/profile', accountProfile, owner.kind === 'account' ? owner.key : null);
    const preference = data?.preferences.notificationRefresh;
    useEffect(() => {
        if (preference !== 'minute' && preference !== 'five_minutes') return;
        const timer = window.setInterval(() => {
            if (document.visibilityState === 'visible') {
                reloadList();
                reloadCount();
            }
        }, preference === 'minute' ? 60_000 : 300_000);
        return () => window.clearInterval(timer);
    }, [preference, reloadList, reloadCount]);
}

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

function readGuestState(scope: string): GuestRead {
    try {
        const saved = JSON.parse(localStorage.getItem(guestReadKey) ?? 'null');
        if (saved?.scope === scope && Array.isArray(saved.read)) {
            return { read: [...new Set<string>(saved.read.filter((value: unknown) => typeof value === 'string' && stableId.test(value)))],
                readThrough: typeof saved.readThrough === 'string' && stableId.test(saved.readThrough) ? saved.readThrough : null };
        }
    } catch { /* The current session starts with unread events. */ }
    return { read: [], readThrough: null };
}

function useGuestRead(owner: Owner) {
    const [state, set] = useState<GuestRead>(() => owner.kind === 'guest' ? readGuestState(owner.key) : { read: [], readThrough: null });
    useEffect(() => {
        if (owner.kind !== 'guest') return;
        function onStorage(event: StorageEvent) {
            if (event.key === guestReadKey || event.key === null) set(readGuestState(owner.key));
        }
        window.addEventListener('storage', onStorage);
        return () => window.removeEventListener('storage', onStorage);
    }, [owner.kind, owner.key]);
    function save(next: GuestRead) {
        try {
            localStorage.setItem(guestReadKey, JSON.stringify({
                scope: owner.key, read: next.read, ...(next.readThrough ? { readThrough: next.readThrough } : {}),
            }));
        } catch { /* Reads still work in memory. */ }
        set(next);
    }
    function mark(id: string) {
        const latest = readGuestState(owner.key);
        const sameAnchor = latest.readThrough === state.readThrough;
        save({
            read: [...new Set([...(sameAnchor ? [...latest.read, ...state.read] : latest.read), id])],
            readThrough: latest.readThrough ?? state.readThrough,
        });
    }
    const load = useCallback((path: string, decode: typeof guestPage, signal: AbortSignal) =>
        queryGuestPage(path, decode, signal, state), [state]);
    return { ids: new Set(state.read), complete: state.read.length <= GUEST_QUERY_LIMIT, load, mark,
        markThrough: (id: string) => save({ read: [], readThrough: id }) };
}

const stamp = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' });
function NoticeObject({ notice }: { notice: Notice }) {
    const isProgram = notice.objectType === 'program';
    const title = displayText(notice.objectTitle, notice.objectId);
    if (title) {
        const path = isProgram ? programPath(notice.objectId) : '/app/competitions/' + encodeURIComponent(notice.objectId);
        return <RouteLink to={path}>{title}</RouteLink>;
    }
    return <span>{isProgram ? 'Программа' : 'Конкурсная группа'} сейчас недоступна</span>;
}

const facts = [
    ['rowCount', 'Число записей'], ['seats', 'Количество мест'], ['budgetSeats', 'Бюджетные места'],
    ['rank', 'Место'], ['score', 'Баллы'], ['consent', 'Конкурсное согласие'],
] as const;
const display = (value: string | number | boolean) => typeof value === 'boolean' ? value ? 'Да' : 'Нет' : value;
const sourceKinds = { archive: 'Архив', live: 'Опубликованный список', admissions: 'Документ о приёме' };

function NoticeCard({ notice, read, busy, onRead }: { notice: Notice; read: boolean; busy?: boolean; onRead?: () => void }) {
    const sourceUrl = publicSourceUrl(notice.provenance.url);
    return <Surface className="af-notice-card" title={eventLabels[notice.eventType]}>
        <div className="af-notice-meta"><time dateTime={notice.createdAt}>{stamp.format(new Date(notice.createdAt))}</time>
            {!read && <Pill>Непрочитано</Pill>}</div>
        <p><NoticeObject notice={notice} /></p>
        <p>{sourceKinds[notice.provenance.kind]}{sourceUrl && <> · <a href={sourceUrl} target="_blank" rel="noreferrer">Источник ↗</a></>}</p>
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
    for (const sub of accountObjects.data ?? []) known.set(sub.objectType + ':' + sub.objectId, displayText(sub.displayTitle, sub.objectId) || (sub.objectType === 'program' ? 'Программа недоступна' : 'Конкурсная группа недоступна'));
    for (const sub of guestObjects.data ?? []) known.set('competition_group:' + sub.group.id, displayText(sub.group.title, sub.group.id) || 'Конкурсная группа');
    const selected = filters.objectId ? filters.objectType + ':' + filters.objectId : '';
    if (selected && !known.has(selected)) known.set(selected, 'Выбранный объект недоступен');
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
            <option value="">Все события</option>{(owner.kind === 'account' ? publicTypes : eventTypes).map(type => <option value={type} key={type}>{eventLabels[type]}</option>)}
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
    const [clearing, setClearing] = useState(false);
    const submission = useSubmission();
    const params = encodeFilters(filters);
    if (cursorStack.length) params.set('before', cursorStack.at(-1)!);
    const accountList = useResource(feedPath + '?' + params, page, account ? owner.key : null);
    const guestList = useResource(guestFeedPath + '?' + params, guestPage, account ? null : owner.key, state.load);
    const resource = account ? accountList : guestList;
    const counter = useResource(feedPath + '/unread-count', unreadCount, account ? owner.key : null);
    useNotificationRefresh(owner, accountList.retry, counter.retry);
    const guestMarks = new Set(guestList.data?.readIds);
    const shown = resource.data?.items.filter(item => account || !filters.unread || !state.ids.has(item.id));
    const unread = account ? counter.loading ? undefined : counter.data : state.complete ? guestList.data?.unreadCount : undefined;
    const next = resource.data?.nextCursor;
    const cursorError = next && cursorStack.includes(next) ? new ApiError(502, 'Сервер вернул повторяющийся курсор.') : undefined;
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
        {account && counter.error ? <p role="alert">Не удалось загрузить счётчик. <button className={button} type="button" onClick={counter.retry}>Повторить</button></p>
            : !account && !state.complete ? <p>Точный счётчик недоступен. Отметьте всю историю прочитанной, чтобы восстановить счётчик.</p>
            : unread !== undefined && !resource.error ? <p>Всего непрочитанных <b>{unread}</b></p>
            : resource.loading || counter.loading ? <p role="status">Загружаем счётчик…</p> : null}
        <div className="af-notice-actions">
            <button type="button" className={button} disabled={submission.busy || resource.loading || (account ? !unread : !guestList.data?.latestId || unread === 0)} onClick={() => {
                if (account) change(readAll, 'Все уведомления отмечены прочитанными.', true);
                else if (guestList.data?.latestId) {
                    state.markThrough(guestList.data.latestId);
                    setCursors([]);
                }
            }}>Отметить все прочитанными</button>
            {account && <button type="button" className={button} disabled={submission.busy || resource.loading} onClick={() => setClearing(true)}>Очистить историю</button>}
        </div>
        {clearing && <div role="group" aria-label="Подтверждение очистки истории">
            <p>Удалить уведомления из вашей истории?</p>
            <button type="button" className={button} autoFocus onClick={() => setClearing(false)}>Отмена</button>
            <button type="button" className={button} onClick={() => { setClearing(false); change(clearHistory, 'История очищена.', true); }}>Подтвердить очистку</button>
        </div>}
        {submission.notices}
        <ResourceState {...resource} error={resource.error ?? cursorError} hasData={!!resource.data && !resource.error && !cursorError}>
            {resource.loading && !resource.data ? null : shown?.length ? <div className="af-notice-list">{shown.map(notice =>
                <NoticeCard key={notice.id} notice={notice} busy={submission.busy || resource.loading}
                    read={account ? notice.readAt !== null : state.ids.has(notice.id) || guestMarks.has(notice.id)}
                    onRead={() => {
                        if (account) change(signal => readOne(notice.id, signal), 'Уведомление прочитано.');
                        else state.mark(notice.id);
                    }} />)}</div>
                : <EmptyMessage title={next || cursorStack.length ? 'На этой странице уведомлений нет' : 'Уведомлений пока нет'}
                    description={next ? 'Можно проверить следующую страницу.' : 'По выбранным условиям событий нет.'} />}
            <div className="af-notice-actions">
                {cursorStack.length > 0 && <button type="button" className={button} disabled={resource.loading}
                    onClick={() => setCursors(items => items.slice(0, -1))}>Предыдущая страница</button>}
                {next && !cursorError && <button type="button" className={button} disabled={resource.loading || submission.busy} onClick={() =>
                    setCursors(items => [...items, next])}>Следующая страница</button>}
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
    const accountList = useResource(feedPath + '?limit=3', page, account ? owner.key : null);
    const guestList = useResource(guestFeedPath + '?limit=3', guestPage, account ? null : owner.key, state.load);
    const list = account ? accountList : guestList;
    const count = useResource(feedPath + '/unread-count', unreadCount, account ? owner.key : null);
    useNotificationRefresh(owner, accountList.retry, count.retry);
    const error = list.error ?? count.error;
    const unread = account ? count.data : state.complete ? guestList.data?.unreadCount : undefined;
    return <ResourceState error={error} loading={list.loading || count.loading} retry={() => { list.retry(); count.retry(); }}>
        {list.data && <>{unread !== undefined ? <p>Всего непрочитанных <b>{unread}</b></p> : !account && !state.complete && <p>Точный счётчик недоступен.</p>}
            {list.data.items.length ? <ul>{list.data.items.map(item =>
                <li key={item.id}><time dateTime={item.createdAt}>{stamp.format(new Date(item.createdAt))}</time> · {eventLabels[item.eventType]}</li>)}</ul>
                : <p>Уведомлений пока нет.</p>}</>}
    </ResourceState>;
}

export function NotificationSummary() {
    if (localDemo) return null;
    return <Surface title="Уведомления" className="af-notice-summary">
        <NotificationOwner summary>{owner => <Summary key={owner.kind + ':' + owner.key} owner={owner} />}</NotificationOwner>
        <Action to="/app/notifications" variant="outline">Центр уведомлений ↗</Action>
    </Surface>;
}
