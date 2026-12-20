// Lückentext bearbeiten (Stufe 4.2). Lücken in eckigen Klammern (tasks/gapSyntax.ts).
import { useId, useState } from 'react';
import { TaskSettings } from './ChoiceBlockEditor';
import { MathPreview } from './MathBlockEditor';
import { formatGaps, gapsOf, parseGaps, type Segment } from './tasks/gapSyntax';
import type { GapfillData } from './tasks/scoring';
import { validateBlock, type BlockProblem } from './validate';

interface Props {
  initial: GapfillData;
  readOnly: boolean;
  onChange: (data: Record<string, unknown>) => void;
}

export const NEW_GAPFILL: GapfillData = {
  mode: 'type',
  segments: ['Die Hauptstadt von Deutschland ist ', { gap: 'g1', answers: ['Berlin'] }, '.'],
  caseSensitive: false,
  trimSpaces: true,
  points: 1,
  scoring: 'perGap',
  maxTries: 0,
  showSolution: true,
};

export function cleanGapfill(d: GapfillData): Record<string, unknown> {
  const out: Record<string, unknown> = {
    mode: d.mode,
    segments: d.segments,
    caseSensitive: !!d.caseSensitive,
    trimSpaces: d.trimSpaces !== false,
    points: d.points,
    scoring: d.scoring,
    maxTries: d.maxTries ?? 0,
    showSolution: d.showSolution !== false,
  };
  if (d.instruction?.trim()) out.instruction = d.instruction.trim();
  return out;
}

export function GapfillBlockEditor({ initial, readOnly, onChange }: Props) {
  const id = useId();
  const [d, setD] = useState<GapfillData>(initial);
  const [text, setText] = useState(() => formatGaps(initial.segments));
  const [errors, setErrors] = useState<string[]>([]);
  const [problems, setProblems] = useState<BlockProblem[]>([]);

  const update = (next: GapfillData, syntaxErrors = errors) => {
    setD(next);
    if (syntaxErrors.length) return;
    const clean = cleanGapfill(next);
    const found = validateBlock('gapfill', clean);
    setProblems(found);
    if (!found.length) onChange(clean);
  };

  const onText = (value: string) => {
    setText(value);
    const parsed = parseGaps(value, d.segments);
    setErrors(parsed.errors);
    update({ ...d, segments: parsed.segments }, parsed.errors);
  };

  const setHint = (index: number, hint: string) => {
    let n = -1;
    const segments: Segment[] = d.segments.map((s) => {
      if (typeof s === 'string') return s;
      n += 1;
      if (n !== index) return s;
      const g = { ...s };
      if (hint.trim()) g.hint = hint.slice(0, 300);
      else delete g.hint;
      return g;
    });
    update({ ...d, segments });
  };

  const gaps = gapsOf(d.segments);
  const selectWithoutWrong = d.mode === 'select' && gaps.some((g) => !g.distractors?.length);

  return (
    <div className="sc-gapfill-editor">
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-instr`}>Arbeitsauftrag (optional)</label>
        <input id={`${id}-instr`} className="form-control" maxLength={1000} placeholder="Fülle die Lücken aus."
               value={d.instruction ?? ''} readOnly={readOnly} onChange={(e) => update({ ...d, instruction: e.target.value })} />
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-mode`}>Antworten</label>
        <select id={`${id}-mode`} className="form-select" value={d.mode} disabled={readOnly}
                onChange={(e) => update({ ...d, mode: e.target.value as GapfillData['mode'] })}>
          <option value="type">eintippen</option>
          <option value="select">aus Liste auswählen (handyfreundlich)</option>
        </select>
      </div>
      <div className="mb-2">
        <label className="form-label" htmlFor={`${id}-text`}>Text mit Lücken</label>
        <textarea id={`${id}-text`} className={`form-control font-monospace${errors.length ? ' is-invalid' : ''}`} rows={5}
                  value={text} readOnly={readOnly} spellCheck={false} onChange={(e) => onText(e.target.value)}
                  aria-describedby={`${id}-help`} />
        <MathPreview text={text} />
        <div id={`${id}-help`} className="form-text">
          Lücke in eckige Klammern: <code>[Berlin]</code>. Weitere richtige Antworten mit <code>|</code>:{' '}
          <code>[1/2 | 0,5]</code>. Falsche Auswahl (Modus „auswählen“) mit <code>~</code>: <code>[Köln ~ München]</code>.
        </div>
        {errors.map((e) => <div key={e} className="text-danger small" role="alert">{e}</div>)}
      </div>

      {gaps.length > 0 && (
        <div className="mb-3">
          <div className="form-label small">Lücken ({gaps.length})</div>
          <ol className="list-group list-group-numbered">
            {gaps.map((g, i) => (
              <li key={g.gap} className="list-group-item" data-testid="gap-item">
                <span className="fw-semibold">{g.answers.join(' | ')}</span>
                {g.distractors?.length ? <span className="text-body-secondary small"> · falsch: {g.distractors.join(', ')}</span> : null}
                <input className="form-control form-control-sm mt-1" aria-label={`Tipp zu Lücke ${i + 1}`} placeholder="Tipp (optional)"
                       maxLength={300} value={g.hint ?? ''} readOnly={readOnly} onChange={(e) => setHint(i, e.target.value)} />
              </li>
            ))}
          </ol>
          {selectWithoutWrong && (
            <div className="small text-warning-emphasis mt-1">
              Im Modus „auswählen“ braucht jede Lücke falsche Möglichkeiten (mit ~), sonst ist die Antwort offensichtlich.
            </div>
          )}
        </div>
      )}

      <div className="row g-2 mb-2">
        <div className="col-12">
          <label className="form-label small" htmlFor={`${id}-scoring`}>Bewertung</label>
          <select id={`${id}-scoring`} className="form-select" value={d.scoring} disabled={readOnly}
                  onChange={(e) => update({ ...d, scoring: e.target.value as GapfillData['scoring'] })}>
            <option value="perGap">anteilig je richtiger Lücke</option>
            <option value="allOrNothing">nur wenn alle Lücken richtig sind</option>
          </select>
        </div>
        <div className="col-12">
          <div className="form-check form-switch">
            <input className="form-check-input" type="checkbox" role="switch" id={`${id}-case`} checked={!!d.caseSensitive}
                   disabled={readOnly} onChange={(e) => update({ ...d, caseSensitive: e.target.checked })} />
            <label className="form-check-label" htmlFor={`${id}-case`}>Groß- und Kleinschreibung beachten</label>
          </div>
          <div className="form-check form-switch">
            <input className="form-check-input" type="checkbox" role="switch" id={`${id}-trim`} checked={d.trimSpaces !== false}
                   disabled={readOnly} onChange={(e) => update({ ...d, trimSpaces: e.target.checked })} />
            <label className="form-check-label" htmlFor={`${id}-trim`}>Leerzeichen am Rand und doppelte ignorieren</label>
          </div>
        </div>
      </div>
      <TaskSettings d={d} readOnly={readOnly} onChange={(patch) => update({ ...d, ...patch })} />
      {problems.map((p) => <div key={p.message} className="text-danger small" role="alert">{p.message}</div>)}
    </div>
  );
}
