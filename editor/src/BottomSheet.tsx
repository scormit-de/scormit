// Bottom-Sheet auf dem Handy, mittiges Fenster ab 768 px.
// Natives <dialog>: Fokus bleibt im Sheet, Escape schließt, Hintergrund ist inert.
import { useEffect, useRef, type ReactNode } from 'react';

interface Props {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  full?: boolean;
  testId?: string;
}

export function BottomSheet({ open, title, onClose, children, footer, full, testId }: Props) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      if (typeof d.showModal === 'function') d.showModal();
      else d.setAttribute('open', '');
    } else if (!open && d.open) {
      d.close();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      className={`sc-sheet${full ? ' sc-sheet-full' : ''}`}
      aria-label={title}
      data-testid={testId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      {open && (
        <div className="sc-sheet-body">
          <div className="sc-sheet-grip" aria-hidden="true" />
          <div className="d-flex align-items-center gap-2 px-3 pt-1 pb-2 border-bottom">
            <h2 className="h6 mb-0 flex-grow-1 text-truncate">{title}</h2>
            <button type="button" className="btn btn-link text-body p-2" aria-label="Schließen" onClick={onClose}>
              <i className="bi bi-x-lg" />
            </button>
          </div>
          <div className="sc-sheet-content px-3 py-3">{children}</div>
          {footer && <div className="sc-sheet-footer px-3 py-2 border-top">{footer}</div>}
        </div>
      )}
    </dialog>
  );
}
