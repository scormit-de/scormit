// Stufe 9a: Formeln ($…$ wie auf dem Server), KaTeX-Ausgabe, Video/Audio im Player.
import katex from 'katex';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it } from 'vitest';
import cases from './cases.json';
import { hasMath, latexProblem, splitMath } from './inline';
import { MathText, renderLatex, Tex } from './MathText';
import { MediaBlock } from '../player/MediaBlock';
import { RichText } from '../player/RichText';
import type { PackageContent } from '../player/content';
import type { Block, CourseDoc } from '../types';
import { cleanMedia, estimateConverted, formatBytes } from '../MediaBlockEditor';
import { validateBlock } from '../validate';

const holder = globalThis as unknown as { katex?: unknown };

describe('$…$ erkennen', () => {
  it('gleiche Fälle wie app/services/math_text.py', () => {
    for (const c of cases as { in: string; out: [string, string][] }[]) {
      expect(splitMath(c.in), c.in).toEqual(c.out);
    }
  });
  it('hasMath und verbotene Befehle', () => {
    expect(hasMath('5 $ und 10 $')).toBe(false);
    expect(hasMath('Es gilt $x=1$')).toBe(true);
    expect(latexProblem('\\href{javascript:alert(1)}{x}')).toMatch(/href/);
    expect(latexProblem('\\htmlStyle{color:red}{x}')).toMatch(/htmlStyle/);
    expect(latexProblem('\\frac{1}{2}')).toBeNull();
    expect(latexProblem('\\urlaub')).toBeNull();
  });
});

describe('KaTeX', () => {
  afterEach(() => { delete holder.katex; });

  it('ohne KaTeX bleibt die Formel als Code lesbar', () => {
    const html = renderToStaticMarkup(<MathText text="Es gilt $x^2$." />);
    expect(html).toContain('<code class="sc-math-raw">x^2</code>');
  });

  it('setzt Formeln mit MathML und ohne Links', () => {
    holder.katex = katex;
    const html = renderToStaticMarkup(<MathText text="Es gilt $x^2$." />);
    expect(html).toContain('class="katex"');
    expect(html).toContain('<math');
    // trust: false – \href wird nicht zum Link (und schon vorher abgefangen)
    const out = renderLatex(katex, '\\href{javascript:alert(1)}{x}', false);
    expect(out).not.toMatch(/<a |href=/); // nur als Text in der TeX-Annotation
    expect(renderToStaticMarkup(<Tex latex={'\\href{javascript:alert(1)}{x}'} />)).toContain('sc-math-raw');
  });

  it('Sprechtext statt Formel für Screenreader', () => {
    holder.katex = katex;
    const html = renderToStaticMarkup(<Tex latex="a^2+b^2=c^2" display label="a Quadrat plus b Quadrat" />);
    expect(html).toContain('<span class="sc-sr-only">a Quadrat plus b Quadrat</span>');
    expect(html).toContain('aria-hidden="true"');
  });

  it('Formel im Textblock', () => {
    holder.katex = katex;
    const data = { doc: { type: 'doc', content: [{ type: 'paragraph', content: [
      { type: 'text', text: 'Fett $\\pi$', marks: [{ type: 'bold' }] }] }] } };
    const html = renderToStaticMarkup(<RichText data={data} />);
    expect(html).toMatch(/<strong>.*class="katex".*<\/strong>/);
  });

  it('kaputte Formel bricht nichts', () => {
    holder.katex = katex;
    expect(() => renderToStaticMarkup(<MathText text="$\\frac{1}{$" />)).not.toThrow();
  });
});

describe('Video/Audio', () => {
  const content = {
    format: 1, course: {} as CourseDoc, tracking: 'none', version: null, legal: {},
    media: { ['a'.repeat(64)]: 'media/a.mp4', ['b'.repeat(64)]: 'media/b.vtt' },
  } as PackageContent;
  const block: Block = { id: 'm1', type: 'media', rev: 1, data: {
    kind: 'video', media: `sha256:${'a'.repeat(64)}`, title: 'Versuch', transcript: 'Erster Absatz\n\nZweiter',
    tracks: [{ media: `sha256:${'b'.repeat(64)}`, lang: 'de', label: 'Deutsch' }],
  } };

  it('rendert Video mit Untertitel und Transkript', () => {
    const html = renderToStaticMarkup(<MediaBlock block={block} content={content} onDone={() => {}} />);
    expect(html).toContain('<video');
    expect(html).toContain('aria-label="Versuch"');
    expect(html).toMatch(/<track[^>]*srcLang="de"|<track[^>]*srclang="de"/);
    expect(html).toContain('<summary>Transkript</summary>');
    expect(html.match(/<p>/g)?.length).toBe(2);
  });

  it('erledigt bei 90 % oder geöffnetem Transkript', async () => {
    const done: string[] = [];
    const host = document.createElement('div');
    document.body.append(host);
    const root = createRoot(host);
    await act(async () => root.render(<MediaBlock block={block} content={content} onDone={(id) => done.push(id)} />));
    const video = host.querySelector('video')!;
    Object.defineProperty(video, 'duration', { value: 100, configurable: true });
    Object.defineProperty(video, 'currentTime', { value: 50, configurable: true, writable: true });
    await act(async () => { video.dispatchEvent(new Event('timeupdate')); });
    expect(done).toEqual([]);
    video.currentTime = 91;
    await act(async () => { video.dispatchEvent(new Event('timeupdate')); });
    await act(async () => { video.dispatchEvent(new Event('ended')); });
    expect(done).toEqual(['m1']);
    await act(async () => root.unmount());
    host.remove();
  });

  it('Editor: Daten säubern, Schema, Schätzung', () => {
    const clean = cleanMedia({ kind: 'audio', media: `sha256:${'a'.repeat(64)}`, title: ' Ton ', poster: `sha256:${'c'.repeat(64)}`,
      tracks: [{ media: `sha256:${'b'.repeat(64)}`, lang: 'de', label: 'x' }], transcript: '  ' });
    expect(clean).toEqual({ kind: 'audio', media: `sha256:${'a'.repeat(64)}`, title: 'Ton' });
    expect(validateBlock('media', clean)).toEqual([]);
    expect(validateBlock('media', { kind: 'video', title: 'x' }).length).toBeGreaterThan(0);
    expect(validateBlock('math', { latex: 'x' })).toEqual([]);
    expect(estimateConverted('video', 60)).toBe(Math.round(60 * 1_728_000 / 8));
    expect(formatBytes(5 * 1024 * 1024)).toBe('5,0 MB');
    expect(formatBytes(150 * 1024 * 1024)).toBe('150 MB');
  });
});
