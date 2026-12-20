// Textblock im Player: TipTap-JSON → React-Elemente über eine Allowlist.
// Kein innerHTML; React maskiert jeden Text. Links nur https/mailto, neuer Tab.
import type { ReactNode } from 'react';
import { MathText } from '../math/MathText';

type Mark = { type: string; attrs?: { href?: string } };
type Node = { type?: string; text?: string; attrs?: { level?: number; start?: number }; content?: Node[]; marks?: Mark[] };

const SAFE_HREF = /^(https:\/\/|mailto:)/;

function withMarks(text: ReactNode, marks: Mark[] | undefined, key: string): ReactNode {
  let out = text;
  for (const m of marks ?? []) {
    switch (m.type) {
      case 'bold': out = <strong key={key}>{out}</strong>; break;
      case 'italic': out = <em key={key}>{out}</em>; break;
      case 'underline': out = <u key={key}>{out}</u>; break;
      case 'code': out = <code key={key}>{out}</code>; break;
      case 'subscript': out = <sub key={key}>{out}</sub>; break;
      case 'superscript': out = <sup key={key}>{out}</sup>; break;
      case 'link': {
        const href = String(m.attrs?.href ?? '');
        if (SAFE_HREF.test(href)) {
          out = (
            <a key={key} href={href} target="_blank" rel="noopener noreferrer">
              {out}<span className="sc-sr-only"> (öffnet in neuem Tab)</span>
            </a>
          );
        }
        break;
      }
      default: break;
    }
  }
  return out;
}

function render(nodes: Node[] | undefined, prefix: string): ReactNode[] {
  return (nodes ?? []).map((n, i) => {
    const key = `${prefix}${i}`;
    const kids = () => render(n.content, `${key}.`);
    switch (n.type) {
      case 'text': return withMarks(n.text?.includes('$') ? <MathText key={key} text={n.text} /> : n.text ?? '', n.marks, key);
      case 'hardBreak': return <br key={key} />;
      case 'paragraph': return <p key={key}>{kids()}</p>;
      case 'heading': {
        const level = Math.min(4, Math.max(2, Number(n.attrs?.level ?? 2)));
        const Tag = `h${level}` as 'h2' | 'h3' | 'h4';
        return <Tag key={key}>{kids()}</Tag>;
      }
      case 'blockquote': return <blockquote key={key}>{kids()}</blockquote>;
      case 'bulletList': return <ul key={key}>{kids()}</ul>;
      case 'orderedList': {
        const start = Number(n.attrs?.start ?? 1);
        return <ol key={key} start={start > 1 ? start : undefined}>{kids()}</ol>;
      }
      case 'listItem': return <li key={key}>{kids()}</li>;
      default: return null;
    }
  });
}

export function RichText({ data }: { data: Record<string, unknown> }) {
  const doc = (data as { doc?: Node }).doc;
  return <div className="sc-text">{render(doc?.content, 't')}</div>;
}
