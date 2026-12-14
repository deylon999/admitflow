import { date } from '../../shared/api';
import { eventTypes, objectTypes, publicId } from './notificationApi';

export function decodeFilters(search: string) {
    const params = new URLSearchParams(search);
    const getDate = (key: string) => {
        const value = params.get(key) ?? '';
        if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000')) return '';
        try { return date(value); } catch { return ''; }
    };
    const eventType = eventTypes.find(value => value === params.get('eventType')) ?? '';
    const objectType = objectTypes.find(value => value === params.get('objectType')) ?? '';
    const objectId = params.get('objectId') ?? '';
    return { eventType, objectType, objectId: objectType && publicId.test(objectId) ? objectId : '',
        createdFrom: getDate('createdFrom'), createdThrough: getDate('createdThrough'), unread: params.get('unread') === '1' };
}
export type Filters = ReturnType<typeof decodeFilters>;
export function encodeFilters(filters: Filters) {
    const { unread, ...fields } = filters;
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(fields)) if (value) params.set(key, value);
    if (unread) params.set('unread', '1');
    return params;
}
