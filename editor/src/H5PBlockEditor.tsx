// Einstellungen eines H5P-Blocks: Punkte, wann erledigt, Inhalt bearbeiten (neue contentId).
import { useId, useState } from 'react';
import { H5PSheet, type H5PSaved } from './H5PSheet';
import { validateBlock, type BlockProblem } from './validate';

export interface H5PData {
  contentId: string;
  library: string;
  title: string;
  points: number;
  completion?: 'xapi' | 'seen';
}

interface Props {
  courseId: string;
  initial: H5PData;
  readOnly: boolean;
  onChange: (data: Record<string, unknown>) => void;
}

export function H5PBlockEditor({ courseId, initial, readOnly, onChange }: Props) {
  const id = useId();
  const [d, setD] = useState<H5PData>(initial);
  const [editing, setEditing] = useState(false);
  const [problems, setProblems] = useState<BlockProblem[]>([]);

  const update = (next: H5PData) => {
    setD(next);
    const clean = { ...next, title: next.title.slice(0, 255), completion: next.completion ?? 'xapi' };
    const found = validateBlock('h5p', clean);
    setProblems(found);
    if (!found.length) onChange(clean);
  };

  const onSaved = (s: H5PSaved) => {
    setEditing(false);
    update({ ...d, contentId: s.contentId, library: s.library, title: s.title || d.title });
  };

  return (
    <div className="sc-h5p-editor">
      <div className="border rounded p-3 mb-3">
        <div className="fw-semibold">{d.title}</div>
        <div className="small text-body-secondary">{d.library} · Fassung {d.contentId}</div>
        {!readOnly && (
          <button type="button" className="btn btn-outline-primary mt-2" onClick={() => setEditing(true)}>
            <i className="bi bi-pencil" aria-hidden="true" /> Inhalt bearbeiten
          </button>
        )}
      </div>
      <div className="row g-2 mb-2">
        <div className="col-6">
          <label className="form-label small" htmlFor={`${id}-pts`}>Punkte im Kurs</label>
          <input id={`${id}-pts`} className="form-control" type="number" inputMode="numeric" min={0} max={100} value={d.points}
                 readOnly={readOnly} onChange={(e) => update({ ...d, points: Math.max(0, Math.min(100, Number(e.target.value) || 0)) })} />
        </div>
        <div className="col-6">
          <label className="form-label small" htmlFor={`${id}-done`}>Erledigt, wenn …</label>
          <select id={`${id}-done`} className="form-select" value={d.completion ?? 'xapi'} disabled={readOnly}
                  onChange={(e) => update({ ...d, completion: e.target.value as H5PData['completion'] })}>
            <option value="xapi">beantwortet</option>
            <option value="seen">angesehen</option>
          </select>
        </div>
      </div>
      <p className="small text-body-secondary">
        Das Ergebnis aus H5P wird auf die Punkte im Kurs umgerechnet. „Angesehen“ passt für Inhalte ohne Aufgabe (z. B. Akkordeon).
      </p>
      {problems.map((p) => <div key={p.message} className="text-danger small" role="alert">{p.message}</div>)}
      {editing && <H5PSheet courseId={courseId} contentId={d.contentId} onSaved={onSaved} onClose={() => setEditing(false)} />}
    </div>
  );
}
