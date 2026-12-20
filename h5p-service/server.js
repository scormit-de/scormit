// H5P-Dienst für Scormit (ADR 0002, Stufe 5). Muster aus Spike 0.4.
//
// Zugang: nur mit X-H5P-Service-Token und X-User-Id (setzt ausschließlich die
// Scormit-App). X-User-Role entscheidet über Bibliotheken: installieren und
// aktualisieren darf nur der Superadmin (eigenes IPermissionSystem, V6).
// Kursrechte kennt nur die App; sie lässt Inhalte nur durch, die zu einem
// Kurs der Person gehören.
//
// Wege:
//   /h5p/…           h5p-express (Ajax, Bibliotheken, Kern, Editor, Dateien) – über den App-Proxy
//   /h5p/shell/…     eigene Editor-Hülle mit viewport (V5) für das iframe im Scormit-Editor
//   /internal/…      nur App ↔ Dienst (der Browser-Proxy reicht nur /h5p/ durch)
//
// Jedes Speichern legt einen NEUEN Inhalt an (unveränderliche contentIds).
'use strict';

const fs = require('fs');
const path = require('path');
const express = require('express');
const H5P = require('@lumieducation/h5p-server');
const { h5pAjaxExpressRouter } = require('@lumieducation/h5p-express');

const PORT = Number(process.env.PORT || 8080);
const TOKEN = process.env.H5P_SERVICE_TOKEN || '';
const DATA = process.env.H5P_DATA_DIR || '/data';
const CORE = path.join(__dirname, 'h5p', 'core');
const EDITOR = path.join(__dirname, 'h5p', 'editor');

function requireService(req, res, next) {
  if (req.path === '/healthz') return next();
  if (!TOKEN || req.get('x-h5p-service-token') !== TOKEN) {
    return res.status(401).json({ error: { code: 'H5P_SERVICE_TOKEN', message: 'Nur über Scormit erreichbar.' } });
  }
  const id = req.get('x-user-id');
  if (!id) return res.status(401).json({ error: { code: 'H5P_USER', message: 'Nutzer fehlt.' } });
  req.user = {
    id,
    name: req.get('x-user-name') || 'Lehrkraft',
    email: `${id}@scormit.invalid`,
    type: 'local',
    role: req.get('x-user-role') || 'teacher',
  };
  req.language = 'de';
  return next();
}

// Zweite Verteidigungslinie hinter dem App-Proxy (app/routers/h5p_proxy.py): Die
// App prüft Kursrechte anhand des Pfads. Express ordnet Wege aber von Haus aus
// ohne Rücksicht auf Groß-/Kleinschreibung und Schrägstrich am Ende zu, und der
// Router von @lumieducation/h5p-express (express.Router() ohne Optionen)
// übernimmt 'case sensitive routing' / 'strict routing' der App nicht. Darum
// weist der Dienst selbst alles ab, was nicht exakt einer der bekannten Wege ist.
// contentUserData und finishedData (Lernstände) sind bewusst nicht dabei.
const H5P_PREFIXES = new Set(['ajax', 'shell', 'params', 'content', 'play', 'download', 'core', 'editor', 'libraries', 'temp-files']);

function strictPaths(req, res, next) {
  // req.path ist nicht dekodiert: '%50arams' oder '%2e%2e' passen hier nie.
  const segs = String(req.path).split('/').slice(1);
  const clean = segs.every((s) => s !== '' && s !== '.' && s !== '..' && !/%2e|%2f|%5c|\\/i.test(s));
  const known = (segs[0] === 'healthz' && segs.length === 1) || segs[0] === 'internal'
    || (segs[0] === 'h5p' && H5P_PREFIXES.has(segs[1]));
  if (clean && known) return next();
  return res.status(404).json({ error: { code: 'H5P_NOT_FOUND', message: 'Diesen Weg gibt es nicht.' } });
}

/** V6: Bibliotheken nur durch den Superadmin; Inhalte prüft die App. */
class ScormitPermissions {
  async checkForContent() { return true; }
  async checkForUserData() { return false; }
  async checkForTemporaryFile() { return true; }
  async checkForGeneralAction(user, permission) {
    if (permission === H5P.GeneralPermission.CreateRestricted) return true;
    return user && user.role === 'superadmin';
  }
}

/** V5: Editor-Hülle mit viewport; meldet „gespeichert“ per postMessage an den Scormit-Editor. */
function shellRenderer(model) {
  const esc = (s) => String(s).replace(/</g, '\\u003c');
  return `<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>H5P-Editor</title>
<script>
// CSRF wie in der Scormit-App (Double Submit): Kopf an jede ändernde Anfrage an den
// eigenen Ursprung hängen. Der H5P-Editor nutzt XHR (jQuery) und fetch.
(function () {
  function token() { var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/); return m ? decodeURIComponent(m[1]) : ''; }
  function same(url) { try { return new URL(url, location.href).origin === location.origin; } catch (e) { return false; } }
  var open = XMLHttpRequest.prototype.open, send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url) { this.__sc = !/^(GET|HEAD|OPTIONS)$/i.test(method) && same(url); return open.apply(this, arguments); };
  XMLHttpRequest.prototype.send = function () { if (this.__sc) this.setRequestHeader('X-CSRF-Token', token()); return send.apply(this, arguments); };
  var f = window.fetch;
  window.fetch = function (input, init) {
    init = init || {};
    var method = (init.method || (input && input.method) || 'GET').toUpperCase();
    if (!/^(GET|HEAD|OPTIONS)$/.test(method) && same(typeof input === 'string' ? input : input.url)) {
      var h = new Headers(init.headers || (input && input.headers) || {}); h.set('X-CSRF-Token', token()); init.headers = h;
    }
    return f.call(this, input, init);
  };
})();
window.H5PIntegration = ${esc(JSON.stringify(model.integration))};
// Die H5P-Editor-Skripte lesen window.parent.H5PEditor/H5PIntegration und halten
// sich für eingebettet, sobald parent !== window. Die Hülle soll für H5P die oberste
// Ebene sein: echtes Elternfenster (Scormit-Editor) merken, parent auf sich selbst
// setzen (parent ist laut HTML-Standard [Replaceable]).
window.__scormitParent = window.parent;
window.parent = window;</script>
${model.styles.map((s) => `<link rel="stylesheet" href="${s}">`).join('\n')}
${model.scripts.map((s) => `<script src="${s}"></script>`).join('\n')}
<style>
  html, body { margin: 0; padding: 0; background: #fff; }
  body { padding: 8px; overflow-x: hidden; }
  .h5p-editor-iframe, .h5peditor { max-width: 100%; }
  #scormit-status { font: 14px system-ui, sans-serif; color: #57606a; margin: 8px 0; }
</style>
</head>
<body>
<div class="h5p-create"><div class="h5p-editor"></div></div>
<p id="scormit-status" role="status" aria-live="polite"></p>
<script>
(function ($) {
  var ns = H5PEditor, h5peditor, busy = false, ready = false;
  var params = new URLSearchParams(location.search);
  var contentId = params.get('contentId');
  var parentOrigin = location.origin;
  var host = window.__scormitParent || window.parent;
  function tell(msg) { try { host.postMessage(Object.assign({ source: 'scormit-h5p' }, msg), parentOrigin); } catch (e) {} }
  function status(t) { document.getElementById('scormit-status').textContent = t; }

  H5PEditor.init = function () {
    H5PEditor.$ = H5P.jQuery;
    H5PEditor.basePath = H5PIntegration.editor.libraryUrl;
    H5PEditor.fileIcon = H5PIntegration.editor.fileIcon;
    H5PEditor.ajaxPath = H5PIntegration.editor.ajaxPath;
    H5PEditor.filesPath = H5PIntegration.editor.filesPath;
    H5PEditor.apiVersion = H5PIntegration.editor.apiVersion;
    H5PEditor.contentLanguage = H5PIntegration.editor.language;
    H5PEditor.copyrightSemantics = H5PIntegration.editor.copyrightSemantics;
    H5PEditor.metadataSemantics = H5PIntegration.editor.metadataSemantics;
    H5PEditor.assets = H5PIntegration.editor.assets;
    H5PEditor.baseUrl = '';
    H5PEditor.enableContentHub = false;
    if (contentId) H5PEditor.contentId = contentId;
    var $editor = $('.h5p-editor');
    // „bereit“ erst melden, wenn der Editor wirklich steht: beim Bearbeiten, sobald
    // das Formular des Inhalts geladen ist; beim Anlegen, sobald die Typauswahl da ist.
    // Speichern vorher würde den H5P-Editor in einen undefinierten Zustand bringen.
    function whenReady(needsParams) {
      var started = Date.now();
      (function poll() {
        var ok = false;
        try { ok = !!h5peditor && (!needsParams || h5peditor.getParams().params !== undefined); } catch (e) { ok = false; }
        if (ok) { ready = true; tell({ type: 'ready' }); return; }
        if (Date.now() - started > 120000) { tell({ type: 'error', message: 'timeout' }); return; }
        setTimeout(poll, 300);
      })();
    }
    if (contentId) {
      $.ajax({ type: 'GET', url: '${model.urlGenerator.parameters()}/' + contentId,
        success: function (res) {
          h5peditor = new ns.Editor(res.library, JSON.stringify(res.params), $editor[0], function () { whenReady(true); });
        },
        error: function () { status('Der Inhalt ließ sich nicht laden.'); tell({ type: 'error', message: 'load' }); } });
    } else {
      h5peditor = new ns.Editor(undefined, undefined, $editor[0], function () { whenReady(false); });
    }
  };

  H5PEditor.getAjaxUrl = function (action, parameters) {
    var url = H5PIntegration.editor.ajaxPath + action;
    if (parameters !== undefined) {
      for (var p in parameters) if (Object.prototype.hasOwnProperty.call(parameters, p)) url += '&' + p + '=' + parameters[p];
    }
    return url;
  };

  // Der Scormit-Editor fordert das Speichern an (Knopf im Bottom-Sheet).
  window.addEventListener('message', function (ev) {
    if (ev.origin !== parentOrigin || ev.source !== host || !ev.data || ev.data.source !== 'scormit-editor' || ev.data.type !== 'save') return;
    if (!h5peditor || busy || !ready) return;
    var p = h5peditor.getParams();
    if (p.params === undefined) { tell({ type: 'invalid' }); return; }
    busy = true;
    status('Speichert …');
    h5peditor.getContent(function (content) {
      $.ajax({
        type: 'POST', url: 'save' + location.search, contentType: 'application/json',
        data: JSON.stringify({ library: content.library, params: JSON.parse(content.params) }),
        success: function (res) {
          busy = false; status('');
          tell({ type: 'saved', contentId: res.contentId, library: content.library, title: (res.metadata && res.metadata.title) || '' });
        },
        error: function (xhr) { busy = false; status('Speichern fehlgeschlagen.'); tell({ type: 'error', message: xhr.responseText }); }
      });
    }, function () { busy = false; status('Bitte die markierten Felder ausfüllen.'); tell({ type: 'invalid' }); });
  });

  $(document).ready(H5PEditor.init);
})(H5P.jQuery);
</script>
</body>
</html>`;
}

function libraryFromDir(dir) {
  const m = /^([A-Za-z0-9._-]+)-(\d+)\.(\d+)$/.exec(dir);
  return m ? { machineName: m[1], majorVersion: Number(m[2]), minorVersion: Number(m[3]) } : null;
}

const safeFile = (p) => !p.split('/').some((s) => s === '..' || s === '') && !p.startsWith('/');

async function createApp() {
  const config = await new H5P.H5PConfig(new H5P.fsImplementations.InMemoryStorage(), {
    baseUrl: '/h5p',
  }).load();
  const editor = H5P.fs(
    config,
    path.join(DATA, 'libraries'),
    path.join(DATA, 'temporary-storage'),
    path.join(DATA, 'content'),
    undefined, undefined, undefined, undefined,
    { permissionSystem: new ScormitPermissions() },
  );
  // Die Standardseite von h5p-server wird nicht genutzt; render() liefert immer die Hülle.
  editor.setRenderer(shellRenderer);
  const player = new H5P.H5PPlayer(editor.libraryStorage, editor.contentStorage, config);

  const app = express();
  app.disable('x-powered-by');
  // Gilt für die Wege der App selbst (Hülle, play, healthz, Einhängepunkte);
  // den h5p-express-Router deckt strictPaths ab.
  app.set('case sensitive routing', true);
  app.set('strict routing', true);
  app.use(requireService);
  app.use(strictPaths);
  app.use(express.json({ limit: '10mb' }));
  app.get('/healthz', (req, res) => res.json({ status: 'ok' }));

  // --- Editor-Hülle (V5) ------------------------------------------------------
  app.get('/h5p/shell/editor', async (req, res) => {
    try {
      res.type('html').send(await editor.render(req.query.contentId || undefined, 'de', req.user));
    } catch (e) {
      res.status(404).json({ error: { code: 'H5P_NOT_FOUND', message: 'H5P-Inhalt nicht gefunden.' } });
    }
  });
  app.post('/h5p/shell/save', async (req, res) => {
    try {
      const { library, params } = req.body;
      // contentId undefined = immer neuer Inhalt (ADR 0002, unveränderlich)
      const r = await editor.saveOrUpdateContentReturnMetaData(undefined, params.params, params.metadata, library, req.user);
      res.json({ contentId: String(r.id), metadata: r.metadata, library });
    } catch (e) {
      res.status(422).json({ error: { code: 'H5P_PARAMS_INVALID', message: e.message } });
    }
  });

  app.use(config.baseUrl, h5pAjaxExpressRouter(editor, CORE, EDITOR));

  app.get(config.baseUrl + '/play/:id', async (req, res) => {
    try {
      res.send(await player.render(req.params.id, req.user, 'de'));
    } catch (e) {
      res.status(404).json({ error: { code: 'H5P_NOT_FOUND', message: 'H5P-Inhalt nicht gefunden.' } });
    }
  });

  // --- Intern (nur App) --------------------------------------------------------
  const internal = express.Router({ caseSensitive: true, strict: true });
  // Express 4 fängt abgelehnte Promises nicht: jede async-Route einpacken,
  // damit ein Fehler eine 500-Antwort wird und nicht den Prozess beendet.
  for (const method of ['get', 'post', 'delete']) {
    const original = internal[method].bind(internal);
    internal[method] = (route, ...handlers) => original(route, ...handlers.map((h) => (req, res, next) =>
      Promise.resolve(h(req, res, next)).catch((e) => {
        console.error(`intern ${method.toUpperCase()} ${route}:`, e && e.message);
        if (!res.headersSent) res.status(500).json({ error: { code: 'H5P_INTERNAL', message: String(e && e.message || e) } });
      })));
  }
  const fail = (res, status, code, message) => res.status(status).json({ error: { code, message } });

  internal.get('/content-types', async (req, res) => {
    try {
      await editor.contentTypeCache.updateIfNecessary();
    } catch (e) {
      // Hub nicht erreichbar: nur lokale Bibliotheken
    }
    const hub = (await editor.contentTypeCache.get()) || [];
    const installed = await editor.libraryManager.listInstalledLibraries();
    const local = {};
    for (const [name, versions] of Object.entries(installed)) {
      const top = versions.filter((v) => v.runnable).sort((a, b) => b.majorVersion - a.majorVersion || b.minorVersion - a.minorVersion)[0];
      if (top) local[name] = `${top.majorVersion}.${top.minorVersion}.${top.patchVersion}`;
    }
    const names = new Set([...hub.map((h) => h.machineName), ...Object.keys(local)]);
    res.json({
      hubReachable: hub.length > 0,
      contentTypes: [...names].sort().map((machineName) => {
        const h = hub.find((x) => x.machineName === machineName);
        return {
          machineName,
          title: h ? h.title : machineName,
          summary: h ? h.summary : '',
          latest: h ? `${h.majorVersion}.${h.minorVersion}.${h.patchVersion}` : null,
          installed: local[machineName] || null,
        };
      }),
    });
  });

  internal.post('/content-types/:machineName/install', async (req, res) => {
    if (req.user.role !== 'superadmin') return fail(res, 403, 'H5P_INSTALL_FORBIDDEN', 'Nur der Superadmin installiert Bibliotheken.');
    try {
      await editor.contentTypeCache.updateIfNecessary();
      const result = await editor.contentTypeRepository.installContentType(req.params.machineName, req.user);
      res.json({ installed: result.map((r) => ({ name: r.newVersion ? `${r.newVersion.machineName} ${r.newVersion.majorVersion}.${r.newVersion.minorVersion}` : '', type: r.type })) });
    } catch (e) {
      fail(res, 502, 'H5P_HUB', `Installation fehlgeschlagen: ${e.message}`);
    }
  });

  // semantics.json einer installierten Bibliothek (für MCP: list_h5p_types, F11)
  internal.get('/semantics/:ubername', async (req, res) => {
    const m = /^([A-Za-z0-9._-]+) (\d+)\.(\d+)$/.exec(req.params.ubername);
    if (!m) return fail(res, 400, 'H5P_LIBRARY', 'Erwartet z. B. "H5P.MultiChoice 1.16".');
    try {
      res.json(await editor.libraryManager.getSemantics({ machineName: m[1], majorVersion: Number(m[2]), minorVersion: Number(m[3]) }));
    } catch (e) {
      fail(res, 404, 'H5P_NOT_FOUND', 'Bibliothek nicht installiert.');
    }
  });

  internal.post('/import', express.raw({ type: 'application/octet-stream', limit: '100mb' }), async (req, res) => {
    if (!Buffer.isBuffer(req.body) || !req.body.length) return fail(res, 422, 'H5P_PACKAGE_INVALID', 'Keine Datei erhalten.');
    try {
      const { metadata, parameters } = await editor.uploadPackage(req.body, req.user);
      const main = metadata.preloadedDependencies.find((d) => d.machineName === metadata.mainLibrary);
      const ubername = `${main.machineName} ${main.majorVersion}.${main.minorVersion}`;
      const id = await editor.saveOrUpdateContent(undefined, parameters, metadata, ubername, req.user);
      res.status(201).json({ contentId: String(id), library: ubername, title: metadata.title || '' });
    } catch (e) {
      const msg = e.message || String(e);
      // h5p-server: H5pError bzw. AggregateH5pError mit Kennungen der Einzelfehler
      const ids = [e.errorId, ...(typeof e.getErrors === 'function' ? e.getErrors().map((x) => x.errorId) : [])].filter(Boolean);
      console.error('Import abgelehnt:', ids.join(', ') || msg);
      const missing = ids.some((id) => /librar|dependenc/i.test(id)) || /install-missing-libraries|not installed/i.test(msg);
      fail(res, 422, missing ? 'H5P_LIBRARY_NOT_ALLOWED' : 'H5P_PACKAGE_INVALID',
        missing ? 'Das Paket braucht H5P-Bibliotheken, die hier nicht installiert sind.' : `Das H5P-Paket ist ungültig: ${msg}`);
    }
  });

  internal.get('/contents', async (req, res) => {
    const ids = await editor.contentManager.listContent(req.user);
    const out = ids.map((id) => {
      let modified = null;
      try { modified = fs.statSync(path.join(DATA, 'content', String(id))).mtime.toISOString(); } catch (e) { /* weg */ }
      return { contentId: String(id), modified };
    });
    res.json({ contents: out });
  });

  internal.post('/contents', async (req, res) => {
    try {
      const { library, params, title } = req.body;
      const metadata = { title: title || 'H5P-Inhalt', mainLibrary: library.split(' ')[0], language: 'de',
        license: 'U', embedTypes: ['div'], defaultLanguage: 'de', preloadedDependencies: [] };
      const r = await editor.saveOrUpdateContentReturnMetaData(undefined, params, metadata, library, req.user);
      res.status(201).json({ contentId: String(r.id), library, title: r.metadata.title });
    } catch (e) {
      fail(res, 422, 'H5P_PARAMS_INVALID', `Die Parameter passen nicht zum H5P-Typ: ${e.message}`);
    }
  });

  internal.get('/contents/:id', async (req, res) => {
    try {
      const metadata = await editor.contentManager.getContentMetadata(req.params.id, req.user);
      const params = await editor.contentManager.getContentParameters(req.params.id, req.user);
      const main = metadata.preloadedDependencies.find((d) => d.machineName === metadata.mainLibrary);
      res.json({ contentId: req.params.id, library: `${main.machineName} ${main.majorVersion}.${main.minorVersion}`, title: metadata.title, params, metadata });
    } catch (e) {
      fail(res, 404, 'H5P_NOT_FOUND', 'H5P-Inhalt nicht gefunden.');
    }
  });

  internal.post('/contents/:id/copy', async (req, res) => {
    try {
      const pkg = await collectPackage((sink) => editor.exportContent(req.params.id, sink, req.user));
      const { metadata, parameters } = await editor.uploadPackage(pkg, req.user);
      const main = metadata.preloadedDependencies.find((d) => d.machineName === metadata.mainLibrary);
      const id = await editor.saveOrUpdateContent(undefined, parameters, metadata, `${main.machineName} ${main.majorVersion}.${main.minorVersion}`, req.user);
      res.status(201).json({ contentId: String(id) });
    } catch (e) {
      fail(res, 422, 'H5P_COPY_FAILED', `Kopieren fehlgeschlagen: ${e.message}`);
    }
  });

  internal.get('/contents/:id/export', async (req, res) => {
    try {
      res.type('application/zip');
      await editor.exportContent(req.params.id, res, req.user);
    } catch (e) {
      if (!res.headersSent) fail(res, 404, 'H5P_NOT_FOUND', 'H5P-Inhalt nicht gefunden.');
    }
  });

  internal.delete('/contents/:id', async (req, res) => {
    try {
      await editor.contentManager.deleteContent(req.params.id, req.user);
      res.status(204).end();
    } catch (e) {
      fail(res, 404, 'H5P_NOT_FOUND', 'H5P-Inhalt nicht gefunden.');
    }
  });

  // Dateien für h5p-standalone (Vorschau): h5p.json, content/content.json, content/<datei>, Bibliotheken
  internal.get('/standalone/content/:id/h5p.json', async (req, res) => {
    try { res.json(await editor.contentManager.getContentMetadata(req.params.id, req.user)); }
    catch (e) { fail(res, 404, 'H5P_NOT_FOUND', 'H5P-Inhalt nicht gefunden.'); }
  });
  internal.get('/standalone/content/:id/content/*', async (req, res) => {
    const file = req.params[0];
    if (!safeFile(file)) return fail(res, 400, 'H5P_PATH', 'Ungültiger Pfad.');
    try {
      if (file === 'content.json') return res.json(await editor.contentManager.getContentParameters(req.params.id, req.user));
      const stream = await editor.contentManager.getContentFileStream(req.params.id, file, req.user);
      res.type(path.extname(file) || 'application/octet-stream');
      stream.on('error', () => res.status(404).end()).pipe(res);
    } catch (e) { fail(res, 404, 'H5P_NOT_FOUND', 'Datei nicht gefunden.'); }
  });
  internal.get('/standalone/libraries/:dir/*', async (req, res) => {
    const lib = libraryFromDir(req.params.dir);
    const file = req.params[0];
    if (!lib || !safeFile(file)) return fail(res, 400, 'H5P_PATH', 'Ungültiger Pfad.');
    try {
      const stream = await editor.libraryStorage.getFileStream(lib, file);
      res.type(path.extname(file) || 'application/octet-stream');
      stream.on('error', () => res.status(404).end()).pipe(res);
    } catch (e) { fail(res, 404, 'H5P_NOT_FOUND', 'Datei nicht gefunden.'); }
  });

  app.use('/internal', internal);
  // Letzte Absicherung für alle übrigen Wege
  app.use((err, req, res, next) => {
    console.error('Fehler:', err && err.message);
    if (res.headersSent) return next(err);
    return res.status(500).json({ error: { code: 'H5P_INTERNAL', message: 'Interner Fehler im H5P-Dienst.' } });
  });
  return app;
}

process.on('unhandledRejection', (e) => console.error('Unbehandelt:', e && e.message ? e.message : e));

if (require.main === module) {
  if (!TOKEN) console.warn('H5P_SERVICE_TOKEN fehlt — der Dienst weist alle Anfragen ab.');
  createApp().then((app) => app.listen(PORT, '0.0.0.0', () => console.log(`H5P-Dienst auf Port ${PORT}`)));
}

/**
 * Paket eines Exports vollständig einsammeln. `exportContent` kehrt zurück, sobald das
 * ZIP abgeschlossen ist – geschrieben wird es danach noch (yazl leitet in den Strom und
 * beendet ihn selbst). Wer den Strom vorher von Hand schließt, bekommt bei größeren
 * Inhalten ein abgeschnittenes ZIP („unable-to-unzip“, Handtest Stufe 10.8).
 */
function collectPackage(write) {
  const { PassThrough } = require('stream');
  return new Promise((resolve, reject) => {
    const chunks = [];
    const sink = new PassThrough();
    sink.on('data', (c) => chunks.push(c));
    sink.on('end', () => resolve(Buffer.concat(chunks)));
    sink.on('error', reject);
    Promise.resolve().then(() => write(sink)).catch(reject);
  });
}

module.exports = { createApp, requireService, strictPaths, ScormitPermissions, shellRenderer, libraryFromDir, safeFile, collectPackage };
