// H5P-Editor im Vollbild-Sheet (Stufe 5.2, Entscheidung: eigene Seite im iframe).
// Die Hülle (/h5p/shell/editor, H5P-Dienst über den App-Proxy) meldet per
// postMessage „bereit“ und „gespeichert: contentId“. Jedes Speichern legt einen
// neuen Inhalt an (ADR 0002).
import { useEffect, useRef, useState } from 'react';
import { BottomSheet } from './BottomSheet';

export interface H5PSaved {
  contentId: string;
  library: string;
  title: string;
}

interface Props {
  courseId: string;
  contentId?: string;
  onSaved: (saved: H5PSaved) => void;
  onClose: () => void;
}

type Phase = 'loading' | 'ready' | 'saving' | 'invalid' | 'error';

export function H5PSheet({ courseId, contentId, onSaved, onClose }: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [phase, setPhase] = useState<Phase>('loading');
  const [message, setMessage] = useState<string | null>(null);
  const src = `/h5p/shell/editor?course=${encodeURIComponent(courseId)}${contentId ? `&contentId=${encodeURIComponent(contentId)}` : ''}`;

  useEffect(() => {
    const onMessage = (ev: MessageEvent) => {
      if (ev.origin !== window.location.origin || ev.source !== frame.current?.contentWindow) return;
      const data = ev.data as { source?: string; type?: string; contentId?: string; library?: string; title?: string; message?: string };
      if (data?.source !== 'scormit-h5p') return;
      if (data.type === 'ready') setPhase('ready');
      else if (data.type === 'invalid') { setPhase('invalid'); setMessage('Bitte fülle im H5P-Editor die markierten Felder aus.'); }
      else if (data.type === 'error') { setPhase('error'); setMessage('Speichern fehlgeschlagen. Ist der Inhaltstyp freigegeben?'); }
      else if (data.type === 'saved' && data.contentId && data.library) {
        onSaved({ contentId: String(data.contentId), library: data.library, title: data.title || 'H5P-Inhalt' });
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [onSaved]);

  const save = () => {
    setMessage(null);
    setPhase('saving');
    frame.current?.contentWindow?.postMessage({ source: 'scormit-editor', type: 'save' }, window.location.origin);
  };

  return (
    <BottomSheet open full title={contentId ? 'H5P-Inhalt bearbeiten' : 'H5P-Inhalt anlegen'} onClose={onClose} testId="h5p-sheet"
                 footer={
                   <div className="d-flex align-items-center gap-2">
                     <span className="small flex-grow-1 text-body-secondary" role="status" aria-live="polite">
                       {phase === 'loading' && 'H5P-Editor lädt …'}
                       {phase === 'saving' && 'Speichert …'}
                       {message && <span className="text-danger">{message}</span>}
                     </span>
                     <button type="button" className="btn btn-outline-secondary" onClick={onClose}>Abbrechen</button>
                     <button type="button" className="btn btn-primary" disabled={phase === 'loading' || phase === 'saving'} onClick={save}>
                       Speichern
                     </button>
                   </div>
                 }>
      <iframe ref={frame} src={src} title="H5P-Editor" className="sc-h5p-frame" data-testid="h5p-frame" />
      <p className="small text-body-secondary mt-2 mb-0">
        Jedes Speichern legt eine neue Fassung an; ältere Kursversionen behalten ihre Fassung.
      </p>
    </BottomSheet>
  );
}
