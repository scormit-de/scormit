// Export (Stufe 3.4) und Vorschau (3.6) aus dem Editor.
import { useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api';
import { BottomSheet } from './BottomSheet';

type Format = 'scorm12' | 'scorm2004' | 'html';

interface Job {
  id: string;
  format: Format;
  status: 'queued' | 'running' | 'done' | 'failed';
  version: number;
  bytes: number | null;
  downloadUrl: string | null;
  error: string | null;
  expiresAt: string | null;
}

const FORMATS: { value: Format; label: string; hint: string }[] = [
  { value: 'scorm2004', label: 'SCORM 2004', hint: 'Empfohlen für HTML-Share.' },
  { value: 'scorm12', label: 'SCORM 1.2', hint: 'Für ältere Lernplattformen.' },
  { value: 'html', label: 'Offline-HTML', hint: 'Zum Öffnen per Doppelklick, ohne Lernplattform.' },
];

/** Vorschau in neuem Tab. Fenster sofort öffnen (Pop-up-Sperre), Adresse danach setzen. */
export async function openPreview(base: string, runtime: 'scorm12' | 'scorm2004' | 'none' = 'scorm2004'): Promise<string | null> {
  const win = window.open('about:blank', '_blank');
  try {
    const res = await api<{ url: string }>(`${base}/preview`, { body: { runtime } });
    if (win) {
      win.opener = null;
      win.location.href = res.url;
    }
    return res.url;
  } catch {
    win?.close();
    return null;
  }
}

interface ListedJob extends Job {
  createdAt: string | null;
  expired: boolean;
}

interface ExportList {
  htmlshare: { sent: boolean; pageId: number | null };
  items: ListedJob[];
}

const FORMAT_LABEL: Record<Format, string> = { scorm2004: 'SCORM 2004', scorm12: 'SCORM 1.2', html: 'Offline-HTML' };

interface Sent {
  pageId: number;
  pageVersion: number;
  created: boolean;
  manageUrl: string | null;
}

function SendToHtmlShare({ job }: { job: Job }) {
  const [link, setLink] = useState<{ configured: boolean; status: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<{ configured: boolean; status: string | null }>('/me/htmlshare').then(setLink).catch(() => setLink(null));
  }, []);
  if (!link?.configured || job.format === 'html') return null;
  if (link.status !== 'confirmed') {
    return (
      <p className="small text-body-secondary mt-2 mb-0">
        {link.status === 'pending'
          ? 'Direktes Senden an HTML-Share geht, sobald der HTML-Share-Admin deine Verbindung freigibt.'
          : 'Direktes Senden an HTML-Share: Bitte den Admin, dein Konto zu verbinden.'}
      </p>
    );
  }
  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      setSent(await api<Sent>(`/exports/${job.id}/htmlshare`, { method: 'POST' }));
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-2" data-testid="htmlshare-send">
      {!sent && (
        <button type="button" className="btn btn-outline-primary w-100" disabled={busy} onClick={send}>
          {busy ? <><span className="spinner-border spinner-border-sm" aria-hidden="true" /> Sendet …</> : <><i className="bi bi-send" aria-hidden="true" /> An HTML-Share senden</>}
        </button>
      )}
      {sent && (
        <div className="alert alert-success small mt-2 mb-0" role="status">
          {sent.created ? 'Neue Seite in HTML-Share angelegt' : `Neue Version ${sent.pageVersion} in HTML-Share`} (nicht öffentlich).
          Freigabe-Link und Modus stellst du dort ein.
          {sent.manageUrl && <> <a href={sent.manageUrl} target="_blank" rel="noopener noreferrer">In HTML-Share öffnen</a></>}
        </div>
      )}
      {error && <div className="alert alert-danger small mt-2 mb-0" role="alert">{error}</div>}
    </div>
  );
}

export function ExportSheet({ base, onClose, onProblems }: {
  base: string; onClose: () => void; onProblems: () => void;
}) {
  const [format, setFormat] = useState<Format>('scorm2004');
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [earlier, setEarlier] = useState<ExportList | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    // Zusatz: Scheitert die Liste, bleibt das Exportieren benutzbar.
    api<ExportList>(`${base}/exports`).then(setEarlier).catch(() => setEarlier(null));
  }, [base]);

  const poll = (id: string) => {
    timer.current = window.setTimeout(async () => {
      try {
        const next = await api<Job>(`/exports/${id}`);
        setJob(next);
        if (next.status === 'queued' || next.status === 'running') poll(id);
      } catch (e) {
        setError((e as ApiError).message);
      }
    }, 800);
  };

  const start = async () => {
    setError(null);
    setJob(null);
    try {
      const created = await api<Job>(`${base}/exports`, { body: { format } });
      setJob(created);
      poll(created.id);
    } catch (e) {
      const err = e as ApiError;
      setError(err.message);
      if (err.code === 'COURSE_INVALID') onProblems();
    }
  };

  const running = job && (job.status === 'queued' || job.status === 'running');

  return (
    <BottomSheet open title="Exportieren" onClose={onClose} testId="export-sheet">
      <fieldset className="mb-3">
        <legend className="form-label fs-6">Format</legend>
        {FORMATS.map((f) => (
          <div className="form-check mb-2" key={f.value}>
            <input className="form-check-input" type="radio" name="sc-format" id={`sc-format-${f.value}`}
                   checked={format === f.value} onChange={() => setFormat(f.value)} />
            <label className="form-check-label" htmlFor={`sc-format-${f.value}`}>
              {f.label} <span className="d-block small text-body-secondary">{f.hint}</span>
            </label>
          </div>
        ))}
      </fieldset>
      <p className="small text-body-secondary">
        Der Export speichert den jetzigen Stand als neue Version – außer du hast ihn gerade erst als Version gespeichert.
      </p>
      <button type="button" className="btn btn-primary w-100 mb-3" disabled={!!running} onClick={start}>
        {running ? <><span className="spinner-border spinner-border-sm" aria-hidden="true" /> Wird gebaut …</> : 'Export starten'}
      </button>
      {error && <div className="alert alert-danger small" role="alert">{error}</div>}
      {job?.status === 'done' && job.downloadUrl && (
        <div className="alert alert-success" role="status">
          <p className="mb-2">Version {job.version} ist fertig ({Math.round((job.bytes ?? 0) / 1024)} KB).</p>
          <a className="btn btn-success w-100" href={job.downloadUrl} download data-testid="export-download">
            <i className="bi bi-download" /> ZIP herunterladen
          </a>
          <p className="small mb-0 mt-2">Der Download bleibt 7 Tage verfügbar.</p>
          <SendToHtmlShare job={job} />
        </div>
      )}
      {job?.status === 'failed' && <div className="alert alert-danger small" role="alert">{job.error}</div>}
      {earlier && (earlier.items.length > 0 || earlier.htmlshare.sent) && (
        <section className="mt-3" data-testid="export-earlier">
          <h3 className="h6">Frühere Exporte</h3>
          {earlier.htmlshare.sent && (
            <p className="small text-body-secondary mb-2">
              <i className="bi bi-send-check" aria-hidden="true" /> Dieser Kurs wurde schon an HTML-Share gesendet. Erneutes Senden legt dort eine neue Version an.
            </p>
          )}
          <ul className="list-group">
            {earlier.items.map((j) => (
              <li key={j.id} className="list-group-item d-flex align-items-center gap-2" data-testid="export-earlier-row">
                <div className="flex-grow-1 small">
                  {FORMAT_LABEL[j.format]} · Version {j.version}
                  <span className="d-block text-body-secondary">
                    {j.createdAt ? new Date(j.createdAt).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' }) : ''}
                    {j.status === 'failed' && ' · fehlgeschlagen'}
                    {(j.status === 'queued' || j.status === 'running') && ' · wird gebaut'}
                    {j.status === 'done' && j.expired && ' · abgelaufen'}
                  </span>
                </div>
                {j.downloadUrl && (
                  <a className="btn btn-outline-secondary btn-sm flex-shrink-0" href={j.downloadUrl} download
                     aria-label={`${FORMAT_LABEL[j.format]}, Version ${j.version} herunterladen`}>
                    <i className="bi bi-download" aria-hidden="true" />
                  </a>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </BottomSheet>
  );
}
