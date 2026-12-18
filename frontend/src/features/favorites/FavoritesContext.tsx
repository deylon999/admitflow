import { createContext, use, useEffect, useRef, useState, type ReactNode } from 'react';
import type { CatalogProgram } from '../../catalog/types';
import { retryAccount } from '../../shared/account';
import { accountInvalidated, ApiError } from '../../shared/api';
import { useResource } from '../../shared/resource';
import { useAccount } from '../../shared/useAccount';
import { changeGuestFavorites, useGuestFavorites } from './guestFavorites';
import { clearFavorites, deleteFavorite, favoriteList, importGuestFavorites, setFavorite } from './favoritesApi';
import { GuestTransferOffer } from './GuestTransferOffer';
import { favoriteLimit } from './selection';

type AccountList = ReturnType<typeof favoriteList>['items'];
type Favorites = {
  status: 'guest' | 'account' | 'checking' | 'error';
  ids: string[];
  entries?: AccountList;
  loading: boolean;
  busy?: boolean;
  error?: Error;
  message?: string;
  warning?: string;
  retry: () => void;
  toggle?: (program: CatalogProgram) => void;
  remove?: (id: string) => void;
  clear?: () => void;
};
const Context = createContext<Favorites | null>(null);
export function useFavorites() { return use(Context); }

export function FavoritesProvider({ active, children }: { active: boolean; children: ReactNode }) {
  const account = useAccount();
  const owner = account.status === 'authenticated' ? account.session.account.id : null;
  const list = useResource('account/favorites', favoriteList, active ? owner : null);
  const guest = useGuestFavorites();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string>();
  const pending = useRef<AbortController | null>(null);

  useEffect(() => {
    const cancel = () => {
      pending.current?.abort();
      pending.current = null;
    };
    const reset = () => {
      cancel();
      setBusy(false);
      setMessage(undefined);
    };
    window.addEventListener(accountInvalidated, reset);
    return () => { window.removeEventListener(accountInvalidated, reset); cancel(); };
  }, []);

  function mutate<T>(operation: (signal: AbortSignal) => Promise<T>, finish?: (result: T) => void) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setMessage(undefined);
    void operation(controller.signal).then(result => {
      if (controller.signal.aborted) return;
      finish?.(result);
      list.retry();
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setMessage(error instanceof Error ? error.message : 'Не удалось обновить избранное.');
        // A lost response can arrive after commit. Reconcile with the server.
        list.retry();
      }
    }).finally(() => {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    });
  }

  function change(update: (ids: string[]) => string[]) {
    setMessage(undefined);
    try { changeGuestFavorites(update); }
    catch (error) {
      setMessage(error instanceof Error ? error.message : 'Не удалось обновить избранное.');
    }
  }

  let state: Favorites;
  if (owner) {
    const ids = list.data?.items.map(item => item.programId) ?? [];
    const remove = (programId: string) => mutate(signal => deleteFavorite(programId, signal));
    state = {
      status: 'account', ids, entries: list.data?.items, loading: list.loading, busy,
      error: list.error, message, retry: list.retry, remove, clear: () => mutate(clearFavorites),
      toggle: program => {
        if (program.programId && ids.includes(program.programId)) remove(program.programId);
        else mutate(signal => setFavorite(program.id, signal));
      },
    };
  } else if (account.status === 'anonymous' || (account.status === 'error'
      && account.error instanceof ApiError && account.error.code === 'auth_unavailable')) {
    state = {
      status: 'guest', ids: guest.ids, loading: false, warning: guest.warning, message, retry: retryAccount,
      toggle: program => change(ids => {
        if (ids.includes(program.id)) return ids.filter(id => id !== program.id);
        if (ids.length >= favoriteLimit) throw new Error('В избранном уже 100 программ.');
        return [...ids, program.id];
      }),
      remove: id => change(ids => ids.filter(saved => saved !== id)),
      clear: () => change(() => []),
    };
  } else {
    const error = account.status === 'error' ? account.error : undefined;
    state = { status: error ? 'error' : 'checking', ids: [], loading: !error, error, retry: retryAccount };
  }
  return <Context value={state}>
    <GuestTransferOffer owner={owner} ids={guest.ids} busy={busy} error={message} warning={guest.warning}
      transfer={(ids, finish) => mutate(signal => importGuestFavorites(ids, signal), result => {
        const accepted = new Set(result.filter(item => item.status === 'added' || item.status === 'already_saved').map(item => item.id));
        changeGuestFavorites(current => current.filter(id => !accepted.has(id)));
        finish(result);
      })} />
    {children}
  </Context>;
}
