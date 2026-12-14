import { useSyncExternalStore } from 'react';
import { favoriteLimit, isPublicProgramId } from './selection';

export const guestFavoritesKey = 'admitflow:guest-favorites:v1';
type GuestFavorites = { ids: string[]; warning?: string };
const unavailable = 'Хранилище браузера недоступно. Изменения могут исчезнуть после перезагрузки.';

export function decodeGuestFavorites(raw: string | null): GuestFavorites {
  if (raw === null) return { ids: [] };
  try {
    const value: unknown = JSON.parse(raw);
    if (!Array.isArray(value)) throw new Error();
    const ids = [...new Set(value.filter(isPublicProgramId))].slice(0, favoriteLimit);
    const warning = ids.length !== value.length ? 'Часть записей гостевого избранного не удалось прочитать.' : undefined;
    return { ids, warning };
  } catch {
    return { ids: [], warning: 'Не удалось прочитать гостевое избранное.' };
  }
}

function readGuestFavorites(fallback: string[] = []): GuestFavorites {
  try { return decodeGuestFavorites(window.localStorage.getItem(guestFavoritesKey)); }
  catch { return { ids: fallback, warning: unavailable }; }
}

let snapshot = readGuestFavorites();
let memoryOnly = false;
const listeners = new Set<() => void>();
function publish(value: GuestFavorites) {
  snapshot = value;
  for (const listener of listeners) listener();
}

window.addEventListener('storage', event => {
  if (event.key === guestFavoritesKey || event.key === null) {
    memoryOnly = false;
    publish(readGuestFavorites(snapshot.ids));
  }
});

export function changeGuestFavorites(update: (ids: string[]) => string[]) {
  const ids = update(memoryOnly ? snapshot.ids : readGuestFavorites(snapshot.ids).ids);
  try {
    if (ids.length) window.localStorage.setItem(guestFavoritesKey, JSON.stringify(ids));
    else window.localStorage.removeItem(guestFavoritesKey);
    memoryOnly = false;
    publish({ ids });
  } catch {
    memoryOnly = true;
    publish({ ids, warning: unavailable });
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useGuestFavorites() {
  return useSyncExternalStore(subscribe, () => snapshot);
}
