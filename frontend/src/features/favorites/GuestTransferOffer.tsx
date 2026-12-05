import { useState } from 'react';
import { Surface } from '../../shared/UI';
import type { ImportOutcome } from './favoritesApi';

type Transfer = (ids: string[], finish: (result: ImportOutcome[]) => void) => void;

export function GuestTransferOffer({ owner, ids, busy, error, warning, transfer }: {
  owner: string | null;
  ids: string[];
  busy: boolean;
  error?: string;
  warning?: string;
  transfer: Transfer;
}) {
  const [attempt, setAttempt] = useState<{ owner: string; dismissed?: boolean; result?: ImportOutcome[] }>();
  const current = attempt?.owner === owner ? attempt : undefined;
  if (!owner || current?.dismissed || (!ids.length && !current?.result)) return null;

  const result = current?.result;
  const accepted = result?.filter(row => row.status === 'added' || row.status === 'already_saved').length ?? 0;
  const unavailable = result?.filter(row => row.status === 'unavailable').length ?? 0;
  const full = result?.filter(row => row.status === 'limit_reached').length ?? 0;
  return <Surface title={ids.length ? 'Перенести гостевое избранное?' : 'Гостевое избранное перенесено'} tone="soft">
    {ids.length > 0 && <p>В этом браузере сохранено {ids.length} программ. Перенос добавит доступные программы в избранное аккаунта.</p>}
    {result && <p role="status">Перенесено или уже сохранено: {accepted}. {unavailable > 0 && `Недоступно: ${unavailable}. `}
      {full > 0 && `Не поместилось в избранное: ${full}. `}
      {(unavailable > 0 || full > 0) && 'Остальные записи остались в гостевом списке.'}</p>}
    {current && error && <p role="alert">{error}</p>}
    {warning && <p role="status">{warning}</p>}
    <div className="af-favorites-actions">
      {ids.length > 0 && <button type="button" className="af-action af-action--primary" disabled={busy}
        onClick={() => {
          setAttempt({ owner, result });
          transfer([...ids], outcome => setAttempt({ owner, result: outcome }));
        }}>{busy ? 'Переносим…' : result ? 'Повторить перенос' : 'Перенести в аккаунт'}</button>}
      <button type="button" className="af-action af-action--outline" disabled={busy}
        onClick={() => setAttempt({ owner, dismissed: true })}>{ids.length ? 'Не сейчас' : 'Закрыть'}</button>
    </div>
  </Surface>;
}
