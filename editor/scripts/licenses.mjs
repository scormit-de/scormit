// Lizenztexte aller Laufzeit-Bibliotheken aus package-lock.json in eine Datei
// schreiben (THIRD_PARTY_LICENSES.md). Editor und Player liefern die Bibliotheken
// gebündelt aus; MIT, BSD und OFL verlangen, dass der Lizenztext mitkommt.
//
//   node scripts/licenses.mjs <zieldatei> [<zieldatei> …]
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');

function licenseFile(dir) {
  if (!existsSync(dir)) return null;
  const name = readdirSync(dir).find((f) => /^(licen[cs]e|copying)(\.|-|$)/i.test(f));
  return name ? readFileSync(join(dir, name), 'utf8').replace(/\r\n/g, '\n').trim() : null;
}

/** Text mit allen Paketen, die nicht nur zum Bauen gebraucht werden. */
export function collectLicenses() {
  const lock = JSON.parse(readFileSync(join(root, 'package-lock.json'), 'utf8'));
  const byText = new Map();
  const missing = [];
  for (const [path, entry] of Object.entries(lock.packages)) {
    if (!path || entry.dev) continue;
    const name = path.replace(/^.*node_modules\//, '');
    const label = `${name} ${entry.version} (${entry.license ?? 'Lizenz siehe Paket'})`;
    const text = licenseFile(join(root, path));
    if (text === null) {
      missing.push(label);
      continue;
    }
    if (!byText.has(text)) byText.set(text, []);
    byText.get(text).push(label);
  }
  const parts = [
    'Scormit enthält Bibliotheken anderer Projekte. Es folgen ihre Lizenztexte.',
    'Übersicht: THIRD_PARTY_LICENSES.md im Quellcode von Scormit.',
  ];
  for (const [text, labels] of [...byText].sort((a, b) => a[1][0].localeCompare(b[1][0]))) {
    parts.push(`${'='.repeat(72)}\n${labels.sort().join('\n')}\n${'-'.repeat(72)}\n${text}`);
  }
  if (missing.length) {
    parts.push(`${'='.repeat(72)}\nOhne Lizenzdatei im Paket (Lizenz laut package.json):\n${missing.sort().join('\n')}`);
  }
  return `${parts.join('\n\n')}\n`;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const targets = process.argv.slice(2);
  if (!targets.length) {
    console.error('Aufruf: node scripts/licenses.mjs <zieldatei> [<zieldatei> …]');
    process.exit(2);
  }
  const text = collectLicenses();
  for (const target of targets) {
    mkdirSync(dirname(resolve(target)), { recursive: true });
    writeFileSync(resolve(target), text);
    console.log(`Lizenztexte geschrieben: ${target}`);
  }
}
