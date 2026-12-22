import { programTitle, displayText } from '../../catalog/display';
import { useState } from 'react';
import { RouteLink } from '../../app/RouteLink';
import { program } from '../../catalog/decode';
import { programPath, SourceNote } from '../../catalog/parts';
import { useCatalog } from '../../catalog/state';
import type { CatalogProgram } from '../../catalog/types';
import { ApiError } from '../../shared/api';
import { ResourceState } from '../../shared/ResourceState';
import { Action, EmptyMessage, PageTitle, Surface } from '../../shared/UI';
import { useFavorites } from './FavoritesContext';

function FavoriteRow({ item, remove, busy }: { item: CatalogProgram | null; remove: () => void; busy?: boolean }) {
  return <Surface className="af-favorite-row">
    <div>{item ? <>
      <h3><RouteLink to={programPath(item.id)}>{programTitle(item)}</RouteLink></h3>
      <p>{displayText(item.universityName, item.universityId) || 'Вуз'} · {item.year}</p>
      <SourceNote source={item.provenance} />
    </> : <h3>Программа недоступна</h3>}</div>
    <button type="button" className="af-action af-action--outline" disabled={busy} onClick={remove}
      aria-label={item ? `Удалить из избранного: ${programTitle(item)}` : 'Удалить недоступную программу'}>Удалить</button>
  </Surface>;
}

function GuestFavoriteRow({ id, remove }: { id: string; remove: () => void }) {
  const resource = useCatalog(`programs/${encodeURIComponent(id)}`, program);
  if (resource.error instanceof ApiError && resource.error.status === 404) {
    return <FavoriteRow item={null} remove={remove} />;
  }
  return <ResourceState {...resource}>
    {resource.data && <FavoriteRow item={resource.data.provenance.kind === 'admissions' ? resource.data : null} remove={remove} />}
  </ResourceState>;
}

export function FavoriteRows({ preview = false }: { preview?: boolean }) {
  const favorites = useFavorites();
  const [offset, setOffset] = useState(0);
  if (!favorites) return null;
  const { status, ids, entries, loading, error, retry, busy, remove } = favorites;
  const size = preview ? 3 : 12;
  const start = Math.min(offset, Math.max(0, Math.floor((ids.length - 1) / size) * size));
  return <ResourceState loading={loading} error={error} retry={retry} hasData={status === 'guest' || entries !== undefined}>
    {!ids.length && <EmptyMessage title="В избранном пока ничего нет"
      description="Сохрани программы, чтобы вернуться к ним позже." action={<Action to="/programs">Каталог программ ↗</Action>} />}
    <div className="af-favorite-list">
      {status === 'account' ? entries?.slice(start, start + size).map(row =>
        <FavoriteRow key={row.programId} item={row.program} busy={busy} remove={() => remove?.(row.programId)} />)
        : ids.slice(start, start + size).map(id => <GuestFavoriteRow key={id} id={id} remove={() => remove?.(id)} />)}
    </div>
    {!preview && ids.length > size && <nav className="af-catalog-pagination" aria-label="Страницы избранного">
      <button type="button" className="af-action af-action--outline" disabled={!start} onClick={() => setOffset(start - size)}>Назад</button>
      <span>{start + 1}–{Math.min(start + size, ids.length)} из {ids.length}</span>
      <button type="button" className="af-action af-action--outline" disabled={start + size >= ids.length} onClick={() => setOffset(start + size)}>Далее</button>
    </nav>}
  </ResourceState>;
}

export function FavoritesPage() {
  const favorites = useFavorites();
  if (!favorites) return null;
  return <section className="af-favorites-page">
    <PageTitle title="Избранные программы" description={favorites.status === 'guest' ? 'Гостевой список хранится в этом браузере.' : undefined}
      action={<>
        {favorites.status === 'guest' && <Action to="/auth/login?next=%2Fapp%2Ffavorites" variant="outline">Войти в аккаунт ↗</Action>}
        <Action to="/app/compare" variant="outline">Сравнить программы ↗</Action>
        {favorites.ids.length > 0 && <button type="button" className="af-action af-action--outline"
          disabled={favorites.loading || favorites.busy} onClick={favorites.clear}>Очистить избранное</button>}
      </>} />
    {favorites.warning && <p role="status">{favorites.warning}</p>}
    {favorites.message && <p role="alert">{favorites.message}</p>}
    <FavoriteRows />
  </section>;
}
