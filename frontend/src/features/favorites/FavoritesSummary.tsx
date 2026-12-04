import { Action, Surface } from '../../shared/UI';
import { FavoriteRows } from './FavoritesPage';

export function FavoritesSummary() {
  return <Surface title="Избранные программы" className="af-favorites-summary">
    <FavoriteRows preview />
    <div className="af-favorites-actions">
      <Action to="/app/favorites" variant="outline">Открыть избранное ↗</Action>
      <Action to="/app/compare" variant="outline">Сравнить программы ↗</Action>
    </div>
  </Surface>;
}
