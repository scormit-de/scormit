// Stufe 9b: Editoren für Akkordeon, Zuordnen und Reihenfolge (mobil bedienbar,
// Verschieben über Knöpfe statt Ziehen).
import { useId, useState, type ReactNode } from 'react';
import { ApiError } from './api';
import { TaskSettings } from './ChoiceBlockEditor';
import { mediaUrl, uploadImage } from './ImageBlockEditor';
import { MathPreview } from './MathBlockEditor';
import { moved, type MatchData, type SortData } from './tasks/scoring';
import { validateBlock, type BlockProblem } from './validate';

type OnChange = (data: Record<string, unknown>) => void;

/** Nächste freie Kennung p1, p2, … */
export function nextId(prefix: string, used: string[]): string {
  let n = 1;
  while (used.includes(`${prefix}${n}`)) n++;
  return `${prefix}${n}`;
}

function useValidated<T>(type: string, initial: T, clean: (d: T) => Record<string, unknown>, onChange: OnChange) {
  const [data, setData] = useState<T>(initial);
  const [problems, setProblems] = useState<BlockProblem[]>([]);
  const update = (next: T) => {
    setData(next);
    const c = clean(next);
    const found = validateBlock(type, c);
    setProblems(found);
    if (!found.length) onChange(c);
  };
  return { data, problems, update };
}

function Problems({ problems }: { problems: BlockProblem[] }) {
  return <>{problems.map((p) => <div key={p.path + p.message} className="text-danger small" role="alert">{p.message}</div>)}</>;
}

function RowButtons({ index, count, label, readOnly, min, onMove, onRemove }: {
  index: number; count: number; label: string; readOnly: boolean; min: number;
  onMove: (delta: -1 | 1) => void; onRemove: () => void;
}) {
  if (readOnly) return null;
  return (
    <div className="btn-group btn-group-sm flex-shrink-0">
      <button type="button" className="btn btn-outline-secondary" disabled={index === 0} aria-label={`${label} nach oben`} onClick={() => onMove(-1)}>
        <i className="bi bi-arrow-up" aria-hidden="true" />
      </button>
      <button type="button" className="btn btn-outline-secondary" disabled={index === count - 1} aria-label={`${label} nach unten`} onClick={() => onMove(1)}>
        <i className="bi bi-arrow-down" aria-hidden="true" />
      </button>
      <button type="button" className="btn btn-outline-danger" disabled={count <= min} aria-label={`${label} entfernen`} onClick={onRemove}>
        <i className="bi bi-trash" aria-hidden="true" />
      </button>
    </div>
  );
}

function swap<T>(list: T[], i: number, delta: -1 | 1): T[] {
  const idx = list.map((_, k) => String(k));
  return moved(idx, i, delta).map((k) => list[Number(k)]);
}

function Feedback({ d, readOnly, onChange }: {
  d: { feedback?: { correct?: string; incorrect?: string } }; readOnly: boolean;
  onChange: (fb: { correct?: string; incorrect?: string }) => void;
}) {
  const id = useId();
  return (
    <details className="mb-3">
      <summary className="small">Rückmeldungen</summary>
      <label className="form-label small mt-2" htmlFor={`${id}-ok`}>Wenn alles richtig ist</label>
      <input id={`${id}-ok`} className="form-control mb-2" maxLength={1000} value={d.feedback?.correct ?? ''} readOnly={readOnly}
             onChange={(e) => onChange({ ...d.feedback, correct: e.target.value })} />
      <label className="form-label small" htmlFor={`${id}-no`}>Wenn etwas falsch ist</label>
      <input id={`${id}-no`} className="form-control" maxLength={1000} value={d.feedback?.incorrect ?? ''} readOnly={readOnly}
             onChange={(e) => onChange({ ...d.feedback, incorrect: e.target.value })} />
    </details>
  );
}

function ScoringSwitch({ value, readOnly, onChange, label }: { value: string; readOnly: boolean; onChange: (v: 'perItem' | 'allOrNothing') => void; label: string }) {
  const id = useId();
  return (
    <div className="form-check form-switch mb-3">
      <input className="form-check-input" type="checkbox" role="switch" id={id} checked={value === 'allOrNothing'} disabled={readOnly}
             onChange={(e) => onChange(e.target.checked ? 'allOrNothing' : 'perItem')} />
      <label className="form-check-label" htmlFor={id}>{label}</label>
    </div>
  );
}

function taskCommon(d: { points: number; maxTries?: number; showSolution?: boolean; scoring: string; instruction?: string;
  feedback?: { correct?: string; incorrect?: string } }): Record<string, unknown> {
  const out: Record<string, unknown> = { points: d.points, scoring: d.scoring, maxTries: d.maxTries ?? 0, showSolution: d.showSolution !== false };
  if (d.instruction?.trim()) out.instruction = d.instruction.trim();
  const fb: Record<string, string> = {};
  if (d.feedback?.correct?.trim()) fb.correct = d.feedback.correct.trim();
  if (d.feedback?.incorrect?.trim()) fb.incorrect = d.feedback.incorrect.trim();
  if (Object.keys(fb).length) out.feedback = fb;
  return out;
}

function Instruction({ value, placeholder, readOnly, onChange }: { value?: string; placeholder: string; readOnly: boolean; onChange: (v: string) => void }) {
  const id = useId();
  return (
    <div className="mb-3">
      <label className="form-label" htmlFor={id}>Arbeitsauftrag</label>
      <input id={id} className="form-control" maxLength={1000} placeholder={placeholder} value={value ?? ''} readOnly={readOnly}
             onChange={(e) => onChange(e.target.value)} />
      <MathPreview text={value} />
    </div>
  );
}

// --- Akkordeon ------------------------------------------------------------------

export interface AccordionData { items: { title: string; body: string }[]; allowMultiple?: boolean }

export const NEW_ACCORDION: AccordionData = {
  items: [{ title: 'Erster Abschnitt', body: 'Text zum ersten Abschnitt.' }, { title: 'Zweiter Abschnitt', body: 'Text zum zweiten Abschnitt.' }],
  allowMultiple: true,
};

export function cleanAccordion(d: AccordionData): Record<string, unknown> {
  return { items: d.items.map((i) => ({ title: i.title.trim(), body: i.body.trim() })), allowMultiple: d.allowMultiple !== false };
}

export function AccordionBlockEditor({ initial, readOnly, onChange }: { initial: AccordionData; readOnly: boolean; onChange: OnChange }) {
  const id = useId();
  const { data: d, problems, update } = useValidated('accordion', initial, cleanAccordion, onChange);
  const setItem = (i: number, patch: Partial<AccordionData['items'][number]>) =>
    update({ ...d, items: d.items.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  return (
    <div>
      {d.items.map((item, i) => (
        <div key={i} className="border rounded p-2 mb-2" data-testid="accordion-item">
          <div className="d-flex gap-2 align-items-end mb-2">
            <div className="flex-grow-1">
              <label className="form-label small" htmlFor={`${id}-t${i}`}>Überschrift {i + 1}</label>
              <input id={`${id}-t${i}`} className="form-control" maxLength={200} value={item.title} readOnly={readOnly}
                     onChange={(e) => setItem(i, { title: e.target.value })} />
            </div>
            <RowButtons index={i} count={d.items.length} label={`Abschnitt ${i + 1}`} readOnly={readOnly} min={1}
                        onMove={(delta) => update({ ...d, items: swap(d.items, i, delta) })}
                        onRemove={() => update({ ...d, items: d.items.filter((_, j) => j !== i) })} />
          </div>
          <label className="form-label small" htmlFor={`${id}-b${i}`}>Text {i + 1}</label>
          <textarea id={`${id}-b${i}`} className="form-control" rows={3} maxLength={20000} value={item.body} readOnly={readOnly}
                    onChange={(e) => setItem(i, { body: e.target.value })} />
          <MathPreview text={item.body} />
        </div>
      ))}
      {!readOnly && d.items.length < 20 && (
        <button type="button" className="btn btn-outline-secondary btn-sm mb-3"
                onClick={() => update({ ...d, items: [...d.items, { title: `Abschnitt ${d.items.length + 1}`, body: 'Text' }] })}>
          <i className="bi bi-plus-lg" aria-hidden="true" /> Abschnitt hinzufügen
        </button>
      )}
      <div className="form-check form-switch mb-2">
        <input className="form-check-input" type="checkbox" role="switch" id={`${id}-multi`} checked={d.allowMultiple !== false} disabled={readOnly}
               onChange={(e) => update({ ...d, allowMultiple: e.target.checked })} />
        <label className="form-check-label" htmlFor={`${id}-multi`}>Mehrere Abschnitte gleichzeitig offen</label>
      </div>
      <p className="small text-body-secondary">Leerzeile = neuer Absatz, Formeln mit <code>$…$</code>. Erledigt, wenn alle Abschnitte einmal geöffnet wurden.</p>
      <Problems problems={problems} />
    </div>
  );
}

// --- Zuordnen ---------------------------------------------------------------------

export const NEW_MATCH: MatchData = {
  instruction: 'Ordne richtig zu.',
  pairs: [{ id: 'p1', left: { text: 'Hund' }, right: 'bellt' }, { id: 'p2', left: { text: 'Katze' }, right: 'miaut' }],
  distractors: [],
  points: 1, scoring: 'perItem', maxTries: 0, showSolution: true,
};

export function cleanMatch(d: MatchData): Record<string, unknown> {
  const out = taskCommon(d);
  out.pairs = d.pairs.map((p) => {
    const left: Record<string, unknown> = {};
    if (p.left.text?.trim()) left.text = p.left.text.trim();
    if (p.left.image?.media) left.image = { media: p.left.image.media, alt: p.left.image.alt.trim() };
    return { id: p.id, left, right: p.right.trim() };
  });
  const distractors = (d.distractors ?? []).filter((x) => x.text.trim()).map((x) => ({ id: x.id, text: x.text.trim() }));
  if (distractors.length) out.distractors = distractors;
  return out;
}

export function MatchBlockEditor({ initial, readOnly, onChange }: { initial: MatchData; readOnly: boolean; onChange: OnChange }) {
  const id = useId();
  const { data: d, problems, update } = useValidated('match', initial, cleanMatch, onChange);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const used = [...d.pairs.map((p) => p.id), ...(d.distractors ?? []).map((x) => x.id)];
  const setPair = (i: number, patch: Partial<MatchData['pairs'][number]>) =>
    update({ ...d, pairs: d.pairs.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  const distractors = d.distractors ?? [];

  const addImage = async (i: number, file: File | undefined) => {
    if (!file) return;
    setUploadError(null);
    try {
      const info = await uploadImage(file);
      setPair(i, { left: { ...d.pairs[i].left, image: { media: info.ref, alt: d.pairs[i].left.image?.alt ?? '' } } });
    } catch (e) {
      setUploadError((e as ApiError).message);
    }
  };

  return (
    <div>
      <Instruction value={d.instruction} placeholder="Ordne richtig zu." readOnly={readOnly} onChange={(instruction) => update({ ...d, instruction })} />
      <p className="form-label mb-1">Paare <span className="small text-body-secondary">(links → rechts)</span></p>
      {d.pairs.map((p, i) => (
        <div key={p.id} className="border rounded p-2 mb-2" data-testid="match-pair">
          <div className="d-flex gap-2 align-items-start">
            <div className="flex-grow-1 d-grid gap-2">
              <input className="form-control" aria-label={`Paar ${i + 1} links`} maxLength={300} value={p.left.text ?? ''} readOnly={readOnly}
                     placeholder={p.left.image ? 'Text (optional)' : 'links'} onChange={(e) => setPair(i, { left: { ...p.left, text: e.target.value } })} />
              <input className="form-control" aria-label={`Paar ${i + 1} rechts`} maxLength={300} value={p.right} readOnly={readOnly}
                     placeholder="rechts" onChange={(e) => setPair(i, { right: e.target.value })} />
              {p.left.image && (
                <div className="d-flex gap-2 align-items-center">
                  <img className="sc-thumb" src={mediaUrl(p.left.image.media)} alt="" />
                  <input className="form-control form-control-sm" aria-label={`Alternativtext Bild Paar ${i + 1}`} placeholder="Was zeigt das Bild?"
                         maxLength={500} value={p.left.image.alt} readOnly={readOnly}
                         onChange={(e) => setPair(i, { left: { ...p.left, image: { ...p.left.image!, alt: e.target.value } } })} />
                  {!readOnly && (
                    <button type="button" className="btn btn-sm btn-link" onClick={() => setPair(i, { left: { text: p.left.text || 'links' } })}>Bild weg</button>
                  )}
                </div>
              )}
              {!readOnly && !p.left.image && (
                <>
                  <label className="btn btn-sm btn-outline-secondary align-self-start" htmlFor={`${id}-img${i}`}>
                    <i className="bi bi-image" aria-hidden="true" /> Bild links statt Text
                  </label>
                  <input id={`${id}-img${i}`} className="visually-hidden" type="file" accept="image/png,image/jpeg,image/webp,image/gif,image/svg+xml"
                         onChange={(e) => void addImage(i, e.target.files?.[0])} />
                </>
              )}
            </div>
            <RowButtons index={i} count={d.pairs.length} label={`Paar ${i + 1}`} readOnly={readOnly} min={2}
                        onMove={(delta) => update({ ...d, pairs: swap(d.pairs, i, delta) })}
                        onRemove={() => update({ ...d, pairs: d.pairs.filter((_, j) => j !== i) })} />
          </div>
        </div>
      ))}
      {!readOnly && d.pairs.length < 12 && (
        <button type="button" className="btn btn-outline-secondary btn-sm mb-3"
                onClick={() => update({ ...d, pairs: [...d.pairs, { id: nextId('p', used), left: { text: '' }, right: '' }] })}>
          <i className="bi bi-plus-lg" aria-hidden="true" /> Paar hinzufügen
        </button>
      )}

      <p className="form-label mb-1">Falsche rechte Einträge <span className="small text-body-secondary">(optional, erschweren die Aufgabe)</span></p>
      {distractors.map((x, i) => (
        <div key={x.id} className="d-flex gap-2 mb-2">
          <input className="form-control" aria-label={`Falscher Eintrag ${i + 1}`} maxLength={300} value={x.text} readOnly={readOnly}
                 onChange={(e) => update({ ...d, distractors: distractors.map((y, j) => (j === i ? { ...y, text: e.target.value } : y)) })} />
          {!readOnly && (
            <button type="button" className="btn btn-sm btn-outline-danger" aria-label={`Falschen Eintrag ${i + 1} entfernen`}
                    onClick={() => update({ ...d, distractors: distractors.filter((_, j) => j !== i) })}>
              <i className="bi bi-trash" aria-hidden="true" />
            </button>
          )}
        </div>
      ))}
      {!readOnly && distractors.length < 6 && (
        <button type="button" className="btn btn-outline-secondary btn-sm mb-3"
                onClick={() => update({ ...d, distractors: [...distractors, { id: nextId('x', used), text: '' }] })}>
          <i className="bi bi-plus-lg" aria-hidden="true" /> Falschen Eintrag hinzufügen
        </button>
      )}

      <ScoringSwitch value={d.scoring} readOnly={readOnly} label="Punkte nur, wenn alle Paare stimmen"
                     onChange={(scoring) => update({ ...d, scoring })} />
      <TaskSettings d={d} readOnly={readOnly} onChange={(patch) => update({ ...d, ...patch })} />
      <Feedback d={d} readOnly={readOnly} onChange={(feedback) => update({ ...d, feedback })} />
      {uploadError && <div className="text-danger small" role="alert">{uploadError}</div>}
      <Problems problems={problems} />
    </div>
  );
}

// --- Reihenfolge ------------------------------------------------------------------

export const NEW_SORT: SortData = {
  instruction: 'Bringe in die richtige Reihenfolge.',
  items: [{ id: 's1', text: 'Erstens' }, { id: 's2', text: 'Zweitens' }, { id: 's3', text: 'Drittens' }],
  points: 1, scoring: 'perItem', maxTries: 0, showSolution: true,
};

export function cleanSort(d: SortData): Record<string, unknown> {
  return { ...taskCommon(d), items: d.items.map((i) => ({ id: i.id, text: i.text.trim() })) };
}

export function SortBlockEditor({ initial, readOnly, onChange }: { initial: SortData; readOnly: boolean; onChange: OnChange }) {
  const { data: d, problems, update } = useValidated('sort', initial, cleanSort, onChange);
  const rows: ReactNode[] = d.items.map((item, i) => (
    <div key={item.id} className="d-flex gap-2 align-items-center mb-2" data-testid="sort-edit-item">
      <span className="text-body-secondary" aria-hidden="true">{i + 1}.</span>
      <input className="form-control" aria-label={`Eintrag ${i + 1}`} maxLength={300} value={item.text} readOnly={readOnly}
             onChange={(e) => update({ ...d, items: d.items.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
      <RowButtons index={i} count={d.items.length} label={`Eintrag ${i + 1}`} readOnly={readOnly} min={2}
                  onMove={(delta) => update({ ...d, items: swap(d.items, i, delta) })}
                  onRemove={() => update({ ...d, items: d.items.filter((_, j) => j !== i) })} />
    </div>
  ));
  return (
    <div>
      <Instruction value={d.instruction} placeholder="Bringe in die richtige Reihenfolge." readOnly={readOnly}
                   onChange={(instruction) => update({ ...d, instruction })} />
      <p className="form-label mb-1">Einträge in der <strong>richtigen</strong> Reihenfolge</p>
      <p className="small text-body-secondary">Im Kurs werden sie gemischt.</p>
      {rows}
      {!readOnly && d.items.length < 12 && (
        <button type="button" className="btn btn-outline-secondary btn-sm mb-3"
                onClick={() => update({ ...d, items: [...d.items, { id: nextId('s', d.items.map((x) => x.id)), text: '' }] })}>
          <i className="bi bi-plus-lg" aria-hidden="true" /> Eintrag hinzufügen
        </button>
      )}
      <ScoringSwitch value={d.scoring} readOnly={readOnly} label="Punkte nur, wenn alles an der richtigen Stelle steht"
                     onChange={(scoring) => update({ ...d, scoring })} />
      <TaskSettings d={d} readOnly={readOnly} onChange={(patch) => update({ ...d, ...patch })} />
      <Feedback d={d} readOnly={readOnly} onChange={(feedback) => update({ ...d, feedback })} />
      <Problems problems={problems} />
    </div>
  );
}
