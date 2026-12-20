// H5P-Block im Player (Stufe 5.3, ADR 0002 „xAPI → SCORM“).
// - answered/completed mit Punkten → erledigt, Punkte = raw / max × points.
// - completed ohne Punkte → erledigt, ohne Punkte.
// - completion = seen → erledigt, sobald sichtbar (wie Text).
import { useEffect, useRef, useState } from 'react';
import { available, load } from './h5pRuntime';
import type { TaskProps } from './Tasks';
import { interactionId } from './Tasks';

interface H5PData {
  contentId: string;
  library: string;
  title: string;
  points: number;
  completion?: 'xapi' | 'seen';
}

export function H5PBlock({ block, content, answer, onAnswer, state }: TaskProps & { state?: string }) {
  const d = block.data as unknown as H5PData;
  const ref = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const answerRef = useRef(answer);
  answerRef.current = answer;
  const onAnswerRef = useRef(onAnswer);
  onAnswerRef.current = onAnswer;

  useEffect(() => {
    if (!content.h5p || !available() || !ref.current) return;
    const started = Date.now();
    load(ref.current, block.id, d.contentId, content.h5p, (r) => {
      if (d.completion === 'seen') return;
      const score = r.raw !== null && r.max ? Math.max(0, Math.min(1, r.raw / r.max))
        : r.success === true ? 1 : r.success === false ? 0 : null;
      onAnswerRef.current(block.id, { tries: (answerRef.current?.tries ?? 0) + 1, score: score ?? 0 }, [{
        id: interactionId(block.id),
        type: 'other',
        response: [],
        correctPattern: [],
        correct: r.success === true,
        neutral: r.success === null,
        weighting: d.points,
        description: d.title,
        latencyMs: Date.now() - started,
      }]);
    }, state)
      .then(() => setStatus('ready'))
      .catch(() => setStatus('error'));
    // nur einmal laden; h5p-standalone verwaltet den Inhalt danach selbst
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!content.h5p) {
    return (
      <div className="sc-note" role="note">
        „{d.title}“ ist ein H5P-Inhalt. Er läuft auf einer Lernplattform (SCORM-Paket), nicht in der Offline-Fassung.
      </div>
    );
  }
  return (
    <div className="sc-h5p" role="group" aria-label={d.title}>
      {status === 'loading' && <p className="sc-note">H5P-Inhalt wird geladen …</p>}
      {status === 'error' && <p className="sc-note" role="alert">Dieser H5P-Inhalt ließ sich nicht laden.</p>}
      <div ref={ref} />
      {answer && d.completion !== 'seen' && status === 'ready' && (
        <p className="sc-feedback sc-info" role="status">Bearbeitet{d.points ? `: ${Math.round(answer.score * d.points * 10) / 10} von ${d.points} Punkten` : ''}.</p>
      )}
    </div>
  );
}
