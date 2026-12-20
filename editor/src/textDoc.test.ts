// Akzeptanz 2.5: „Editor erzeugt nur schemagültige Daten“ – geprüft mit ajv gegen
// dieselben Schemas wie der Server, mit echter TipTap-Ausgabe aus schwierigem HTML.
import { Editor } from '@tiptap/react';
import { describe, expect, it } from 'vitest';
import { cleanImageData } from './ImageBlockEditor';
import { plainText, toTextData } from './textDoc';
import { textExtensions } from './textExtensions';
import { validateBlock } from './validate';

function fromHtml(html: string) {
  const editor = new Editor({ extensions: textExtensions(), content: html });
  const json = editor.getJSON();
  editor.destroy();
  return toTextData(json);
}

const NASTY = [
  '',
  '<p></p>',
  '<h1>Titel</h1><h5>Klein</h5><h6>Kleiner</h6>',
  '<pre><code>let x = 1;</code></pre><hr><p>nach der Linie</p>',
  '<p><a href="http://unsicher.example">http</a> <a href="javascript:alert(1)">js</a> <a href="https://ok.example">ok</a></p>',
  '<p><a href="mailto:a@example.org">Mail</a> <s>durch</s> <mark>mark</mark></p>',
  '<blockquote><h2>Zitat-Titel</h2><ul><li>eins</li></ul></blockquote>',
  '<ul><li><h3>Punkt</h3><blockquote><p>tief</p></blockquote></li><li></li></ul>',
  '<ol start="3"><li>drei</li></ol><ol start="1"><li>eins</li></ol>',
  '<p><b><i><u><sub>x</sub><sup>2</sup><code>c</code></u></i></b></p>',
  '<table><tr><td>Zelle</td></tr></table><img src="x.png"><iframe src="https://x"></iframe>',
  '<p style="text-align:center" class="x" data-y="1">Attribute</p>',
  '<p>Zeile<br>Umbruch</p>',
  `<p>${'lang '.repeat(5000)}</p>`,
];

describe('Textblock → Schema', () => {
  it.each(NASTY)('gültig nach Normalisierung: %s', (html) => {
    const data = fromHtml(html.slice(0, 2000));
    expect(validateBlock('text', data)).toEqual([]);
  });

  it('Links ohne https/mailto werden entfernt, gute bleiben', () => {
    const data = fromHtml(NASTY[4]);
    const hrefs = JSON.stringify(data).match(/"href":"[^"]+"/g) ?? [];
    expect(hrefs).toEqual(['"href":"https://ok.example"']);
  });

  it('Überschrift 1 wird 2, 5/6 werden Absatz oder 4', () => {
    const data = fromHtml(NASTY[2]);
    const levels = data.doc.content.filter((n) => n.type === 'heading').map((n) => n.attrs?.level);
    expect(levels.every((l) => l === 2 || l === 3 || l === 4)).toBe(true);
  });

  it('Nummerierung ab 3 bleibt, ab 1 ohne Attribut', () => {
    const data = fromHtml(NASTY[8]);
    const lists = data.doc.content.filter((n) => n.type === 'orderedList');
    expect(lists[0].attrs).toEqual({ start: 3 });
    expect(lists[1].attrs).toBeUndefined();
  });

  it('Rohes JSON mit fremden Knoten und Marken wird bereinigt', () => {
    const data = toTextData({
      type: 'doc',
      content: [
        { type: 'paragraph', attrs: { textAlign: 'center' }, content: [
          { type: 'text', text: 'a', marks: [{ type: 'strike' }, { type: 'bold' }, { type: 'bold' },
            { type: 'link', attrs: { href: 'https://x.de', target: '_blank', class: 'c' } }] },
          { type: 'text', text: '' },
          { type: 'image', attrs: { src: 'x' } },
        ] },
        { type: 'heading', attrs: { level: 9 }, content: [{ type: 'text', text: 'H' }] },
        { type: 'bulletList', content: [] },
      ],
    });
    expect(validateBlock('text', data)).toEqual([]);
    expect(data.doc.content[0]).toEqual({
      type: 'paragraph',
      content: [{ type: 'text', text: 'a', marks: [{ type: 'bold' }, { type: 'link', attrs: { href: 'https://x.de' } }] }],
    });
    expect(data.doc.content[1]).toEqual({ type: 'heading', attrs: { level: 4 }, content: [{ type: 'text', text: 'H' }] });
    expect(data.doc.content).toHaveLength(2);
  });

  it('Vorschautext', () => {
    expect(plainText(fromHtml('<h2>Titel</h2><p>Text <b>fett</b></p>'))).toBe('Titel Text fett');
  });
});

describe('Bildblock → Schema', () => {
  const media = `sha256:${'a'.repeat(64)}`;

  it('Alternativtext ist Pflicht, außer dekorativ', () => {
    expect(validateBlock('image', cleanImageData({ media, decorative: false, alt: '  ' }))).not.toEqual([]);
    expect(validateBlock('image', cleanImageData({ media, decorative: false, alt: 'Ein Hund' }))).toEqual([]);
    expect(validateBlock('image', cleanImageData({ media, decorative: true, alt: 'wird verworfen' }))).toEqual([]);
    expect(cleanImageData({ media, decorative: true, alt: 'x' })).toEqual({ media, decorative: true });
  });

  it('Meldung ist deutsch und verständlich', () => {
    const [p] = validateBlock('image', cleanImageData({ media, decorative: false }));
    expect(p.message).toMatch(/Alternativtext/);
  });

  it('ohne Bild ungültig, Breite nur wenn nicht voll', () => {
    expect(validateBlock('image', cleanImageData({ decorative: true }))).not.toEqual([]);
    expect(cleanImageData({ media, decorative: true, width: 'full' })).not.toHaveProperty('width');
    expect(cleanImageData({ media, decorative: true, width: 'medium' })).toHaveProperty('width', 'medium');
  });
});
