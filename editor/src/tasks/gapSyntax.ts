// Lückentext-Schreibweise im Editor (Entscheidung Stufe 4): eckige Klammern.
//   Die Hauptstadt ist [Berlin].
//   Ein halber Kuchen ist [1/2 | 0,5] Kuchen.       → | trennt richtige Alternativen
//   Der Rhein fließt durch [Köln ~ München ~ Leipzig].  → ~ leitet falsche Auswahl ein (Modus „auswählen“)
// Eckige Klammern im Text: \[ und \].
// Kennungen der Lücken: g1, g2, … nach Reihenfolge, damit sie über Bearbeitungen
// hinweg stabil bleiben (SCORM-Interaktionen, Weitermachen).

export interface Gap {
  gap: string;
  answers: string[];
  distractors?: string[];
  hint?: string;
}

export type Segment = string | Gap;

export interface ParseResult {
  segments: Segment[];
  errors: string[];
}

function unescape(s: string): string {
  return s.replace(/\\([[\]\\|~])/g, '$1');
}

function escapeText(s: string): string {
  return s.replace(/([[\]\\])/g, '\\$1');
}

function escapeAnswer(s: string): string {
  return s.replace(/([[\]\\|~])/g, '\\$1');
}

/** Teilt an einem Trennzeichen, das nicht maskiert ist. */
function splitUnescaped(s: string, sep: string): string[] {
  const out: string[] = [];
  let cur = '';
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === '\\' && i + 1 < s.length) {
      cur += c + s[i + 1];
      i++;
    } else if (c === sep) {
      out.push(cur);
      cur = '';
    } else cur += c;
  }
  out.push(cur);
  return out;
}

/** Text → Segmente. ``previous`` liefert Tipps der bisherigen Lücken (nach Position). */
export function parseGaps(text: string, previous: Segment[] = []): ParseResult {
  const oldGaps = previous.filter((s): s is Gap => typeof s !== 'string');
  const segments: Segment[] = [];
  const errors: string[] = [];
  let buf = '';
  let n = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '\\' && i + 1 < text.length) {
      buf += c + text[i + 1];
      i++;
      continue;
    }
    if (c === ']') {
      errors.push('Eine schließende Klammer ] ohne öffnende [.');
      buf += c;
      continue;
    }
    if (c !== '[') {
      buf += c;
      continue;
    }
    // Lücke bis zur nächsten unmaskierten ]
    let j = i + 1;
    let inner = '';
    while (j < text.length && text[j] !== ']') {
      if (text[j] === '\\' && j + 1 < text.length) {
        inner += text[j] + text[j + 1];
        j += 2;
      } else {
        if (text[j] === '[') break;
        inner += text[j];
        j++;
      }
    }
    if (j >= text.length || text[j] !== ']') {
      errors.push('Eine Lücke ist nicht geschlossen: Es fehlt ].');
      buf += text.slice(i, j);
      i = j - 1;
      continue;
    }
    if (buf) segments.push(unescape(buf));
    buf = '';
    const [answerPart, ...wrong] = splitUnescaped(inner, '~');
    const answers = splitUnescaped(answerPart, '|').map((a) => unescape(a).trim()).filter(Boolean);
    const distractors = wrong.map((a) => unescape(a).trim()).filter(Boolean);
    n += 1;
    if (!answers.length) errors.push(`Lücke ${n} hat keine richtige Antwort.`);
    const gap: Gap = { gap: `g${n}`, answers: answers.length ? answers : ['?'] };
    if (distractors.length) gap.distractors = distractors;
    const hint = oldGaps[n - 1]?.hint;
    if (hint) gap.hint = hint;
    segments.push(gap);
    i = j;
  }
  if (buf) segments.push(unescape(buf));
  if (n === 0) errors.push('Markiere mindestens eine Lücke mit eckigen Klammern, z. B. [Berlin].');
  if (n > 30) errors.push('Höchstens 30 Lücken je Block.');
  return { segments, errors };
}

/** Segmente → Text für das Eingabefeld. */
export function formatGaps(segments: Segment[]): string {
  return segments
    .map((s) => {
      if (typeof s === 'string') return escapeText(s);
      const answers = s.answers.map(escapeAnswer).join(' | ');
      const wrong = (s.distractors ?? []).map((d) => ` ~ ${escapeAnswer(d)}`).join('');
      return `[${answers}${wrong}]`;
    })
    .join('');
}

export function gapsOf(segments: Segment[]): Gap[] {
  return segments.filter((s): s is Gap => typeof s !== 'string');
}
