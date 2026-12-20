// Einstieg des Players (klassisches Skript, auch über file:// lauffähig).
import { createRoot } from 'react-dom/client';
import { loadContent } from './content';
import { Player } from './Player';
import { installStorageShim } from './storageShim';
import { beforeFinish, createTracker } from './tracking';
import './player.css';

async function boot() {
  installStorageShim();
  const root = document.getElementById('scormit-player');
  if (!root) return;
  try {
    const content = await loadContent();
    const tracker = createTracker(content.tracking, content.course.id, content.version);
    const resume = tracker.start();
    const end = () => {
      beforeFinish.forEach((f) => { try { f(); } catch { /* weiter beenden */ } });
      tracker.finish();
    };
    window.addEventListener('pagehide', end);
    window.addEventListener('beforeunload', end);
    document.documentElement.lang = content.course.language;
    createRoot(root).render(<Player content={content} tracker={tracker} resume={resume} />);
  } catch (e) {
    root.textContent = 'Der Kurs konnte nicht geladen werden.';
    console.error(e);
  }
}

void boot();
