// Stufe 9b: Zuordnen und Reihenfolge – Bewertung, SCORM-Formate (gegen scorm-again),
// Bedienung ohne Ziehen; Akkordeon erledigt nach allen Abschnitten.
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { Scorm12API, Scorm2004API } from 'scorm-again';
import { afterEach, describe, expect, it } from 'vitest';
import { AccordionBlock, MatchTask, SortTask } from '../player/Arrange';
import type { PackageContent } from '../player/content';
import type { Answer } from '../player/progress';
import { findApi, Scorm12Tracker, Scorm2004Tracker, type InteractionRecord } from '../player/tracking';
import { cleanMatch, cleanSort, nextId, NEW_MATCH, NEW_SORT } from '../ArrangeEditors';
import type { Block } from '../types';
import { validateBlock } from '../validate';
import { matchChoices, moved, scoreMatch, scoreSort, sortStart, type MatchData, type SortData } from './scoring';

const match: MatchData = {
  instruction: 'Ordne zu', points: 2, scoring: 'perItem',
  pairs: [{ id: 'p1', left: { text: 'Hund' }, right: 'bellt' }, { id: 'p2', left: { text: 'Katze' }, right: 'miaut' },
    { id: 'p3', left: { text: 'Kuh' }, right: 'muht' }],
  distractors: [{ id: 'x1', text: 'quakt' }],
};
const sort: SortData = { points: 1, scoring: 'perItem',
  items: [{ id: 's1', text: 'eins' }, { id: 's2', text: 'zwei' }, { id: 's3', text: 'drei' }, { id: 's4', text: 'vier' }] };

describe('Bewertung', () => {
  it('Zuordnen anteilig und alles oder nichts', () => {
    expect(scoreMatch(match, { p1: 'p1', p2: 'p2', p3: 'p3' })).toMatchObject({ score: 1, correct: true });
    const r = scoreMatch(match, { p1: 'p1', p2: 'x1', p3: 'p2' });
    expect(r.score).toBeCloseTo(1 / 3);
    expect(r.pairs).toEqual({ p1: true, p2: false, p3: false });
    expect(scoreMatch({ ...match, scoring: 'allOrNothing' }, { p1: 'p1' }).score).toBe(0);
    expect(matchChoices(match, 'b').map((c) => c.id).sort()).toEqual(['p1', 'p2', 'p3', 'x1']);
  });

  it('Reihenfolge: Stellen, Start nie schon richtig, Verschieben', () => {
    expect(scoreSort(sort, ['s1', 's2', 's4', 's3'])).toMatchObject({ score: 0.5, places: [true, true, false, false] });
    for (const seed of ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h']) {
      const two: SortData = { ...sort, items: sort.items.slice(0, 2) };
      expect(sortStart(two, seed)).toEqual(['s2', 's1']);
      expect(sortStart(sort, seed)).not.toEqual(['s1', 's2', 's3', 's4']);
    }
    expect(moved(['a', 'b', 'c'], 0, 1)).toEqual(['b', 'a', 'c']);
    expect(moved(['a', 'b', 'c'], 0, -1)).toEqual(['a', 'b', 'c']);
  });

  it('Editor-Vorlagen sind gültig, neue Kennungen eindeutig', () => {
    expect(validateBlock('match', cleanMatch(NEW_MATCH))).toEqual([]);
    expect(validateBlock('sort', cleanSort(NEW_SORT))).toEqual([]);
    expect(nextId('p', ['p1', 'p2', 'x1'])).toBe('p3');
    expect(validateBlock('match', { ...cleanMatch(NEW_MATCH), pairs: [{ id: 'p1', left: {}, right: 'a' }, { id: 'p2', left: { text: 'b' }, right: 'c' }] }).length).toBeGreaterThan(0);
  });
});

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
  { id: 'bm', type: 'matching', response: ['p1.p1', 'p2.x1'], correctPattern: ['p1.p1', 'p2.p2'], correct: false, weighting: 2,
    description: 'Ordne zu | p1=Hund', latencyMs: 1000 },
  { id: 'bs', type: 'sequencing', response: ['s2', 's1'], correctPattern: ['s1', 's2'], correct: false, weighting: 1,
    description: 's1=eins; s2=zwei', latencyMs: 1000 },
];

describe('SCORM-Interaktionen matching und sequencing', () => {
  afterEach(() => {
    delete (window as unknown as Record<string, unknown>).API;
    delete (window as unknown as Record<string, unknown>).API_1484_11;
  });

  it('SCORM 1.2', () => {
    const api = new Scorm12API({ autocommit: false, logLevel: 5 });
    (window as unknown as Record<string, unknown>).API = api;
    const t = new Scorm12Tracker(findApi('API'));
    t.start();
    records.forEach((r) => t.interaction(r));
    const v = flat(api);
    expect(v['cmi.interactions.0.type']).toBe('matching');
    expect(v['cmi.interactions.0.student_response']).toBe('p1.p1,p2.x1');
    expect(v['cmi.interactions.0.correct_responses.0.pattern']).toBe('p1.p1,p2.p2');
    expect(v['cmi.interactions.1.type']).toBe('sequencing');
    expect(v['cmi.interactions.1.student_response']).toBe('s2,s1');
  });

  it('SCORM 2004 (scorm-again prüft das Format)', () => {
    const api = new Scorm2004API({ autocommit: false, logLevel: 5 });
    (window as unknown as Record<string, unknown>).API_1484_11 = api;
    const t = new Scorm2004Tracker(findApi('API_1484_11'));
    t.start();
    records.forEach((r) => t.interaction(r));
    const v = flat(api);
    expect(v['cmi.interactions.0.type']).toBe('matching');
    expect(v['cmi.interactions.0.learner_response']).toBe('p1[.]p1[,]p2[.]x1');
    expect(v['cmi.interactions.0.correct_responses.0.pattern']).toBe('p1[.]p1[,]p2[.]p2');
    expect(v['cmi.interactions.0.result']).toBe('incorrect');
    expect(v['cmi.interactions.1.learner_response']).toBe('s2[,]s1');
    expect(v['cmi.interactions.1.correct_responses.0.pattern']).toBe('s1[,]s2');
  });
});

describe('Bedienung im Player', () => {
  const content = { format: 1, course: {}, media: {}, tracking: 'none', version: null, legal: {} } as unknown as PackageContent;

  async function mount(node: React.ReactNode) {
    const host = document.createElement('div');
    document.body.append(host);
    const root = createRoot(host);
    await act(async () => root.render(node));
    return { host, done: async () => { await act(async () => root.unmount()); host.remove(); } };
  }

  it('Zuordnen über Auswahllisten, Prüfen erst wenn alles gewählt', async () => {
    const block: Block = { id: 'm1', type: 'match', rev: 1, data: { ...match, maxTries: 1 } as unknown as Record<string, unknown> };
    const got: [Answer, InteractionRecord[]][] = [];
    const { host, done } = await mount(<MatchTask block={block} content={content} answer={undefined}
                                                  onAnswer={(_, a, r) => got.push([a, r])} />);
    const selects = [...host.querySelectorAll('select')];
    expect(selects).toHaveLength(3);
    expect(host.querySelector('label[for]')?.textContent).toContain('Gehört zu „Hund“');
    const submit = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Zuordnung prüfen')!;
    expect(submit.disabled).toBe(true);
    const pick = async (el: HTMLSelectElement, value: string) => {
      await act(async () => {
        const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')!.set!;
        setter.call(el, value);
        el.dispatchEvent(new Event('change', { bubbles: true }));
      });
    };
    await pick(selects[0], 'p1');
    await pick(selects[1], 'p2');
    await pick(selects[2], 'x1');
    expect(submit.disabled).toBe(false);
    await act(async () => submit.click());
    expect(got[0][0].score).toBeCloseTo(2 / 3);
    expect(got[0][1][0]).toMatchObject({ type: 'matching', response: ['p1.p1', 'p2.p2', 'p3.x1'] });
    await done();
    // nach dem letzten Versuch (Antwort kommt vom Player zurück): Lösung zeigen
    const again = await mount(<MatchTask block={block} content={content} answer={{ tries: 1, score: 2 / 3 }} onAnswer={() => {}} />);
    expect(again.host.textContent).toContain('Richtig: muht');
    expect(again.host.querySelectorAll('select:disabled')).toHaveLength(3);
    await again.done();
  });

  it('Reihenfolge mit Pfeilen und Ansage', async () => {
    const block: Block = { id: 's1', type: 'sort', rev: 1, data: { ...sort, items: sort.items.slice(0, 2) } as unknown as Record<string, unknown> };
    const got: [Answer, InteractionRecord[]][] = [];
    const { host, done } = await mount(<SortTask block={block} content={content} answer={undefined}
                                                 onAnswer={(_, a, r) => got.push([a, r])} />);
    const texts = () => [...host.querySelectorAll('.sc-sort-text')].map((e) => e.textContent);
    expect(texts()).toEqual(['zwei', 'eins']);
    const down = host.querySelector<HTMLButtonElement>('button[aria-label="„zwei“ nach unten"]')!;
    await act(async () => down.click());
    expect(texts()).toEqual(['eins', 'zwei']);
    expect(host.querySelector('[aria-live="polite"]')?.textContent).toBe('„zwei“ ist jetzt an Stelle 2 von 2.');
    const submit = [...host.querySelectorAll('button')].find((b) => b.textContent === 'Reihenfolge prüfen')!;
    await act(async () => submit.click());
    expect(got[0][0]).toEqual({ tries: 1, score: 1 });
    expect(got[0][1][0]).toMatchObject({ type: 'sequencing', response: ['s1', 's2'], correct: true });
    expect(host.querySelector('button[aria-label="„zwei“ nach unten"]')).toBeNull();
    await done();
  });

  it('Akkordeon: erledigt erst nach allen Abschnitten, einzeln offen', async () => {
    const block: Block = { id: 'a1', type: 'accordion', rev: 1, data: { allowMultiple: false, items: [
      { title: 'A', body: 'eins\n\nzwei' }, { title: 'B', body: 'drei' }] } };
    const done: string[] = [];
    const { host, done: cleanup } = await mount(<AccordionBlock block={block} onDone={(id) => done.push(id)} />);
    const [a, b] = [...host.querySelectorAll('details')];
    expect(a.querySelectorAll('p')).toHaveLength(2);
    await act(async () => { a.open = true; a.dispatchEvent(new Event('toggle')); });
    expect(done).toEqual([]);
    await act(async () => { b.open = true; b.dispatchEvent(new Event('toggle')); });
    expect(a.open).toBe(false);
    expect(done).toEqual(['a1']);
    await cleanup();
  });
});
