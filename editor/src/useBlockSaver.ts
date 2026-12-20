// Autosave eines Blocks mit If-Match (ADR 0003).
// - Änderungen werden gesammelt und nach kurzer Pause gespeichert.
// - Gleichzeitig läuft höchstens ein Request; was währenddessen dazukommt,
//   geht danach mit der neuen Revision raus.
// - 409 BLOCK_CONFLICT: Speichern stoppt, der Editor zeigt beide Fassungen zur Wahl.
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api';
import type { Block, BlockEnvelope } from './types';

export type SaveState = 'idle' | 'pending' | 'saving' | 'saved' | 'conflict' | 'error';

export interface Conflict {
  theirs: Block;
  mine: Record<string, unknown>;
}

const DELAY = 700;

export function useBlockSaver(courseId: string, block: Block, onSaved: (b: BlockEnvelope) => void) {
  const [state, setState] = useState<SaveState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const rev = useRef(block.rev);
  const queued = useRef<Record<string, unknown> | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const running = useRef(false);
  const onSavedRef = useRef(onSaved);
  onSavedRef.current = onSaved;

  const flush = useCallback(async () => {
    window.clearTimeout(timer.current);
    if (running.current || queued.current === null) return;
    const changes = queued.current;
    queued.current = null;
    running.current = true;
    setState('saving');
    try {
      const res = await api<BlockEnvelope>(`/courses/${courseId}/blocks/${block.id}`, {
        method: 'PATCH',
        body: changes,
        ifMatch: rev.current,
      });
      rev.current = res.block.rev;
      onSavedRef.current(res);
      setError(null);
      setState(queued.current ? 'pending' : 'saved');
    } catch (e) {
      const err = e as ApiError;
      if (err.code === 'BLOCK_CONFLICT') {
        const current = (err.current as { block: Block }).block;
        setConflict({ theirs: current, mine: (changes.data as Record<string, unknown>) ?? {} });
        queued.current = null;
        setState('conflict');
      } else {
        // Später erneut versuchen: Änderung bleibt in der Warteschlange.
        queued.current = { ...changes, ...(queued.current ?? {}) };
        setError(err.message);
        setState('error');
      }
    } finally {
      running.current = false;
    }
    if (queued.current !== null) timer.current = window.setTimeout(flush, DELAY);
  }, [courseId, block.id]);

  const schedule = useCallback(
    (changes: Record<string, unknown>) => {
      if (conflict) return;
      queued.current = { ...(queued.current ?? {}), ...changes };
      setState('pending');
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(flush, DELAY);
    },
    [flush, conflict],
  );

  /** Meine Fassung über die fremde schreiben (mit deren Revision). */
  const keepMine = useCallback(() => {
    if (!conflict) return;
    rev.current = conflict.theirs.rev;
    queued.current = { data: conflict.mine };
    setConflict(null);
    void flush();
  }, [conflict, flush]);

  /** Fremde Fassung übernehmen; der Editor lädt sie neu. */
  const takeTheirs = useCallback((): Block | null => {
    if (!conflict) return null;
    rev.current = conflict.theirs.rev;
    const theirs = conflict.theirs;
    setConflict(null);
    setState('saved');
    onSavedRef.current({ lessonId: '', position: -1, block: theirs, courseRevision: -1 });
    return theirs;
  }, [conflict]);

  // Beim Schließen sofort speichern, was noch wartet.
  useEffect(() => () => {
    if (queued.current !== null) void flush();
  }, [flush]);

  return { state, error, conflict, schedule, flush, keepMine, takeTheirs };
}

export const SAVE_LABEL: Record<SaveState, string> = {
  idle: '',
  pending: 'Ungespeichert …',
  saving: 'Speichert …',
  saved: 'Gespeichert',
  conflict: 'Konflikt',
  error: 'Nicht gespeichert',
};
