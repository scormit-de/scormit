// Auswahlfrage bearbeiten (Stufe 4.1): Einfach-, Mehrfachauswahl, Wahr/Falsch.
import { useId, useState } from 'react';
import { MathPreview } from './MathBlockEditor';
import type { ChoiceData, ChoiceOption } from './tasks/scoring';
import { validateBlock, type BlockProblem } from './validate';

interface Props {
  initial: ChoiceData;
  readOnly: boolean;
  onChange: (data: Record<string, unknown>) => void;
}

const IDS = 'abcdefghij'.split('');

export const NEW_CHOICE: ChoiceData = {
  mode: 'single',
  question: 'Neue Frage',
  options: [
    { id: 'a', text: 'Richtige Antwort', correct: true },
    { id: 'b', text: 'Falsche Antwort', correct: false },
  ],
  shuffle: true,
  points: 1,
  maxTries: 0,
  showSolution: true,
};

/** Für das Schema aufräumen: leere Feedbacks weg, passende Felder je Modus. */
export function cleanChoice(d: ChoiceData): Record<string, unknown> {
  const out: Record<string, unknown> = {
    mode: d.mode,
    question: d.question.trim(),
    points: d.points,
    shuffle: d.shuffle !== false,
    maxTries: d.maxTries ?? 0,
    showSolution: d.showSolution !== false,
  };
  if (d.mode === 'truefalse') out.answer = d.answer ?? true;
  else {
    out.options = (d.options ?? []).map((o) => {
      const opt: Record<string, unknown> = { id: o.id, text: o.text.trim(), correct: o.correct };
      if (o.feedback?.trim()) opt.feedback = o.feedback.trim();
      return opt;
    });
  }
  const fb: Record<string, string> = {};
  if (d.feedback?.correct?.trim()) fb.correct = d.feedback.correct.trim();
  if (d.feedback?.incorrect?.trim()) fb.incorrect = d.feedback.incorrect.trim();
  if (Object.keys(fb).length) out.feedback = fb;
  if (d.image) out.image = d.image;
  return out;
}

export function ChoiceBlockEditor({ initial, readOnly, onChange }: Props) {
  const id = useId();
  const [d, setD] = useState<ChoiceData>(initial);
  const [problems, setProblems] = useState<BlockProblem[]>([]);

  const update = (next: ChoiceData) => {
    setD(next);
    const clean = cleanChoice(next);
    const found = validateBlock('choice', clean);
    setProblems(found);
    if (!found.length) onChange(clean);
  };
  const options = d.options ?? [];
  const setOption = (i: number, patch: Partial<ChoiceOption>) => {
    let next = options.map((o, j) => (j === i ? { ...o, ...patch } : o));
    if (patch.correct && d.mode === 'single') next = next.map((o, j) => ({ ...o, correct: j === i }));
    update({ ...d, options: next });
  };
  const addOption = () => {
    const free = IDS.find((x) => !options.some((o) => o.id === x));
    if (free) update({ ...d, options: [...options, { id: free, text: '', correct: false }] });
  };
  const setMode = (mode: ChoiceData['mode']) => {
    if (mode === 'truefalse') update({ ...d, mode, answer: d.answer ?? true });
    else {
      let opts = options.length ? options : NEW_CHOICE.options!;
      if (mode === 'single' && opts.filter((o) => o.correct).length !== 1) {
        const first = Math.max(0, opts.findIndex((o) => o.correct));
        opts = opts.map((o, j) => ({ ...o, correct: j === first }));
      }
      update({ ...d, mode, options: opts });
    }
  };

  return (
    <div className="sc-choice-editor">
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-mode`}>Art der Frage</label>
        <select id={`${id}-mode`} className="form-select" value={d.mode} disabled={readOnly}
                onChange={(e) => setMode(e.target.value as ChoiceData['mode'])}>
          <option value="single">Eine richtige Antwort</option>
          <option value="multiple">Mehrere richtige Antworten</option>
          <option value="truefalse">Wahr oder falsch</option>
        </select>
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-q`}>Frage</label>
        <textarea id={`${id}-q`} className="form-control" rows={2} maxLength={2000} value={d.question} readOnly={readOnly}
                  onChange={(e) => update({ ...d, question: e.target.value })} />
        <div className="form-text">Formeln mit Dollarzeichen: <code>$x^2$</code>.</div>
        <MathPreview text={d.question} />
      </div>

      {d.mode === 'truefalse' ? (
        <fieldset className="mb-3">
          <legend className="form-label fs-6">Richtige Antwort</legend>
          {[true, false].map((v) => (
            <div className="form-check form-check-inline" key={String(v)}>
              <input className="form-check-input" type="radio" id={`${id}-tf-${v}`} name={`${id}-tf`} checked={d.answer === v}
                     disabled={readOnly} onChange={() => update({ ...d, answer: v })} />
              <label className="form-check-label" htmlFor={`${id}-tf-${v}`}>{v ? 'Wahr' : 'Falsch'}</label>
            </div>
          ))}
        </fieldset>
      ) : (
        <fieldset className="mb-3">
          <legend className="form-label fs-6">Antworten <span className="small text-body-secondary">(richtige ankreuzen)</span></legend>
          {options.map((o, i) => (
            <div key={o.id} className="border rounded p-2 mb-2" data-testid="choice-option">
              <div className="d-flex align-items-center gap-2">
                <input className="form-check-input flex-shrink-0 m-0" style={{ width: 24, height: 24 }}
                       type={d.mode === 'single' ? 'radio' : 'checkbox'} name={`${id}-correct`} checked={o.correct}
                       aria-label={`Antwort ${i + 1} ist richtig`} disabled={readOnly}
                       onChange={(e) => setOption(i, { correct: d.mode === 'single' ? true : e.target.checked })} />
                <input className="form-control" aria-label={`Antwort ${i + 1}`} maxLength={500} value={o.text} readOnly={readOnly}
                       onChange={(e) => setOption(i, { text: e.target.value })} />
                {!readOnly && options.length > 2 && (
                  <button type="button" className="btn btn-outline-danger btn-sm" aria-label={`Antwort ${i + 1} entfernen`}
                          onClick={() => update({ ...d, options: options.filter((_, j) => j !== i) })}>
                    <i className="bi bi-x-lg" />
                  </button>
                )}
              </div>
              <input className="form-control form-control-sm mt-2" aria-label={`Rückmeldung zu Antwort ${i + 1}`}
                     placeholder="Rückmeldung, wenn gewählt (optional)" maxLength={1000} value={o.feedback ?? ''} readOnly={readOnly}
                     onChange={(e) => setOption(i, { feedback: e.target.value })} />
            </div>
          ))}
          {!readOnly && options.length < 10 && (
            <button type="button" className="btn btn-outline-primary btn-sm" onClick={addOption}>
              <i className="bi bi-plus-lg" /> Antwort hinzufügen
            </button>
          )}
        </fieldset>
      )}

      <TaskSettings d={d} readOnly={readOnly} onChange={(patch) => update({ ...d, ...patch })} withShuffle={d.mode !== 'truefalse'} />

      <details className="mb-2">
        <summary>Rückmeldungen</summary>
        <div className="mt-2">
          <label className="form-label small" htmlFor={`${id}-fb-ok`}>Bei richtiger Antwort</label>
          <input id={`${id}-fb-ok`} className="form-control mb-2" maxLength={1000} placeholder="Richtig!" value={d.feedback?.correct ?? ''}
                 readOnly={readOnly} onChange={(e) => update({ ...d, feedback: { ...d.feedback, correct: e.target.value } })} />
          <label className="form-label small" htmlFor={`${id}-fb-no`}>Bei falscher Antwort</label>
          <input id={`${id}-fb-no`} className="form-control" maxLength={1000} placeholder="Leider nicht richtig." value={d.feedback?.incorrect ?? ''}
                 readOnly={readOnly} onChange={(e) => update({ ...d, feedback: { ...d.feedback, incorrect: e.target.value } })} />
        </div>
      </details>
      {problems.map((p) => <div key={p.message} className="text-danger small" role="alert">{p.message}</div>)}
    </div>
  );
}

/** Punkte, Versuche, Lösung zeigen, Mischen – gemeinsam für beide Aufgabentypen. */
export function TaskSettings({ d, readOnly, onChange, withShuffle }: {
  d: { points: number; maxTries?: number; showSolution?: boolean; shuffle?: boolean };
  readOnly: boolean;
  onChange: (patch: { points?: number; maxTries?: number; showSolution?: boolean; shuffle?: boolean }) => void;
  withShuffle?: boolean;
}) {
  const id = useId();
  return (
    <div className="row g-2 mb-3">
      <div className="col-6">
        <label className="form-label small" htmlFor={`${id}-pts`}>Punkte</label>
        <input id={`${id}-pts`} className="form-control" type="number" inputMode="numeric" min={0} max={100} value={d.points}
               readOnly={readOnly} onChange={(e) => onChange({ points: Math.max(0, Math.min(100, Number(e.target.value) || 0)) })} />
      </div>
      <div className="col-6">
        <label className="form-label small" htmlFor={`${id}-tries`}>Versuche</label>
        <select id={`${id}-tries`} className="form-select" value={d.maxTries ?? 0} disabled={readOnly}
                onChange={(e) => onChange({ maxTries: Number(e.target.value) })}>
          <option value={0}>unbegrenzt</option>
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <div className="col-12">
        <div className="form-check form-switch">
          <input className="form-check-input" type="checkbox" role="switch" id={`${id}-sol`} checked={d.showSolution !== false}
                 disabled={readOnly} onChange={(e) => onChange({ showSolution: e.target.checked })} />
          <label className="form-check-label" htmlFor={`${id}-sol`}>Nach dem letzten Versuch die Lösung zeigen</label>
        </div>
        {withShuffle && (
          <div className="form-check form-switch">
            <input className="form-check-input" type="checkbox" role="switch" id={`${id}-mix`} checked={d.shuffle !== false}
                   disabled={readOnly} onChange={(e) => onChange({ shuffle: e.target.checked })} />
            <label className="form-check-label" htmlFor={`${id}-mix`}>Antworten mischen</label>
          </div>
        )}
      </div>
      {d.points === 0 && <div className="col-12 small text-body-secondary">0 Punkte: Die Aufgabe zählt nur als erledigt, nicht für die Bewertung.</div>}
    </div>
  );
}
