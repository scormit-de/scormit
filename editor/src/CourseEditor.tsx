// Kursbaum: Lektionen und Blöcke, Sortieren per Finger (dnd-kit), Aktionen im Bottom-Sheet.
// Jede Änderung ist eine Operation der Kurs-API (ADR 0003); die Antwort ersetzt den Stand.
import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  MouseSensor,
  TouchSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { api, ApiError } from './api';
import { BlockSheet } from './BlockSheet';
import { BottomSheet } from './BottomSheet';
import { CourseSettingsSheet } from './CourseSettingsSheet';
import { ExportSheet, openPreview } from './ExportSheet';
import { H5PSheet, type H5PSaved } from './H5PSheet';
import { cleanChoice, NEW_CHOICE } from './ChoiceBlockEditor';
import { cleanGapfill, NEW_GAPFILL } from './GapfillBlockEditor';
import { gapsOf } from './tasks/gapSyntax';
import type { GapfillData } from './tasks/scoring';
import { ImageBlockEditor, mediaUrl, type ImageData } from './ImageBlockEditor';
import { cleanMath, NEW_MATH } from './MathBlockEditor';
import { cleanAccordion, cleanMatch, cleanSort, NEW_ACCORDION, NEW_MATCH, NEW_SORT } from './ArrangeEditors';
import { MediaUpload, type AVInfo } from './MediaBlockEditor';
import { Tex } from './math/MathText';
import { Link, navigate } from './router';
import { plainText } from './textDoc';
import {
  EDITABLE_TYPES,
  ROLE_LABEL,
  TYPE_ICON,
  TYPE_LABEL,
  type Block,
  type BlockEnvelope,
  type CourseDoc,
  type CourseEnvelope,
  type Lesson,
  type Member,
  type Problem,
  type Role,
  type VersionMeta,
} from './types';

type Sheet =
  | { kind: 'block'; blockId: string; jobId?: string }
  | { kind: 'actions'; blockId: string }
  | { kind: 'add'; lessonId: string }
  | { kind: 'newImage'; lessonId: string }
  | { kind: 'newMedia'; lessonId: string }
  | { kind: 'lesson'; lessonId: string }
  | { kind: 'course' }
  | { kind: 'versions' }
  | { kind: 'members' }
  | { kind: 'check' }
  | { kind: 'export' }
  | { kind: 'settings' }
  | { kind: 'newH5p'; lessonId: string };

const EMPTY_TEXT = { doc: { type: 'doc', content: [{ type: 'paragraph' }] } };
const NEW_DATA: Record<string, () => Record<string, unknown>> = {
  text: () => EMPTY_TEXT,
  choice: () => cleanChoice(NEW_CHOICE),
  gapfill: () => cleanGapfill(NEW_GAPFILL),
  math: () => cleanMath(NEW_MATH),
  accordion: () => cleanAccordion(NEW_ACCORDION),
  match: () => cleanMatch(NEW_MATCH),
  sort: () => cleanSort(NEW_SORT),
};

function h5pBlockData(saved: H5PSaved) {
  return { contentId: saved.contentId, library: saved.library, title: (saved.title || 'H5P-Inhalt').slice(0, 255), points: 1, completion: 'xapi' };
}

function useDndSensors() {
  return useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 150, tolerance: 8 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
}

function findBlock(doc: CourseDoc, id: string): { lesson: Lesson; block: Block; index: number } | null {
  for (const lesson of doc.lessons) {
    const index = lesson.blocks.findIndex((b) => b.id === id);
    if (index >= 0) return { lesson, block: lesson.blocks[index], index };
  }
  return null;
}

// --- Sortierbare Zeilen -----------------------------------------------------

function SortableRow({ id, disabled, children, handleLabel }: {
  id: string; disabled: boolean; children: (handle: ReactNode) => ReactNode; handleLabel: string;
}) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } =
    useSortable({ id, disabled });
  const style = { transform: CSS.Transform.toString(transform), transition };
  const handle = disabled ? null : (
    <button type="button" ref={setActivatorNodeRef} className="btn sc-handle" aria-label={handleLabel}
            data-testid={`handle-${id}`} {...attributes} {...listeners}>
      <i className="bi bi-grip-vertical" />
    </button>
  );
  return (
    <div ref={setNodeRef} style={style} className={isDragging ? 'sc-dragging' : undefined}>
      {children(handle)}
    </div>
  );
}

function BlockPreview({ block }: { block: Block }) {
  if (block.type === 'text') {
    const text = plainText(block.data);
    return <span className={text ? '' : 'text-body-secondary fst-italic'}>{text || 'Leerer Text'}</span>;
  }
  if (block.type === 'image') {
    const d = block.data as unknown as ImageData;
    return (
      <span className="d-flex align-items-center gap-2 min-w-0">
        {d.media && <img className="sc-thumb" src={mediaUrl(d.media)} alt="" />}
        <span className="text-truncate">{d.decorative ? 'Dekoratives Bild' : d.alt || 'Bild'}</span>
      </span>
    );
  }
  if (block.type === 'media') {
    const d = block.data as { kind: string; title: string };
    return <span>{d.title} <span className="text-body-secondary small">({d.kind === 'video' ? 'Video' : 'Audio'})</span></span>;
  }
  if (block.type === 'accordion') {
    const d = block.data as { items: { title: string }[] };
    return <span>{d.items.map((i) => i.title).join(' · ')}</span>;
  }
  if (block.type === 'match' || block.type === 'sort') {
    const d = block.data as { instruction?: string; pairs?: unknown[]; items?: unknown[] };
    const n = (d.pairs ?? d.items ?? []).length;
    return <span>{d.instruction || TYPE_LABEL[block.type]} <span className="text-body-secondary small">({n} {block.type === 'match' ? 'Paare' : 'Einträge'})</span></span>;
  }
  if (block.type === 'math') {
    const d = block.data as { latex: string };
    return <span className="text-truncate"><Tex latex={d.latex} /></span>;
  }
  if (block.type === 'gapfill') {
    const d = block.data as unknown as GapfillData;
    const text = d.segments.map((s) => (typeof s === 'string' ? s : ' ___ ')).join('').replace(/\s+/g, ' ').trim();
    return <span>{d.instruction ? `${d.instruction}: ` : ''}{text} <span className="text-body-secondary small">({gapsOf(d.segments).length} Lücken)</span></span>;
  }
  const d = block.data as { title?: string; question?: string };
  return <span>{d.question || d.title || TYPE_LABEL[block.type] || block.type}</span>;
}

// --- Hauptansicht -----------------------------------------------------------

export function CourseEditor({ courseId }: { courseId: string }) {
  const [env, setEnv] = useState<CourseEnvelope | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [types, setTypes] = useState<string[]>([]);
  const sensors = useDndSensors();

  useEffect(() => {
    api<{ type: string }[]>('/block-types').then((list) => setTypes(list.map((t) => t.type))).catch(() => setTypes([]));
  }, []);

  const reload = useCallback(async () => {
    try {
      setEnv(await api<CourseEnvelope>(`/courses/${courseId}`));
      setLoadError(null);
    } catch (e) {
      setLoadError((e as ApiError).message);
    }
  }, [courseId]);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    if (env) document.title = `${env.course.title} – Scormit`;
  }, [env]);

  /** Operation ausführen; Antwort mit Kurs ersetzt den Stand, Fehler → Hinweis + neu laden. */
  const run = useCallback(async (op: () => Promise<CourseEnvelope | BlockEnvelope | void>) => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await op();
      if (res && 'course' in res) setEnv(res);
      else if (res && 'block' in res) applyBlock(res);
      return true;
    } catch (e) {
      setNotice((e as ApiError).message);
      await reload();
      return false;
    } finally {
      setBusy(false);
    }
  }, [reload]);

  const applyBlock = useCallback((res: BlockEnvelope) => {
    setEnv((prev) => {
      if (!prev) return prev;
      const course = structuredClone(prev.course);
      const found = findBlock(course, res.block.id);
      if (found) found.lesson.blocks[found.index] = res.block;
      else {
        const lesson = course.lessons.find((l) => l.id === res.lessonId);
        lesson?.blocks.splice(res.position, 0, res.block);
      }
      if (res.courseRevision > 0) course.revision = res.courseRevision;
      return { ...prev, course };
    });
  }, []);

  if (loadError) {
    return (
      <div className="container py-3">
        <div className="alert alert-danger">{loadError}</div>
        <Link href="/dashboard" className="btn btn-outline-secondary">Zur Kursliste</Link>
      </div>
    );
  }
  if (!env) {
    return <div className="container py-4 text-center"><span className="spinner-border" aria-label="Lädt" /></div>;
  }

  const { course, role } = env;
  const canEdit = role !== 'viewer';
  const base = `/courses/${courseId}`;

  const onLessonDragEnd = (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const from = course.lessons.findIndex((l) => l.id === e.active.id);
    const to = course.lessons.findIndex((l) => l.id === e.over!.id);
    setEnv({ ...env, course: { ...course, lessons: arrayMove(course.lessons, from, to) } });
    void run(() => api<CourseEnvelope>(`${base}/lessons/${e.active.id}/move`, { body: { position: to } }));
  };

  const onBlockDragEnd = (lesson: Lesson) => (e: DragEndEvent) => {
    if (!e.over || e.active.id === e.over.id) return;
    const from = lesson.blocks.findIndex((b) => b.id === e.active.id);
    const to = lesson.blocks.findIndex((b) => b.id === e.over!.id);
    const lessons = course.lessons.map((l) => (l.id === lesson.id ? { ...l, blocks: arrayMove(l.blocks, from, to) } : l));
    setEnv({ ...env, course: { ...course, lessons } });
    void run(() => api<CourseEnvelope>(`${base}/blocks/${e.active.id}/move`, {
      body: { lessonId: lesson.id, position: to },
    }));
  };

  const jumpTo = (p: Problem) => {
    setSheet(null);
    const id = p.blockId ? `b-${p.blockId}` : p.lessonId ? `l-${p.lessonId}` : null;
    if (!id) return;
    setHighlight(id);
    window.setTimeout(() => {
      document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 50);
    window.setTimeout(() => setHighlight(null), 4000);
  };

  const current = sheet && 'blockId' in sheet ? findBlock(course, sheet.blockId) : null;

  return (
    <div className="sc-editor container py-3">
      <div className="d-flex align-items-center gap-2 mb-3">
        <Link href="/dashboard" className="btn btn-link px-1" aria-label="Zur Kursliste">
          <i className="bi bi-arrow-left" />
        </Link>
        <h1 className="h5 mb-0 flex-grow-1 text-truncate" data-testid="course-title">{course.title}</h1>
        <button type="button" className="btn btn-outline-secondary" aria-label="Vorschau"
                onClick={() => { void openPreview(base).then((url) => { if (!url) setNotice('Die Vorschau ließ sich nicht öffnen.'); }); }}>
          <i className="bi bi-play-circle" aria-hidden="true" />
        </button>
        <button type="button" className="btn btn-outline-secondary" aria-label="Kurs prüfen"
                onClick={() => setSheet({ kind: 'check' })}>
          <i className="bi bi-clipboard-check" aria-hidden="true" /> <span className="d-none d-sm-inline" aria-hidden="true">Prüfen</span>
        </button>
        <button type="button" className="btn btn-outline-secondary" aria-label="Kursmenü"
                onClick={() => setSheet({ kind: 'course' })}>
          <i className="bi bi-three-dots-vertical" />
        </button>
      </div>

      {!canEdit && (
        <div className="alert alert-secondary small py-2" role="note">
          <i className="bi bi-eye" /> Du kannst diesen Kurs nur ansehen.
        </div>
      )}
      {notice && (
        <div className="alert alert-warning d-flex align-items-start gap-2 py-2" role="alert" data-testid="notice">
          <span className="flex-grow-1 small">{notice}</span>
          <button type="button" className="btn-close" aria-label="Hinweis schließen" onClick={() => setNotice(null)} />
        </div>
      )}

      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onLessonDragEnd}>
        <SortableContext items={course.lessons.map((l) => l.id)} strategy={verticalListSortingStrategy}>
          {course.lessons.map((lesson, li) => (
            <SortableRow key={lesson.id} id={lesson.id} disabled={!canEdit || busy}
                         handleLabel={`Lektion ${lesson.title} verschieben`}>
              {(handle) => (
                <section id={`l-${lesson.id}`} className={`card mb-3 sc-lesson${highlight === `l-${lesson.id}` ? ' sc-highlight' : ''}`}
                         aria-label={`Lektion ${li + 1}: ${lesson.title}`}>
                  <div className="card-header d-flex align-items-center gap-1 py-1 px-1">
                    {handle}
                    <h2 className="h6 mb-0 flex-grow-1 text-truncate ps-1">
                      <span className="text-body-secondary me-1">{li + 1}.</span>{lesson.title}
                      {lesson.gateAfter && <i className="bi bi-lock ms-1 text-body-secondary" title="Sperrt die nächste Lektion" />}
                    </h2>
                    {canEdit && (
                      <button type="button" className="btn sc-icon-btn" aria-label={`Lektion ${lesson.title}: Aktionen`}
                              onClick={() => setSheet({ kind: 'lesson', lessonId: lesson.id })}>
                        <i className="bi bi-three-dots" />
                      </button>
                    )}
                  </div>
                  <div className="list-group list-group-flush">
                    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onBlockDragEnd(lesson)}>
                      <SortableContext items={lesson.blocks.map((b) => b.id)} strategy={verticalListSortingStrategy}>
                        {lesson.blocks.map((block) => (
                          <SortableRow key={block.id} id={block.id} disabled={!canEdit || busy}
                                       handleLabel={`${TYPE_LABEL[block.type] ?? block.type} verschieben`}>
                            {(bh) => (
                              <div id={`b-${block.id}`} data-testid="block-row"
                                   className={`list-group-item d-flex align-items-center gap-1 px-1 py-1 sc-block${block.hidden ? ' sc-hidden' : ''}${highlight === `b-${block.id}` ? ' sc-highlight' : ''}`}>
                                {bh}
                                <button type="button" className="btn text-start flex-grow-1 d-flex align-items-center gap-2 min-w-0 sc-block-main"
                                        onClick={() => setSheet({ kind: 'block', blockId: block.id })}>
                                  <i className={`bi ${TYPE_ICON[block.type] ?? 'bi-square'} text-body-secondary`} aria-hidden="true" />
                                  <span className="visually-hidden">{TYPE_LABEL[block.type] ?? block.type}: </span>
                                  <span className="text-truncate min-w-0"><BlockPreview block={block} /></span>
                                  {block.hidden && <span className="badge text-bg-secondary ms-auto">ausgeblendet</span>}
                                  {block.requiresCompletion && <i className="bi bi-flag ms-auto text-body-secondary" title="Pflicht" />}
                                </button>
                                {canEdit && (
                                  <button type="button" className="btn sc-icon-btn" aria-label="Block: Aktionen"
                                          onClick={() => setSheet({ kind: 'actions', blockId: block.id })}>
                                    <i className="bi bi-three-dots" />
                                  </button>
                                )}
                              </div>
                            )}
                          </SortableRow>
                        ))}
                      </SortableContext>
                    </DndContext>
                    {lesson.blocks.length === 0 && (
                      <div className="list-group-item text-body-secondary small py-3">Noch keine Blöcke.</div>
                    )}
                  </div>
                  {canEdit && (
                    <div className="card-body py-2 px-2">
                      <button type="button" className="btn btn-outline-primary w-100" disabled={busy}
                              onClick={() => setSheet({ kind: 'add', lessonId: lesson.id })}>
                        <i className="bi bi-plus-lg" /> Block hinzufügen
                      </button>
                    </div>
                  )}
                </section>
              )}
            </SortableRow>
          ))}
        </SortableContext>
      </DndContext>

      {canEdit && (
        <AddLesson disabled={busy} onAdd={(title) =>
          run(() => api<CourseEnvelope>(`${base}/lessons`, { body: { title } }))} />
      )}

      {/* --- Sheets --- */}
      {sheet?.kind === 'block' && current && (
        <BlockSheet key={current.block.id} courseId={courseId} block={current.block} readOnly={!canEdit} jobId={sheet.jobId}
                    onSaved={applyBlock} onClose={() => setSheet(null)} />
      )}

      {sheet?.kind === 'actions' && current && (
        <BlockActions course={course} lesson={current.lesson} block={current.block} index={current.index}
                      onClose={() => setSheet(null)}
                      onEdit={() => setSheet({ kind: 'block', blockId: current.block.id })}
                      run={async (op) => { const ok = await run(op); if (ok) setSheet(null); }}
                      base={base} />
      )}

      {sheet?.kind === 'add' && (
        <BottomSheet open title="Block hinzufügen" onClose={() => setSheet(null)} testId="add-sheet">
          <div className="d-grid gap-2">
            {EDITABLE_TYPES.map((t) => (
              <button key={t} type="button" className="btn btn-outline-secondary text-start py-3" disabled={busy}
                      onClick={async () => {
                        if (t === 'image') {
                          setSheet({ kind: 'newImage', lessonId: sheet.lessonId });
                          return;
                        }
                        if (t === 'media') {
                          setSheet({ kind: 'newMedia', lessonId: sheet.lessonId });
                          return;
                        }
                        try {
                          const res = await api<BlockEnvelope>(`${base}/lessons/${sheet.lessonId}/blocks`, {
                            body: { type: t, data: NEW_DATA[t]() },
                          });
                          applyBlock(res);
                          setSheet({ kind: 'block', blockId: res.block.id });
                        } catch (e) {
                          setNotice((e as ApiError).message);
                          setSheet(null);
                        }
                      }}>
                <i className={`bi ${TYPE_ICON[t]} me-2`} aria-hidden="true" />{TYPE_LABEL[t]}
              </button>
            ))}
            {types.includes('h5p') ? (
              <>
                <button type="button" className="btn btn-outline-secondary text-start py-3" disabled={busy}
                        onClick={() => setSheet({ kind: 'newH5p', lessonId: sheet.lessonId })}>
                  <i className={`bi ${TYPE_ICON.h5p} me-2`} aria-hidden="true" />H5P-Inhalt anlegen
                </button>
                <label className="btn btn-outline-secondary text-start py-3 mb-0">
                  <i className="bi bi-file-earmark-arrow-up me-2" aria-hidden="true" />H5P-Datei hochladen (.h5p)
                  <input type="file" accept=".h5p" className="visually-hidden" data-testid="h5p-upload"
                         onChange={async (e) => {
                           const file = e.target.files?.[0];
                           if (!file) return;
                           const lessonId = sheet.lessonId;
                           setSheet(null);
                           const form = new FormData();
                           form.append('file', file);
                           await run(async () => {
                             const saved = await api<H5PSaved>(`${base}/h5p`, { form });
                             return api<BlockEnvelope>(`${base}/lessons/${lessonId}/blocks`, { body: { type: 'h5p', data: h5pBlockData(saved) } });
                           });
                         }} />
                </label>
              </>
            ) : null}
          </div>
        </BottomSheet>
      )}

      {sheet?.kind === 'newH5p' && (
        <H5PSheet courseId={courseId} onClose={() => setSheet(null)}
                  onSaved={async (saved) => {
                    const lessonId = sheet.lessonId;
                    const ok = await run(() => api<BlockEnvelope>(`${base}/lessons/${lessonId}/blocks`, {
                      body: { type: 'h5p', data: h5pBlockData(saved) },
                    }));
                    if (ok) setSheet(null);
                  }} />
      )}

      {sheet?.kind === 'newImage' && (
        <NewImageSheet onClose={() => setSheet(null)}
                       onCreate={async (data) => {
                         const ok = await run(() => api<BlockEnvelope>(`${base}/lessons/${sheet.lessonId}/blocks`, {
                           body: { type: 'image', data },
                         }));
                         if (ok) setSheet(null);
                       }} />
      )}

      {sheet?.kind === 'newMedia' && (
        <BottomSheet open full title="Video oder Audio hinzufügen" onClose={() => setSheet(null)} testId="new-media-sheet">
          <MediaUpload label="Video oder Audio wählen"
                       onUploaded={async (info: AVInfo, kind) => {
                         const lessonId = sheet.lessonId;
                         try {
                           const res = await api<BlockEnvelope>(`${base}/lessons/${lessonId}/blocks`, {
                             body: { type: 'media', data: { kind, media: info.ref, title: kind === 'video' ? 'Video' : 'Audio' } },
                           });
                           applyBlock(res);
                           setSheet({ kind: 'block', blockId: res.block.id, jobId: info.job?.id });
                         } catch (e) {
                           setNotice((e as ApiError).message);
                           setSheet(null);
                         }
                       }} />
          <p className="small text-body-secondary mt-3">Danach vergibst du Titel, Untertitel und Transkript.</p>
        </BottomSheet>
      )}

      {sheet?.kind === 'lesson' && (
        <LessonSheet revision={course.revision} lesson={course.lessons.find((l) => l.id === sheet.lessonId)!} onlyOne={course.lessons.length === 1}
                     onClose={() => setSheet(null)} base={base}
                     run={async (op) => { const ok = await run(op); if (ok) setSheet(null); }} />
      )}

      {sheet?.kind === 'course' && (
        <BottomSheet open title="Kurs" onClose={() => setSheet(null)}>
          {canEdit && (
            <RenameForm label="Kurstitel" value={course.title} maxLength={200}
                        onSave={async (title) => {
                          const ok = await run(() => api<CourseEnvelope>(base, {
                            method: 'PATCH', body: { title }, ifMatch: course.revision,
                          }));
                          if (ok) setSheet(null);
                        }} />
          )}
          <div className="list-group">
            <button type="button" className="list-group-item list-group-item-action py-3" onClick={() => setSheet({ kind: 'settings' })}>
              <i className="bi bi-sliders me-2" aria-hidden="true" />Kurseinstellungen
              <span className="d-block small text-body-secondary">Freigabe, Bestehensgrenze, Farbe, Schrift</span>
            </button>
            <button type="button" className="list-group-item list-group-item-action py-3" onClick={() => setSheet({ kind: 'versions' })}>
              <i className="bi bi-clock-history me-2" />Versionen
            </button>
            <button type="button" className="list-group-item list-group-item-action py-3" onClick={() => setSheet({ kind: 'members' })}>
              <i className="bi bi-people me-2" />Mitarbeit <span className="text-body-secondary small">({ROLE_LABEL[role]})</span>
            </button>
            <button type="button" className="list-group-item list-group-item-action py-3" onClick={() => setSheet({ kind: 'check' })}>
              <i className="bi bi-clipboard-check me-2" />Kurs prüfen
            </button>
            <button type="button" className="list-group-item list-group-item-action py-3" onClick={() => setSheet({ kind: 'export' })}>
              <i className="bi bi-box-arrow-up me-2" />Exportieren
            </button>
            {(['scorm12', 'none'] as const).map((rt) => (
              <button key={rt} type="button" className="list-group-item list-group-item-action py-3"
                      onClick={() => { setSheet(null); void openPreview(base, rt); }}>
                <i className="bi bi-play-circle me-2" />Vorschau {rt === 'scorm12' ? 'mit SCORM 1.2' : 'ohne Lernplattform'}
              </button>
            ))}
            {/* Kopieren darf jedes Mitglied (die Kopie gehört dann mir), Löschen nur Besitzer:innen – wie die API. */}
            <button type="button" className="list-group-item list-group-item-action py-3" data-testid="course-duplicate"
                    onClick={async () => {
                      try {
                        const res = await api<CourseEnvelope>(`${base}/duplicate`, { method: 'POST' });
                        setSheet(null);
                        navigate(`/editor/kurs/${res.course.id}`);
                      } catch (e) {
                        setSheet(null);
                        setNotice((e as ApiError).message);
                      }
                    }}>
              <i className="bi bi-copy me-2" aria-hidden="true" />Kurs kopieren
              <span className="d-block small text-body-secondary">Neuer Kurs „Kopie von …“, der dir gehört; ohne Versionen und Mitarbeitende</span>
            </button>
            {role === 'owner' && (
              <button type="button" className="list-group-item list-group-item-action py-3 text-danger" data-testid="course-delete"
                      onClick={async () => {
                        if (!window.confirm(`Kurs „${course.title}“ löschen? Er verschwindet für alle, die daran mitarbeiten, und liegt 30 Tage im Papierkorb (Meine Kurse → Papierkorb). Danach wird er endgültig gelöscht.`)) return;
                        try {
                          await api<void>(base, { method: 'DELETE' });
                          navigate('/dashboard');
                        } catch (e) {
                          setSheet(null);
                          setNotice((e as ApiError).message);
                        }
                      }}>
                <i className="bi bi-trash me-2" aria-hidden="true" />Kurs löschen
              </button>
            )}
          </div>
        </BottomSheet>
      )}

      {sheet?.kind === 'versions' && (
        <VersionsSheet base={base} canEdit={canEdit} onClose={() => setSheet(null)}
                       onRestored={(res) => { setEnv(res); setSheet(null); setNotice('Version wiederhergestellt. Der vorherige Stand ist als Version gesichert.'); }} />
      )}
      {sheet?.kind === 'members' && <MembersSheet base={base} role={role} onClose={() => setSheet(null)} />}
      {sheet?.kind === 'check' && <CheckSheet base={base} onClose={() => setSheet(null)} onJump={jumpTo} />}
      {sheet?.kind === 'settings' && (
        <CourseSettingsSheet base={base} course={course} readOnly={!canEdit} onClose={() => setSheet(null)}
                             onSaved={(res) => { setEnv(res); setSheet(null); }} />
      )}
      {sheet?.kind === 'export' && (
        <ExportSheet base={base} onClose={() => setSheet(null)} onProblems={() => setSheet({ kind: 'check' })} />
      )}
    </div>
  );
}

// --- Kleine Formulare und Sheets --------------------------------------------

function RenameForm({ label, value, maxLength, onSave }: {
  label: string; value: string; maxLength: number; onSave: (v: string) => void;
}) {
  const [v, setV] = useState(value);
  return (
    <form className="mb-3" onSubmit={(e) => { e.preventDefault(); if (v.trim()) onSave(v.trim()); }}>
      <label className="form-label" htmlFor="sc-rename">{label}</label>
      <div className="input-group">
        <input id="sc-rename" className="form-control" value={v} maxLength={maxLength} required
               onChange={(e) => setV(e.target.value)} />
        <button className="btn btn-primary" type="submit" disabled={!v.trim() || v.trim() === value}>Speichern</button>
      </div>
    </form>
  );
}

function AddLesson({ onAdd, disabled }: { onAdd: (title: string) => Promise<boolean>; disabled: boolean }) {
  const [title, setTitle] = useState('');
  return (
    <form className="input-group mb-4" onSubmit={async (e) => {
      e.preventDefault();
      if (title.trim() && (await onAdd(title.trim()))) setTitle('');
    }}>
      <label className="visually-hidden" htmlFor="sc-new-lesson">Titel der neuen Lektion</label>
      <input id="sc-new-lesson" className="form-control" placeholder="Neue Lektion" maxLength={200} value={title}
             onChange={(e) => setTitle(e.target.value)} />
      <button className="btn btn-outline-primary" type="submit" disabled={disabled || !title.trim()}>
        <i className="bi bi-plus-lg" /> Lektion
      </button>
    </form>
  );
}

function BlockActions({ course, lesson, block, index, onClose, onEdit, run, base }: {
  course: CourseDoc; lesson: Lesson; block: Block; index: number; base: string;
  onClose: () => void; onEdit: () => void;
  run: (op: () => Promise<CourseEnvelope | BlockEnvelope>) => Promise<void>;
}) {
  const url = `${base}/blocks/${block.id}`;
  const move = (lessonId: string, position: number) =>
    run(() => api<CourseEnvelope>(`${url}/move`, { body: { lessonId, position } }));
  const others = course.lessons.filter((l) => l.id !== lesson.id);
  return (
    <BottomSheet open title={`${TYPE_LABEL[block.type] ?? block.type}: Aktionen`} onClose={onClose} testId="actions-sheet">
      <div className="list-group mb-3">
        <button type="button" className="list-group-item list-group-item-action py-3" onClick={onEdit}>
          <i className="bi bi-pencil me-2" />Bearbeiten
        </button>
        <button type="button" className="list-group-item list-group-item-action py-3" disabled={index === 0}
                onClick={() => move(lesson.id, index - 1)}>
          <i className="bi bi-arrow-up me-2" />Nach oben
        </button>
        <button type="button" className="list-group-item list-group-item-action py-3" disabled={index === lesson.blocks.length - 1}
                onClick={() => move(lesson.id, index + 1)}>
          <i className="bi bi-arrow-down me-2" />Nach unten
        </button>
        <button type="button" className="list-group-item list-group-item-action py-3"
                onClick={() => run(() => api<BlockEnvelope>(`${url}/duplicate`, { method: 'POST' }))}>
          <i className="bi bi-copy me-2" />Kopieren
        </button>
        <button type="button" className="list-group-item list-group-item-action py-3"
                onClick={() => run(() => api<BlockEnvelope>(url, { method: 'PATCH', body: { hidden: !block.hidden }, ifMatch: block.rev }))}>
          <i className={`bi ${block.hidden ? 'bi-eye' : 'bi-eye-slash'} me-2`} />{block.hidden ? 'Einblenden' : 'Ausblenden'}
        </button>
        <button type="button" className="list-group-item list-group-item-action py-3"
                onClick={() => run(() => api<BlockEnvelope>(url, { method: 'PATCH', body: { requiresCompletion: !block.requiresCompletion }, ifMatch: block.rev }))}>
          <i className="bi bi-flag me-2" />{block.requiresCompletion ? 'Kein Pflichtblock mehr' : 'Als Pflichtblock markieren'}
        </button>
        <button type="button" className="list-group-item list-group-item-action py-3 text-danger"
                onClick={() => {
                  if (window.confirm('Diesen Block löschen? Ältere Versionen behalten ihn.')) {
                    void run(() => api<CourseEnvelope>(url, { method: 'DELETE', ifMatch: block.rev }));
                  }
                }}>
          <i className="bi bi-trash me-2" />Löschen
        </button>
      </div>
      {others.length > 0 && (
        <>
          <h3 className="h6">In andere Lektion verschieben</h3>
          <div className="list-group">
            {others.map((l) => (
              <button key={l.id} type="button" className="list-group-item list-group-item-action py-3"
                      onClick={() => move(l.id, l.blocks.length)}>
                <i className="bi bi-box-arrow-in-right me-2" />{l.title}
              </button>
            ))}
          </div>
        </>
      )}
    </BottomSheet>
  );
}

function NewImageSheet({ onClose, onCreate }: { onClose: () => void; onCreate: (d: Record<string, unknown>) => void }) {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  return (
    <BottomSheet open full title="Bild hinzufügen" onClose={onClose} testId="new-image-sheet"
                 footer={
                   <button type="button" className="btn btn-primary w-100" disabled={!data} onClick={() => data && onCreate(data)}>
                     Bild einfügen
                   </button>
                 }>
      <ImageBlockEditor initial={{ decorative: false }} readOnly={false}
                        onChange={(d) => setData(d.media ? d : null)} />
      {!data && <p className="small text-body-secondary mt-2">Erst Bild wählen und beschreiben, dann einfügen.</p>}
    </BottomSheet>
  );
}

const SEVERITY_ICON: Record<Problem['severity'], string> = {
  error: 'bi-x-octagon text-danger',
  warning: 'bi-exclamation-triangle text-warning',
  info: 'bi-info-circle text-info',
};
const SEVERITY_LABEL: Record<Problem['severity'], string> = { error: 'Fehler', warning: 'Hinweis', info: 'Zur Kenntnis' };

function LessonSheet({ lesson, onlyOne, onClose, run, base, revision }: {
  lesson: Lesson; onlyOne: boolean; base: string; revision: number; onClose: () => void;
  run: (op: () => Promise<CourseEnvelope>) => Promise<void>;
}) {
  const url = `${base}/lessons/${lesson.id}`;
  return (
    <BottomSheet open title={`Lektion: ${lesson.title}`} onClose={onClose}>
      <RenameForm label="Titel der Lektion" value={lesson.title} maxLength={200}
                  onSave={(title) => run(() => api<CourseEnvelope>(url, { method: 'PATCH', body: { title } }))} />
      <div className="form-check form-switch mb-3">
        <input id="sc-gate" className="form-check-input" type="checkbox" role="switch" checked={!!lesson.gateAfter}
               onChange={(e) => run(() => api<CourseEnvelope>(url, { method: 'PATCH', body: { gateAfter: e.target.checked } }))} />
        <label className="form-check-label" htmlFor="sc-gate">
          Nächste Lektion erst freigeben, wenn alle Pflichtblöcke hier erledigt sind
        </label>
      </div>
      <button type="button" className="btn btn-outline-danger w-100" disabled={onlyOne}
              onClick={() => {
                if (window.confirm(`Lektion „${lesson.title}“ samt ${lesson.blocks.length} Blöcken löschen?`)) {
                  // Mit Revision: Hat inzwischen jemand anderes geändert, wird nichts gelöscht (409).
                  void run(() => api<CourseEnvelope>(url, { method: 'DELETE', ifMatch: revision }));
                }
              }}>
        <i className="bi bi-trash" /> Lektion löschen
      </button>
      {onlyOne && <p className="small text-body-secondary mt-2 mb-0">Ein Kurs braucht mindestens eine Lektion.</p>}
    </BottomSheet>
  );
}

function VersionsSheet({ base, canEdit, onClose, onRestored }: {
  base: string; canEdit: boolean; onClose: () => void; onRestored: (c: CourseEnvelope) => void;
}) {
  const [versions, setVersions] = useState<VersionMeta[] | null>(null);
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => setVersions(await api<VersionMeta[]>(`${base}/versions`)), [base]);
  useEffect(() => { void load().catch((e) => setError((e as ApiError).message)); }, [load]);

  return (
    <BottomSheet open full title="Versionen" onClose={onClose} testId="versions-sheet">
      {canEdit && (
        <form className="mb-3" onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api<VersionMeta>(`${base}/versions`, { body: { note: note.trim() || null } });
            setNote('');
            await load();
          } catch (err) { setError((err as ApiError).message); }
        }}>
          <label className="form-label" htmlFor="sc-note">Notiz zur neuen Version (optional)</label>
          <div className="input-group">
            <input id="sc-note" className="form-control" maxLength={500} value={note} placeholder="z. B. vor dem Umbau"
                   onChange={(e) => setNote(e.target.value)} />
            <button className="btn btn-primary" type="submit"><i className="bi bi-save" /> Speichern</button>
          </div>
        </form>
      )}
      {error && <div className="alert alert-danger small">{error}</div>}
      {versions === null ? <span className="spinner-border spinner-border-sm" /> : versions.length === 0 ? (
        <p className="text-body-secondary">Noch keine Version gespeichert.</p>
      ) : (
        <ul className="list-group">
          {versions.map((v) => (
            <li key={v.number} className="list-group-item d-flex align-items-center gap-2" data-testid="version-row">
              <div className="flex-grow-1 min-w-0">
                <div className="fw-semibold">Version {v.number}{v.note && <span className="fw-normal"> – {v.note}</span>}</div>
                <div className="small text-body-secondary">
                  {new Date(v.createdAt).toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' })}
                  {v.createdBy && ` · ${v.createdBy}`}
                </div>
              </div>
              {canEdit && (
                <button type="button" className="btn btn-sm btn-outline-secondary" onClick={async () => {
                  if (!window.confirm(`Version ${v.number} wiederherstellen? Der jetzige Stand wird vorher als Version gesichert.`)) return;
                  try {
                    onRestored(await api<CourseEnvelope>(`${base}/versions/${v.number}/restore`, { method: 'POST' }));
                  } catch (err) { setError((err as ApiError).message); }
                }}>Wiederherstellen</button>
              )}
            </li>
          ))}
        </ul>
      )}
    </BottomSheet>
  );
}

function MembersSheet({ base, role, onClose }: { base: string; role: Role; onClose: () => void }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [email, setEmail] = useState('');
  const [newRole, setNewRole] = useState<Role>('editor');
  const [error, setError] = useState<string | null>(null);
  const isOwner = role === 'owner';
  const load = useCallback(async () => setMembers(await api<Member[]>(`${base}/members`)), [base]);
  useEffect(() => { void load().catch((e) => setError((e as ApiError).message)); }, [load]);
  const act = async (op: () => Promise<unknown>) => {
    setError(null);
    try { await op(); await load(); } catch (e) { setError((e as ApiError).message); }
  };

  return (
    <BottomSheet open full title="Mitarbeit" onClose={onClose}>
      {isOwner && (
        <form className="mb-3" onSubmit={(e) => {
          e.preventDefault();
          void act(async () => { await api(`${base}/members`, { body: { email: email.trim(), role: newRole } }); setEmail(''); });
        }}>
          <label className="form-label" htmlFor="sc-member-email">Person per E-Mail dazuholen</label>
          <input id="sc-member-email" className="form-control mb-2" type="email" inputMode="email" required value={email}
                 placeholder="kollegin@schule.example.org" onChange={(e) => setEmail(e.target.value)} />
          <div className="input-group">
            <select className="form-select" aria-label="Rolle" value={newRole} onChange={(e) => setNewRole(e.target.value as Role)}>
              <option value="editor">{ROLE_LABEL.editor}</option>
              <option value="viewer">{ROLE_LABEL.viewer}</option>
              <option value="owner">{ROLE_LABEL.owner}</option>
            </select>
            <button className="btn btn-primary" type="submit">Hinzufügen</button>
          </div>
          <div className="form-text">Die Person braucht ein Konto auf dieser Instanz.</div>
        </form>
      )}
      {error && <div className="alert alert-danger small" role="alert">{error}</div>}
      {members === null ? <span className="spinner-border spinner-border-sm" /> : (
        <ul className="list-group">
          {members.map((m) => (
            <li key={m.userId} className="list-group-item">
              <div className="fw-semibold">{m.name}</div>
              <div className="small text-body-secondary text-truncate mb-1">{m.email}</div>
              {isOwner ? (
                <div className="d-flex gap-2">
                  <select className="form-select form-select-sm" aria-label={`Rolle von ${m.name}`} value={m.role}
                          onChange={(e) => act(() => api(`${base}/members/${m.userId}`, { method: 'PUT', body: { role: e.target.value } }))}>
                    {(['owner', 'editor', 'viewer'] as Role[]).map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                  </select>
                  <button type="button" className="btn btn-sm btn-outline-danger" aria-label={`${m.name} entfernen`}
                          onClick={() => window.confirm(`${m.name} aus dem Kurs entfernen?`) &&
                            act(() => api(`${base}/members/${m.userId}`, { method: 'DELETE' }))}>
                    <i className="bi bi-person-dash" />
                  </button>
                </div>
              ) : <span className="badge text-bg-light">{ROLE_LABEL[m.role]}</span>}
            </li>
          ))}
        </ul>
      )}
    </BottomSheet>
  );
}

function CheckSheet({ base, onClose, onJump }: { base: string; onClose: () => void; onJump: (p: Problem) => void }) {
  const [result, setResult] = useState<{ valid: boolean; problems: Problem[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<{ valid: boolean; problems: Problem[] }>(`${base}/validate`, { method: 'POST' })
      .then(setResult)
      .catch((e) => setError((e as ApiError).message));
  }, [base]);
  return (
    <BottomSheet open full title="Kurs prüfen" onClose={onClose} testId="check-sheet">
      {error && <div className="alert alert-danger">{error}</div>}
      {!result && !error && <span className="spinner-border spinner-border-sm" aria-label="Prüft" />}
      {result && result.problems.length === 0 && (
        <div className="alert alert-success"><i className="bi bi-check-circle" /> Keine Fehler und keine Hinweise.</div>
      )}
      {result && result.problems.length > 0 && (
        <>
          <p className="small text-body-secondary">
            {result.valid ? 'Keine Fehler, nur Hinweise.' : 'Fehler verhindern später den Export.'} Tippe auf eine Meldung, um hinzuspringen.
          </p>
          <div className="list-group">
            {result.problems.map((p, i) => (
              <button key={i} type="button" className="list-group-item list-group-item-action d-flex gap-2 py-3"
                      data-testid="problem" onClick={() => onJump(p)} disabled={!p.blockId && !p.lessonId}>
                <i className={`bi ${SEVERITY_ICON[p.severity]}`} aria-label={SEVERITY_LABEL[p.severity]} />
                <span className="text-start">{p.message}</span>
              </button>
            ))}
          </div>
        </>
      )}
    </BottomSheet>
  );
}
