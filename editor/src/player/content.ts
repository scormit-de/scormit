// Paketinhalt (app/services/package_content.py) laden: eingebettet (Offline-HTML)
// oder als content.json neben index.html (SCORM, Vorschau).
import type { CourseDoc } from '../types';

export type Tracking = 'scorm12' | 'scorm2004' | 'none';

export interface PackageContent {
  format: number;
  course: CourseDoc;
  media: Record<string, string>;
  tracking: Tracking;
  version: number | null;
  legal: { imprint?: string; privacy?: string };
  /** Basis der H5P-Dateien im Paket („h5p“) oder null (Offline-HTML: kein H5P). */
  h5p?: string | null;
}

export async function loadContent(): Promise<PackageContent> {
  const embedded = document.getElementById('scormit-content');
  if (embedded?.textContent) return JSON.parse(embedded.textContent) as PackageContent;
  const res = await fetch(new URL('content.json', window.location.href).href, { credentials: 'omit' });
  if (!res.ok) throw new Error(`content.json: ${res.status}`);
  return (await res.json()) as PackageContent;
}

/** sha256:<hex> → Pfad im Paket. Unbekannt → undefined (Bild fehlt). */
export function mediaSrc(content: PackageContent, ref: unknown): string | undefined {
  if (typeof ref !== 'string') return undefined;
  const path = content.media[ref.replace(/^sha256:/, '')];
  return path ? new URL(path, window.location.href).href : undefined;
}
