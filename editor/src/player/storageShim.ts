// V4: In der Sandbox-Vorschau (undurchsichtiger Ursprung) und in manchen LMS-iframes
// wirft schon der Zugriff auf localStorage/sessionStorage. Dann einen Speicher im
// Arbeitsspeicher einsetzen, damit Player (und später H5P) nicht abbrechen.

class MemoryStorage implements Storage {
  private data = new Map<string, string>();
  get length() { return this.data.size; }
  clear() { this.data.clear(); }
  getItem(key: string) { return this.data.has(key) ? this.data.get(key)! : null; }
  key(index: number) { return Array.from(this.data.keys())[index] ?? null; }
  removeItem(key: string) { this.data.delete(key); }
  setItem(key: string, value: string) { this.data.set(key, String(value)); }
}

export function installStorageShim(win: Window = window): string[] {
  const replaced: string[] = [];
  for (const name of ['localStorage', 'sessionStorage'] as const) {
    let ok = false;
    try {
      const s = win[name];
      const probe = '__scormit_probe__';
      s.setItem(probe, '1');
      s.removeItem(probe);
      ok = true;
    } catch {
      ok = false;
    }
    if (!ok) {
      Object.defineProperty(win, name, { value: new MemoryStorage(), configurable: true });
      replaced.push(name);
    }
  }
  return replaced;
}
