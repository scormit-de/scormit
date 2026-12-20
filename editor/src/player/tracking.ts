// Tracking-Schicht (Stufe 3.2): scorm12, scorm2004, none.
// Der Player setzt Status und Erfolg selbst (V1),
// Sitzungszeit beim Beenden und bei pagehide (V9).
import type { Outcome } from './progress';
import { time12, time2004 } from './progress';

export interface Resume {
  suspendData: string | null;
  location: string | null;
}

/** Eine beantwortete Aufgabe (bzw. Lücke) für cmi.interactions (Stufe 4, V8). */
export interface InteractionRecord {
  id: string;
  type: 'choice' | 'true-false' | 'fill-in' | 'matching' | 'sequencing' | 'other';
  /** Gewählte Kennungen (choice), "true"/"false" (true-false), eingegebener Text (fill-in),
   *  Paare "links.rechts" (matching) bzw. Kennungen in Reihenfolge (sequencing). */
  response: string[];
  correctPattern: string[];
  correct: boolean;
  /** Ergebnis „neutral“ (z. B. H5P ohne richtig/falsch). */
  neutral?: boolean;
  weighting: number;
  /** Nur 2004: Frage samt Zuordnung der Antwort-Kennungen. */
  description: string;
  latencyMs: number;
}

export interface Tracker {
  readonly kind: 'scorm12' | 'scorm2004' | 'none';
  /** Verbindung zum LMS steht (sonst läuft der Kurs ohne Meldung). */
  readonly connected: boolean;
  start(): Resume;
  report(outcome: Outcome, suspendData: string, location: string): void;
  interaction(rec: InteractionRecord): void;
  finish(): void;
}

const pad = (n: number, w = 2) => String(n).padStart(w, '0');

/** Vor dem Beenden (pagehide) noch einmal den neuesten Stand melden (H5P-Zustand, 5.6). */
export const beforeFinish: Array<() => void> = [];

type Api12 = {
  LMSInitialize(a: string): string;
  LMSFinish(a: string): string;
  LMSGetValue(k: string): string;
  LMSSetValue(k: string, v: string): string;
  LMSCommit(a: string): string;
};
type Api2004 = {
  Initialize(a: string): string;
  Terminate(a: string): string;
  GetValue(k: string): string;
  SetValue(k: string, v: string): string;
  Commit(a: string): string;
};

/** SCORM-API im Fenster, in Eltern (bis 10 Ebenen) oder im Öffner suchen. */
export function findApi<T>(name: 'API' | 'API_1484_11', start: Window = window): T | null {
  const look = (w: Window | null): T | null => {
    let win: Window | null = w;
    for (let i = 0; win && i < 10; i++) {
      try {
        const api = (win as unknown as Record<string, unknown>)[name];
        if (api) return api as T;
      } catch {
        return null; // fremder Ursprung
      }
      if (win.parent === win) break;
      win = win.parent;
    }
    return null;
  };
  let opener: Window | null = null;
  try {
    opener = start.opener as Window | null;
  } catch {
    opener = null;
  }
  return look(start) ?? look(opener);
}

const COMMIT_EVERY_MS = 2000;

abstract class ScormTracker<A> implements Tracker {
  abstract readonly kind: 'scorm12' | 'scorm2004';
  protected api: A | null;
  protected started = Date.now();
  protected finished = false;
  protected lastCommit = 0;
  protected pending = false;
  protected complete = false;
  private timer: number | undefined;

  constructor(api: A | null) {
    this.api = api;
  }

  get connected() {
    return this.api !== null;
  }

  abstract start(): Resume;
  protected abstract write(outcome: Outcome, suspendData: string, location: string): void;
  protected abstract commit(): void;
  protected abstract close(): void;
  protected abstract writeInteraction(rec: InteractionRecord): void;

  interaction(rec: InteractionRecord) {
    if (!this.api || this.finished) return;
    this.writeInteraction(rec);
    this.pending = true;
  }

  report(outcome: Outcome, suspendData: string, location: string) {
    if (!this.api || this.finished) return;
    this.write(outcome, suspendData, location);
    this.pending = true;
    const now = Date.now();
    // Abschluss sofort melden, sonst höchstens alle 2 s committen.
    if (outcome.complete && !this.complete) {
      this.complete = true;
      this.flush();
    } else if (now - this.lastCommit >= COMMIT_EVERY_MS) {
      this.flush();
    } else {
      window.clearTimeout(this.timer);
      this.timer = window.setTimeout(() => this.flush(), COMMIT_EVERY_MS - (now - this.lastCommit));
    }
  }

  protected flush() {
    if (!this.api || !this.pending) return;
    window.clearTimeout(this.timer);
    this.commit();
    this.pending = false;
    this.lastCommit = Date.now();
  }

  finish() {
    if (!this.api || this.finished) return;
    this.finished = true;
    window.clearTimeout(this.timer);
    this.close();
  }
}

export class Scorm12Tracker extends ScormTracker<Api12> {
  readonly kind = 'scorm12' as const;
  private status = '';

  start(): Resume {
    if (!this.api) return { suspendData: null, location: null };
    this.api.LMSInitialize('');
    this.status = this.api.LMSGetValue('cmi.core.lesson_status');
    if (this.status === 'not attempted' || this.status === '') {
      this.api.LMSSetValue('cmi.core.lesson_status', 'incomplete');
      this.status = 'incomplete';
    }
    this.complete = ['completed', 'passed', 'failed'].includes(this.status);
    const entry = this.api.LMSGetValue('cmi.core.entry');
    const resume = entry === 'resume';
    return {
      suspendData: resume ? this.api.LMSGetValue('cmi.suspend_data') || null : null,
      location: resume ? this.api.LMSGetValue('cmi.core.lesson_location') || null : null,
    };
  }

  protected write(o: Outcome, suspendData: string, location: string) {
    const api = this.api!;
    let status = o.complete ? 'completed' : 'incomplete';
    if (o.passed === true) status = 'passed';
    else if (o.passed === false) status = 'failed';
    // Nicht zurückfallen: was einmal abgeschlossen war, bleibt es.
    if (['completed', 'passed', 'failed'].includes(this.status) && status === 'incomplete') status = this.status;
    if (status !== this.status) {
      api.LMSSetValue('cmi.core.lesson_status', status);
      this.status = status;
    }
    if (o.score !== null) {
      api.LMSSetValue('cmi.core.score.min', '0');
      api.LMSSetValue('cmi.core.score.max', '100');
      api.LMSSetValue('cmi.core.score.raw', String(Math.round(o.score)));
    }
    api.LMSSetValue('cmi.suspend_data', suspendData.slice(0, 4096));
    api.LMSSetValue('cmi.core.lesson_location', location.slice(0, 255));
    api.LMSSetValue('cmi.core.exit', o.complete ? '' : 'suspend');
  }

  protected writeInteraction(rec: InteractionRecord) {
    const api = this.api!;
    const n = Number.parseInt(api.LMSGetValue('cmi.interactions._count'), 10) || 0;
    const fmt = (v: string[]) => rec.type === 'true-false'
      ? (v[0] === 'true' ? 't' : 'f')
      : rec.type === 'choice' || rec.type === 'matching' || rec.type === 'sequencing' ? v.join(',') : (v[0] ?? '');
    const now = new Date();
    const k = `cmi.interactions.${n}`;
    api.LMSSetValue(`${k}.id`, rec.id);
    api.LMSSetValue(`${k}.type`, rec.type === 'other' ? 'performance' : rec.type);
    api.LMSSetValue(`${k}.time`, `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`);
    api.LMSSetValue(`${k}.weighting`, String(rec.weighting));
    if (rec.response.length) api.LMSSetValue(`${k}.student_response`, fmt(rec.response).slice(0, 255));
    if (rec.correctPattern.length) api.LMSSetValue(`${k}.correct_responses.0.pattern`, fmt(rec.correctPattern).slice(0, 255));
    api.LMSSetValue(`${k}.result`, rec.neutral ? 'neutral' : rec.correct ? 'correct' : 'wrong');
    api.LMSSetValue(`${k}.latency`, time12(rec.latencyMs));
  }

  protected commit() {
    this.api!.LMSCommit('');
  }

  protected close() {
    const api = this.api!;
    api.LMSSetValue('cmi.core.session_time', time12(Date.now() - this.started));
    api.LMSSetValue('cmi.core.exit', this.complete ? '' : 'suspend');
    api.LMSCommit('');
    api.LMSFinish('');
  }
}

export class Scorm2004Tracker extends ScormTracker<Api2004> {
  readonly kind = 'scorm2004' as const;

  start(): Resume {
    if (!this.api) return { suspendData: null, location: null };
    this.api.Initialize('');
    const completion = this.api.GetValue('cmi.completion_status');
    this.complete = completion === 'completed';
    if (completion === 'unknown' || completion === 'not attempted' || completion === '') {
      this.api.SetValue('cmi.completion_status', 'incomplete');
    }
    const resume = this.api.GetValue('cmi.entry') === 'resume';
    return {
      suspendData: resume ? this.api.GetValue('cmi.suspend_data') || null : null,
      location: resume ? this.api.GetValue('cmi.location') || null : null,
    };
  }

  protected write(o: Outcome, suspendData: string, location: string) {
    const api = this.api!;
    const complete = o.complete || this.complete;
    api.SetValue('cmi.completion_status', complete ? 'completed' : 'incomplete');
    api.SetValue('cmi.progress_measure', (complete ? 1 : o.progress).toFixed(2));
    if (o.passed !== null) api.SetValue('cmi.success_status', o.passed ? 'passed' : 'failed');
    if (o.score !== null) {
      api.SetValue('cmi.score.min', '0');
      api.SetValue('cmi.score.max', '100');
      api.SetValue('cmi.score.raw', String(Math.round(o.score)));
      api.SetValue('cmi.score.scaled', (o.score / 100).toFixed(2));
    }
    api.SetValue('cmi.suspend_data', suspendData.slice(0, 64000));
    api.SetValue('cmi.location', location.slice(0, 1000));
    api.SetValue('cmi.exit', complete ? 'normal' : 'suspend');
  }

  protected writeInteraction(rec: InteractionRecord) {
    const api = this.api!;
    const n = Number.parseInt(api.GetValue('cmi.interactions._count'), 10) || 0;
    const clean = (v: string) => v.replace(/\[,\]/g, ',').slice(0, 250);
    const fmt = (v: string[]) => rec.type === 'true-false'
      ? (v[0] === 'true' ? 'true' : 'false')
      : rec.type === 'matching' ? v.map((pair) => clean(pair).replace('.', '[.]')).join('[,]') : v.map(clean).join('[,]');
    const k = `cmi.interactions.${n}`;
    api.SetValue(`${k}.id`, rec.id);
    api.SetValue(`${k}.type`, rec.type);
    api.SetValue(`${k}.timestamp`, new Date().toISOString().slice(0, 19));
    api.SetValue(`${k}.weighting`, String(rec.weighting));
    if (rec.response.length) api.SetValue(`${k}.learner_response`, fmt(rec.response));
    if (rec.correctPattern.length) api.SetValue(`${k}.correct_responses.0.pattern`, fmt(rec.correctPattern));
    api.SetValue(`${k}.result`, rec.neutral ? 'neutral' : rec.correct ? 'correct' : 'incorrect');
    api.SetValue(`${k}.latency`, time2004(rec.latencyMs));
    api.SetValue(`${k}.description`, rec.description.slice(0, 250));
  }

  protected commit() {
    this.api!.Commit('');
  }

  protected close() {
    const api = this.api!;
    api.SetValue('cmi.session_time', time2004(Date.now() - this.started));
    api.SetValue('cmi.exit', this.complete ? 'normal' : 'suspend');
    api.Commit('');
    api.Terminate('');
  }
}

/** Ohne LMS (Offline-HTML): Stand im Browser, falls Speicher erlaubt ist. */
export class LocalTracker implements Tracker {
  readonly kind = 'none' as const;
  readonly connected = false;
  private key: string;

  constructor(courseId: string, version: number | null) {
    this.key = `scormit:${courseId}:${version ?? 'draft'}`;
  }

  start(): Resume {
    try {
      const raw = window.localStorage.getItem(this.key);
      if (!raw) return { suspendData: null, location: null };
      const parsed = JSON.parse(raw) as Resume;
      return { suspendData: parsed.suspendData ?? null, location: parsed.location ?? null };
    } catch {
      return { suspendData: null, location: null };
    }
  }

  report(_o: Outcome, suspendData: string, location: string) {
    try {
      window.localStorage.setItem(this.key, JSON.stringify({ suspendData, location }));
    } catch {
      // Speicher gesperrt (z. B. Sandbox): Fortschritt nur für diese Sitzung
    }
  }

  interaction(_rec: InteractionRecord) {}

  finish() {}
}

export function createTracker(kind: 'scorm12' | 'scorm2004' | 'none', courseId: string, version: number | null): Tracker {
  if (kind === 'scorm12') return new Scorm12Tracker(findApi<Api12>('API'));
  if (kind === 'scorm2004') return new Scorm2004Tracker(findApi<Api2004>('API_1484_11'));
  return new LocalTracker(courseId, version);
}
