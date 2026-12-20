// Stufe 3.1/3.2: Fortschrittslogik, suspend_data, Zeitformate und die Tracking-Schicht
// gegen die echte Laufzeit von scorm-again (wie HTML-Share), Textdarstellung ohne innerHTML.
import { renderToStaticMarkup } from 'react-dom/server';
import { Scorm12API, Scorm2004API } from 'scorm-again';
import { afterEach, describe, expect, it } from 'vitest';
import type { CourseDoc } from '../types';
import { decodeState, encodeState, locked, outcome, time12, time2004 } from './progress';
import { RichText } from './RichText';
import { installStorageShim } from './storageShim';
import { createTracker, findApi, Scorm12Tracker, Scorm2004Tracker } from './tracking';

const text = (t: string) => ({ doc: { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: t }] }] } });

function course(overrides: Partial<CourseDoc['settings']> = {}, gate = false): CourseDoc {
  return {
    schemaVersion: 1, id: '00000000-0000-4000-8000-000000000001', revision: 3, title: 'Test', language: 'de',
    settings: { navigation: 'free', completion: 'allLessons', passingScore: 0, ...overrides },
    theme: { primaryColor: '#0d6efd', font: 'system' },
    lessons: [
      { id: 'l1', title: 'Eins', gateAfter: gate, blocks: [
        { id: 'a', type: 'text', rev: 1, data: text('A'), requiresCompletion: true },
        { id: 'b', type: 'text', rev: 1, data: text('B') }] },
      { id: 'l2', title: 'Zwei', blocks: [{ id: 'c', type: 'text', rev: 1, data: text('C') }] },
      { id: 'l3', title: 'Drei', blocks: [] },
    ],
  };
}

/** Alle Werte, auch nur schreibbare (exit, session_time), wie sie ans LMS gingen. */
function cmi(api: { renderCMIToJSONObject(): unknown }): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (node: unknown, path: string) => {
    if (node && typeof node === 'object') {
      for (const [k, v] of Object.entries(node)) walk(v, path ? `${path}.${k}` : k);
    } else out[path] = String(node ?? '');
  };
  walk(api.renderCMIToJSONObject(), '');
  return out;
}

afterEach(() => {
  const w = window as unknown as Record<string, unknown>;
  delete w.API;
  delete w.API_1484_11;
});

describe('Fortschritt und Freischaltung', () => {
  it('frei: nichts gesperrt', () => {
    expect(locked(course(), 2, new Set())).toBe(false);
  });

  it('sequentiell: nächste Lektion erst nach Abschluss der vorherigen', () => {
    const c = course({ navigation: 'sequential' });
    expect(locked(c, 1, new Set(['a']))).toBe(true);
    expect(locked(c, 1, new Set(['a', 'b']))).toBe(false);
    expect(locked(c, 2, new Set(['a', 'b']))).toBe(true);
  });

  it('gateAfter: nur Pflichtblöcke zählen', () => {
    const c = course({}, true);
    expect(locked(c, 1, new Set(['b']))).toBe(true);
    expect(locked(c, 1, new Set(['a']))).toBe(false);
  });

  it('abgeschlossen, wenn alle Blöcke gesehen sind; leere Lektion zählt als erledigt', () => {
    expect(outcome(course(), new Set(['a', 'b'])).complete).toBe(false);
    const o = outcome(course(), new Set(['a', 'b', 'c']));
    expect(o).toMatchObject({ complete: true, passed: null, score: null, progress: 1 });
  });
});

describe('suspend_data', () => {
  it('hin und zurück, kompakt', () => {
    const c = course();
    const raw = encodeState(c, { lesson: 1, done: new Set(['a', 'c']), answers: new Map() });
    expect(raw).toMatch(/^2;1;3;[^;]*;$/);
    expect(raw.length).toBeLessThan(20);
    expect(decodeState(c, raw)).toEqual({ lesson: 1, done: new Set(['a', 'c']), answers: new Map() });
  });

  it('60 Blöcke bleiben weit unter 4096 Zeichen', () => {
    const c = course();
    c.lessons[0].blocks = Array.from({ length: 60 }, (_, i) => ({ id: `x${i}`, type: 'text', rev: 1, data: text('x') }));
    const raw = encodeState(c, { lesson: 0, done: new Set(c.lessons[0].blocks.map((b) => b.id)), answers: new Map() });
    expect(raw.length).toBeLessThan(40);
  });

  it('geänderter Kurs: nur die Lektion bleibt, Unsinn wird ignoriert', () => {
    const c = course();
    expect(decodeState(c, '1;2;99;AAAA')).toEqual({ lesson: 2, done: new Set(), answers: new Map() });
    expect(decodeState(c, 'kaputt')).toBeNull();
    expect(decodeState(c, '1;50;3;Bw')?.lesson).toBe(2);
  });
});

describe('Zeitformate', () => {
  it('SCORM 1.2 HHHH:MM:SS.SS', () => {
    expect(time12(3_723_450)).toBe('0001:02:03.45');
    expect(time12(0)).toBe('0000:00:00.00');
  });
  it('SCORM 2004 ISO 8601', () => {
    expect(time2004(3_723_450)).toBe('PT1H2M3.45S');
    expect(time2004(5000)).toBe('PT5S');
  });
});

describe('Tracking gegen scorm-again', () => {
  it('SCORM 1.2: Status, Ort, suspend_data, exit, Sitzungszeit', () => {
    const api = new Scorm12API({ autocommit: false, logLevel: 5 });
    (window as unknown as Record<string, unknown>).API = api;
    const c = course();
    const t = createTracker('scorm12', c.id, 1);
    expect(t).toBeInstanceOf(Scorm12Tracker);
    expect(t.connected).toBe(true);
    expect(t.start()).toEqual({ suspendData: null, location: null });
    expect(api.cmi.core.lesson_status).toBe('incomplete');

    const half = new Set(['a']);
    t.report(outcome(c, half), encodeState(c, { lesson: 0, done: half, answers: new Map() }), '0');
    expect(api.cmi.core.lesson_status).toBe('incomplete');
    expect(cmi(api)['cmi.core.exit']).toBe('suspend');
    expect(api.cmi.suspend_data).toMatch(/^2;0;3;/);
    expect(api.cmi.core.lesson_location).toBe('0');

    const all = new Set(['a', 'b', 'c']);
    t.report(outcome(c, all), encodeState(c, { lesson: 1, done: all, answers: new Map() }), '1');
    expect(api.cmi.core.lesson_status).toBe('completed');
    expect(cmi(api)['cmi.core.exit']).toBe('');
    expect(api.cmi.core.score.raw).toBe(''); // ohne bewertete Blöcke keine Punkte

    t.finish();
    expect(api.isTerminated()).toBe(true);
    expect(cmi(api)['cmi.core.session_time']).toMatch(/^\d{2,4}:\d{2}:\d{2}/);
  });

  it('SCORM 1.2: abgeschlossen fällt nicht zurück', () => {
    const api = new Scorm12API({ autocommit: false, logLevel: 5 });
    api.loadFromJSON({ core: { lesson_status: 'completed', entry: 'resume' }, suspend_data: '1;1;3;Bw' } as never);
    (window as unknown as Record<string, unknown>).API = api;
    const c = course();
    const t = new Scorm12Tracker(findApi('API'));
    const resume = t.start();
    expect(resume.suspendData).toBe('1;1;3;Bw');
    t.report(outcome(c, new Set()), encodeState(c, { lesson: 0, done: new Set(), answers: new Map() }), '0');
    expect(api.cmi.core.lesson_status).toBe('completed');
  });

  it('SCORM 2004: completion, progress, location, exit, session_time', () => {
    const api = new Scorm2004API({ autocommit: false, logLevel: 5 });
    (window as unknown as Record<string, unknown>).API_1484_11 = api;
    const c = course();
    const t = createTracker('scorm2004', c.id, 1);
    expect(t).toBeInstanceOf(Scorm2004Tracker);
    t.start();
    expect(api.cmi.completion_status).toBe('incomplete');

    const half = new Set(['a']);
    t.report(outcome(c, half), encodeState(c, { lesson: 0, done: half, answers: new Map() }), '0');
    expect(api.cmi.completion_status).toBe('incomplete');
    expect(api.cmi.progress_measure).toBe('0.33');
    expect(cmi(api)['cmi.exit']).toBe('suspend');
    expect(api.cmi.location).toBe('0');
    expect(api.cmi.success_status).toBe('unknown');

    const all = new Set(['a', 'b', 'c']);
    t.report(outcome(c, all), encodeState(c, { lesson: 2, done: all, answers: new Map() }), '2');
    expect(api.cmi.completion_status).toBe('completed');
    expect(cmi(api)['cmi.exit']).toBe('normal');
    t.finish();
    expect(api.isTerminated()).toBe(true);
    expect(cmi(api)['cmi.session_time']).toMatch(/^PT[\d.HMS]+$/);
  });

  it('ohne LMS: läuft weiter, meldet nicht verbunden', () => {
    const t = createTracker('scorm2004', 'x', 1);
    expect(t.connected).toBe(false);
    expect(t.start()).toEqual({ suspendData: null, location: null });
    expect(() => t.report(outcome(course(), new Set()), '', '0')).not.toThrow();
  });

  it('Offline: Stand im Browser', () => {
    const c = course();
    const t = createTracker('none', c.id, 2);
    t.report(outcome(c, new Set(['a'])), '1;0;3;AQ', '0');
    expect(createTracker('none', c.id, 2).start()).toEqual({ suspendData: '1;0;3;AQ', location: '0' });
  });
});

describe('Textdarstellung', () => {
  it('nur erlaubte Elemente, unsichere Links fallen weg, kein Markup aus Text', () => {
    const html = renderToStaticMarkup(
      <RichText data={{ doc: { type: 'doc', content: [
        { type: 'heading', attrs: { level: 1 }, content: [{ type: 'text', text: 'Titel' }] },
        { type: 'paragraph', content: [
          { type: 'text', text: '<img src=x onerror=alert(1)>' },
          { type: 'text', text: 'böse', marks: [{ type: 'link', attrs: { href: 'javascript:alert(1)' } }] },
          { type: 'text', text: 'gut', marks: [{ type: 'bold' }, { type: 'link', attrs: { href: 'https://example.org' } }] },
        ] },
        { type: 'iframe', attrs: { src: 'https://evil' } },
        { type: 'orderedList', attrs: { start: 3 }, content: [{ type: 'listItem', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'drei' }] }] }] },
      ] } }} />,
    );
    expect(html).toContain('<h2>Titel</h2>');
    expect(html).toContain('&lt;img src=x onerror=alert(1)&gt;');
    expect(html).not.toContain('javascript:');
    expect(html).not.toContain('iframe');
    expect(html).toContain('<a href="https://example.org" target="_blank" rel="noopener noreferrer"><strong>gut</strong>');
    expect(html).toContain('<ol start="3">');
  });
});

describe('Speicher-Ersatz (V4)', () => {
  it('ersetzt gesperrten localStorage', () => {
    const fake = {} as Window;
    Object.defineProperty(fake, 'localStorage', { get() { throw new Error('SecurityError'); }, configurable: true });
    Object.defineProperty(fake, 'sessionStorage', { value: window.sessionStorage, configurable: true });
    expect(installStorageShim(fake)).toEqual(['localStorage']);
    fake.localStorage.setItem('a', '1');
    expect(fake.localStorage.getItem('a')).toBe('1');
  });
});
