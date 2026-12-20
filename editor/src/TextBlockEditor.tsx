// Textblock mit TipTap – nur die Knoten und Marken aus schema/blocks/text.schema.json:
// Absatz, Überschrift 2–4, Zitat, Listen, Zeilenumbruch; fett, kursiv, unterstrichen,
// Code, tief- und hochgestellt, Link (nur https/mailto).
import { EditorContent, useEditor, useEditorState } from '@tiptap/react';
import { useState } from 'react';
import { LatexField } from './MathBlockEditor';
import { hasMath } from './math/inline';
import { MathText } from './math/MathText';
import { textExtensions } from './textExtensions';
import { isAllowedHref, toTextData } from './textDoc';
import { validateBlock, type BlockProblem } from './validate';

interface Props {
  initial: Record<string, unknown>;
  readOnly: boolean;
  onChange: (data: Record<string, unknown>) => void;
  editorRef?: (setContent: (data: Record<string, unknown>) => void) => void;
}

interface ToolProps {
  label: string;
  icon: string;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
}

function Tool({ label, icon, active, disabled, onClick }: ToolProps) {
  return (
    <button
      type="button"
      className={`btn btn-sm sc-tool ${active ? 'btn-secondary' : 'btn-outline-secondary'}`}
      aria-label={label}
      title={label}
      aria-pressed={active}
      disabled={disabled}
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
    >
      <i className={`bi ${icon}`} />
    </button>
  );
}

export function TextBlockEditor({ initial, readOnly, onChange, editorRef }: Props) {
  const [problems, setProblems] = useState<BlockProblem[]>([]);
  const [linkOpen, setLinkOpen] = useState(false);
  const [href, setHref] = useState('https://');
  const [mathOpen, setMathOpen] = useState(false);
  const [tex, setTex] = useState('');
  const [plain, setPlain] = useState('');

  const editor = useEditor({
    editable: !readOnly,
    immediatelyRender: true,
    extensions: textExtensions(),
    content: (initial as { doc?: object }).doc ?? '',
    editorProps: {
      attributes: { class: 'sc-prose form-control', 'aria-label': 'Text des Blocks', 'aria-multiline': 'true' },
    },
    onCreate: ({ editor: ed }) => setPlain(ed.getText({ blockSeparator: '\n' })),
    onUpdate: ({ editor: ed }) => {
      setPlain(ed.getText({ blockSeparator: '\n' }));
      const data = toTextData(ed.getJSON());
      const found = validateBlock('text', data);
      setProblems(found);
      if (!found.length) onChange(data);
    },
  });

  if (editorRef && editor) {
    editorRef((data) => editor.commands.setContent((data as { doc?: object }).doc ?? '', { emitUpdate: false }));
  }

  const s = useEditorState({
    editor,
    selector: ({ editor: ed }) => ({
      bold: ed?.isActive('bold') ?? false,
      italic: ed?.isActive('italic') ?? false,
      underline: ed?.isActive('underline') ?? false,
      code: ed?.isActive('code') ?? false,
      sub: ed?.isActive('subscript') ?? false,
      sup: ed?.isActive('superscript') ?? false,
      h2: ed?.isActive('heading', { level: 2 }) ?? false,
      h3: ed?.isActive('heading', { level: 3 }) ?? false,
      h4: ed?.isActive('heading', { level: 4 }) ?? false,
      bullet: ed?.isActive('bulletList') ?? false,
      ordered: ed?.isActive('orderedList') ?? false,
      quote: ed?.isActive('blockquote') ?? false,
      link: ed?.isActive('link') ?? false,
    }),
  });

  if (!editor || !s) return null;
  const chain = () => editor.chain().focus();

  const applyLink = () => {
    const value = href.trim();
    if (!isAllowedHref(value)) {
      setProblems([{ path: '/href', message: 'Links müssen mit https:// oder mailto: beginnen.' }]);
      return;
    }
    chain().extendMarkRange('link').setLink({ href: value }).run();
    setLinkOpen(false);
  };

  return (
    <div className="sc-text-editor">
      {!readOnly && (
        <div className="sc-toolbar d-flex flex-wrap gap-1 mb-2" role="toolbar" aria-label="Textformat">
          <Tool label="Fett" icon="bi-type-bold" active={s.bold} onClick={() => chain().toggleBold().run()} />
          <Tool label="Kursiv" icon="bi-type-italic" active={s.italic} onClick={() => chain().toggleItalic().run()} />
          <Tool label="Unterstrichen" icon="bi-type-underline" active={s.underline}
                onClick={() => chain().toggleUnderline().run()} />
          <Tool label="Überschrift 2" icon="bi-type-h2" active={s.h2}
                onClick={() => chain().toggleHeading({ level: 2 }).run()} />
          <Tool label="Überschrift 3" icon="bi-type-h3" active={s.h3}
                onClick={() => chain().toggleHeading({ level: 3 }).run()} />
          <Tool label="Überschrift 4" icon="bi-type-h4" active={s.h4}
                onClick={() => chain().toggleHeading({ level: 4 }).run()} />
          <Tool label="Aufzählung" icon="bi-list-ul" active={s.bullet} onClick={() => chain().toggleBulletList().run()} />
          <Tool label="Nummerierte Liste" icon="bi-list-ol" active={s.ordered}
                onClick={() => chain().toggleOrderedList().run()} />
          <Tool label="Zitat" icon="bi-quote" active={s.quote} onClick={() => chain().toggleBlockquote().run()} />
          <Tool label="Code" icon="bi-code" active={s.code} onClick={() => chain().toggleCode().run()} />
          <Tool label="Tiefgestellt" icon="bi-subscript" active={s.sub} onClick={() => chain().toggleSubscript().run()} />
          <Tool label="Hochgestellt" icon="bi-superscript" active={s.sup}
                onClick={() => chain().toggleSuperscript().run()} />
          <Tool label={s.link ? 'Link entfernen' : 'Link einfügen'} icon={s.link ? 'bi-link-45deg' : 'bi-link'}
                active={s.link}
                onClick={() => {
                  if (s.link) chain().unsetLink().run();
                  else {
                    setHref('https://');
                    setLinkOpen(true);
                  }
                }} />
          <Tool label="Formel einfügen" icon="bi-calculator" active={mathOpen}
                onClick={() => { setTex(''); setMathOpen((o) => !o); }} />
          <Tool label="Rückgängig" icon="bi-arrow-counterclockwise" onClick={() => chain().undo().run()} />
          <Tool label="Wiederholen" icon="bi-arrow-clockwise" onClick={() => chain().redo().run()} />
        </div>
      )}
      {linkOpen && (
        <form className="input-group mb-2" onSubmit={(e) => { e.preventDefault(); applyLink(); }}>
          <label className="visually-hidden" htmlFor="sc-link-href">Linkadresse</label>
          <input id="sc-link-href" className="form-control" type="url" inputMode="url" value={href}
                 onChange={(e) => setHref(e.target.value)} autoFocus />
          <button className="btn btn-primary" type="submit">Setzen</button>
          <button className="btn btn-outline-secondary" type="button" onClick={() => setLinkOpen(false)}>Abbrechen</button>
        </form>
      )}
      {mathOpen && (
        <form className="border rounded p-2 mb-2" onSubmit={(e) => {
          e.preventDefault();
          if (tex.trim()) chain().insertContent(`$${tex.trim()}$`).run();
          setMathOpen(false);
        }}>
          <label className="form-label small" htmlFor="sc-inline-tex">Formel (LaTeX)</label>
          <LatexField id="sc-inline-tex" value={tex} onChange={setTex} readOnly={false} rows={2} />
          {tex.trim() && <div className="my-2" aria-hidden="true"><MathText text={`$${tex.trim()}$`} /></div>}
          <div className="d-flex gap-2 mt-2">
            <button className="btn btn-primary btn-sm" type="submit">Einfügen</button>
            <button className="btn btn-outline-secondary btn-sm" type="button" onClick={() => setMathOpen(false)}>Abbrechen</button>
          </div>
        </form>
      )}
      <EditorContent editor={editor} />
      {hasMath(plain) && (
        <div className="form-text sc-math-inline-preview" aria-hidden="true">
          Formeln im Text: {plain.split('\n').filter(hasMath).map((line, i) => <div key={i}><MathText text={line} /></div>)}
        </div>
      )}
      {problems.map((p) => (
        <div key={p.message} className="text-danger small mt-1" role="alert">{p.message}</div>
      ))}
    </div>
  );
}
