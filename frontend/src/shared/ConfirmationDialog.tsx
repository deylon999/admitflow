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

  function dismiss() {
    dialog.current?.close();
    // Update the owner in this event, before the next trigger interaction.
    onClose();
  }

  return <dialog ref={dialog} className="af-modal" aria-labelledby={titleId} aria-describedby={descriptionId}
    onCancel={event => { event.preventDefault(); dismiss(); }}>
    <h2 id={titleId}>{title}</h2>
    <p id={descriptionId}>{description}</p>
    <div>
      <button type="button" onClick={dismiss}>Отмена</button>
      <button type="button" onClick={() => { dismiss(); onConfirm?.(); }}>{confirmLabel}</button>
    </div>
  </dialog>;
}
