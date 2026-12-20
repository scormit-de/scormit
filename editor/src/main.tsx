// Einstieg: Die Jinja-Seite (app/templates/editor.html) liefert Navigation und #editor-root.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { CourseEditor } from './CourseEditor';
import { CourseList } from './CourseList';
import { setKatexLoader } from './math/MathText';
import { courseIdFrom, usePath } from './router';
import './editor.css';

setKatexLoader(() => import('./math/katexLoader').then((m) => m.default));

function App() {
  const path = usePath();
  const courseId = courseIdFrom(path);
  return courseId ? <CourseEditor key={courseId} courseId={courseId} /> : <CourseList />;
}

const root = document.getElementById('editor-root');
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
