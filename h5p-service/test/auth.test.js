// Prüft die Zugangskontrolle des H5P-Dienstes ohne laufenden H5P-Kern.
'use strict';

const test = require('node:test');
const assert = require('node:assert');

process.env.H5P_SERVICE_TOKEN = 'test-token';
const { requireService } = require('../server.js');

function call(path, headers) {
  const req = { path, get: (h) => headers[h.toLowerCase()] };
  let status = 200;
  let nextCalled = false;
  const res = { status(s) { status = s; return this; }, json() { return this; } };
  requireService(req, res, () => { nextCalled = true; });
  return { status, nextCalled, req };
}

test('healthz ohne Token erreichbar', () => {
  assert.equal(call('/healthz', {}).nextCalled, true);
});

test('ohne Token 401', () => {
  assert.equal(call('/h5p/new', {}).status, 401);
});

test('falsches Token 401', () => {
  assert.equal(call('/h5p/new', { 'x-h5p-service-token': 'falsch', 'x-user-id': '1' }).status, 401);
});

test('ohne Nutzer 401', () => {
  assert.equal(call('/h5p/new', { 'x-h5p-service-token': 'test-token' }).status, 401);
});

test('mit Token und Nutzer weiter, Nutzer gesetzt', () => {
  const r = call('/h5p/new', { 'x-h5p-service-token': 'test-token', 'x-user-id': '7', 'x-user-name': 'Frau A' });
  assert.equal(r.nextCalled, true);
  assert.equal(r.req.user.id, '7');
  assert.equal(r.req.user.name, 'Frau A');
});
