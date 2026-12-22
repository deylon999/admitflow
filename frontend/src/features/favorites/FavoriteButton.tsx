import { Icon } from '../../components/Icons';
import { programTitle } from '../../catalog/display';
import { useEffect } from 'react';
import { enableAccount } from '../../shared/account';
import type { CatalogProgram } from '../../catalog/types';
import { useFavorites } from './FavoritesContext';
import { isPublicProgramId } from './selection';

export function FavoriteButton({ program }: { program: CatalogProgram }) {
  const favorites = useFavorites();
  const eligible = program.provenance.kind === 'admissions' && isPublicProgramId(program.programId) && isPublicProgramId(program.id);
  const hasProvider = favorites !== null;
  useEffect(() => {
    if (eligible && hasProvider) enableAccount(true);
  }, [eligible, hasProvider]);
  if (!favorites || !eligible) return null;
  const id = favorites.status === 'account' ? program.programId! : program.id;
  const saved = favorites.ids.includes(id);
  const label = saved ? 'В избранном' : 'В избранное';
  return <button type="button" className="af-action af-action--outline" aria-pressed={saved}
    aria-label={`${label}: ${programTitle(program)}`} title={favorites.error?.message ?? label}
    disabled={favorites.loading || favorites.busy || !!favorites.error || !favorites.toggle}
    onClick={() => favorites.toggle?.(program)}><Icon name="star" size={18} fill={saved ? 'currentColor' : 'none'} /><span>{label}</span></button>;
}

export function FavoriteFeedback() {
  const favorites = useFavorites();
  if (!favorites) return null;
  return <>
    {favorites.warning && <p role="status">{favorites.warning}</p>}
    {favorites.message && <p role="alert">{favorites.message}</p>}
    {favorites.error && <p role="alert">Избранное недоступно. <button type="button"
      className="af-action af-action--outline" onClick={favorites.retry}>Обновить избранное</button></p>}
  </>;
}
