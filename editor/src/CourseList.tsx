// Kursliste („Meine Kurse“): suchen, anlegen, öffnen; Papierkorb mit Wiederherstellen.
import { useCallback, useEffect, useState } from 'react';
import { api, ApiError } from './api';
import { BottomSheet } from './BottomSheet';
import { Link, navigate } from './router';
import { ROLE_LABEL, type CourseEnvelope, type CourseSummary, type TrashedCourse } from './types';

function formatDay(iso: string): string {
  return new Date(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

export function CourseList() {
  const [courses, setCourses] = useState<CourseSummary[] | null>(null);
  const [search, setSearch] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [trash, setTrash] = useState<TrashedCourse[]>([]);
  const [trashOpen, setTrashOpen] = useState(false);

  const loadTrash = useCallback(async () => {
    try {
      setTrash(await api<TrashedCourse[]>('/courses/trash'));
    } catch {
      setTrash([]); // der Papierkorb ist Zusatz: die Kursliste bleibt benutzbar
    }
  }, []);

  useEffect(() => { void loadTrash(); }, [loadTrash]);

  const restore = async (c: TrashedCourse) => {
    setBusy(true);
    try {
      await api<CourseEnvelope>(`/courses/${c.id}/restore`, { method: 'POST' });
      await Promise.all([loadTrash(), load(search.trim())]);
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const load = useCallback(async (q: string) => {
    try {
      const params = q ? `?search=${encodeURIComponent(q)}` : '';
      setCourses(await api<CourseSummary[]>(`/courses${params}`));
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, []);

  useEffect(() => {
    document.title = 'Kurse – Scormit';
    const t = window.setTimeout(() => void load(search.trim()), search ? 250 : 0);
    return () => window.clearTimeout(t);
  }, [search, load]);

  const create = async () => {
    setBusy(true);
    try {
      const res = await api<CourseEnvelope>('/courses', { body: { title: title.trim() } });
      navigate(`/editor/kurs/${res.course.id}`);
    } catch (e) {
      setError((e as ApiError).message);
      setCreating(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="container py-3">
      <div className="d-flex align-items-center gap-2 mb-3">
        <h1 className="h4 mb-0 flex-grow-1">Meine Kurse</h1>
        <button type="button" className="btn btn-primary" onClick={() => { setTitle(''); setCreating(true); }}>
          <i className="bi bi-plus-lg" /> Neuer Kurs
        </button>
      </div>
      <div className="mb-3">
        <label className="visually-hidden" htmlFor="sc-search">Kurse durchsuchen</label>
        <input id="sc-search" className="form-control" type="search" placeholder="Suchen …" value={search}
               onChange={(e) => setSearch(e.target.value)} />
      </div>
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {courses === null && !error && <div className="text-center py-4"><span className="spinner-border" aria-label="Lädt" /></div>}
      {courses?.length === 0 && (
        <p className="text-body-secondary">{search ? 'Kein Kurs passt zur Suche.' : 'Noch keine Kurse. Leg deinen ersten an.'}</p>
      )}
      {courses && courses.length > 0 && (
        <div className="list-group">
          {courses.map((c) => (
            <Link key={c.id} href={`/editor/kurs/${c.id}`} className="list-group-item list-group-item-action py-3"
                  data-testid="course-row">
              <div className="fw-semibold text-truncate">{c.title}</div>
              <div className="small text-body-secondary">
                {c.lessonCount} {c.lessonCount === 1 ? 'Lektion' : 'Lektionen'} · {ROLE_LABEL[c.role]}
                {c.latestVersion !== null && ` · Version ${c.latestVersion}`}
              </div>
            </Link>
          ))}
        </div>
      )}

      {trash.length > 0 && (
        <p className="mt-3 mb-0">
          <button type="button" className="btn btn-link px-0" data-testid="trash-open" onClick={() => setTrashOpen(true)}>
            <i className="bi bi-trash" aria-hidden="true" /> Papierkorb ({trash.length})
          </button>
        </p>
      )}

      <BottomSheet open={trashOpen && trash.length > 0} title="Papierkorb" onClose={() => setTrashOpen(false)} testId="trash-sheet">
        <p className="small text-body-secondary">
          Gelöschte Kurse, die dir gehören. Nach dem genannten Tag werden sie endgültig gelöscht.
        </p>
        <ul className="list-group">
          {trash.map((c) => (
            <li key={c.id} className="list-group-item d-flex align-items-center gap-2 py-3" data-testid="trash-row">
              <div className="flex-grow-1" style={{ minWidth: 0 }}>
                <div className="fw-semibold text-truncate">{c.title}</div>
                <div className="small text-body-secondary">
                  {c.lessonCount} {c.lessonCount === 1 ? 'Lektion' : 'Lektionen'} · endgültig gelöscht ab {formatDay(c.purgeAt)}
                </div>
              </div>
              <button type="button" className="btn btn-outline-primary btn-sm flex-shrink-0" disabled={busy}
                      onClick={() => void restore(c)}>
                Wiederherstellen
              </button>
            </li>
          ))}
        </ul>
      </BottomSheet>

      <BottomSheet open={creating} title="Neuer Kurs" onClose={() => setCreating(false)}>
        <form onSubmit={(e) => { e.preventDefault(); if (title.trim()) void create(); }}>
          <label className="form-label" htmlFor="sc-course-title">Titel</label>
          <input id="sc-course-title" className="form-control mb-3" maxLength={200} required value={title}
                 autoFocus onChange={(e) => setTitle(e.target.value)} placeholder="z. B. Bruchrechnen, Klasse 6" />
          <button className="btn btn-primary w-100" type="submit" disabled={busy || !title.trim()}>Anlegen</button>
        </form>
      </BottomSheet>
    </div>
  );
}
