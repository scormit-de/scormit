// Video/Audio-Block (Stufe 9a). Beim Hochladen wählt die Lehrkraft „Original
// behalten“ oder „Umwandeln“; daneben steht, was das jeweils bedeutet.
import { useEffect, useId, useRef, useState } from 'react';
import { api, ApiError } from './api';
import { mediaUrl, uploadImage } from './ImageBlockEditor';
import { MathPreview } from './MathBlockEditor';
import type { MediaInfo } from './types';
import { validateBlock, type BlockProblem } from './validate';

export interface MediaTrack { media: string; lang: string; label: string; kind?: 'subtitles' | 'captions' }

export interface MediaData {
  kind: 'video' | 'audio';
  media?: string;
  title: string;
  poster?: string;
  tracks?: MediaTrack[];
  transcript?: string;
  caption?: string;
  credit?: string;
}

export interface MediaLimits { imageMaxMb: number; avMaxMb: number; av: boolean; convert: boolean }

export interface AVInfo extends MediaInfo {
  durationMs: number | null;
  kind?: 'video' | 'audio';
  playable?: boolean;
  estimatedBytes?: number | null;
  job?: { id: string; status: string; progress: number };
}

interface JobState { id: string; status: 'queued' | 'running' | 'done' | 'failed'; progress: number; error?: string | null; result?: AVInfo }

// Gleiche Schätzung wie app/services/av.py (Bit/s nach dem Umwandeln).
const EST_VIDEO_BPS = 1_600_000 + 128_000;
const EST_AUDIO_BPS = 128_000;

export function formatBytes(n: number): string {
  if (n >= 1024 * 1024 * 1024) return `${(n / 1024 / 1024 / 1024).toFixed(1).replace('.', ',')} GB`;
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(n >= 10 * 1024 * 1024 ? 0 : 1).replace('.', ',')} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

export function estimateConverted(kind: 'video' | 'audio', seconds: number): number {
  return Math.round(seconds * (kind === 'video' ? EST_VIDEO_BPS : EST_AUDIO_BPS) / 8);
}

export function formatDuration(seconds: number): string {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`;
}

export function cleanMedia(d: MediaData): Record<string, unknown> {
  const out: Record<string, unknown> = { kind: d.kind, title: d.title.trim() };
  if (d.media) out.media = d.media;
  if (d.kind === 'video' && d.poster) out.poster = d.poster;
  const tracks = (d.tracks ?? []).filter((t) => t.media && t.label.trim());
  if (d.kind === 'video' && tracks.length) out.tracks = tracks.map((t) => ({ ...t, label: t.label.trim() }));
  for (const key of ['transcript', 'caption', 'credit'] as const) {
    const v = (d[key] ?? '').trim();
    if (v) out[key] = v;
  }
  return out;
}

let limitsCache: Promise<MediaLimits> | null = null;
export function mediaLimits(): Promise<MediaLimits> {
  limitsCache ??= api<MediaLimits>('/media/limits').catch((e) => { limitsCache = null; throw e; });
  return limitsCache;
}

function csrf(): string {
  const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : '';
}

/** Hochladen mit Fortschritt (fetch kennt keinen Upload-Fortschritt). */
export function uploadAV(file: File, convert: boolean, onProgress: (share: number) => void): Promise<AVInfo> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append('file', file);
    form.append('convert', convert ? 'true' : 'false');
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/v1/media');
    xhr.setRequestHeader('X-CSRF-Token', csrf());
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.onerror = () => reject(new ApiError(0, 'OFFLINE', 'Keine Verbindung zum Server.'));
    xhr.onload = () => {
      let json: { data?: AVInfo; error?: { code?: string; message?: string; field?: string } } | null = null;
      try { json = JSON.parse(xhr.responseText); } catch { /* leer */ }
      if (xhr.status >= 200 && xhr.status < 300 && json?.data) resolve(json.data);
      else if (xhr.status === 413 && !json?.error) reject(new ApiError(413, 'MEDIA_TOO_LARGE', 'Die Datei ist zu groß für den Server.'));
      else reject(new ApiError(xhr.status, json?.error?.code ?? 'HTTP_ERROR', json?.error?.message ?? `Fehler ${xhr.status}`, json?.error?.field ?? null));
    };
    xhr.send(form);
  });
}

/** Dauer einer lokalen Datei, ohne sie hochzuladen (null, wenn der Browser sie nicht lesen kann). */
function localDuration(file: File, kind: 'video' | 'audio'): Promise<number | null> {
  return new Promise((resolve) => {
    const el = document.createElement(kind);
    const url = URL.createObjectURL(file);
    const done = (v: number | null) => { URL.revokeObjectURL(url); resolve(v); };
    el.preload = 'metadata';
    el.onloadedmetadata = () => done(Number.isFinite(el.duration) ? el.duration : null);
    el.onerror = () => done(null);
    setTimeout(() => done(null), 8000);
    el.src = url;
  });
}

function kindOf(file: File): 'video' | 'audio' {
  if (file.type.startsWith('audio/')) return 'audio';
  if (file.type.startsWith('video/')) return 'video';
  return /\.(mp3|m4a|ogg|oga|opus|wav)$/i.test(file.name) ? 'audio' : 'video';
}

/** Datei wählen → Wahl „Original“/„Umwandeln“ mit Erklärung → Hochladen. */
export function MediaUpload({ onUploaded, label }: { onUploaded: (info: AVInfo, kind: 'video' | 'audio') => void; label: string }) {
  const id = useId();
  const [limits, setLimits] = useState<MediaLimits | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [seconds, setSeconds] = useState<number | null>(null);
  const [convert, setConvert] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => { mediaLimits().then(setLimits).catch(() => setLimits(null)); }, []);

  const kind = file ? kindOf(file) : 'video';
  const tooBig = !!(file && limits && file.size > limits.avMaxMb * 1024 * 1024);
  const estimate = seconds ? estimateConverted(kind, seconds) : null;

  const choose = async (f: File | undefined) => {
    setError(null);
    if (!f) return;
    setFile(f);
    setSeconds(null);
    const dur = await localDuration(f, kindOf(f));
    setSeconds(dur);
    // Große Videos: Umwandeln vorschlagen, wenn es spürbar kleiner wird.
    const est = dur ? estimateConverted(kindOf(f), dur) : null;
    setConvert(!!(limits?.convert && est && f.size > est * 2 && f.size > 20 * 1024 * 1024));
  };

  const upload = async () => {
    if (!file) return;
    setProgress(0);
    setError(null);
    try {
      const info = await uploadAV(file, convert, setProgress);
      onUploaded(info, info.kind ?? kind);
      setFile(null);
      if (inputRef.current) inputRef.current.value = '';
    } catch (e) {
      const err = e as ApiError;
      setError(err.code === 'MEDIA_NOT_PLAYABLE' && limits?.convert
        ? 'Dieses Format spielen nicht alle Browser ab. Wähle „Umwandeln“ und lade noch einmal hoch.'
        : err.message);
      if (err.code === 'MEDIA_NOT_PLAYABLE' && limits?.convert) setConvert(true);
    } finally {
      setProgress(null);
    }
  };

  if (limits && !limits.av) {
    return <p className="text-body-secondary small">Video und Audio sind auf diesem Server nicht eingerichtet.</p>;
  }

  return (
    <div className="sc-media-upload">
      <label className="btn btn-outline-primary w-100" htmlFor={`${id}-file`}>
        <i className="bi bi-upload" aria-hidden="true" /> {label}
      </label>
      <input ref={inputRef} id={`${id}-file`} className="visually-hidden" type="file" data-testid="media-file"
             accept="video/mp4,video/webm,video/quicktime,audio/mpeg,audio/mp4,audio/x-m4a,audio/ogg,.mp4,.m4v,.mov,.webm,.mp3,.m4a,.ogg,.opus"
             disabled={progress !== null} onChange={(e) => void choose(e.target.files?.[0])} />
      {limits && <div className="form-text">Höchstens {limits.avMaxMb} MB je Datei.</div>}

      {file && (
        <div className="border rounded p-2 mt-2" data-testid="media-choice">
          <p className="small mb-2">
            <strong>{file.name}</strong>: {formatBytes(file.size)}{seconds ? `, ${formatDuration(seconds)}` : ''}
          </p>
          {tooBig && (
            <div className="alert alert-warning small py-2" role="alert">
              Die Datei ist größer als {limits!.avMaxMb} MB. Kürze das Video am Handy oder wähle eine kleinere Auflösung.
            </div>
          )}
          <fieldset className="mb-2">
            <legend className="form-label fs-6">Wie soll die Datei in den Kurs?</legend>
            <div className="form-check mb-2">
              <input className="form-check-input" type="radio" id={`${id}-keep`} name={`${id}-mode`} checked={!convert}
                     onChange={() => setConvert(false)} />
              <label className="form-check-label" htmlFor={`${id}-keep`}>
                <strong>Original behalten</strong>
                <span className="d-block small text-body-secondary">
                  Sofort fertig, beste Qualität, Größe bleibt {formatBytes(file.size)}. Große Dateien machen das
                  SCORM-Paket groß; es lädt dann bei der Klasse langsam, besonders im WLAN der Schule.
                  Geht nur, wenn das Format überall abspielbar ist.
                </span>
              </label>
            </div>
            <div className="form-check">
              <input className="form-check-input" type="radio" id={`${id}-convert`} name={`${id}-mode`} checked={convert}
                     disabled={!limits?.convert} onChange={() => setConvert(true)} />
              <label className="form-check-label" htmlFor={`${id}-convert`}>
                <strong>Umwandeln</strong>
                <span className="d-block small text-body-secondary">
                  {limits?.convert
                    ? <>Der Server rechnet die Datei um: dauert einige Minuten, danach meist 3- bis 10-mal kleiner
                      {estimate ? <> (etwa {formatBytes(Math.min(estimate, file.size))})</> : null} und auf allen Geräten
                      abspielbar. {kind === 'video' ? 'Etwas weniger scharf (höchstens 1280 Pixel breit). ' : ''}
                      Du kannst sofort weiterarbeiten; bis dahin spielt das Original.</>
                    : 'Auf diesem Server abgeschaltet.'}
                </span>
              </label>
            </div>
          </fieldset>
          {progress !== null ? (
            <div className="progress" role="progressbar" aria-label="Hochladen" aria-valuemin={0} aria-valuemax={100}
                 aria-valuenow={Math.round(progress * 100)}>
              <div className="progress-bar" style={{ width: `${Math.round(progress * 100)}%` }} />
            </div>
          ) : (
            <button type="button" className="btn btn-primary w-100" disabled={tooBig} onClick={() => void upload()}>
              Hochladen
            </button>
          )}
        </div>
      )}
      {error && <div className="text-danger small mt-1" role="alert">{error}</div>}
    </div>
  );
}

/** Stand des Umwandelns abfragen, solange es läuft. */
export function useJob(jobId: string | undefined): JobState | null {
  const [job, setJob] = useState<JobState | null>(null);
  useEffect(() => {
    if (!jobId) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const j = await api<JobState>(`/media/jobs/${jobId}`);
        if (!alive) return;
        setJob(j);
        if (j.status === 'queued' || j.status === 'running') timer = setTimeout(poll, 3000);
      } catch {
        if (alive) timer = setTimeout(poll, 10000);
      }
    };
    void poll();
    return () => { alive = false; clearTimeout(timer); };
  }, [jobId]);
  return job;
}

export function JobStatus({ jobId }: { jobId: string }) {
  const job = useJob(jobId);
  if (!job) return null;
  if (job.status === 'done') {
    return (
      <div className="alert alert-success small py-2" role="status">
        Umgewandelt{job.result ? `: jetzt ${formatBytes(job.result.bytes)}` : ''}. Der Kurs nutzt automatisch die neue Datei.
      </div>
    );
  }
  if (job.status === 'failed') {
    return <div className="alert alert-warning small py-2" role="status">{job.error ?? 'Das Umwandeln hat nicht geklappt.'} Das Original bleibt im Kurs.</div>;
  }
  return (
    <div className="small mb-2" role="status" data-testid="media-job">
      {job.status === 'queued' ? 'Wartet aufs Umwandeln …' : `Wird umgewandelt … ${job.progress} %`}
      <div className="progress mt-1" aria-hidden="true"><div className="progress-bar progress-bar-striped progress-bar-animated" style={{ width: `${Math.max(5, job.progress)}%` }} /></div>
    </div>
  );
}

const LANGS: [string, string][] = [['de', 'Deutsch'], ['en', 'Englisch'], ['fr', 'Französisch'], ['es', 'Spanisch'],
  ['tr', 'Türkisch'], ['uk', 'Ukrainisch'], ['ar', 'Arabisch'], ['ru', 'Russisch'], ['pl', 'Polnisch']];

export function MediaBlockEditor({ initial, readOnly, onChange, jobId: initialJob }: {
  initial: MediaData; readOnly: boolean; onChange: (data: Record<string, unknown>) => void; jobId?: string;
}) {
  const id = useId();
  const [data, setData] = useState<MediaData>(initial);
  const [problems, setProblems] = useState<BlockProblem[]>([]);
  const [jobId, setJobId] = useState<string | undefined>(initialJob);
  const [busy, setBusy] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);

  const update = (patch: Partial<MediaData>) => {
    const next = { ...data, ...patch };
    setData(next);
    const clean = cleanMedia(next);
    const found = validateBlock('media', clean);
    setProblems(found);
    if (!found.length) onChange(clean);
  };

  const uploadSmall = async (file: File | undefined, apply: (info: MediaInfo) => void) => {
    if (!file) return;
    setBusy(true);
    setFileError(null);
    try {
      apply(await uploadImage(file));
    } catch (e) {
      setFileError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const tracks = data.tracks ?? [];
  const src = mediaUrl(data.media);

  return (
    <div className="sc-media-editor">
      <div className="mb-3">
        {src && (data.kind === 'video'
          ? <video className="w-100 rounded bg-black" controls preload="metadata" playsInline src={src} poster={mediaUrl(data.poster)} aria-label={data.title} />
          : <audio className="w-100" controls preload="metadata" src={src} aria-label={data.title} />)}
      </div>
      {jobId && <JobStatus jobId={jobId} />}
      {!readOnly && (
        <div className="mb-3">
          <MediaUpload label={data.media ? 'Andere Datei wählen' : 'Video oder Audio wählen'}
                       onUploaded={(info, kind) => { setJobId(info.job?.id); update({ media: info.ref, kind }); }} />
        </div>
      )}

      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-title`}>Titel <span className="text-danger">*</span></label>
        <input id={`${id}-title`} className="form-control" maxLength={200} value={data.title} readOnly={readOnly}
               placeholder={data.kind === 'video' ? 'z. B. Versuch: Wasser kocht' : 'z. B. Hörtext Lektion 3'}
               onChange={(e) => update({ title: e.target.value })} />
      </div>

      {data.kind === 'video' && (
        <>
          <fieldset className="mb-3">
            <legend className="form-label fs-6">Untertitel (WebVTT)</legend>
            {tracks.map((t, i) => (
              <div key={t.media} className="d-flex flex-wrap gap-2 align-items-end mb-2">
                <div className="flex-grow-1">
                  <label className="form-label small" htmlFor={`${id}-tl-${i}`}>Bezeichnung</label>
                  <input id={`${id}-tl-${i}`} className="form-control form-control-sm" value={t.label} maxLength={60} readOnly={readOnly}
                         onChange={(e) => update({ tracks: tracks.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)) })} />
                </div>
                <div>
                  <label className="form-label small" htmlFor={`${id}-tg-${i}`}>Sprache</label>
                  <select id={`${id}-tg-${i}`} className="form-select form-select-sm" value={t.lang} disabled={readOnly}
                          onChange={(e) => update({ tracks: tracks.map((x, j) => (j === i ? { ...x, lang: e.target.value } : x)) })}>
                    {LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </div>
                <div className="form-check">
                  <input className="form-check-input" type="checkbox" id={`${id}-tc-${i}`} checked={t.kind === 'captions'} disabled={readOnly}
                         onChange={(e) => update({ tracks: tracks.map((x, j) => (j === i ? { ...x, kind: e.target.checked ? 'captions' : 'subtitles' } : x)) })} />
                  <label className="form-check-label small" htmlFor={`${id}-tc-${i}`}>mit Geräuschen</label>
                </div>
                {!readOnly && (
                  <button type="button" className="btn btn-sm btn-outline-danger" aria-label={`Untertitel ${t.label} entfernen`}
                          onClick={() => update({ tracks: tracks.filter((_, j) => j !== i) })}>
                    <i className="bi bi-trash" aria-hidden="true" />
                  </button>
                )}
              </div>
            ))}
            {!readOnly && tracks.length < 10 && (
              <>
                <label className="btn btn-sm btn-outline-secondary" htmlFor={`${id}-vtt`}>
                  <i className="bi bi-badge-cc" aria-hidden="true" /> Untertitel-Datei (.vtt) hinzufügen
                </label>
                <input id={`${id}-vtt`} className="visually-hidden" type="file" accept=".vtt,text/vtt" disabled={busy} data-testid="vtt-file"
                       onChange={(e) => void uploadSmall(e.target.files?.[0], (info) =>
                         update({ tracks: [...tracks, { media: info.ref, lang: 'de', label: tracks.length ? `Untertitel ${tracks.length + 1}` : 'Deutsch', kind: 'subtitles' }] }))} />
              </>
            )}
          </fieldset>

          <div className="mb-3">
            <span className="form-label d-block">Vorschaubild (optional)</span>
            {data.poster && <img className="sc-thumb me-2" src={mediaUrl(data.poster)} alt="" />}
            {!readOnly && (
              <>
                <label className="btn btn-sm btn-outline-secondary" htmlFor={`${id}-poster`}>
                  <i className="bi bi-image" aria-hidden="true" /> {data.poster ? 'Anderes Bild' : 'Bild wählen'}
                </label>
                <input id={`${id}-poster`} className="visually-hidden" type="file" accept="image/png,image/jpeg,image/webp" disabled={busy}
                       onChange={(e) => void uploadSmall(e.target.files?.[0], (info) => update({ poster: info.ref }))} />
                {data.poster && (
                  <button type="button" className="btn btn-sm btn-link" onClick={() => update({ poster: undefined })}>Entfernen</button>
                )}
              </>
            )}
          </div>
        </>
      )}

      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-transcript`}>Transkript</label>
        <textarea id={`${id}-transcript`} className="form-control" rows={4} maxLength={50000} value={data.transcript ?? ''} readOnly={readOnly}
                  aria-describedby={`${id}-transcript-help`} onChange={(e) => update({ transcript: e.target.value })} />
        <div id={`${id}-transcript-help`} className="form-text">
          Was gesagt wird (und wichtige Geräusche). Hilft Gehörlosen und allen ohne Kopfhörer. Leerzeile = neuer Absatz.
        </div>
        <MathPreview text={data.transcript} />
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-caption`}>Bildunterschrift</label>
        <input id={`${id}-caption`} className="form-control" maxLength={500} value={data.caption ?? ''} readOnly={readOnly}
               onChange={(e) => update({ caption: e.target.value })} />
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-credit`}>Nachweis / Lizenz</label>
        <input id={`${id}-credit`} className="form-control" maxLength={300} value={data.credit ?? ''} readOnly={readOnly}
               onChange={(e) => update({ credit: e.target.value })} />
      </div>
      {fileError && <div className="text-danger small" role="alert">{fileError}</div>}
      {problems.map((p) => <div key={p.path + p.message} className="text-danger small" role="alert">{p.message}</div>)}
    </div>
  );
}
