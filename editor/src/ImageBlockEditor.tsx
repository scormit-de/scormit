// Bildblock: Hochladen (auch direkt mit der Kamera), Alternativtext Pflicht,
// außer das Bild ist ausdrücklich dekorativ (WCAG 2.1, 1.1.1).
import { useId, useRef, useState } from 'react';
import { api, ApiError } from './api';
import type { MediaInfo } from './types';
import { validateBlock, type BlockProblem } from './validate';

export interface ImageData {
  media?: string;
  decorative: boolean;
  alt?: string;
  caption?: string;
  credit?: string;
  width?: 'full' | 'wide' | 'medium';
}

interface Props {
  initial: ImageData;
  readOnly: boolean;
  onChange: (data: Record<string, unknown>) => void;
}

export function mediaUrl(ref: string | undefined): string | undefined {
  return ref ? `/api/v1/media/${ref.replace(/^sha256:/, '')}` : undefined;
}

/** Leere optionale Felder weglassen, damit das Schema sie nicht prüft. */
export function cleanImageData(d: ImageData): Record<string, unknown> {
  const out: Record<string, unknown> = { decorative: d.decorative };
  if (d.media) out.media = d.media;
  for (const key of ['alt', 'caption', 'credit'] as const) {
    const v = (d[key] ?? '').trim();
    if (v && !(key === 'alt' && d.decorative)) out[key] = v;
  }
  if (d.width && d.width !== 'full') out.width = d.width;
  return out;
}

export async function uploadImage(file: File): Promise<MediaInfo> {
  const form = new FormData();
  form.append('file', file);
  return api<MediaInfo>('/media', { form });
}

export function ImageBlockEditor({ initial, readOnly, onChange }: Props) {
  const id = useId();
  const [data, setData] = useState<ImageData>(initial);
  const [problems, setProblems] = useState<BlockProblem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const update = (patch: Partial<ImageData>) => {
    const next = { ...data, ...patch };
    setData(next);
    const clean = cleanImageData(next);
    const found = validateBlock('image', clean);
    setProblems(found);
    if (!found.length) onChange(clean);
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setUploadError(null);
    try {
      const info = await uploadImage(file);
      update({ media: info.ref });
    } catch (e) {
      setUploadError((e as ApiError).message);
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  return (
    <div className="sc-image-editor">
      <div className="sc-image-preview mb-2">
        {data.media ? (
          <img src={mediaUrl(data.media)} alt={data.decorative ? '' : data.alt ?? ''} />
        ) : (
          <div className="text-body-secondary small p-4 text-center">Noch kein Bild</div>
        )}
      </div>
      {!readOnly && (
        <div className="mb-3">
          <label className="btn btn-outline-primary w-100" htmlFor={`${id}-file`}>
            {uploading ? (
              <><span className="spinner-border spinner-border-sm" aria-hidden="true" /> Lädt hoch …</>
            ) : (
              <><i className="bi bi-upload" /> {data.media ? 'Anderes Bild wählen' : 'Bild wählen oder fotografieren'}</>
            )}
          </label>
          <input ref={fileRef} id={`${id}-file`} className="visually-hidden" type="file"
                 accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml"
                 disabled={uploading} onChange={(e) => onFile(e.target.files?.[0])} data-testid="image-file" />
          {uploadError && <div className="text-danger small mt-1" role="alert">{uploadError}</div>}
        </div>
      )}

      <div className="form-check form-switch mb-2">
        <input className="form-check-input" type="checkbox" role="switch" id={`${id}-deco`} checked={data.decorative}
               disabled={readOnly} onChange={(e) => update({ decorative: e.target.checked })} />
        <label className="form-check-label" htmlFor={`${id}-deco`}>
          Dekorativ <span className="text-body-secondary small">(reine Verzierung, kein Alternativtext)</span>
        </label>
      </div>

      {!data.decorative && (
        <div className="mb-3">
          <label className="form-label" htmlFor={`${id}-alt`}>Alternativtext <span className="text-danger">*</span></label>
          <textarea id={`${id}-alt`} className={`form-control${problems.some((p) => p.path === '/alt' || p.path === '') ? ' is-invalid' : ''}`}
                    rows={2} maxLength={500} value={data.alt ?? ''} readOnly={readOnly}
                    placeholder="Was ist auf dem Bild zu sehen?"
                    onChange={(e) => update({ alt: e.target.value })} />
          <div className="form-text">Für Menschen, die das Bild nicht sehen. Kurz beschreiben, was wichtig ist.</div>
        </div>
      )}

      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-caption`}>Bildunterschrift</label>
        <input id={`${id}-caption`} className="form-control" maxLength={500} value={data.caption ?? ''}
               readOnly={readOnly} onChange={(e) => update({ caption: e.target.value })} />
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-credit`}>Bildnachweis / Lizenz</label>
        <input id={`${id}-credit`} className="form-control" maxLength={300} value={data.credit ?? ''}
               readOnly={readOnly} placeholder="z. B. Foto: M. Muster, CC BY 4.0"
               onChange={(e) => update({ credit: e.target.value })} />
      </div>
      <div className="mb-2">
        <label className="form-label" htmlFor={`${id}-width`}>Breite im Kurs</label>
        <select id={`${id}-width`} className="form-select" value={data.width ?? 'full'} disabled={readOnly}
                onChange={(e) => update({ width: e.target.value as ImageData['width'] })}>
          <option value="full">Volle Breite</option>
          <option value="wide">Breit</option>
          <option value="medium">Mittel</option>
        </select>
      </div>
      {problems.map((p) => (
        <div key={p.message} className="text-danger small" role="alert">{p.message}</div>
      ))}
    </div>
  );
}
