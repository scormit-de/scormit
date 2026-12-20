// Testlaufzeit der Vorschau (ADR 0005): scorm-again stellt die SCORM-API bereit,
// die HTML-Share sonst im Elternfenster hätte. Ein Balken unten zeigt, was an das
// LMS gemeldet würde. Läuft vor player.js; welche Version, steht in content.json.
import { Scorm12API, Scorm2004API } from 'scorm-again';
import { installStorageShim } from './storageShim';

type Row = [label: string, key: string];

const ROWS: Record<'scorm12' | 'scorm2004', Row[]> = {
  scorm12: [
    ['Status', 'cmi.core.lesson_status'],
    ['Punkte', 'cmi.core.score.raw'],
    ['Ort', 'cmi.core.lesson_location'],
    ['Beenden', 'cmi.core.exit'],
    ['Sitzungszeit', 'cmi.core.session_time'],
    ['suspend_data', 'cmi.suspend_data'],
  ],
  scorm2004: [
    ['Abschluss', 'cmi.completion_status'],
    ['Erfolg', 'cmi.success_status'],
    ['Punkte', 'cmi.score.scaled'],
    ['Fortschritt', 'cmi.progress_measure'],
    ['Ort', 'cmi.location'],
    ['Beenden', 'cmi.exit'],
    ['Sitzungszeit', 'cmi.session_time'],
    ['suspend_data', 'cmi.suspend_data'],
  ],
};

export interface RuntimeHandle {
  kind: 'scorm12' | 'scorm2004';
  values: () => Record<string, string>;
}

function read(api: unknown, key: string): string {
  // Über die JSON-Darstellung lesen: so sind auch nur schreibbare Werte (exit,
  // session_time) sichtbar, und ungesetzte Werte erzeugen keine Fehler im Protokoll.
  try {
    let node: unknown = (api as { renderCMIToJSONObject(): unknown }).renderCMIToJSONObject();
    for (const part of key.split('.')) {
      node = (node as Record<string, unknown> | undefined)?.[part];
    }
    return node === undefined || node === null ? '' : String(node);
  } catch {
    return '';
  }
}

function panel(kind: 'scorm12' | 'scorm2004', values: () => Record<string, string>) {
  const bar = document.createElement('aside');
  bar.className = 'sc-runtime';
  bar.setAttribute('aria-label', 'Testlaufzeit');
  bar.dataset.testid = 'runtime';
  const title = document.createElement('strong');
  title.textContent = `Vorschau · Testlaufzeit ${kind === 'scorm12' ? 'SCORM 1.2' : 'SCORM 2004'}: `;
  const list = document.createElement('dl');
  bar.append(title, list);
  const render = () => {
    list.replaceChildren();
    for (const [label, value] of Object.entries(values())) {
      const dt = document.createElement('dt');
      dt.textContent = label;
      const dd = document.createElement('dd');
      dd.textContent = label === 'suspend_data' ? `${value.length} Zeichen` : value || '–';
      dd.dataset.key = label;
      list.append(dt, dd);
    }
  };
  render();
  document.body.append(bar);
  return render;
}

/** Synchron, damit die API steht, bevor player.js sie sucht. */
export function install(kind: 'scorm12' | 'scorm2004' | 'none'): RuntimeHandle | null {
  installStorageShim();
  if (kind === 'none') return null;
  const settings = { autocommit: false, logLevel: 4 };
  const api = kind === 'scorm12' ? new Scorm12API(settings) : new Scorm2004API(settings);
  const w = window as unknown as Record<string, unknown>;
  if (kind === 'scorm12') w.API = api;
  else w.API_1484_11 = api;
  const values = () => Object.fromEntries(ROWS[kind].map(([label, key]) => [label, read(api, key)]));
  const handle: RuntimeHandle = { kind, values };
  w.__scormitRuntime = handle;
  const start = () => {
    const render = panel(kind, values);
    for (const ev of kind === 'scorm12' ? ['LMSCommit', 'LMSFinish', 'LMSSetValue'] : ['Commit', 'Terminate', 'SetValue']) {
      (api as unknown as { on(e: string, cb: () => void): void }).on(ev, () => window.setTimeout(render, 0));
    }
  };
  if (document.body) start();
  else document.addEventListener('DOMContentLoaded', start);
  return handle;
}

const script = document.currentScript as HTMLScriptElement | null;
const requested = script?.dataset.runtime;
if (requested === 'scorm12' || requested === 'scorm2004') install(requested);
