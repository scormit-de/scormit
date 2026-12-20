// Formeln anzeigen (Editor und Player). KaTeX kommt im Paket als eigenes
// Skript (katex/katex.js, nur bei Kursen mit Formeln) und steht dann als
// window.katex bereit; der Editor lädt es bei Bedarf nach (setKatexLoader).
//
// Die Ausgabe von KaTeX ist HTML; mit trust: false, ohne \href/\url/\html…
// und mit Größenlimits enthält sie nur Spans mit Klassen und Stilen. Das ist
// die einzige Stelle, an der der Player HTML einsetzt.
import { useEffect, useState, type ReactNode } from 'react';
import { KATEX_OPTIONS, latexProblem, splitMath } from './inline';

export interface Katex {
  renderToString(tex: string, options: Record<string, unknown>): string;
}

type KatexHolder = { katex?: Katex };

let loader: (() => Promise<Katex>) | null = null;
let loading: Promise<Katex> | null = null;

export function setKatexLoader(fn: () => Promise<Katex>): void {
  loader = fn;
}

function currentKatex(): Katex | null {
  return (globalThis as unknown as KatexHolder).katex ?? null;
}

export function useKatex(): Katex | null {
  const [katex, setKatex] = useState<Katex | null>(currentKatex);
  useEffect(() => {
    if (katex || !loader) return;
    loading ??= loader().then((k) => {
      (globalThis as unknown as KatexHolder).katex = k;
      return k;
    });
    let alive = true;
    void loading.then((k) => { if (alive) setKatex(k); });
    return () => { alive = false; };
  }, [katex]);
  return katex;
}

export function renderLatex(katex: Katex, latex: string, display: boolean): string {
  return katex.renderToString(latex, { ...KATEX_OPTIONS, displayMode: display });
}

export function Tex({ latex, display = false, label }: { latex: string; display?: boolean; label?: string }) {
  const katex = useKatex();
  const Tag = display ? 'div' : 'span';
  if (!katex || latexProblem(latex)) {
    return <code className="sc-math-raw">{latex}</code>;
  }
  const html = renderLatex(katex, latex, display);
  if (label) {
    return (
      <Tag className={display ? 'sc-math sc-math-display' : 'sc-math'}>
        <span className="sc-sr-only">{label}</span>
        <span aria-hidden="true" dangerouslySetInnerHTML={{ __html: html }} />
      </Tag>
    );
  }
  return <Tag className={display ? 'sc-math sc-math-display' : 'sc-math'} dangerouslySetInnerHTML={{ __html: html }} />;
}

/** Text mit `$…$`; ohne Formeln bleibt es reiner Text. */
export function MathText({ text }: { text: string | undefined | null }): ReactNode {
  if (!text) return null;
  if (!text.includes('$')) return text;
  const pieces = splitMath(text);
  if (pieces.length === 1 && pieces[0][0] === 'text') return pieces[0][1];
  return pieces.map(([kind, value], i) => (kind === 'math' ? <Tex key={i} latex={value} /> : <span key={i}>{value}</span>));
}
