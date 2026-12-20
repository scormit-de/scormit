// Aufgaben im Player (Stufe 4.1, 4.2): Auswahlfrage und Lückentext.
// Erledigt = beantwortet; letzter Versuch zählt; maxTries 0 = unbegrenzt.
// Barrierefrei: fieldset/legend, echte Formularelemente, Rückmeldung in role="status".
import { Fragment, useId, useMemo, useState } from 'react';
import type { Block } from '../types';
import { gapsOf } from '../tasks/gapSyntax';
import { gapChoices, scoreChoice, scoreGapfill, shuffled, type ChoiceData, type GapfillData } from '../tasks/scoring';
import { MathText } from '../math/MathText';
import { mediaSrc, type PackageContent } from './content';
import type { Answer } from './progress';
import type { InteractionRecord } from './tracking';

export interface TaskProps {
  block: Block;
  content: PackageContent;
  answer: Answer | undefined;
  onAnswer: (blockId: string, answer: Answer, records: InteractionRecord[]) => void;
}

/** Kurze, für SCORM 1.2 und 2004 gültige Kennung der Interaktion. */
export function interactionId(blockId: string, part?: string): string {
  return `b${blockId.replace(/-/g, '').slice(0, 12)}${part ? `_${part}` : ''}`;
}

export function Attempts({ tries, max }: { tries: number; max: number }) {
  if (!max) return null;
  return <p className="sc-tries">Versuch {Math.min(tries + 1, max)} von {max}</p>;
}

export function Points({ points, score }: { points: number; score: number }) {
  if (!points) return null;
  const got = Math.round(points * score * 10) / 10;
  return <span> {got.toLocaleString('de-DE')} von {points} {points === 1 ? 'Punkt' : 'Punkten'}.</span>;
}

// --- Auswahlfrage -------------------------------------------------------------

export function ChoiceTask({ block, content, answer, onAnswer }: TaskProps) {
  const d = block.data as unknown as ChoiceData;
  const id = useId();
  const max = d.maxTries ?? 0;
  const tries = answer?.tries ?? 0;
  const [picked, setPicked] = useState<string[]>([]);
  const [checked, setChecked] = useState<{ correct: boolean; score: number } | null>(null);
  const [started] = useState(() => Date.now());

  const options = useMemo(() => {
    if (d.mode === 'truefalse') return [{ id: 'true', text: 'Wahr', correct: d.answer === true }, { id: 'false', text: 'Falsch', correct: d.answer === false }];
    const opts = d.options ?? [];
    return d.shuffle === false ? opts : shuffled(opts, block.id);
  }, [d, block.id]);

  const exhausted = max > 0 && tries >= max;
  const finished = (checked !== null && (checked.correct || exhausted)) || (checked === null && answer !== undefined && (answer.score === 1 || exhausted));
  const showSolution = finished && d.showSolution !== false && !(checked?.correct ?? answer?.score === 1);
  const multiple = d.mode === 'multiple';

  const submit = () => {
    const result = scoreChoice(d, picked);
    setChecked(result);
    const correctIds = options.filter((o) => o.correct).map((o) => o.id);
    const description = d.mode === 'truefalse'
      ? d.question
      : `${d.question} | ${(d.options ?? []).map((o) => `${o.id}=${o.text}`).join('; ')}`;
    onAnswer(block.id, { tries: tries + 1, score: result.score }, [{
      id: interactionId(block.id),
      type: d.mode === 'truefalse' ? 'true-false' : 'choice',
      response: picked,
      correctPattern: correctIds,
      correct: result.correct,
      weighting: d.points,
      description,
      latencyMs: Date.now() - started,
    }]);
  };

  const retry = () => {
    setPicked([]);
    setChecked(null);
  };

  const toggle = (optionId: string) => {
    if (checked) return;
    setPicked((p) => (multiple ? (p.includes(optionId) ? p.filter((x) => x !== optionId) : [...p, optionId]) : [optionId]));
  };

  const imageSrc = d.image ? mediaSrc(content, d.image.media) : undefined;
  return (
    <form className="sc-task" onSubmit={(e) => { e.preventDefault(); if (picked.length && !checked) submit(); }}>
      <fieldset>
        <legend className="sc-question"><MathText text={d.question} /></legend>
        {imageSrc && <img className="sc-task-image" src={imageSrc} alt={d.image!.alt} />}
        {multiple && <p className="sc-task-hint">Mehrere Antworten können richtig sein.</p>}
        <Attempts tries={checked ? tries - 1 : tries} max={max} />
        <div className="sc-options">
          {options.map((o) => {
            const chosen = picked.includes(o.id);
            const mark = checked && chosen ? (o.correct ? 'right' : 'wrong') : showSolution && o.correct ? 'solution' : '';
            return (
              <div key={o.id} className={`sc-option${chosen ? ' sc-chosen' : ''}${mark ? ` sc-${mark}` : ''}`}>
                <input id={`${id}-${o.id}`} type={multiple ? 'checkbox' : 'radio'} name={id} value={o.id}
                       checked={chosen} disabled={!!checked || finished} onChange={() => toggle(o.id)} />
                <label htmlFor={`${id}-${o.id}`}>
                  <MathText text={o.text} />
                  {mark === 'right' && <span className="sc-mark"> ✓<span className="sc-sr-only"> richtig</span></span>}
                  {mark === 'wrong' && <span className="sc-mark"> ✗<span className="sc-sr-only"> falsch</span></span>}
                  {mark === 'solution' && <span className="sc-mark"> (richtige Antwort)</span>}
                </label>
                {checked && chosen && 'feedback' in o && o.feedback && <p className="sc-option-feedback"><MathText text={o.feedback} /></p>}
              </div>
            );
          })}
        </div>
      </fieldset>
      <div role="status" aria-live="polite" className="sc-feedback-area">
        {checked && (
          <p className={`sc-feedback ${checked.correct ? 'sc-ok' : 'sc-no'}`}>
            <MathText text={checked.correct ? (d.feedback?.correct || 'Richtig!') : (d.feedback?.incorrect || 'Leider nicht richtig.')} />
            <Points points={d.points} score={checked.score} />
          </p>
        )}
        {!checked && answer && (
          <p className="sc-feedback sc-info">Bereits beantwortet.<Points points={d.points} score={answer.score} /></p>
        )}
      </div>
      <div className="sc-task-actions">
        {!checked && !finished && (
          <button type="submit" className="sc-btn sc-btn-primary" disabled={!picked.length}>Antwort prüfen</button>
        )}
        {((checked && !finished) || (!checked && answer && !finished)) && (
          <button type="button" className="sc-btn" onClick={retry}>Nochmal versuchen</button>
        )}
      </div>
    </form>
  );
}

// --- Lückentext ---------------------------------------------------------------

export function GapfillTask({ block, answer, onAnswer }: TaskProps) {
  const d = block.data as unknown as GapfillData;
  const id = useId();
  const gaps = gapsOf(d.segments);
  const max = d.maxTries ?? 0;
  const tries = answer?.tries ?? 0;
  const [values, setValues] = useState<Record<string, string>>({});
  const [checked, setChecked] = useState<ReturnType<typeof scoreGapfill> | null>(null);
  const [started] = useState(() => Date.now());

  const exhausted = max > 0 && tries >= max;
  const finished = (checked !== null && (checked.correct || exhausted)) || (checked === null && answer !== undefined && (answer.score === 1 || exhausted));
  const showSolution = finished && d.showSolution !== false && !(checked?.correct ?? answer?.score === 1);
  const complete = gaps.every((g) => (values[g.gap] ?? '').trim() !== '');

  const submit = () => {
    const result = scoreGapfill(d, values);
    setChecked(result);
    const weight = Math.round((d.points / Math.max(1, gaps.length)) * 100) / 100;
    const records: InteractionRecord[] = gaps.map((g, i) => ({
      id: interactionId(block.id, g.gap),
      type: 'fill-in',
      response: [values[g.gap] ?? ''],
      correctPattern: [g.answers[0]],
      correct: result.gaps[g.gap],
      weighting: weight,
      description: `${d.instruction ? `${d.instruction} | ` : ''}Lücke ${i + 1}`,
      latencyMs: Date.now() - started,
    }));
    onAnswer(block.id, { tries: tries + 1, score: result.score }, records);
  };

  const retry = () => {
    // Richtige Lücken bleiben stehen, falsche werden geleert.
    setValues((v) => Object.fromEntries(Object.entries(v).filter(([k]) => checked?.gaps[k])));
    setChecked(null);
  };

  let n = 0;
  return (
    <form className="sc-task" onSubmit={(e) => { e.preventDefault(); if (complete && !checked) submit(); }}>
      <fieldset>
        <legend className="sc-question"><MathText text={d.instruction || 'Fülle die Lücken aus.'} /></legend>
        <Attempts tries={checked ? tries - 1 : tries} max={max} />
        <p className="sc-gaptext">
          {d.segments.map((s, i) => {
            if (typeof s === 'string') return <Fragment key={i}><MathText text={s} /></Fragment>;
            n += 1;
            const label = `Lücke ${n}${s.hint ? ` (Tipp: ${s.hint})` : ''}`;
            const state = checked ? (checked.gaps[s.gap] ? 'right' : 'wrong') : '';
            const value = values[s.gap] ?? '';
            const common = {
              id: `${id}-${s.gap}`,
              'aria-label': label,
              disabled: !!checked || finished,
              className: `sc-gap${state ? ` sc-${state}` : ''}`,
            };
            return (
              <span key={i} className="sc-gap-wrap">
                {d.mode === 'select' ? (
                  <select {...common} value={value} onChange={(e) => setValues((v) => ({ ...v, [s.gap]: e.target.value }))}>
                    <option value="">–</option>
                    {gapChoices(s, block.id).map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                ) : (
                  <input {...common} type="text" autoComplete="off" autoCapitalize="off" spellCheck={false}
                         size={Math.max(4, Math.min(20, s.answers[0].length + 2))} value={value}
                         title={s.hint} onChange={(e) => setValues((v) => ({ ...v, [s.gap]: e.target.value }))} />
                )}
                {state === 'right' && <span className="sc-mark"> ✓<span className="sc-sr-only"> richtig</span></span>}
                {state === 'wrong' && <span className="sc-mark"> ✗<span className="sc-sr-only"> falsch</span></span>}
                {showSolution && !(checked?.gaps[s.gap]) && <span className="sc-solution"> ({s.answers[0]})</span>}
              </span>
            );
          })}
        </p>
      </fieldset>
      <div role="status" aria-live="polite" className="sc-feedback-area">
        {checked && (
          <p className={`sc-feedback ${checked.correct ? 'sc-ok' : 'sc-no'}`}>
            {checked.correct ? 'Alles richtig!' : `${Object.values(checked.gaps).filter(Boolean).length} von ${gaps.length} Lücken richtig.`}
            <Points points={d.points} score={checked.score} />
          </p>
        )}
        {!checked && answer && (
          <p className="sc-feedback sc-info">Bereits beantwortet.<Points points={d.points} score={answer.score} /></p>
        )}
      </div>
      <div className="sc-task-actions">
        {!checked && !finished && (
          <button type="submit" className="sc-btn sc-btn-primary" disabled={!complete}>Antwort prüfen</button>
        )}
        {((checked && !finished) || (!checked && answer && !finished)) && (
          <button type="button" className="sc-btn" onClick={retry}>Nochmal versuchen</button>
        )}
      </div>
    </form>
  );
}
