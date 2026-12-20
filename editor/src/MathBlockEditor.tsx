// Formel-Block (Stufe 9a): LaTeX mit Live-Vorschau und verständlicher Fehlermeldung.
import { useId, useState } from 'react';
import { KATEX_OPTIONS, latexProblem } from './math/inline';
import { MathText, Tex, useKatex } from './math/MathText';
import { validateBlock, type BlockProblem } from './validate';

export interface MathData {
  latex: string;
  alt?: string;
  caption?: string;
}

export const NEW_MATH: MathData = { latex: 'a^2 + b^2 = c^2' };

export function cleanMath(d: MathData): Record<string, unknown> {
  const out: Record<string, unknown> = { latex: d.latex };
  for (const key of ['alt', 'caption'] as const) {
    const v = (d[key] ?? '').trim();
    if (v) out[key] = v;
  }
  return out;
}

/** Fehler von KaTeX (ohne die Formel zu setzen) oder null. */
export function useLatexError(latex: string): string | null {
  const katex = useKatex();
  const own = latexProblem(latex);
  if (own) return own;
  if (!katex || !latex.trim()) return null;
  try {
    katex.renderToString(latex, { ...KATEX_OPTIONS, throwOnError: true });
    return null;
  } catch (e) {
    return String((e as Error).message ?? e).replace(/^KaTeX parse error: /, 'Formel-Fehler: ');
  }
}

const EXAMPLES: [string, string][] = [
  ['Bruch', '\\frac{a}{b}'],
  ['Wurzel', '\\sqrt{x}'],
  ['Hoch', 'x^{2}'],
  ['Tief', 'x_{1}'],
  ['mal', '\\cdot'],
  ['ungefähr', '\\approx'],
  ['Summe', '\\sum_{i=1}^{n} i'],
  ['Pi', '\\pi'],
];

export function LatexField({ id, value, onChange, readOnly, rows = 3 }: {
  id: string; value: string; onChange: (v: string) => void; readOnly: boolean; rows?: number;
}) {
  const error = useLatexError(value);
  return (
    <>
      <textarea id={id} className="form-control font-monospace" rows={rows} value={value} readOnly={readOnly}
                spellCheck={false} autoCapitalize="off" autoCorrect="off" maxLength={4000}
                aria-describedby={`${id}-help`} aria-invalid={!!error}
                onChange={(e) => onChange(e.target.value)} />
      {!readOnly && (
        <div className="d-flex flex-wrap gap-1 mt-1" aria-label="Bausteine einfügen">
          {EXAMPLES.map(([label, tex]) => (
            <button key={label} type="button" className="btn btn-sm btn-outline-secondary"
                    onClick={() => onChange(`${value}${value && !value.endsWith(' ') ? ' ' : ''}${tex}`)}>
              {label}
            </button>
          ))}
        </div>
      )}
      <div id={`${id}-help`} className="form-text">LaTeX, z. B. <code>\frac{'{'}1{'}'}{'{'}2{'}'}</code> für ½.</div>
      {error && <div className="text-danger small" role="alert">{error}</div>}
    </>
  );
}

export function MathBlockEditor({ initial, readOnly, onChange }: {
  initial: MathData; readOnly: boolean; onChange: (data: Record<string, unknown>) => void;
}) {
  const id = useId();
  const [data, setData] = useState<MathData>(initial);
  const [problems, setProblems] = useState<BlockProblem[]>([]);
  const error = useLatexError(data.latex);

  const update = (patch: Partial<MathData>) => {
    const next = { ...data, ...patch };
    setData(next);
    const clean = cleanMath(next);
    const found = validateBlock('math', clean);
    setProblems(found);
    if (!found.length && !latexProblem(next.latex)) onChange(clean);
  };

  return (
    <div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-tex`}>Formel</label>
        <LatexField id={`${id}-tex`} value={data.latex} readOnly={readOnly} onChange={(latex) => update({ latex })} />
      </div>
      <div className="sc-math-preview border rounded p-2 mb-3" aria-label="Vorschau der Formel">
        {data.latex.trim() && !error ? <Tex latex={data.latex} display /> : <span className="text-body-secondary small">Vorschau</span>}
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-alt`}>Sprechtext für Screenreader (optional)</label>
        <input id={`${id}-alt`} className="form-control" value={data.alt ?? ''} readOnly={readOnly} maxLength={500}
               aria-describedby={`${id}-alt-help`} onChange={(e) => update({ alt: e.target.value })} />
        <div id={`${id}-alt-help`} className="form-text">z. B. „a Quadrat plus b Quadrat gleich c Quadrat“. Ohne Angabe liest der Screenreader die Formel selbst.</div>
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor={`${id}-cap`}>Bildunterschrift (optional)</label>
        <input id={`${id}-cap`} className="form-control" value={data.caption ?? ''} readOnly={readOnly} maxLength={500}
               onChange={(e) => update({ caption: e.target.value })} />
      </div>
      {problems.map((p) => <div key={p.path + p.message} className="text-danger small" role="alert">{p.message}</div>)}
    </div>
  );
}

/** Vorschau unter Eingabefeldern, sobald darin `$…$` steht. */
export function MathPreview({ text }: { text: string | undefined }) {
  if (!text || !text.includes('$')) return null;
  return (
    <div className="form-text sc-math-inline-preview" aria-hidden="true">
      Vorschau: <MathText text={text} />
    </div>
  );
}
