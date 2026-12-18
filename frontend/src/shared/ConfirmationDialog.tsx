import { useEffect, useId, useRef } from 'react';

export function ConfirmationDialog({ title, description, confirmLabel, onClose, onConfirm }: {
  title: string;
  description: string;
  confirmLabel: string;
  onClose: () => void;
  onConfirm?: () => void;
}) {
  const titleId = useId();
  const descriptionId = useId();
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => { dialog.current?.showModal(); }, []);

  return <dialog ref={dialog} className="af-modal" aria-labelledby={titleId} aria-describedby={descriptionId} onClose={onClose}>
    <h2 id={titleId}>{title}</h2>
    <p id={descriptionId}>{description}</p>
    <div>
      <button type="button" onClick={() => dialog.current?.close()}>Отмена</button>
      <button type="button" onClick={() => { dialog.current?.close(); onConfirm?.(); }}>{confirmLabel}</button>
    </div>
  </dialog>;
}
