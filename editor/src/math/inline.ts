// Formeln in Texten (Stufe 9a): `$…$` erkennen. Gleiche Regeln wie
// app/services/math_text.py; gemeinsame Fälle in ./cases.json.
//
// - `\$` ist ein Dollarzeichen.
// - Eine Formel beginnt mit `$`, auf das kein Leerzeichen und kein zweites `$`
//   folgt, und endet am nächsten `$` (`\$` darin zählt nicht), vor dem kein
//   Leerzeichen steht und hinter dem keine Ziffer folgt. Sonst bleibt `$` Text.
// Bewusst ohne Lookbehind-Regex: ältere Safari-Versionen (iPad) kennen ihn nicht.

export type Piece = ['text' | 'math', string];

const isSpace = (c: string) => /\s/.test(c);
const isDigit = (c: string) => c >= '0' && c <= '9';

export function splitMath(text: string): Piece[] {
  const out: Piece[] = [];
  let buf = '';
  const n = text.length;
  let i = 0;
  const flush = () => {
    if (buf) out.push(['text', buf]);
    buf = '';
  };
  while (i < n) {
    const c = text[i];
    if (c === '\\' && text[i + 1] === '$') {
      buf += '$';
      i += 2;
      continue;
    }
    if (c === '$' && i + 1 < n && !isSpace(text[i + 1]) && text[i + 1] !== '$') {
      let k = i + 1;
      let end = -1;
      while (k < n) {
        if (text[k] === '\\') {
          k += 2;
          continue;
        }
        if (text[k] === '$') {
          if (!isSpace(text[k - 1]) && !(k + 1 < n && isDigit(text[k + 1]))) end = k;
          break;
        }
        k++;
      }
      if (end > 0) {
        flush();
        out.push(['math', text.slice(i + 1, end)]);
        i = end + 1;
        continue;
      }
    }
    buf += c;
    i++;
  }
  flush();
  return out;
}

export function hasMath(text: string | undefined | null): boolean {
  return !!text && text.includes('$') && splitMath(text).some(([k]) => k === 'math');
}

export const MAX_LATEX = 4000;
const FORBIDDEN = /\\(href|url|includegraphics|htmlClass|htmlId|htmlStyle|htmlData)(?![A-Za-z])/;

/** Fehlermeldung für eine Formel oder null (zweite Schicht zu KaTeX `trust: false`). */
export function latexProblem(latex: string): string | null {
  if (latex.length > MAX_LATEX) return `Die Formel ist länger als ${MAX_LATEX} Zeichen.`;
  const m = FORBIDDEN.exec(latex);
  return m ? `Der Befehl \\${m[1]} ist in Formeln nicht erlaubt.` : null;
}

/** Feste KaTeX-Einstellungen für Editor, Vorschau und Pakete. */
export const KATEX_OPTIONS = {
  throwOnError: false,
  trust: false,
  strict: 'ignore',
  maxSize: 20,
  maxExpand: 300,
  output: 'htmlAndMathml',
} as const;
