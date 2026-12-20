// Fortschritt, Bewertung und Freischaltung – reine Logik.
//
// - Text, Bild: erledigt, sobald gesehen (≥ 50 % im Sichtfeld).
// - Aufgaben (Auswahlfrage, Lückentext): erledigt, sobald beantwortet – letzter Versuch zählt.
// - Erreichbare Punkte: Summe ``points`` aller sichtbaren Aufgaben mit points > 0.
//   Kurs-Prozent = erreicht / erreichbar × 100, gerundet; ohne Erreichbares keine Punkte.
// - completion = allLessons: abgeschlossen, wenn alle Blöcke erledigt sind.
//   completion = passingScore: abgeschlossen, sobald die Grenze erreicht ist.
// - passed/failed nur bei passingScore > 0; failed erst, wenn alle bewerteten
//   Aufgaben beantwortet sind und die Grenze verfehlt ist.
// - Freischalten: Lektion i ist gesperrt, wenn eine frühere Lektion j
//   (navigation = sequential und j nicht erledigt) oder
//   (j.gateAfter und nicht alle Pflichtblöcke von j erledigt).
import type { Block, CourseDoc, Lesson } from '../types';

export interface Answer {
  tries: number;
  /** Anteil 0–1 der Blockpunkte im letzten Versuch. */
  score: number;
}

export interface State {
  lesson: number;
  done: Set<string>;
  answers: Map<string, Answer>;
  /** Innerer H5P-Zustand je Block (nur SCORM 2004, Stufe 5.6). */
  h5pStates?: Map<string, string>;
}

export const SCORED_TYPES = new Set(['choice', 'gapfill', 'match', 'sort', 'h5p']);

/** Aufgabe = erledigt erst durch Beantworten. H5P mit completion „seen“ zählt wie Text. */
export function isTask(b: Block): boolean {
  if (b.type === 'h5p') return (b.data as { completion?: string }).completion !== 'seen';
  return SCORED_TYPES.has(b.type);
}

export function isScored(b: Block): boolean {
  return isTask(b) && Number((b.data as { points?: number }).points ?? 0) > 0;
}

export function allBlocks(course: CourseDoc): Block[] {
  return course.lessons.flatMap((l) => l.blocks);
}

export function blockIds(course: CourseDoc): string[] {
  return allBlocks(course).map((b) => b.id);
}

export function lessonDone(lesson: Lesson, done: Set<string>): boolean {
  return lesson.blocks.every((b) => done.has(b.id));
}

export function requiredDone(lesson: Lesson, done: Set<string>): boolean {
  return lesson.blocks.filter((b) => b.requiresCompletion).every((b) => done.has(b.id));
}

export function locked(course: CourseDoc, index: number, done: Set<string>): boolean {
  for (let j = 0; j < index; j++) {
    const l = course.lessons[j];
    if (course.settings.navigation === 'sequential' && !lessonDone(l, done)) return true;
    if (l.gateAfter && !requiredDone(l, done)) return true;
  }
  return false;
}

export function progressMeasure(course: CourseDoc, done: Set<string>): number {
  const ids = blockIds(course);
  if (!ids.length) return 1;
  return ids.filter((id) => done.has(id)).length / ids.length;
}

/** Punkte in Prozent (0–100, gerundet) oder null ohne bewertete Aufgaben. */
export function scorePercent(course: CourseDoc, answers: Map<string, Answer>): number | null {
  const scored = allBlocks(course).filter(isScored);
  const reachable = scored.reduce((sum, b) => sum + Number((b.data as { points: number }).points), 0);
  if (!reachable) return null;
  const reached = scored.reduce(
    (sum, b) => sum + Number((b.data as { points: number }).points) * (answers.get(b.id)?.score ?? 0), 0);
  return Math.round((reached / reachable) * 100);
}

export interface Outcome {
  complete: boolean;
  passed: boolean | null; // null = ohne Bewertung bzw. noch offen
  score: number | null;
  progress: number;
}

export function outcome(course: CourseDoc, done: Set<string>, answers: Map<string, Answer> = new Map()): Outcome {
  const allDone = course.lessons.every((l) => lessonDone(l, done));
  const score = scorePercent(course, answers);
  const passing = course.settings.passingScore;
  let passed: boolean | null = null;
  if (passing > 0 && score !== null) {
    const allAnswered = allBlocks(course).filter(isScored).every((b) => answers.has(b.id));
    if (score >= passing) passed = true;
    else if (allAnswered) passed = false;
  }
  const byScore = course.settings.completion === 'passingScore' && passing > 0 && score !== null;
  const complete = byScore ? passed === true : allDone;
  return { complete, passed, score, progress: progressMeasure(course, done) };
}

// --- suspend_data -----------------------------------------------------------
// Kompakt, weil SCORM 1.2 nur 4096 Zeichen erlaubt:
//   "2;<Lektion>;<n>;<Bitmap erledigt, base64url>;<Antworten>"
// n = Anzahl Blöcke; passt sie nicht mehr (neue Kursversion), zählt nur die Lektion.
// Antworten: "<Blockindex>.<Versuche>.<Prozent>" (base36), durch Komma getrennt.
// Optional ein sechster Teil: H5P-Zustände als base64url(JSON {Blockindex: Zustand}),
// nur bei SCORM 2004 und nur, solange das Budget reicht (ADR 0002, Stufe 5.6).
// Version 1 (Stufe 3, ohne Antworten) wird weiter gelesen.

function toB64(bytes: Uint8Array): string {
  let s = '';
  bytes.forEach((b) => { s += String.fromCharCode(b); });
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromB64(text: string): Uint8Array {
  const s = atob(text.replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

function strToB64(text: string): string {
  return toB64(new TextEncoder().encode(text));
}

function b64ToStr(text: string): string {
  return new TextDecoder().decode(fromB64(text));
}

export const SUSPEND_LIMIT_2004 = 64000;

export function encodeState(course: CourseDoc, state: State, budget = 0): string {
  const ids = blockIds(course);
  const bits = new Uint8Array(Math.ceil(ids.length / 8));
  const answers: string[] = [];
  ids.forEach((id, i) => {
    if (state.done.has(id)) bits[i >> 3] |= 1 << (i & 7);
    const a = state.answers.get(id);
    if (a) answers.push(`${i.toString(36)}.${a.tries.toString(36)}.${Math.round(a.score * 100).toString(36)}`);
  });
  const base = `2;${state.lesson};${ids.length};${toB64(bits)};${answers.join(',')}`;
  if (budget > 0 && state.h5pStates?.size) {
    const byIndex: Record<string, string> = {};
    ids.forEach((id, i) => {
      const s = state.h5pStates!.get(id);
      if (s) byIndex[i.toString(36)] = s;
    });
    const extra = `;${strToB64(JSON.stringify(byIndex))}`;
    if (base.length + extra.length <= budget) return base + extra;
  }
  return base;
}

export function decodeState(course: CourseDoc, raw: string | null | undefined): State | null {
  if (!raw) return null;
  const parts = raw.split(';');
  const v1 = parts[0] === '1' && parts.length === 4;
  const v2 = parts[0] === '2' && (parts.length === 5 || parts.length === 6);
  if (!v1 && !v2) return null;
  const lesson = Math.min(Math.max(0, Number.parseInt(parts[1], 10) || 0), course.lessons.length - 1);
  const ids = blockIds(course);
  const done = new Set<string>();
  const answers = new Map<string, Answer>();
  if (Number.parseInt(parts[2], 10) === ids.length) {
    try {
      const bits = fromB64(parts[3]);
      ids.forEach((id, i) => {
        if (bits[i >> 3] & (1 << (i & 7))) done.add(id);
      });
    } catch {
      // kaputter Stand: nur die Lektion übernehmen
    }
    if (v2 && parts[4]) {
      for (const item of parts[4].split(',')) {
        const [i, tries, pct] = item.split('.').map((x) => Number.parseInt(x, 36));
        if (Number.isInteger(i) && ids[i] && Number.isInteger(tries) && Number.isInteger(pct)) {
          answers.set(ids[i], { tries, score: Math.min(1, Math.max(0, pct / 100)) });
        }
      }
    }
  }
  const h5pStates = new Map<string, string>();
  if (v2 && parts.length === 6 && Number.parseInt(parts[2], 10) === ids.length) {
    try {
      const byIndex = JSON.parse(b64ToStr(parts[5])) as Record<string, string>;
      for (const [k, v] of Object.entries(byIndex)) {
        const id = ids[Number.parseInt(k, 36)];
        if (id && typeof v === 'string') h5pStates.set(id, v);
      }
    } catch {
      // Zustand verworfen: H5P beginnt von vorn
    }
  }
  return h5pStates.size ? { lesson, done, answers, h5pStates } : { lesson, done, answers };
}

// --- Zeitformate ------------------------------------------------------------

/** SCORM 1.2 CMITimespan: HHHH:MM:SS.SS */
export function time12(ms: number): string {
  const total = Math.max(0, ms) / 1000;
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return `${String(Math.min(h, 9999)).padStart(4, '0')}:${String(m).padStart(2, '0')}:${s.toFixed(2).padStart(5, '0')}`;
}

/** SCORM 2004 timeinterval (ISO 8601): PT#H#M#S */
export function time2004(ms: number): string {
  const total = Math.max(0, Math.round(ms / 10) / 100);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = Math.round((total % 60) * 100) / 100;
  return `PT${h ? `${h}H` : ''}${m ? `${m}M` : ''}${s}S`;
}
