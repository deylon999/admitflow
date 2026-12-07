import { ApiError, array, bool, checksum, count, date, invalid, nullable, object, oneOf, request, text, url } from '../../shared/api';
import { csrfToken, noContent } from '../../shared/authDto';

export const publicTypes = ['snapshot_added', 'seats_changed', 'source_error'] as const;
export const eventTypes = [...publicTypes, 'rank_changed', 'score_changed', 'consent_changed'] as const;
export const objectTypes = ['program', 'competition_group'] as const;
export const frequencies = ['off', 'instant', 'daily'] as const;
export const eventLabels: Record<typeof eventTypes[number], string> = {
    snapshot_added: 'Опубликованы конкурсные данные', seats_changed: 'Изменилось количество мест',
    source_error: 'Источник не удалось проверить', rank_changed: 'Изменилось место',
    score_changed: 'Изменились баллы', consent_changed: 'Изменилось конкурсное согласие',
};
export const publicId = /^[A-Za-z0-9_-]{1,80}$/;
export const stableId = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const checkId = (value: unknown) => publicId.test(text(value)) ? text(value) : invalid();
export const eventId = (value: unknown) => stableId.test(text(value)) ? text(value) : invalid();

function facts(value: unknown) {
    const row = object(value);
    function numeric(key: string) { return row[key] === undefined ? undefined : count(row[key]); }
    const score = row.score === undefined ? undefined : text(row.score);
    if (score !== undefined && !/^\d+(?:\.\d+)?$/.test(score)) invalid();
    return { rowCount: numeric('rowCount'), seats: numeric('seats'), budgetSeats: numeric('budgetSeats'),
        rank: numeric('rank'), score, consent: row.consent === undefined ? undefined : bool(row.consent),
        errorCode: row.errorCode === undefined ? undefined : checkId(row.errorCode),
        title: row.title === undefined ? undefined : text(row.title) };
}
export function event(value: unknown) {
    const v = object(value), p = object(v.provenance);
    return { id: eventId(v.id), eventType: oneOf(v.eventType, eventTypes), objectType: oneOf(v.objectType, objectTypes),
        objectId: checkId(v.objectId), objectTitle: nullable(v.objectTitle ?? null, text), createdAt: date(v.createdAt), readAt: nullable(v.readAt, date),
        source: checkId(v.source), before: facts(v.before), after: facts(v.after),
        provenance: { kind: oneOf(p.kind, ['archive', 'live', 'admissions']), url: nullable(p.url, url),
            checkedAt: date(p.checkedAt), sha256: nullable(p.sha256, checksum) } };
}
export type Notice = ReturnType<typeof event>;
export function page(value: unknown) {
    const v = object(value);
    return { items: array(v.items, event), nextCursor: nullable(v.nextCursor, eventId) };
}
export type NoticePage = ReturnType<typeof page>;
export const unreadCount = (value: unknown) => count(object(value).unreadCount);
export const guestSession = (value: unknown) => checksum(object(value).draftScope);
export const preferencesPath = 'account/notification-preferences';
export const feedPath = 'account/notifications';
export const subscriptionsPath = 'account/notification-subscriptions';
export function preferences(value: unknown) {
    const v = object(value);
    return { inApp: bool(v.inApp), eventTypes: array(v.eventTypes, value => oneOf(value, publicTypes)),
        emailEnabled: bool(v.emailEnabled), frequency: oneOf(v.frequency, frequencies),
        notificationConsent: bool(v.notificationConsent), smtpConfigured: bool(v.smtpConfigured), supportsWeekly: bool(v.supportsWeekly) };
}
export type Preferences = ReturnType<typeof preferences>;
export type PreferenceForm = Pick<Preferences, 'inApp' | 'eventTypes' | 'emailEnabled' | 'frequency'>;
export function subscriptions(value: unknown) {
    return array(value, entry => {
        const v = object(entry);
        return { id: checkId(v.id), displayTitle: nullable(v.displayTitle ?? null, text), objectId: checkId(v.objectId), objectType: oneOf(v.objectType, objectTypes),
            eventTypes: array(v.eventTypes, item => oneOf(item, publicTypes)) };
    });
}
export type NotificationSubscription = ReturnType<typeof subscriptions>[number];
type SubscriptionForm = Pick<NotificationSubscription, 'objectId' | 'objectType' | 'eventTypes'>;
type Payload = PreferenceForm | SubscriptionForm;

async function write<T>(path: string, method: 'PUT' | 'POST' | 'DELETE', decode: (value: unknown) => T,
    expectedStatus: number, signal: AbortSignal, json?: Payload) {
    for (let attempt = 0; attempt < 2; attempt++) {
        signal.throwIfAborted();
        const token = await request('auth/csrf', csrfToken, { signal, expectedStatus: 200 });
        try {
            return await request(path, decode, { method, json, headers: { 'X-CSRF-Token': token }, signal, expectedStatus });
        } catch (error) {
            if (attempt === 0 && error instanceof ApiError && error.status === 403 && error.code === 'csrf_invalid') continue;
            throw error;
        }
    }
    throw new ApiError(403);
}
export const readOne = (id: string, signal: AbortSignal) => write(feedPath + '/' + encodeURIComponent(id) + '/read', 'POST', noContent, 204, signal);
export const readAll = (signal: AbortSignal) => write(feedPath + '/read-all', 'POST', noContent, 204, signal);
export const clearHistory = (signal: AbortSignal) => write(feedPath, 'DELETE', noContent, 204, signal);
export const savePreferences = (form: PreferenceForm, signal: AbortSignal) => write(preferencesPath, 'PUT', preferences, 200, signal, form);
export const resetPreferences = (signal: AbortSignal) => write(preferencesPath, 'DELETE', preferences, 200, signal);
export const subscribe = (form: SubscriptionForm, signal: AbortSignal) => write(subscriptionsPath, 'POST', v => subscriptions([v])[0], 200, signal, form);
export const unsubscribe = (id: string, signal: AbortSignal) => write(subscriptionsPath + '?id=' + encodeURIComponent(id), 'DELETE', noContent, 204, signal);

export const GUEST_QUERY_LIMIT = 1000;
export type GuestRead = { read: string[]; readThrough: string | null };
export const guestFeedPath = 'notifications/query';
export function guestPage(value: unknown) {
    const v = object(value);
    return { ...page(value), unreadCount: unreadCount(v), latestId: nullable(v.latestId, eventId), readIds: array(v.readIds, eventId) };
}
export function queryGuestPage<T>(path: string, decode: (value: unknown) => T, signal: AbortSignal, state: GuestRead) {
    return request(path, decode, {
        method: 'POST', signal, json: { readIds: state.read.slice(0, GUEST_QUERY_LIMIT), readThrough: state.readThrough },
    });
}
