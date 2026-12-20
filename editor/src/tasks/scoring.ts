// Auswerten von Auswahlfrage und Lückentext (Stufe 4.1, 4.2). Reine Funktionen,
// von Player und Tests genutzt.
import { gapsOf, type Gap, type Segment } from './gapSyntax';

export interface ChoiceOption {
  id: string;
  text: string;
  correct: boolean;
  feedback?: string;
}

export interface ChoiceData {
  mode: 'single' | 'multiple' | 'truefalse';
  question: string;
  options?: ChoiceOption[];
  answer?: boolean;
  shuffle?: boolean;
  points: number;
  maxTries?: number;
  showSolution?: boolean;
  feedback?: { correct?: string; incorrect?: string };
  image?: { media: string; alt: string };
}

export interface GapfillData {
  instruction?: string;
  mode: 'type' | 'select';
  segments: Segment[];
  caseSensitive?: boolean;
  trimSpaces?: boolean;
  points: number;
  scoring: 'perGap' | 'allOrNothing';
  maxTries?: number;
  showSolution?: boolean;
}

export interface Result {
  /** Anteil 0–1 der Blockpunkte. */
  score: number;
  correct: boolean;
}

/** Auswahlfrage: ``response`` = gewählte Kennungen; bei Wahr/Falsch ``['true']``/``['false']``. */
export function scoreChoice(d: ChoiceData, response: string[]): Result {
  if (d.mode === 'truefalse') {
    const ok = response.length === 1 && response[0] === String(d.answer);
    return { score: ok ? 1 : 0, correct: ok };
  }
  const correct = new Set((d.options ?? []).filter((o) => o.correct).map((o) => o.id));
  const chosen = new Set(response);
  const ok = correct.size === chosen.size && [...correct].every((id) => chosen.has(id));
  return { score: ok ? 1 : 0, correct: ok };
}

export function normalize(value: string, d: Pick<GapfillData, 'caseSensitive' | 'trimSpaces'>): string {
  let v = value.normalize('NFC');
  if (d.trimSpaces !== false) v = v.trim().replace(/\s+/g, ' ');
  if (!d.caseSensitive) v = v.toLocaleLowerCase('de');
  return v;
}

export function gapCorrect(gap: Gap, value: string, d: GapfillData): boolean {
  const v = normalize(value, d);
  return gap.answers.some((a) => normalize(a, d) === v);
}

/** Lückentext: ``response`` = Eingabe je Lückenkennung. */
export function scoreGapfill(d: GapfillData, response: Record<string, string>): Result & { gaps: Record<string, boolean> } {
  const gaps = gapsOf(d.segments);
  const perGap: Record<string, boolean> = {};
  for (const g of gaps) perGap[g.gap] = gapCorrect(g, response[g.gap] ?? '', d);
  const right = Object.values(perGap).filter(Boolean).length;
  const all = gaps.length > 0 && right === gaps.length;
  const score = d.scoring === 'allOrNothing' ? (all ? 1 : 0) : gaps.length ? right / gaps.length : 0;
  return { score, correct: all, gaps: perGap };
}

/** Feste Mischung je Block (gleiche Reihenfolge nach Neuladen). */
export function shuffled<T>(items: T[], seed: string): T[] {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  const out = items.slice();
  for (let i = out.length - 1; i > 0; i--) {
    h = Math.imul(h ^ (h >>> 15), 2246822507) ^ Math.imul(h ^ (h >>> 13), 3266489909);
    const j = ((h >>> 0) % (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

/** Auswahlliste für eine Lücke im Modus „auswählen“: richtige + falsche, gemischt. */
export function gapChoices(gap: Gap, seed: string): string[] {
  return shuffled([gap.answers[0], ...(gap.distractors ?? [])], `${seed}:${gap.gap}`);
}

// --- Zuordnen und Reihenfolge (Stufe 9b) -------------------------------------

export interface MatchPair {
  id: string;
  left: { text?: string; image?: { media: string; alt: string } };
  right: string;
}

export interface MatchData {
  instruction?: string;
  pairs: MatchPair[];
  distractors?: { id: string; text: string }[];
  points: number;
  scoring: 'perItem' | 'allOrNothing';
  maxTries?: number;
  showSolution?: boolean;
  feedback?: { correct?: string; incorrect?: string };
}

export interface SortData {
  instruction?: string;
  items: { id: string; text: string }[];
  points: number;
  scoring: 'perItem' | 'allOrNothing';
  maxTries?: number;
  showSolution?: boolean;
  feedback?: { correct?: string; incorrect?: string };
}

function partial(right: number, total: number, scoring: 'perItem' | 'allOrNothing'): Result {
  const all = total > 0 && right === total;
  return { score: scoring === 'allOrNothing' ? (all ? 1 : 0) : total ? right / total : 0, correct: all };
}

/** Zuordnen: ``response`` = rechte Kennung je linker Kennung (Paar-ID bzw. Ablenker-ID). */
export function scoreMatch(d: MatchData, response: Record<string, string>): Result & { pairs: Record<string, boolean> } {
  const pairs: Record<string, boolean> = {};
  for (const p of d.pairs) pairs[p.id] = response[p.id] === p.id;
  return { ...partial(Object.values(pairs).filter(Boolean).length, d.pairs.length, d.scoring), pairs };
}

/** Rechte Auswahl für Zuordnen: alle rechten Einträge und Ablenker, fest gemischt. */
export function matchChoices(d: MatchData, seed: string): { id: string; text: string }[] {
  return shuffled([...d.pairs.map((p) => ({ id: p.id, text: p.right })), ...(d.distractors ?? [])], `${seed}:r`);
}

/** Reihenfolge: ``order`` = Kennungen in der gelegten Reihenfolge. */
export function scoreSort(d: SortData, order: string[]): Result & { places: boolean[] } {
  const places = d.items.map((item, i) => order[i] === item.id);
  return { ...partial(places.filter(Boolean).length, d.items.length, d.scoring), places };
}

/** Startreihenfolge: gemischt, aber nie schon richtig. */
export function sortStart(d: SortData, seed: string): string[] {
  const ids = d.items.map((i) => i.id);
  let out = shuffled(ids, seed);
  if (out.every((id, i) => id === ids[i])) out = [...out.slice(1), out[0]];
  return out;
}

/** Ein Eintrag eine Stelle nach oben (-1) oder unten (+1). */
export function moved(order: string[], index: number, delta: -1 | 1): string[] {
  const j = index + delta;
  if (j < 0 || j >= order.length) return order;
  const out = order.slice();
  [out[index], out[j]] = [out[j], out[index]];
  return out;
}
