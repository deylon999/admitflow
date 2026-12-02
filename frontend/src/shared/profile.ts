import { ApiError, request } from './api';
import { csrfToken, noContent } from './authDto';
import { accountProfile, type AccountProfile, type AccountProfileWrite } from './profileDto';

async function mutation<T>(path: string, method: 'PUT' | 'DELETE', decode: (value: unknown) => T,
    json: AccountProfileWrite | undefined, signal?: AbortSignal): Promise<T> {
    for (let attempt = 0; attempt < 2; attempt++) {
        signal?.throwIfAborted();
        const csrf = await request('auth/csrf', csrfToken, { signal, expectedStatus: 200 });
        signal?.throwIfAborted();
        try {
            return await request(path, decode, {
                method, json, signal, expectedStatus: method === 'DELETE' ? 204 : 200,
                headers: { 'X-CSRF-Token': csrf },
            });
        } catch (error) {
            // A stale pre-auth context can be rotated safely; never retry an ambiguous write.
            if (attempt === 0 && error instanceof ApiError && error.status === 403 && error.code === 'csrf_invalid') continue;
            throw error;
        }
    }
    throw new ApiError(403, 'Не удалось подтвердить безопасность запроса. Повторите действие.');
}

export function saveAccountProfile(profile: AccountProfileWrite, signal?: AbortSignal): Promise<AccountProfile> {
    return mutation('account/profile', 'PUT', accountProfile, profile, signal);
}

export function deleteAccountProfile(signal?: AbortSignal): Promise<null> {
    return mutation('account/profile', 'DELETE', noContent, undefined, signal);
}

export function deleteAccountExam(subject: string, signal?: AbortSignal): Promise<null> {
    return mutation(`account/profile/exams/${encodeURIComponent(subject)}`, 'DELETE', noContent, undefined, signal);
}
