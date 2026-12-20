// Stufe 9b: Akkordeon, Zuordnen, Reihenfolge.
// Bedienung zuerst ohne Ziehen: Zuordnen über native Auswahllisten (auf dem Handy
// das Auswahlrad, für Screenreader ein normales Formularfeld), Reihenfolge über
// Knöpfe „nach oben/unten“ mit Ansage. Ziehen (dnd-kit) gibt es beim Sortieren zusätzlich.
import { closestCenter, DndContext, MouseSensor, TouchSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { arrayMove, SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useId, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Block } from '../types';
import { MathText } from '../math/MathText';
import { matchChoices, moved, scoreMatch, scoreSort, sortStart, type MatchData, type SortData } from '../tasks/scoring';
import { mediaSrc } from './content';
import { Attempts, interactionId, Points, type TaskProps } from './Tasks';

// --- gemeinsamer Ablauf: prüfen, nochmal, Lösung --------------------------------

function useTaskFlow(answer: TaskProps['answer'], maxTries: number | undefined) {
  const max = maxTries ?? 0;
  const tries = answer?.tries ?? 0;
  const [checked, setChecked] = useState<{ correct: boolean; score: number } | null>(null);
  const [started] = useState(() => Date.now());
  const exhausted = max > 0 && tries >= max;
  const finished = (checked !== null && (checked.correct || exhausted))
    || (checked === null && answer !== undefined && (answer.score === 1 || exhausted));
  return { max, tries, checked, setChecked, started, finished };
}

function Feedback({ checked, answer, points, feedback, okDefault }: {
  checked: { correct: boolean; score: number } | null;
  answer: TaskProps['answer'];
  points: number;
  feedback?: { correct?: string; incorrect?: string };
  okDefault: string;
}) {
  return (
    <div role="status" aria-live="polite" className="sc-feedback-area">
      {checked && (
        <p className={`sc-feedback ${checked.correct ? 'sc-ok' : 'sc-no'}`}>
          <MathText text={checked.correct ? (feedback?.correct || okDefault) : (feedback?.incorrect || 'Noch nicht ganz richtig.')} />
          <Points points={points} score={checked.score} />
        </p>
      )}
      {!checked && answer && (
        <p className="sc-feedback sc-info">Bereits beantwortet.<Points points={points} score={answer.score} /></p>
      )}
    </div>
  );
}

function Actions({ label, canSubmit, checked, finished, answered, onRetry }: {
  label: string; canSubmit: boolean; checked: boolean; finished: boolean; answered: boolean; onRetry: () => void;
}) {
  return (
    <div className="sc-task-actions">
      {!checked && !finished && <button type="submit" className="sc-btn sc-btn-primary" disabled={!canSubmit}>{label}</button>}
      {((checked && !finished) || (!checked && answered && !finished)) && (
        <button type="button" className="sc-btn" onClick={onRetry}>Nochmal versuchen</button>
      )}
    </div>
  );
}

const plain = (s: string) => s.replace(/\$/g, '');

// --- Zuordnen ---------------------------------------------------------------------

export function MatchTask({ block, content, answer, onAnswer }: TaskProps) {
  const d = block.data as unknown as MatchData;
  const id = useId();
  const flow = useTaskFlow(answer, d.maxTries);
  const choices = useMemo(() => matchChoices(d, block.id), [d, block.id]);
  const [picks, setPicks] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Record<string, boolean> | null>(null);
  const complete = d.pairs.every((p) => picks[p.id]);
  const showSolution = flow.finished && d.showSolution !== false && !(flow.checked?.correct ?? answer?.score === 1);
  const rightText = (rid: string) => choices.find((c) => c.id === rid)?.text ?? '';
  const leftLabel = (p: MatchData['pairs'][number]) => p.left.text ?? p.left.image?.alt ?? p.id;

  const submit = () => {
    const r = scoreMatch(d, picks);
    flow.setChecked(r);
    setResult(r.pairs);
    onAnswer(block.id, { tries: flow.tries + 1, score: r.score }, [{
      id: interactionId(block.id),
      type: 'matching',
      response: d.pairs.map((p) => `${p.id}.${picks[p.id]}`),
      correctPattern: d.pairs.map((p) => `${p.id}.${p.id}`),
      correct: r.correct,
      weighting: d.points,
      description: `${d.instruction ? `${d.instruction} | ` : ''}${d.pairs.map((p) => `${p.id}=${plain(leftLabel(p))}`).join('; ')} | ${choices.map((c) => `${c.id}=${plain(c.text)}`).join('; ')}`,
      latencyMs: Date.now() - flow.started,
    }]);
  };

  return (
    <form className="sc-task sc-match" onSubmit={(e) => { e.preventDefault(); if (complete && !flow.checked) submit(); }}>
      <fieldset>
        <legend className="sc-question"><MathText text={d.instruction || 'Ordne richtig zu.'} /></legend>
        <Attempts tries={flow.checked ? flow.tries - 1 : flow.tries} max={flow.max} />
        <ul className="sc-match-list">
          {d.pairs.map((p) => {
            const mark = result ? (result[p.id] ? 'right' : 'wrong') : '';
            const src = p.left.image ? mediaSrc(content, p.left.image.media) : undefined;
            return (
              <li key={p.id} className={`sc-match-row${mark ? ` sc-${mark}` : ''}`} data-testid="match-row">
                <div className="sc-match-left">
                  {src && <img src={src} alt={p.left.image!.alt} />}
                  {p.left.text && <span><MathText text={p.left.text} /></span>}
                </div>
                <label className="sc-sr-only" htmlFor={`${id}-${p.id}`}>Gehört zu „{plain(leftLabel(p))}“</label>
                <select id={`${id}-${p.id}`} className="sc-gap sc-match-select" value={picks[p.id] ?? ''}
                        disabled={!!flow.checked || flow.finished}
                        onChange={(e) => setPicks((x) => ({ ...x, [p.id]: e.target.value }))}>
                  <option value="">– wählen –</option>
                  {choices.map((c) => <option key={c.id} value={c.id}>{plain(c.text)}</option>)}
                </select>
                {mark === 'right' && <span className="sc-mark">✓<span className="sc-sr-only"> richtig</span></span>}
                {mark === 'wrong' && <span className="sc-mark">✗<span className="sc-sr-only"> falsch</span></span>}
                {showSolution && !result?.[p.id] && <span className="sc-solution">Richtig: <MathText text={rightText(p.id)} /></span>}
              </li>
            );
          })}
        </ul>
      </fieldset>
      <Feedback checked={flow.checked} answer={answer} points={d.points} feedback={d.feedback} okDefault="Alles richtig zugeordnet!" />
      <Actions label="Zuordnung prüfen" canSubmit={complete} checked={!!flow.checked} finished={flow.finished} answered={!!answer}
               onRetry={() => { flow.setChecked(null); setResult(null); }} />
    </form>
  );
}

// --- Reihenfolge -----------------------------------------------------------------

function SortRow({ itemId, children, disabled }: { itemId: string; children: (handle: ReactNode) => ReactNode; disabled: boolean }) {
  // Ohne die Tastatur-Attribute von dnd-kit: Tastatur und Screenreader nutzen die Pfeil-Knöpfe.
  const { listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: itemId, disabled });
  const handle = disabled ? null : (
    <span ref={setActivatorNodeRef} className="sc-sort-handle" aria-hidden="true" {...listeners}>⋮⋮</span>
  );
  return (
    <li ref={setNodeRef}
        style={{ transform: CSS.Transform.toString(transform), transition }} className={`sc-sort-item${isDragging ? ' sc-dragging' : ''}`}
        data-testid="sort-item">
      {children(handle)}
    </li>
  );
}

// Ansagen macht die Aufgabe selbst (aria-live, deutsch); dnd-kit bleibt stumm.
const SILENT = {
  announcements: { onDragStart: () => undefined, onDragOver: () => undefined, onDragEnd: () => undefined, onDragCancel: () => undefined },
  screenReaderInstructions: { draggable: '' },
};

export function SortTask({ block, answer, onAnswer }: TaskProps) {
  const d = block.data as unknown as SortData;
  const flow = useTaskFlow(answer, d.maxTries);
  const start = useMemo(() => sortStart(d, block.id), [d, block.id]);
  const [order, setOrder] = useState<string[]>(start);
  const [places, setPlaces] = useState<boolean[] | null>(null);
  const [said, setSaid] = useState('');
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 8 } }),
  );
  const text = (itemId: string) => d.items.find((i) => i.id === itemId)?.text ?? '';
  const locked = !!flow.checked || flow.finished;
  const showSolution = flow.finished && d.showSolution !== false && !(flow.checked?.correct ?? answer?.score === 1);

  const move = (index: number, delta: -1 | 1) => {
    const next = moved(order, index, delta);
    setOrder(next);
    setSaid(`„${plain(text(order[index]))}“ ist jetzt an Stelle ${index + delta + 1} von ${order.length}.`);
  };
  const onDragEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const from = order.indexOf(String(e.active.id));
    const to = order.indexOf(String(e.over.id));
    setOrder(arrayMove(order, from, to));
    setSaid(`„${plain(text(String(e.active.id)))}“ ist jetzt an Stelle ${to + 1} von ${order.length}.`);
  };

  const submit = () => {
    const r = scoreSort(d, order);
    flow.setChecked(r);
    setPlaces(r.places);
    onAnswer(block.id, { tries: flow.tries + 1, score: r.score }, [{
      id: interactionId(block.id),
      type: 'sequencing',
      response: order,
      correctPattern: d.items.map((i) => i.id),
      correct: r.correct,
      weighting: d.points,
      description: `${d.instruction ? `${d.instruction} | ` : ''}${d.items.map((i) => `${i.id}=${plain(i.text)}`).join('; ')}`,
      latencyMs: Date.now() - flow.started,
    }]);
  };

  return (
    <form className="sc-task sc-sort" onSubmit={(e) => { e.preventDefault(); if (!flow.checked) submit(); }}>
      <fieldset>
        <legend className="sc-question"><MathText text={d.instruction || 'Bringe in die richtige Reihenfolge.'} /></legend>
        <p className="sc-task-hint">Mit den Pfeilen verschieben{locked ? '' : ' oder am Griff ziehen'}.</p>
        <Attempts tries={flow.checked ? flow.tries - 1 : flow.tries} max={flow.max} />
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd} accessibility={SILENT}>
          <SortableContext items={order} strategy={verticalListSortingStrategy}>
            <ol className="sc-sort-list">
              {order.map((itemId, i) => {
                const mark = places ? (places[i] ? 'right' : 'wrong') : '';
                return (
                  <SortRow key={itemId} itemId={itemId} disabled={locked}>
                    {(handle) => (
                      <div className={`sc-sort-row${mark ? ` sc-${mark}` : ''}`}>
                        {handle}
                        <span className="sc-sort-pos" aria-hidden="true">{i + 1}.</span>
                        <span className="sc-sort-text"><MathText text={text(itemId)} /></span>
                        {mark === 'right' && <span className="sc-mark">✓<span className="sc-sr-only"> richtig</span></span>}
                        {mark === 'wrong' && <span className="sc-mark">✗<span className="sc-sr-only"> falsch</span></span>}
                        {!locked && (
                          <span className="sc-sort-buttons">
                            <button type="button" className="sc-btn sc-btn-icon" disabled={i === 0}
                                    aria-label={`„${plain(text(itemId))}“ nach oben`} onClick={() => move(i, -1)}>↑</button>
                            <button type="button" className="sc-btn sc-btn-icon" disabled={i === order.length - 1}
                                    aria-label={`„${plain(text(itemId))}“ nach unten`} onClick={() => move(i, 1)}>↓</button>
                          </span>
                        )}
                      </div>
                    )}
                  </SortRow>
                );
              })}
            </ol>
          </SortableContext>
        </DndContext>
        <p className="sc-sr-only" aria-live="polite">{said}</p>
        {showSolution && (
          <div className="sc-solution-box">
            <p className="sc-solution">Richtige Reihenfolge:</p>
            <ol>{d.items.map((item) => <li key={item.id}><MathText text={item.text} /></li>)}</ol>
          </div>
        )}
      </fieldset>
      <Feedback checked={flow.checked} answer={answer} points={d.points} feedback={d.feedback} okDefault="Richtige Reihenfolge!" />
      <Actions label="Reihenfolge prüfen" canSubmit checked={!!flow.checked} finished={flow.finished} answered={!!answer}
               onRetry={() => { flow.setChecked(null); setPlaces(null); setSaid(''); }} />
    </form>
  );
}

// --- Akkordeon ----------------------------------------------------------------------

export interface AccordionData {
  items: { title: string; body: string }[];
  allowMultiple?: boolean;
}

export function AccordionBlock({ block, onDone }: { block: Block; onDone: (id: string) => void }) {
  const d = block.data as unknown as AccordionData;
  const opened = useRef(new Set<number>());
  const refs = useRef<(HTMLDetailsElement | null)[]>([]);
  const onToggle = (i: number, open: boolean) => {
    if (!open) return;
    if (d.allowMultiple === false) refs.current.forEach((el, j) => { if (el && j !== i && el.open) el.open = false; });
    if (opened.current.has(i)) return;
    opened.current.add(i);
    if (opened.current.size === d.items.length) onDone(block.id);
  };
  return (
    <div className="sc-accordion">
      {d.items.map((item, i) => (
        <details key={i} ref={(el) => { refs.current[i] = el; }} className="sc-accordion-item"
                 onToggle={(e) => onToggle(i, (e.currentTarget as HTMLDetailsElement).open)}>
          <summary><MathText text={item.title} /></summary>
          <div className="sc-accordion-body">
            {item.body.split(/\n\s*\n/).map((p, k) => <p key={k}><MathText text={p.trim()} /></p>)}
          </div>
        </details>
      ))}
    </div>
  );
}
