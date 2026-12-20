// Blockdaten im Browser gegen dieselben Schemas prüfen wie der Server (schema/blocks/).
// Der Server prüft immer noch einmal; hier geht es um sofortige Rückmeldung
// und darum, ungültige Stände gar nicht erst abzuschicken.
import Ajv2020, { type ErrorObject, type ValidateFunction } from 'ajv/dist/2020';
import textSchema from '../../schema/blocks/text.schema.json';
import imageSchema from '../../schema/blocks/image.schema.json';
import choiceSchema from '../../schema/blocks/choice.schema.json';
import gapfillSchema from '../../schema/blocks/gapfill.schema.json';
import h5pSchema from '../../schema/blocks/h5p.schema.json';
import mediaSchema from '../../schema/blocks/media.schema.json';
import mathSchema from '../../schema/blocks/math.schema.json';
import accordionSchema from '../../schema/blocks/accordion.schema.json';
import matchSchema from '../../schema/blocks/match.schema.json';
import sortSchema from '../../schema/blocks/sort.schema.json';

const ajv = new Ajv2020({ allErrors: true, strict: false });
const validators: Record<string, ValidateFunction> = {
  text: ajv.compile(textSchema),
  image: ajv.compile(imageSchema),
  choice: ajv.compile(choiceSchema),
  gapfill: ajv.compile(gapfillSchema),
  h5p: ajv.compile(h5pSchema),
  media: ajv.compile(mediaSchema),
  math: ajv.compile(mathSchema),
  accordion: ajv.compile(accordionSchema),
  match: ajv.compile(matchSchema),
  sort: ajv.compile(sortSchema),
};

export interface BlockProblem {
  path: string;
  message: string;
}

function message(e: ErrorObject): string {
  if (e.instancePath === '/alt' || (e.keyword === 'required' && e.params.missingProperty === 'alt')) {
    return 'Bitte beschreibe das Bild (Alternativtext) oder markiere es als dekorativ.';
  }
  if (e.keyword === 'pattern' && e.instancePath.endsWith('/href')) {
    return 'Links müssen mit https:// oder mailto: beginnen.';
  }
  if (e.keyword === 'maxLength') return 'Der Text ist zu lang.';
  if (e.keyword === 'minLength') return 'Ein Textfeld ist leer.';
  if (e.keyword === 'minContains' || e.keyword === 'maxContains' || e.keyword === 'contains') {
    if (e.instancePath === '/options') return 'Markiere die richtige Antwort (bei Einfachauswahl genau eine).';
    if (e.instancePath === '/segments') return 'Markiere 1 bis 30 Lücken mit eckigen Klammern.';
  }
  if (e.keyword === 'minItems' && e.instancePath === '/options') return 'Es braucht mindestens zwei Antworten.';
  if (e.keyword === 'maxItems' && e.instancePath === '/options') return 'Höchstens zehn Antworten.';
  if (e.keyword === 'required') return `Pflichtangabe fehlt: ${e.params.missingProperty}.`;
  return 'Die Angabe ist ungültig.';
}

/** Probleme (leer = gültig). Unbekannte Typen prüft nur der Server. */
export function validateBlock(type: string, data: unknown): BlockProblem[] {
  const v = validators[type];
  if (!v) return [];
  if (v(data)) return [];
  const seen = new Set<string>();
  const out: BlockProblem[] = [];
  for (const e of v.errors ?? []) {
    if (e.keyword === 'if' || e.keyword === 'not' || e.keyword === 'oneOf') continue;
    const msg = message(e);
    if (seen.has(msg)) continue;
    seen.add(msg);
    out.push({ path: e.instancePath, message: msg });
  }
  // Nur Folgefehler (if/not/oneOf) übrig: trotzdem ungültig melden.
  return out.length ? out : [{ path: '', message: 'Die Angabe ist ungültig.' }];
}
