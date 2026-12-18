import { useCallback, useEffect, useState } from 'react';
import { accountChanged, accountInvalidated, apiScope, ApiError, request, sessionBound, sessionChanged, sessionExpired, type Decoder } from './api';
type State<T> = {
    key: string;
    data?: T;
    error?: Error;
    loading: boolean;
};
type Loader<T> = (path: string, decode: Decoder<T>, signal: AbortSignal) => Promise<T>;
function loadResource<T>(path: string, decode: Decoder<T>, signal: AbortSignal) {
    return request(path, decode, { signal });
}
export function useResource<T>(path: string, decode: Decoder<T>, ownerKey?: string | null, load: Loader<T> = loadResource) {
    const key = ownerKey ? path + '\0' + ownerKey : path;
    const [attempt, setAttempt] = useState(0);
    const [state, setState] = useState<State<T>>({ key, loading: true });
    useEffect(() => {
        if (ownerKey === null) {
            setState({ key, loading: false });
            return;
        }
        let active = true;
        const controller = new AbortController();
        const changed = () => {
            if (!sessionBound(path)) return;
            active = false;
            controller.abort();
            setState({ key, loading: true });
            setAttempt(n => n + 1);
        };
        const expired = () => {
            if (!sessionBound(path)) return;
            active = false;
            controller.abort();
            setState({ key, loading: false, error: new ApiError(401) });
        };
        const accountReset = () => {
            if (apiScope(path) !== 'account') return;
            active = false;
            controller.abort();
            setState({ key, loading: false, error: new ApiError(401, 'Состояние аккаунта изменилось.', false) });
        };
        const accountReady = () => {
            if (apiScope(path) === 'account') setAttempt(n => n + 1);
        };
        window.addEventListener(accountInvalidated, accountReset);
        window.addEventListener(accountChanged, accountReady);
        window.addEventListener(sessionChanged, changed);
        window.addEventListener(sessionExpired, expired);
        setState(old => ({ key, data: old.key === key ? old.data : undefined, loading: true }));
        load(path, decode, controller.signal).then(data => {
            if (active)
                setState({ key, data, loading: false });
        }, error => {
            if (active)
                setState(old => ({ key, data: old.key === key && !(error instanceof ApiError && [401, 403, 404, 410].includes(error.status)) ? old.data : undefined, error, loading: false }));
        });
        return () => {
            active = false;
            controller.abort();
            window.removeEventListener(accountInvalidated, accountReset);
            window.removeEventListener(accountChanged, accountReady);
            window.removeEventListener(sessionChanged, changed);
            window.removeEventListener(sessionExpired, expired);
        };
    }, [path, key, decode, attempt, ownerKey, load]);
    const retry = useCallback(() => setAttempt(n => n + 1), []);
    return { ...(ownerKey !== null && state.key === key ? state : { key, loading: ownerKey !== null }), retry };
}
