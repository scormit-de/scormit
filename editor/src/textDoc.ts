// TipTap-JSON → Blockdaten nach schema/blocks/text.schema.json.
// Der Editor lässt nur erlaubte Knoten zu; diese Funktion ist die zweite Schicht:
// Was TipTap trotzdem liefert (Attribute wie textAlign, Links ohne https, Code-Blöcke
// aus dem Einfügen), wird hier in erlaubte Formen gebracht oder entfernt.

type Json = Record<string, unknown>;
type Node = { type?: string; attrs?: Json; content?: Node[]; text?: string; marks?: { type: string; attrs?: Json }[] };

const SIMPLE_MARKS = new Set(['bold', 'italic', 'underline', 'code', 'subscript', 'superscript']);
const LINK_OK = /^(https:\/\/|mailto:)/;
const MAX_TOP = 500;

export function isAllowedHref(href: string): boolean {
  return LINK_OK.test(href.trim());
}

function inline(nodes: Node[] | undefined): Node[] {
  const out: Node[] = [];
  for (const n of nodes ?? []) {
    if (n.type === 'hardBreak') {
      out.push({ type: 'hardBreak' });
    } else if (n.type === 'text' && typeof n.text === 'string' && n.text.length > 0) {
      const marks: Node['marks'] = [];
      for (const m of n.marks ?? []) {
        if (SIMPLE_MARKS.has(m.type)) {
          if (!marks.some((x) => x.type === m.type)) marks.push({ type: m.type });
        } else if (m.type === 'link') {
          const href = String(m.attrs?.href ?? '').trim();
          if (isAllowedHref(href) && href.length <= 2000 && !marks.some((x) => x.type === 'link')) {
            marks.push({ type: 'link', attrs: { href } });
          }
        }
      }
      const text: Node = { type: 'text', text: n.text.slice(0, 20000) };
      if (marks.length) text.marks = marks.slice(0, 5);
      out.push(text);
    }
  }
  return out;
}

function paragraph(content: Node[] | undefined): Node {
  const c = inline(content);
  return c.length ? { type: 'paragraph', content: c } : { type: 'paragraph' };
}

/** Alles in Absätze verflachen (für Zitate und Listenpunkte, die nur Absätze tragen). */
function paragraphsOf(node: Node): Node[] {
  switch (node.type) {
    case 'paragraph':
    case 'heading':
      return [paragraph(node.content)];
    case 'codeBlock':
      return [paragraph((node.content ?? []).map((t) => ({ type: 'text', text: t.text })))];
    case 'horizontalRule':
      return [];
    default:
      return (node.content ?? []).flatMap(paragraphsOf);
  }
}

function list(node: Node): Node | null {
  const items: Node[] = [];
  for (const item of node.content ?? []) {
    if (item.type !== 'listItem') continue;
    const content: Node[] = [];
    for (const child of item.content ?? []) {
      if (child.type === 'paragraph') content.push(paragraph(child.content));
      else if (child.type === 'bulletList' || child.type === 'orderedList') {
        const nested = list(child);
        if (nested) content.push(nested);
      } else content.push(...paragraphsOf(child));
    }
    if (!content.length || content[0].type !== 'paragraph') content.unshift({ type: 'paragraph' });
    items.push({ type: 'listItem', content });
  }
  if (!items.length) return null;
  const out: Node = { type: node.type, content: items };
  const start = Number(node.attrs?.start ?? 1);
  if (node.type === 'orderedList' && Number.isInteger(start) && start > 1) out.attrs = { start };
  return out;
}

function block(node: Node): Node[] {
  switch (node.type) {
    case 'paragraph':
      return [paragraph(node.content)];
    case 'heading': {
      const raw = Number(node.attrs?.level ?? 2);
      const level = Math.min(4, Math.max(2, Number.isFinite(raw) ? raw : 2));
      return [{ type: 'heading', attrs: { level }, content: inline(node.content) }];
    }
    case 'blockquote': {
      const paras = (node.content ?? []).flatMap(paragraphsOf);
      return [{ type: 'blockquote', content: paras.length ? paras : [{ type: 'paragraph' }] }];
    }
    case 'bulletList':
    case 'orderedList': {
      const l = list(node);
      return l ? [l] : [];
    }
    default:
      return paragraphsOf(node);
  }
}

/** Normalisierte Blockdaten {doc} aus dem TipTap-Dokument. */
export function toTextData(tiptap: Node): { doc: { type: 'doc'; content: Node[] } } {
  let content = (tiptap.content ?? []).flatMap(block).slice(0, MAX_TOP);
  if (!content.length) content = [{ type: 'paragraph' }];
  return { doc: { type: 'doc', content } };
}

/** Reiner Text (für die Vorschau im Kursbaum). */
export function plainText(data: unknown, max = 120): string {
  const parts: string[] = [];
  const walk = (n: Node) => {
    if (n.type === 'text' && n.text) parts.push(n.text);
    else if (n.type === 'hardBreak') parts.push(' ');
    for (const c of n.content ?? []) {
      walk(c);
      if (c.type && c.type !== 'text' && c.type !== 'hardBreak') parts.push(' ');
    }
  };
  const doc = (data as { doc?: Node })?.doc;
  if (doc) walk(doc);
  const text = parts.join('').replace(/\s+/g, ' ').trim();
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}
