import { useEffect, useRef, useState } from 'react';
import { invalid, request, sessionChanged, sessionExpired } from '../../shared/api';
import { accountProfile } from '../../shared/profileDto';
import { useAccount } from '../../shared/useAccount';
import { useResource } from '../../shared/resource';
import { ResourceState } from '../../shared/ResourceState';
import { EmptyMessage, PageTitle, Surface } from '../../shared/UI';
import { day } from '../competitions/format';
import { changeEvent, events } from './decode';

function RefreshNotifications({ refresh }: { refresh: () => void }) {
    const { data } = useResource('account/profile', accountProfile);
    const preference = data?.preferences.notifications ? data.preferences.notificationRefresh : 'manual';
    useEffect(() => {
        if (preference !== 'minute' && preference !== 'five_minutes') return;
        const timer = window.setInterval(() => {
            if (document.visibilityState === 'visible') refresh();
        }, preference === 'minute' ? 60_000 : 300_000);
        return () => window.clearInterval(timer);
    }, [preference, refresh]);
    return null;
}

export function LiveEvents() {
    const account = useAccount();
    const [cursors, setCursors] = useState<string[]>([]);
    const [unread, setUnread] = useState(false);
    const [kind, setKind] = useState('');
    const [pending, setPending] = useState(false);
    const [writeError, setWriteError] = useState('');
    const write = useRef<AbortController | null>(null);
    const cursor = cursors.at(-1);
    const query = new URLSearchParams();
    if (kind) query.set('kind', kind);
    if (cursor) query.set('before', cursor);
    if (unread) query.set('unread', 'true');
    const r = useResource(query.size ? `changes?${query}` : 'changes', events);

    useEffect(() => {
        const clear = () => {
            write.current?.abort();
            write.current = null;
            setPending(false);
            setWriteError('');
            setCursors([]);
        };
        window.addEventListener(sessionChanged, clear);
        window.addEventListener(sessionExpired, clear);
        return () => {
            write.current?.abort();
            window.removeEventListener(sessionChanged, clear);
            window.removeEventListener(sessionExpired, clear);
        };
    }, []);

    async function acknowledge(id: string) {
        if (write.current) return;
        const controller = new AbortController();
        write.current = controller;
        setPending(true);
        setWriteError('');
        try {
            await request(`changes/${encodeURIComponent(id)}/seen`, value => {
                const event = changeEvent(value);
                if (event.id !== id || !event.seenAt) invalid();
                return event;
            }, { method: 'POST', signal: controller.signal });
            r.retry();
        } catch {
            if (!controller.signal.aborted) setWriteError('Не удалось отметить уведомление. Повторите попытку.');
        } finally {
            if (write.current === controller) {
                write.current = null;
                if (!controller.signal.aborted) setPending(false);
            }
        }
    }

    return <>
        {account.status === 'authenticated' && <RefreshNotifications key={account.session.account.id} refresh={r.retry} />}
        <PageTitle kicker="API · СОБЫТИЯ" title="Изменения сохранённых списков"/>
        <label>Тип изменения <select value={kind} onChange={event => {
            setKind(event.target.value);
            setCursors([]);
        }}>
            <option value="">Все изменения</option>
            <option value="position">Позиция</option>
            <option value="seats">Число мест</option>
            <option value="consent">Согласие</option>
        </select></label>
        <label><input type="checkbox" checked={unread} onChange={event => {
                setUnread(event.target.checked);
                setCursors([]);
            }}/> Только непрочитанные</label>
        <ResourceState {...r} hasData={!!r.data}>{r.data && <>
            <p aria-live="polite">Непрочитанных: {r.data.unreadCount}</p>
            {writeError && <p role="alert">{writeError}</p>}
            {r.data.items.length ? r.data.items.map(event => <Surface key={event.id} title={event.title}>
                <time dateTime={event.createdAt}>{day(event.createdAt)}</time>
                {event.seenAt ? <p>Прочитано</p> : <button type="button" className="af-action af-action--outline"
                    disabled={pending || r.loading} onClick={() => void acknowledge(event.id)}>Отметить прочитанным</button>}
            </Surface>) : <EmptyMessage title={unread ? 'Непрочитанных изменений нет' : 'Изменений пока нет'}
                description={unread ? 'Вы можете посмотреть все изменения.' : 'Здесь появятся события по вашим подпискам.'}/>}
            <button type="button" className="af-action af-action--outline" disabled={!cursors.length || r.loading}
                onClick={() => setCursors(items => items.slice(0, -1))}>Назад</button>
            <button type="button" className="af-action af-action--outline" disabled={!r.data.nextCursor || r.loading}
                onClick={() => { if (r.data?.nextCursor) setCursors(items => [...items, r.data!.nextCursor!]); }}>Далее</button>
        </>}</ResourceState>
    </>;
}
