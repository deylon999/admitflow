import { useEffect, useRef, useState } from 'react';
import { accountInvalidated, ApiError } from '../../shared/api';
import { noContent } from '../../shared/authDto';
import { useResource } from '../../shared/resource';
import { Action, Surface } from '../../shared/UI';
import { changePreferences, preferencesPath, savedPreferences } from './discoveryApi';

export function SavedFilters({ owner, filters, apply, onSaved }: {
  owner: string; filters: URLSearchParams; apply: (next: URLSearchParams) => void; onSaved: () => void;
}) {
  const resource = useResource(preferencesPath, savedPreferences, owner);
  const [notice, setNotice] = useState<{ text: string; error: boolean }>();
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => {
    const cancel = () => { pending.current?.abort(); pending.current = null; };
    const reset = () => { cancel(); setBusy(false); setNotice(undefined); };
    window.addEventListener(accountInvalidated, reset);
    return () => { window.removeEventListener(accountInvalidated, reset); cancel(); };
  }, []);

  async function mutate(remove: boolean) {
    if (pending.current) return;
    if (!remove && resource.data?.canSave !== true) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setNotice(undefined);
    try {
      if (remove) await changePreferences('DELETE', noContent, filters, controller.signal);
      else await changePreferences('PUT', savedPreferences, filters, controller.signal);
      if (controller.signal.aborted) return;
      setNotice({ text: remove ? 'Сохранённые фильтры удалены.' : 'Фильтры сохранены.', error: false });
      resource.retry();
      onSaved();
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.code === 'consent_required') resource.retry();
      setNotice({ text: error instanceof Error ? error.message : 'Не удалось изменить фильтры.', error: true });
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  return <Surface title="Сохранённые фильтры" className="af-discovery-saved">
    {resource.loading && <p role="status">Загружаем настройки…</p>}
    {resource.error && <p role="alert">Настройки сейчас недоступны. <button type="button"
      className="af-action af-action--outline" onClick={resource.retry}>Повторить загрузку настроек</button></p>}
    {resource.data?.canSave === false && <p>Для сохранения нужно согласие на обработку персональных данных.
      {' '}<Action to="/app/profile" variant="outline">Открыть профиль ↗</Action></p>}
    <div className="af-favorites-actions">
      <button type="button" className="af-action af-action--outline"
        disabled={busy || resource.loading || !!resource.error || !resource.data?.canSave}
        onClick={() => void mutate(false)}>Сохранить фильтры</button>
      {resource.data?.filters && <>
        <button type="button" className="af-action af-action--outline" disabled={busy || resource.loading}
          onClick={() => apply(resource.data!.filters!)}>Применить сохранённые</button>
        <button type="button" className="af-action af-action--outline" disabled={busy || resource.loading}
          onClick={() => void mutate(true)}>Удалить сохранённые фильтры</button>
      </>}
    </div>
    {notice && <p role={notice.error ? 'alert' : 'status'}>{notice.text}</p>}
  </Surface>;
}
