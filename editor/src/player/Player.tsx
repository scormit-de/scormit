// Player (Stufe 3.1): Kursnavigation, Fortschritt, Lektionswechsel, Theme.
// Tastatur: Sprunglink, alle Bedienelemente sind Buttons/Links, Fokus wandert beim
// Lektionswechsel auf die Lektionsüberschrift.
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import type { Block } from '../types';
import { mediaSrc, type PackageContent } from './content';
import { decodeState, encodeState, isTask, lessonDone, locked, outcome, SUSPEND_LIMIT_2004, type Answer, type State } from './progress';
import { H5PBlock } from './H5PBlock';
import { MediaBlock } from './MediaBlock';
import { AccordionBlock, MatchTask, SortTask } from './Arrange';
import { MathText, Tex } from '../math/MathText';
import { currentState } from './h5pRuntime';
import { RichText } from './RichText';
import { ChoiceTask, GapfillTask } from './Tasks';
import { beforeFinish, type InteractionRecord, type Tracker } from './tracking';

const FONT_FAMILY: Record<string, string> = {
  system: 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
  'atkinson-hyperlegible': '"Atkinson Hyperlegible", system-ui, sans-serif',
  'open-sans': '"Open Sans", system-ui, sans-serif',
  andika: 'Andika, system-ui, sans-serif',
};

/** Schwarz oder Weiß auf der Hauptfarbe, je nachdem, was besser lesbar ist. */
export function onColor(hex: string): string {
  const c = (i: number) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const l = 0.2126 * c(1) + 0.7152 * c(3) + 0.0722 * c(5);
  return (1.05 / (l + 0.05)) >= ((l + 0.05) / 0.05) ? '#ffffff' : '#000000';
}

function useSeen(onSeen: (id: string) => void) {
  const observer = useRef<IntersectionObserver | null>(null);
  const cb = useRef(onSeen);
  cb.current = onSeen;
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return;
    observer.current = new IntersectionObserver((entries) => {
      for (const e of entries) {
        const tallEnough = e.intersectionRect.height >= window.innerHeight * 0.5;
        if (e.isIntersecting && (e.intersectionRatio >= 0.5 || tallEnough)) {
          cb.current((e.target as HTMLElement).dataset.block!);
          observer.current?.unobserve(e.target);
        }
      }
    }, { threshold: [0, 0.25, 0.5, 0.75, 1] });
    return () => observer.current?.disconnect();
  }, []);
  return useCallback((el: HTMLElement | null) => {
    if (!el) return;
    if (observer.current) observer.current.observe(el);
    else cb.current(el.dataset.block!); // ohne IntersectionObserver: sofort als gesehen zählen
  }, []);
}

interface BlockViewProps {
  block: Block;
  content: PackageContent;
  answer: Answer | undefined;
  onAnswer: (blockId: string, answer: Answer, records: InteractionRecord[]) => void;
  onDone: (blockId: string) => void;
  h5pState?: string;
}

/** Blöcke, die selbst melden, wann sie erledigt sind (nicht schon beim Sehen). */
const SELF_REPORTING = new Set(['media', 'accordion']);

function BlockView({ block, content, answer, onAnswer, onDone, h5pState }: BlockViewProps) {
  if (block.type === 'h5p') return <H5PBlock block={block} content={content} answer={answer} onAnswer={onAnswer} state={h5pState} />;
  if (block.type === 'text') return <RichText data={block.data} />;
  if (block.type === 'accordion') return <AccordionBlock block={block} onDone={onDone} />;
  if (block.type === 'match') return <MatchTask block={block} content={content} answer={answer} onAnswer={onAnswer} />;
  if (block.type === 'sort') return <SortTask block={block} content={content} answer={answer} onAnswer={onAnswer} />;
  if (block.type === 'media') return <MediaBlock block={block} content={content} onDone={onDone} />;
  if (block.type === 'math') {
    const d = block.data as { latex: string; alt?: string; caption?: string };
    return (
      <figure className="sc-figure sc-math-block">
        <Tex latex={d.latex} display label={d.alt} />
        {d.caption && <figcaption><MathText text={d.caption} /></figcaption>}
      </figure>
    );
  }
  if (block.type === 'choice') return <ChoiceTask block={block} content={content} answer={answer} onAnswer={onAnswer} />;
  if (block.type === 'gapfill') return <GapfillTask block={block} content={content} answer={answer} onAnswer={onAnswer} />;
  if (block.type === 'image') {
    const d = block.data as { media?: string; decorative?: boolean; alt?: string; caption?: string; credit?: string; width?: string };
    const src = mediaSrc(content, d.media);
    return (
      <figure className={`sc-figure sc-w-${d.width ?? 'full'}`}>
        {src ? <img src={src} alt={d.decorative ? '' : d.alt ?? ''} loading="lazy" /> : <div className="sc-missing">Bild fehlt</div>}
        {(d.caption || d.credit) && (
          <figcaption>
            <MathText text={d.caption} />
            {d.credit && <small className="sc-credit">{d.credit}</small>}
          </figcaption>
        )}
      </figure>
    );
  }
  return (
    <div className="sc-note" role="note">
      Dieser Inhalt kann in dieser Version des Players noch nicht angezeigt werden.
    </div>
  );
}

interface Props {
  content: PackageContent;
  tracker: Tracker;
  resume: { suspendData: string | null; location: string | null };
}

export function Player({ content, tracker, resume }: Props) {
  const { course } = content;
  const initial = useMemo<State>(() => {
    const decoded = decodeState(course, resume.suspendData);
    const lesson = Number.parseInt(resume.location ?? '', 10);
    return {
      lesson: Number.isInteger(lesson) && lesson >= 0 && lesson < course.lessons.length ? lesson : decoded?.lesson ?? 0,
      done: decoded?.done ?? new Set(),
      answers: decoded?.answers ?? new Map(),
      h5pStates: decoded?.h5pStates,
    };
  }, [course, resume]);
  const [state, setState] = useState<State>(initial);
  const [navOpen, setNavOpen] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const firstRender = useRef(true);

  const result = outcome(course, state.done, state.answers);
  const lesson = course.lessons[state.lesson];

  // Bei SCORM 2004 auch den inneren H5P-Zustand mitschicken, solange das Budget reicht (5.6).
  const h5pIds = useMemo(() => course.lessons.flatMap((l) => l.blocks.filter((b) => b.type === 'h5p').map((b) => b.id)), [course]);
  const suspend = useCallback((s: State) => {
    if (tracker.kind !== 'scorm2004' || !h5pIds.length) return encodeState(course, s);
    const states = new Map(s.h5pStates ?? []);
    h5pIds.forEach((id) => { const cur = currentState(id); if (cur) states.set(id, cur); });
    return encodeState(course, { ...s, h5pStates: states }, SUSPEND_LIMIT_2004);
  }, [course, tracker, h5pIds]);

  // Jede Änderung an Fortschritt oder Lektion melden.
  useEffect(() => {
    tracker.report(result, suspend(state), String(state.lesson));
  }, [state, tracker, course]); // eslint-disable-line react-hooks/exhaustive-deps

  // Beim Verlassen den neuesten H5P-Zustand mitgeben.
  const latest = useRef({ state, result });
  latest.current = { state, result };
  useEffect(() => {
    const hook = () => tracker.report(latest.current.result, suspend(latest.current.state), String(latest.current.state.lesson));
    beforeFinish.push(hook);
    return () => { beforeFinish.splice(beforeFinish.indexOf(hook), 1); };
  }, [tracker, suspend]);

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    headingRef.current?.focus();
    window.scrollTo({ top: 0 });
  }, [state.lesson]);

  const taskIds = useMemo(() => new Set(course.lessons.flatMap((l) => l.blocks
    .filter((b) => isTask(b) || SELF_REPORTING.has(b.type)).map((b) => b.id))), [course]);
  const markDone = useCallback((id: string) => {
    setState((s) => (s.done.has(id) ? s : { ...s, done: new Set(s.done).add(id) }));
  }, []);
  const markSeen = useCallback((id: string) => {
    if (taskIds.has(id)) return; // Aufgaben und Medien melden selbst, wann sie erledigt sind
    markDone(id);
  }, [taskIds, markDone]);

  const onAnswer = useCallback((blockId: string, answer: Answer, records: InteractionRecord[]) => {
    records.forEach((r) => tracker.interaction(r));
    setState((s) => ({
      ...s,
      done: new Set(s.done).add(blockId),
      answers: new Map(s.answers).set(blockId, answer),
    }));
  }, [tracker]);
  const observe = useSeen(markSeen);

  const go = (index: number) => {
    if (index < 0 || index >= course.lessons.length || locked(course, index, state.done)) return;
    setState((s) => ({ ...s, lesson: index }));
    setNavOpen(false);
  };

  const nextLocked = state.lesson + 1 < course.lessons.length && locked(course, state.lesson + 1, state.done);
  const percent = Math.round(result.progress * 100);
  const style = {
    '--sc-primary': course.theme.primaryColor,
    '--sc-on-primary': onColor(course.theme.primaryColor),
    '--sc-font': FONT_FAMILY[course.theme.font] ?? FONT_FAMILY.system,
  } as CSSProperties;

  return (
    <div className="sc-player" style={style} lang={course.language}>
      <a className="sc-skip" href="#sc-main">Zum Inhalt springen</a>
      <header className="sc-header">
        <button type="button" className="sc-btn sc-nav-toggle" aria-expanded={navOpen} aria-controls="sc-nav"
                onClick={() => setNavOpen((o) => !o)}>
          <span aria-hidden="true">☰</span> Inhalt
        </button>
        <p className="sc-course-title">{course.title}</p>
        <div className="sc-progress" role="progressbar" aria-label="Fortschritt im Kurs"
             aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-valuetext={`${percent} Prozent`}>
          <div className="sc-progress-bar" style={{ width: `${percent}%` }} />
        </div>
      </header>

      <div className="sc-layout">
        <nav id="sc-nav" className={`sc-nav${navOpen ? ' sc-open' : ''}`} aria-label="Lektionen">
          <ol>
            {course.lessons.map((l, i) => {
              const isLocked = locked(course, i, state.done);
              const isDone = lessonDone(l, state.done);
              return (
                <li key={l.id}>
                  <button type="button" className="sc-lesson-link" disabled={isLocked}
                          aria-current={i === state.lesson ? 'step' : undefined} onClick={() => go(i)}>
                    <span className="sc-lesson-state" aria-hidden="true">{isLocked ? '🔒' : isDone ? '✓' : i + 1}</span>
                    <span>{l.title}</span>
                    <span className="sc-sr-only">{isLocked ? ' (gesperrt)' : isDone ? ' (erledigt)' : ''}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>

        <main id="sc-main" className="sc-main" tabIndex={-1}>
          <p className="sc-lesson-count">Lektion {state.lesson + 1} von {course.lessons.length}</p>
          <h1 ref={headingRef} tabIndex={-1} className="sc-lesson-title">{lesson.title}</h1>
          {lesson.blocks.map((b) => (
            <section key={b.id} ref={observe} data-block={b.id} className={`sc-block sc-block-${b.type}`}>
              <BlockView block={b} content={content} answer={state.answers.get(b.id)} onAnswer={onAnswer} onDone={markDone}
                         h5pState={initial.h5pStates?.get(b.id)} />
            </section>
          ))}
          {lesson.blocks.length === 0 && <p className="sc-note">Diese Lektion hat noch keinen Inhalt.</p>}

          {result.complete && state.lesson === course.lessons.length - 1 && (
            <div className="sc-done" role="status">Geschafft! Du hast den Kurs abgeschlossen.</div>
          )}

          <div className="sc-pager">
            <button type="button" className="sc-btn" disabled={state.lesson === 0} onClick={() => go(state.lesson - 1)}>
              ← Zurück
            </button>
            {state.lesson + 1 < course.lessons.length && (
              <button type="button" className="sc-btn sc-btn-primary" disabled={nextLocked}
                      aria-describedby={nextLocked ? 'sc-locked-hint' : undefined}
                      onClick={() => go(state.lesson + 1)}>
                Weiter →
              </button>
            )}
          </div>
          {nextLocked && (
            <p id="sc-locked-hint" className="sc-hint">Die nächste Lektion wird frei, wenn du diese durchgearbeitet hast.</p>
          )}
        </main>
      </div>

      <footer className="sc-footer">
        {content.legal.imprint && <a href={content.legal.imprint} target="_blank" rel="noopener noreferrer">Impressum</a>}
        {content.legal.privacy && <a href={content.legal.privacy} target="_blank" rel="noopener noreferrer">Datenschutz</a>}
        {!tracker.connected && tracker.kind !== 'none' && (
          <span className="sc-offline">Keine Lernplattform gefunden – der Fortschritt wird nicht gemeldet.</span>
        )}
      </footer>
    </div>
  );
}
