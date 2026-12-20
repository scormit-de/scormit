// Stufe 4: Lückensyntax, Auswertung, Bewertungsregeln (Tabelle mit 20 Fällen),
// suspend_data v2 und SCORM-Interaktionen gegen scorm-again.
import { Scorm12API, Scorm2004API } from 'scorm-again';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanChoice, NEW_CHOICE } from '../ChoiceBlockEditor';
import { cleanGapfill, NEW_GAPFILL } from '../GapfillBlockEditor';
import { decodeState, encodeState, locked, outcome, type Answer } from '../player/progress';
import { Scorm12Tracker, Scorm2004Tracker, findApi, type InteractionRecord } from '../player/tracking';
import type { Block, CourseDoc } from '../types';
import { validateBlock } from '../validate';
import { formatGaps, gapsOf, parseGaps } from './gapSyntax';
import { gapChoices, scoreChoice, scoreGapfill, shuffled, type ChoiceData, type GapfillData } from './scoring';

afterEach(() => {
  const w = window as unknown as Record<string, unknown>;
  delete w.API;
  delete w.API_1484_11;
});

describe('Lückensyntax', () => {
  it('Klammern, Alternativen, falsche Auswahl, Brüche', () => {
    const { segments, errors } = parseGaps('Ein halber Kuchen ist [1/2 | 0,5] Kuchen. Fluss: [Rhein ~ Elbe ~ Main].');
    expect(errors).toEqual([]);
    expect(segments).toEqual([
      'Ein halber Kuchen ist ', { gap: 'g1', answers: ['1/2', '0,5'] }, ' Kuchen. Fluss: ',
      { gap: 'g2', answers: ['Rhein'], distractors: ['Elbe', 'Main'] }, '.',
    ]);
    expect(formatGaps(segments)).toBe('Ein halber Kuchen ist [1/2 | 0,5] Kuchen. Fluss: [Rhein ~ Elbe ~ Main].');
  });

  it('maskierte Klammern bleiben Text, Tipps bleiben an ihrer Lücke', () => {
    const first = parseGaps('Index \\[1\\] ist [eins].');
    expect(first.segments[0]).toBe('Index [1] ist ');
    const withHint = first.segments.map((s) => (typeof s === 'string' ? s : { ...s, hint: 'Zahlwort' }));
    const again = parseGaps('Index \\[1\\] ist [eins | Eins].', withHint);
    expect(gapsOf(again.segments)[0]).toEqual({ gap: 'g1', answers: ['eins', 'Eins'], hint: 'Zahlwort' });
    expect(formatGaps(again.segments)).toBe('Index \\[1\\] ist [eins | Eins].');
  });

  it('verständliche Fehler', () => {
    expect(parseGaps('Ohne Lücke').errors[0]).toMatch(/mindestens eine Lücke/);
    expect(parseGaps('Offen [Berlin').errors[0]).toMatch(/nicht geschlossen/);
    expect(parseGaps('Leer [ ~ falsch]').errors[0]).toMatch(/keine richtige Antwort/);
  });
});

describe('Auswertung', () => {
  const single: ChoiceData = { ...NEW_CHOICE };
  const multi: ChoiceData = { mode: 'multiple', question: 'Q', points: 2, options: [
    { id: 'a', text: 'A', correct: true }, { id: 'b', text: 'B', correct: true }, { id: 'c', text: 'C', correct: false }] };

  it('Auswahlfrage: einfach, mehrfach (alles oder nichts), wahr/falsch', () => {
    expect(scoreChoice(single, ['a'])).toEqual({ score: 1, correct: true });
    expect(scoreChoice(single, ['b'])).toEqual({ score: 0, correct: false });
    expect(scoreChoice(multi, ['b', 'a']).correct).toBe(true);
    expect(scoreChoice(multi, ['a']).correct).toBe(false);
    expect(scoreChoice(multi, ['a', 'b', 'c']).correct).toBe(false);
    const tf: ChoiceData = { mode: 'truefalse', question: 'Q', answer: false, points: 1 };
    expect(scoreChoice(tf, ['false']).correct).toBe(true);
    expect(scoreChoice(tf, ['true']).correct).toBe(false);
  });

  it('Lückentext: Groß/Klein, Leerzeichen, Alternativen, anteilig und alles-oder-nichts', () => {
    const d: GapfillData = { ...NEW_GAPFILL, segments: parseGaps('[Berlin] und [1/2 | 0,5]').segments };
    expect(scoreGapfill(d, { g1: '  berlin ', g2: '0,5' })).toMatchObject({ score: 1, correct: true });
    expect(scoreGapfill(d, { g1: 'Bonn', g2: '1/2' })).toMatchObject({ score: 0.5, correct: false, gaps: { g1: false, g2: true } });
    expect(scoreGapfill({ ...d, caseSensitive: true }, { g1: 'berlin', g2: '1/2' }).gaps.g1).toBe(false);
    expect(scoreGapfill({ ...d, trimSpaces: false }, { g1: ' Berlin', g2: '1/2' }).gaps.g1).toBe(false);
    expect(scoreGapfill({ ...d, scoring: 'allOrNothing' }, { g1: 'Bonn', g2: '1/2' }).score).toBe(0);
  });

  it('Mischen ist je Block fest und verliert nichts', () => {
    const items = ['a', 'b', 'c', 'd', 'e', 'f'];
    expect(shuffled(items, 'x')).toEqual(shuffled(items, 'x'));
    expect([...shuffled(items, 'y')].sort()).toEqual(items);
    const g = { gap: 'g1', answers: ['Rhein', 'rhein'], distractors: ['Elbe'] };
    expect([...gapChoices(g, 'b')].sort()).toEqual(['Elbe', 'Rhein']);
  });

  it('Editor-Vorlagen sind schemagültig', () => {
    expect(validateBlock('choice', cleanChoice(NEW_CHOICE))).toEqual([]);
    expect(validateBlock('gapfill', cleanGapfill(NEW_GAPFILL))).toEqual([]);
    expect(validateBlock('choice', cleanChoice({ ...NEW_CHOICE, mode: 'truefalse', answer: false }))).toEqual([]);
    const twoRight = cleanChoice({ ...NEW_CHOICE, options: NEW_CHOICE.options!.map((o) => ({ ...o, correct: true })) });
    expect(validateBlock('choice', twoRight)[0].message).toMatch(/genau eine/);
  });
});

// --- 4.3 Bewertungsregeln als Tabelle -------------------------------------------

const txt = (id: string, extra: Partial<Block> = {}): Block => ({ id, type: 'text', rev: 1, data: {}, ...extra });
const task = (id: string, points: number, extra: Partial<Block> = {}): Block =>
  ({ id, type: 'choice', rev: 1, data: { ...NEW_CHOICE, points }, ...extra });

function doc(settings: Partial<CourseDoc['settings']>, lessons: Block[][], gates: boolean[] = []): CourseDoc {
  return {
    schemaVersion: 1, id: 'c', revision: 1, title: 'T', language: 'de',
    settings: { navigation: 'free', completion: 'allLessons', passingScore: 0, ...settings },
    theme: { primaryColor: '#000000', font: 'system' },
    lessons: lessons.map((blocks, i) => ({ id: `l${i}`, title: `L${i}`, gateAfter: gates[i], blocks })),
  };
}

const ans = (entries: [string, number][]) => new Map<string, Answer>(entries.map(([id, score]) => [id, { tries: 1, score }]));

type Case = [name: string, course: CourseDoc, done: string[], answers: [string, number][],
  expected: { complete: boolean; passed: boolean | null; score: number | null }];

const CASES: Case[] = [
  ['ohne Aufgaben, nichts gesehen', doc({}, [[txt('a')]]), [], [], { complete: false, passed: null, score: null }],
  ['ohne Aufgaben, alles gesehen', doc({}, [[txt('a')]]), ['a'], [], { complete: true, passed: null, score: null }],
  ['Aufgabe mit 0 Punkten zählt nicht zur Wertung', doc({}, [[task('t', 0)]]), ['t'], [['t', 0]], { complete: true, passed: null, score: null }],
  ['Punkte ohne Bestehensgrenze: kein passed', doc({}, [[task('t', 2)]]), ['t'], [['t', 1]], { complete: true, passed: null, score: 100 }],
  ['erreichbare Punkte gewichtet', doc({}, [[task('a', 1), task('b', 3)]]), ['a', 'b'], [['a', 1], ['b', 0]], { complete: true, passed: null, score: 25 }],
  ['gerundet', doc({}, [[task('a', 1), task('b', 1), task('c', 1)]]), ['a', 'b', 'c'], [['a', 1], ['b', 1], ['c', 0]], { complete: true, passed: null, score: 67 }],
  ['anteilige Punkte (Lückentext)', doc({}, [[task('a', 4)]]), ['a'], [['a', 0.5]], { complete: true, passed: null, score: 50 }],
  ['unbeantwortet zählt 0', doc({}, [[task('a', 1), task('b', 1)]]), ['a'], [['a', 1]], { complete: false, passed: null, score: 50 }],
  ['Grenze erreicht → passed, auch wenn noch nicht alles erledigt', doc({ passingScore: 50 }, [[task('a', 1), task('b', 1)]]), ['a'], [['a', 1]], { complete: false, passed: true, score: 50 }],
  ['Grenze verfehlt, noch offen → kein failed', doc({ passingScore: 80 }, [[task('a', 1), task('b', 1)]]), ['a'], [['a', 1]], { complete: false, passed: null, score: 50 }],
  ['Grenze verfehlt, alles beantwortet → failed', doc({ passingScore: 80 }, [[task('a', 1), task('b', 1)]]), ['a', 'b'], [['a', 1], ['b', 0]], { complete: true, passed: false, score: 50 }],
  ['Grenze genau erreicht', doc({ passingScore: 50 }, [[task('a', 1), task('b', 1)]]), ['a', 'b'], [['a', 1], ['b', 0]], { complete: true, passed: true, score: 50 }],
  ['completion=passingScore: abgeschlossen sobald Grenze erreicht', doc({ completion: 'passingScore', passingScore: 50 }, [[task('a', 1), task('b', 1)], [txt('x')]]), ['a'], [['a', 1]], { complete: true, passed: true, score: 50 }],
  ['completion=passingScore: verfehlt → nicht abgeschlossen', doc({ completion: 'passingScore', passingScore: 80 }, [[task('a', 1), task('b', 1)]]), ['a', 'b'], [['a', 1], ['b', 0]], { complete: false, passed: false, score: 50 }],
  ['completion=passingScore ohne bewertete Aufgaben → wie allLessons', doc({ completion: 'passingScore', passingScore: 50 }, [[txt('a')]]), ['a'], [], { complete: true, passed: null, score: null }],
  ['letzter Versuch zählt (schlechter)', doc({ passingScore: 50 }, [[task('a', 1)]]), ['a'], [['a', 0]], { complete: true, passed: false, score: 0 }],
];

describe('Bewertungsregeln (4.3)', () => {
  it.each(CASES)('%s', (_name, course, done, answers, expected) => {
    expect(outcome(course, new Set(done), ans(answers))).toMatchObject(expected);
  });

  const lessons = [[txt('a'), task('t', 1, { requiresCompletion: true })], [txt('b')], [txt('c')]];
  it.each([
    ['frei: nie gesperrt', doc({}, lessons), 2, [], false],
    ['sequentiell: gesperrt, solange die vorige nicht erledigt ist', doc({ navigation: 'sequential' }, lessons), 1, ['a'], true],
    ['sequentiell: frei, wenn alle Blöcke der vorigen erledigt sind', doc({ navigation: 'sequential' }, lessons), 1, ['a', 't'], false],
    ['gateAfter: Pflichtaufgabe offen → gesperrt, auch für spätere Lektionen', doc({}, lessons, [true]), 2, ['a', 'b'], true],
    ['gateAfter: Pflichtaufgabe beantwortet → frei (falsch beantwortet zählt)', doc({}, lessons, [true]), 1, ['t'], false],
  ] as [string, CourseDoc, number, string[], boolean][])('%s', (_n, course, index, done, expected) => {
    expect(locked(course, index, new Set(done))).toBe(expected);
  });

  it('mindestens 20 Fälle', () => {
    expect(CASES.length + 5).toBeGreaterThanOrEqual(20);
  });
});

// --- 4.4 Weitermachen ------------------------------------------------------------

describe('suspend_data v2 (4.4)', () => {
  it('60 Blöcke mit Antworten bleiben unter 4096 Zeichen, gleicher Stand nach Neuladen', () => {
    const blocks = Array.from({ length: 60 }, (_, i) => (i % 2 ? task(`t${i}`, 2) : txt(`x${i}`)));
    const course = doc({}, [blocks.slice(0, 30), blocks.slice(30)]);
    const done = new Set(blocks.map((b) => b.id));
    const answers = new Map<string, Answer>(blocks.filter((b) => b.type === 'choice').map((b, i) => [b.id, { tries: (i % 4) + 1, score: (i % 5) / 4 > 1 ? 1 : (i % 5) / 4 }]));
    const raw = encodeState(course, { lesson: 1, done, answers });
    expect(raw.length).toBeLessThan(4096);
    expect(raw.length).toBeLessThan(400);
    const back = decodeState(course, raw)!;
    expect(back.lesson).toBe(1);
    expect(back.done).toEqual(done);
    expect(back.answers).toEqual(answers);
    expect(outcome(course, back.done, back.answers)).toEqual(outcome(course, done, answers));
  });

  it('liest Version 1 aus Stufe 3', () => {
    const course = doc({}, [[txt('a'), txt('b')]]);
    expect(decodeState(course, '1;0;2;Aw')).toEqual({ lesson: 0, done: new Set(['a', 'b']), answers: new Map() });
  });
});

// --- Interaktionen gegen scorm-again --------------------------------------------

function flat(api: { renderCMIToJSONObject(): unknown }): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (node: unknown, path: string) => {
    if (node && typeof node === 'object') for (const [k, v] of Object.entries(node)) walk(v, path ? `${path}.${k}` : k);
    else out[path] = String(node ?? '');
  };
  walk(api.renderCMIToJSONObject(), '');
  return out;
}

const records: InteractionRecord[] = [
  { id: 'b0123456789ab', type: 'choice', response: ['a', 'c'], correctPattern: ['a', 'b'], correct: false, weighting: 2,
    description: 'Welche sind Primzahlen? | a=2; b=3; c=4', latencyMs: 4200 },
  { id: 'b0123456789ac', type: 'true-false', response: ['true'], correctPattern: ['true'], correct: true, weighting: 1,
    description: 'Die Erde ist rund.', latencyMs: 1000 },
  { id: 'b0123456789ad_g1', type: 'fill-in', response: ['0,5'], correctPattern: ['1/2'], correct: true, weighting: 0.5,
    description: 'Lücke 1', latencyMs: 2000 },
];

describe('SCORM-Interaktionen (4.1, 4.2)', () => {
  it('SCORM 1.2: choice, true-false, fill-in; passed/failed im lesson_status', () => {
    const api = new Scorm12API({ autocommit: false, logLevel: 5 });
    (window as unknown as Record<string, unknown>).API = api;
    const t = new Scorm12Tracker(findApi('API'));
    t.start();
    records.forEach((r) => t.interaction(r));
    const v = flat(api);
    expect(v['cmi.interactions.0.type']).toBe('choice');
    expect(v['cmi.interactions.0.student_response']).toBe('a,c');
    expect(v['cmi.interactions.0.result']).toBe('wrong');
    expect(v['cmi.interactions.0.weighting']).toBe('2');
    expect(v['cmi.interactions.0.correct_responses.0.pattern']).toBe('a,b');
    expect(v['cmi.interactions.1.student_response']).toBe('t');
    expect(v['cmi.interactions.1.result']).toBe('correct');
    expect(v['cmi.interactions.2.id']).toBe('b0123456789ad_g1');
    expect(v['cmi.interactions.2.student_response']).toBe('0,5');
    expect(v['cmi.interactions.0.latency']).toMatch(/^(00)?00:00:04.20$/);

    const course = doc({ passingScore: 60 }, [[task('a', 1), task('b', 1)]]);
    t.report(outcome(course, new Set(['a', 'b']), ans([['a', 1], ['b', 0]])), '', '0');
    expect(api.cmi.core.lesson_status).toBe('failed');
    expect(api.cmi.core.score.raw).toBe('50');
    t.report(outcome(course, new Set(['a', 'b']), ans([['a', 1], ['b', 1]])), '', '0');
    expect(api.cmi.core.lesson_status).toBe('passed');
    expect(api.cmi.core.score.raw).toBe('100');
  });

  it('SCORM 2004: Antworten mit Beschreibung (V8), success_status und score.scaled', () => {
    const api = new Scorm2004API({ autocommit: false, logLevel: 5 });
    (window as unknown as Record<string, unknown>).API_1484_11 = api;
    const t = new Scorm2004Tracker(findApi('API_1484_11'));
    t.start();
    records.forEach((r) => t.interaction(r));
    const v = flat(api);
    expect(v['cmi.interactions.0.learner_response']).toBe('a[,]c');
    expect(v['cmi.interactions.0.result']).toBe('incorrect');
    expect(v['cmi.interactions.0.description']).toBe('Welche sind Primzahlen? | a=2; b=3; c=4');
    expect(v['cmi.interactions.1.learner_response']).toBe('true');
    expect(v['cmi.interactions.2.learner_response']).toBe('0,5');
    expect(v['cmi.interactions.2.correct_responses.0.pattern']).toBe('1/2');
    expect(v['cmi.interactions.0.latency']).toBe('PT4.2S');

    const course = doc({ passingScore: 60 }, [[task('a', 1), task('b', 3)]]);
    t.report(outcome(course, new Set(['a']), ans([['a', 1]])), '', '0');
    expect(api.cmi.success_status).toBe('unknown');
    expect(api.cmi.score.scaled).toBe('0.25');
    t.report(outcome(course, new Set(['a', 'b']), ans([['a', 1], ['b', 1]])), '', '0');
    expect(api.cmi.success_status).toBe('passed');
    expect(api.cmi.score.scaled).toBe('1.00');
    expect(api.cmi.score.raw).toBe('100');
  });
});

// --- 5.6 H5P-Zustand in suspend_data ------------------------------------------------

describe('H5P-Zustand in suspend_data (5.6)', () => {
  const h5pBlock = (id: string): Block => ({ id, type: 'h5p', rev: 1, data: { contentId: '1', library: 'H5P.MultiChoice 1.16', title: 'T', points: 1 } });
  const blocks = Array.from({ length: 60 }, (_, i) => (i % 3 === 0 ? h5pBlock(`h${i}`) : txt(`x${i}`)));
  const course = doc({}, [blocks]);
  const done = new Set(blocks.map((b) => b.id));
  const answers = new Map<string, Answer>(blocks.filter((b) => b.type === 'h5p').map((b) => [b.id, { tries: 1, score: 1 }]));
  const states = new Map(blocks.filter((b) => b.type === 'h5p').map((b) => [b.id, JSON.stringify({ answers: [1, 2, 3], x: 'ä'.repeat(40) })]));

  it('ohne Budget (SCORM 1.2): kein Zustand, 60 Blöcke weit unter 4096', () => {
    const raw = encodeState(course, { lesson: 0, done, answers, h5pStates: states });
    expect(raw.split(';')).toHaveLength(5);
    expect(raw.length).toBeLessThan(4096);
    expect(decodeState(course, raw)!.h5pStates).toBeUndefined();
  });

  it('mit Budget (SCORM 2004): Zustand kommt zurück', () => {
    const raw = encodeState(course, { lesson: 0, done, answers, h5pStates: states }, 64000);
    expect(raw.split(';')).toHaveLength(6);
    expect(decodeState(course, raw)!.h5pStates).toEqual(states);
  });

  it('Budget überschritten: Zustand fällt weg, Fortschritt bleibt', () => {
    const big = new Map([...states].map(([k]) => [k, 'z'.repeat(5000)]));
    const raw = encodeState(course, { lesson: 0, done, answers, h5pStates: big }, 64000);
    expect(raw.length).toBeLessThan(1000);
    const back = decodeState(course, raw)!;
    expect(back.done).toEqual(done);
    expect(back.answers).toEqual(answers);
  });

  it('H5P mit completion „seen“ ist keine Aufgabe und zählt nicht zur Wertung', () => {
    const seen: Block = { ...h5pBlock('s'), data: { ...h5pBlock('s').data, completion: 'seen', points: 5 } };
    const c = doc({}, [[seen, task('t', 1)]]);
    expect(outcome(c, new Set(['s', 't']), ans([['t', 1]]))).toMatchObject({ complete: true, score: 100 });
  });
});
