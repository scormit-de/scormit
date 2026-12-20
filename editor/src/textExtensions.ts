// TipTap-Erweiterungen des Textblocks – geteilt von Editor und Tests.
// Erlaubt ist, was schema/blocks/text.schema.json kennt; der Rest ist ausgeschaltet.
import StarterKit from '@tiptap/starter-kit';
import Subscript from '@tiptap/extension-subscript';
import Superscript from '@tiptap/extension-superscript';
import { isAllowedHref } from './textDoc';

export function textExtensions() {
  return [
    StarterKit.configure({
      heading: { levels: [2, 3, 4] },
      codeBlock: false,
      horizontalRule: false,
      strike: false,
      link: {
        openOnClick: false,
        autolink: true,
        defaultProtocol: 'https',
        isAllowedUri: (url) => isAllowedHref(url),
        HTMLAttributes: { rel: 'noopener noreferrer', target: '_blank' },
      },
    }),
    Subscript,
    Superscript,
  ];
}
