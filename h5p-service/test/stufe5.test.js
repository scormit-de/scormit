// Stufe 5: Rechte (V6), Editor-Hülle (V5), Pfadprüfung – ohne laufenden H5P-Kern.
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const H5P = require('@lumieducation/h5p-server');

process.env.H5P_SERVICE_TOKEN = 'test-token';
const { ScormitPermissions, shellRenderer, libraryFromDir, safeFile, requireService, strictPaths, collectPackage } = require('../server.js');

test('nur der Superadmin installiert oder aktualisiert Bibliotheken', async () => {
  const p = new ScormitPermissions();
  for (const perm of [H5P.GeneralPermission.InstallRecommended, H5P.GeneralPermission.UpdateAndInstallLibraries]) {
    assert.equal(await p.checkForGeneralAction({ role: 'superadmin' }, perm), true);
    assert.equal(await p.checkForGeneralAction({ role: 'admin' }, perm), false);
    assert.equal(await p.checkForGeneralAction({ role: 'teacher' }, perm), false);
  }
  assert.equal(await p.checkForUserData(), false);
});

test('Rolle kommt aus dem Kopf der App, sonst Lehrkraft', () => {
  const req = { path: '/x', get: (h) => ({ 'x-h5p-service-token': 'test-token', 'x-user-id': '3', 'x-user-role': 'superadmin' })[h.toLowerCase()] };
  requireService(req, { status() { return this; }, json() { return this; } }, () => {});
  assert.equal(req.user.role, 'superadmin');
  const req2 = { path: '/x', get: (h) => ({ 'x-h5p-service-token': 'test-token', 'x-user-id': '3' })[h.toLowerCase()] };
  requireService(req2, { status() { return this; }, json() { return this; } }, () => {});
  assert.equal(req2.user.role, 'teacher');
});

test('Editor-Hülle: viewport, postMessage nur an den eigenen Ursprung, kein </script> aus Daten', () => {
  const html = shellRenderer({
    integration: { editor: {}, title: '</script><script>alert(1)</script>' },
    styles: ['/h5p/core/styles/h5p.css'],
    scripts: ['/h5p/core/js/jquery.js'],
    urlGenerator: { parameters: () => '/h5p/params' },
  });
  assert.match(html, /<meta name="viewport" content="width=device-width, initial-scale=1">/);
  assert.match(html, /host\.postMessage\(.*parentOrigin\)/);
  assert.match(html, /window\.parent = window;/);
  assert.match(html, /ev\.origin !== parentOrigin \|\| ev\.source !== host/);
  assert.doesNotMatch(html, /<\/script><script>alert/);
  assert.match(html, /\/h5p\/params/);
  assert.match(html, /X-CSRF-Token/);
});

test('Bibliotheksordner und Dateipfade', () => {
  assert.deepEqual(libraryFromDir('H5P.MultiChoice-1.16'), { machineName: 'H5P.MultiChoice', majorVersion: 1, minorVersion: 16 });
  assert.equal(libraryFromDir('../etc-1.0x'), null);
  assert.equal(safeFile('images/a.png'), true);
  assert.equal(safeFile('../../etc/passwd'), false);
  assert.equal(safeFile('/abs'), false);
});

// Zweite Verteidigungslinie hinter dem App-Proxy: nur exakt geschriebene, bekannte Wege.
function strict(path) {
  let status = 200;
  let nextCalled = false;
  strictPaths({ path }, { status(s) { status = s; return this; }, json() { return this; } }, () => { nextCalled = true; });
  return nextCalled ? 'weiter' : status;
}

test('strictPaths lässt nur exakt geschriebene, bekannte Wege durch', () => {
  for (const p of ['/healthz', '/h5p/ajax', '/h5p/params/12', '/h5p/download/12', '/h5p/play/12', '/h5p/content/12/images/a.png',
    '/h5p/shell/editor', '/h5p/shell/save', '/h5p/core/js/h5p.js', '/h5p/editor/scripts/x.js', '/h5p/temp-files/a.png',
    '/h5p/libraries/H5P.MultiChoice-1.16/language/de.json', '/internal/contents/12', '/internal/semantics/H5P.MultiChoice%201.16']) {
    assert.equal(strict(p), 'weiter', p);
  }
  for (const p of ['/h5p/Params/12', '/h5p/PARAMS/12', '/H5P/params/12', '/h5p/Download/12', '/h5p/Content/12/x', '/h5p/Play/12',
    '/h5p/AJAX', '/h5p/ajax/', '/h5p//params/12', '/h5p/params//12', '/h5p/params/12/', '//h5p/params/12',
    '/h5p/%50arams/12', '/h5p/params%2F12', '/h5p/core/../params/12', '/h5p/core/%2e%2e/params/12', '/h5p/core/%2E%2E/params/12',
    '/h5p/contentUserData/12/state/0', '/h5p/finishedData', '/h5p/new', '/h5p', '/h5p/', '/Internal/contents/12',
    '/internal/contents/12/', '/healthz/', '/Healthz', '/', '/x']) {
    assert.equal(strict(p), 404, p);
  }
});

test('hinter strictPaths erreicht kein anders geschriebener Weg einen Express-Router ohne Optionen', async () => {
  const express = require('express');
  const app = express();
  app.set('case sensitive routing', true);
  app.set('strict routing', true);
  app.use(strictPaths);
  const router = express.Router(); // wie in @lumieducation/h5p-express: ohne caseSensitive/strict
  router.get('/params/:contentId', (req, res) => res.json({ id: req.params.contentId }));
  router.get('/ajax', (req, res) => res.json({ ajax: true }));
  app.use('/h5p', router);
  const server = await new Promise((resolve) => { const s = app.listen(0, '127.0.0.1', () => resolve(s)); });
  const status = async (p) => (await fetch(`http://127.0.0.1:${server.address().port}${p}`)).status;
  try {
    assert.equal(await status('/h5p/params/12'), 200);
    assert.equal(await status('/h5p/ajax?action=x'), 200);
    for (const p of ['/h5p/Params/12', '/h5p/PARAMS/12', '/H5P/params/12', '/h5p/params/12/', '/h5p//params/12',
      '/h5p/%50arams/12', '/h5p/AJAX?action=library-install', '/h5p/ajax/?action=library-install']) {
      assert.equal(await status(p), 404, p);
    }
  } finally {
    server.close();
  }
});

test('collectPackage wartet, bis der Export zu Ende geschrieben ist', async () => {
  // Wie yazl in h5p-server: Die Funktion kehrt sofort zurück, geschrieben wird danach.
  const late = (sink) => {
    const { Readable } = require('node:stream');
    const parts = ['PK', 'x'.repeat(200000), 'ende'];
    const source = new Readable({
      read() {
        const next = parts.shift();
        setTimeout(() => this.push(next === undefined ? null : next), 10);
      },
    });
    source.pipe(sink);
    return Promise.resolve();
  };
  const pkg = await collectPackage(late);
  assert.strictEqual(pkg.length, 2 + 200000 + 4);
  assert.strictEqual(pkg.subarray(-4).toString(), 'ende');

  await assert.rejects(collectPackage(() => Promise.reject(new Error('kein Zugriff'))), /kein Zugriff/);
});
