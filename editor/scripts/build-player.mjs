// Player (player.js, player.css), Vorschau-Laufzeit (runtime.js) und Schriften
// nach ../app/player_dist/ bauen. Klassische Skripte (IIFE), feste Dateinamen:
// laufen im LMS-iframe und per Doppelklick über file:// (Offline-HTML).
import { build } from 'vite';
import react from '@vitejs/plugin-react';
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const out = resolve(process.env.PLAYER_OUT ?? join(root, '../app/player_dist'));

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

async function bundle(entry, name) {
  await build({
    root,
    configFile: false,
    logLevel: 'warn',
    plugins: [react()],
    define: { 'process.env.NODE_ENV': '"production"' },
    build: {
      outDir: out,
      emptyOutDir: false,
      sourcemap: false,
      cssCodeSplit: false,
      rollupOptions: {
        input: join(root, entry),
        output: {
          format: 'iife',
          entryFileNames: `${name}.js`,
          assetFileNames: (info) => (info.names?.[0] ?? info.name ?? '').endsWith('.css') ? `${name}.css` : `assets/[name][extname]`,
        },
      },
    },
  });
}

await bundle('src/player/main.tsx', 'player');
await bundle('src/player/runtime.ts', 'runtime');
rmSync(join(out, 'runtime.css'), { force: true });

// Schriften: nur latin und latin-ext, 400/700, normal und kursiv, nur woff2.
const FONTS = {
  'atkinson-hyperlegible': '@fontsource/atkinson-hyperlegible',
  'open-sans': '@fontsource/open-sans',
  andika: '@fontsource/andika',
};
for (const [key, pkg] of Object.entries(FONTS)) {
  const dir = join(root, 'node_modules', pkg);
  const target = join(out, 'fonts', key);
  mkdirSync(target, { recursive: true });
  const blocks = [];
  for (const file of ['400.css', '400-italic.css', '700.css', '700-italic.css']) {
    const css = readFileSync(join(dir, file), 'utf8');
    for (const m of css.matchAll(/\/\* ([\w-]+) \*\/\s*@font-face \{([^}]*)\}/g)) {
      const [, label, body] = m;
      if (!/-latin(-ext)?-\d+-(normal|italic)$/.test(label)) continue;
      const woff2 = body.match(/url\(\.\/files\/([\w-]+\.woff2)\)/)?.[1];
      if (!woff2) continue;
      copyFileSync(join(dir, 'files', woff2), join(target, woff2));
      const cleaned = body.replace(/src:[^;]+;/, `src: url(./${woff2}) format('woff2');`);
      blocks.push(`/* ${label} */\n@font-face {${cleaned}}`);
    }
  }
  const license = `/* ${pkg} – SIL Open Font License 1.1 (siehe docs/herkunft.md) */\n`;
  writeFileSync(join(target, `${key}.css`), license + blocks.join('\n') + '\n');
}
console.log(`Player gebaut: ${out}`);

// h5p-standalone (MIT) für H5P-Blöcke in Paketen und Vorschau – Dateien unverändert.
import { cpSync } from 'node:fs';
const standalone = join(root, 'node_modules', 'h5p-standalone', 'dist');
cpSync(standalone, join(out, 'h5p-standalone'), {
  recursive: true,
  filter: (src) => !src.endsWith('.d.ts'),
});
console.log('h5p-standalone kopiert');

// KaTeX (MIT) für Formeln – nur in Paketen von Kursen mit Formeln (exporter.katex_files).
// Skript unverändert; im Stil nur WOFF2 (alle Zielbrowser können es).
const katexDist = join(root, 'node_modules', 'katex', 'dist');
const katexOut = join(out, 'katex');
mkdirSync(join(katexOut, 'fonts'), { recursive: true });
copyFileSync(join(katexDist, 'katex.min.js'), join(katexOut, 'katex.js'));
const katexCss = readFileSync(join(katexDist, 'katex.min.css'), 'utf8')
  .replace(/src:([^;}]+)/g, (_, list) => {
    const woff2 = list.match(/url\((fonts\/[\w-]+\.woff2)\)/)?.[1];
    return woff2 ? `src:url(${woff2}) format("woff2")` : `src:${list}`;
  });
for (const m of katexCss.matchAll(/url\((fonts\/[\w-]+\.woff2)\)/g)) {
  copyFileSync(join(katexDist, m[1]), join(katexOut, m[1]));
}
writeFileSync(join(katexOut, 'katex.css'), `/* KaTeX ${JSON.parse(readFileSync(join(root, 'node_modules/katex/package.json'), 'utf8')).version} – MIT (siehe docs/herkunft.md) */\n${katexCss}`);
console.log('KaTeX kopiert');

// Lizenztexte der gebündelten Bibliotheken: kommen in jedes exportierte Paket.
const { collectLicenses } = await import('./licenses.mjs');
writeFileSync(join(out, 'LICENSES.txt'), collectLicenses());
console.log('LICENSES.txt geschrieben');
