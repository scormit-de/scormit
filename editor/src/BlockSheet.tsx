// Block bearbeiten im Bottom-Sheet: Autosave mit If-Match, Konflikt-Hinweis bei 409.
import { lazy, Suspense, useState } from 'react';
import { BottomSheet } from './BottomSheet';
import { ChoiceBlockEditor } from './ChoiceBlockEditor';
import { GapfillBlockEditor } from './GapfillBlockEditor';
import { H5PBlockEditor, type H5PData } from './H5PBlockEditor';
import { ImageBlockEditor, type ImageData } from './ImageBlockEditor';
import { MathBlockEditor, type MathData } from './MathBlockEditor';
import { AccordionBlockEditor, MatchBlockEditor, SortBlockEditor, type AccordionData } from './ArrangeEditors';
import { MediaBlockEditor, type MediaData } from './MediaBlockEditor';
import type { ChoiceData, GapfillData, MatchData, SortData } from './tasks/scoring';
import { plainText } from './textDoc';
import { TYPE_LABEL, type Block, type BlockEnvelope } from './types';
import { SAVE_LABEL, useBlockSaver } from './useBlockSaver';

// TipTap ist der größte Teil des Bundles; erst laden, wenn ein Textblock aufgeht.
const TextBlockEditor = lazy(() => import('./TextBlockEditor').then((m) => ({ default: m.TextBlockEditor })));

interface Props {
  courseId: string;
  block: Block;
  readOnly: boolean;
  onSaved: (b: BlockEnvelope) => void;
  onClose: () => void;
  /** Läuft gerade ein Umwandel-Auftrag für diesen Block (Video/Audio)? */
  jobId?: string;
}

export function BlockSheet({ courseId, block, readOnly, onSaved, onClose, jobId }: Props) {
  const saver = useBlockSaver(courseId, block, onSaved);
  const [base, setBase] = useState(block.data);
  const [mount, setMount] = useState(0);

  const close = async () => {
    await saver.flush();
    onClose();
  };

  const takeTheirs = () => {
    const theirs = saver.takeTheirs();
    if (theirs) {
      setBase(theirs.data);
      setMount((n) => n + 1);
    }
  };

  const onChange = (data: Record<string, unknown>) => saver.schedule({ data });

  let body;
  if (block.type === 'text') {
    body = (
      <Suspense fallback={<span className="spinner-border spinner-border-sm" aria-label="Editor lädt" />}>
        <TextBlockEditor key={mount} initial={base} readOnly={readOnly} onChange={onChange} />
      </Suspense>
    );
  } else if (block.type === 'image') {
    body = <ImageBlockEditor key={mount} initial={base as unknown as ImageData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'media') {
    body = <MediaBlockEditor key={mount} initial={base as unknown as MediaData} readOnly={readOnly} onChange={onChange} jobId={jobId} />;
  } else if (block.type === 'math') {
    body = <MathBlockEditor key={mount} initial={base as unknown as MathData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'accordion') {
    body = <AccordionBlockEditor key={mount} initial={base as unknown as AccordionData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'match') {
    body = <MatchBlockEditor key={mount} initial={base as unknown as MatchData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'sort') {
    body = <SortBlockEditor key={mount} initial={base as unknown as SortData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'choice') {
    body = <ChoiceBlockEditor key={mount} initial={base as unknown as ChoiceData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'gapfill') {
    body = <GapfillBlockEditor key={mount} initial={base as unknown as GapfillData} readOnly={readOnly} onChange={onChange} />;
  } else if (block.type === 'h5p') {
    body = <H5PBlockEditor key={mount} courseId={courseId} initial={base as unknown as H5PData} readOnly={readOnly} onChange={onChange} />;
  } else {
    body = (
      <p className="text-body-secondary">
        {TYPE_LABEL[block.type] ?? block.type} lässt sich hier nicht bearbeiten.
      </p>
    );
  }

  const stateClass = saver.state === 'error' || saver.state === 'conflict' ? 'text-danger' : 'text-body-secondary';

  return (
    <BottomSheet
      open
      full
      title={`${TYPE_LABEL[block.type] ?? block.type} bearbeiten`}
      onClose={close}
      testId="block-sheet"
      footer={
        <div className="d-flex align-items-center gap-2">
          <span className={`small flex-grow-1 ${stateClass}`} role="status" aria-live="polite" data-testid="save-state">
            {saver.state === 'saved' && <i className="bi bi-check2 me-1" />}
            {SAVE_LABEL[saver.state]}
            {saver.error && saver.state === 'error' && ` – ${saver.error}`}
          </span>
          <button type="button" className="btn btn-primary" onClick={close}>Fertig</button>
        </div>
      }
    >
      {saver.conflict && (
        <div className="alert alert-warning" role="alert" data-testid="conflict">
          <p className="mb-2">
            <strong>Jemand anderes hat diesen Block gerade geändert.</strong> Welche Fassung soll gelten?
          </p>
          {saver.conflict.theirs.type === 'text' && (
            <p className="small mb-2">Andere Fassung: „{plainText(saver.conflict.theirs.data, 160)}“</p>
          )}
          <div className="d-flex flex-wrap gap-2">
            <button type="button" className="btn btn-sm btn-warning" onClick={saver.keepMine}>Meine behalten</button>
            <button type="button" className="btn btn-sm btn-outline-secondary" onClick={takeTheirs}>Andere übernehmen</button>
          </div>
        </div>
      )}
      {body}
    </BottomSheet>
  );
}
