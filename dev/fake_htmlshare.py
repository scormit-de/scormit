"""Nachgebaute HTML-Share-Gegenstelle für Handtests (Partner-API, ADR 0006).

Nur für Wegwerf-Stapel: ein kleiner HTTP-Dienst ohne Abhängigkeiten, der sich wie
``/api/v1/partner`` von HTML-Share verhält – derselbe Vertrag wie der Nachbau in
``app/tests/test_stufe6.py`` (dort als httpx-Transport). Nichts wird gespeichert
außer Zählern im Speicher; hochgeladene Pakete werden nur geprüft („ist ein ZIP mit
imsmanifest.xml“) und verworfen.

Start (im Netz des Stapels, z. B. im App-Image, das Python schon hat):

    docker run -d --name <projekt>-fake --network <projekt>_internal \\
        -e FAKE_PARTNER_KEY=<schlüssel> <app-image> python -c "$(cat dev/fake_htmlshare.py)"

In Scormit dann ``htmlshare_url=http://<projekt>-fake:9000`` und denselben Schlüssel
eintragen. Eine vorgeschlagene Verbindung bestätigt der Test selbst – so wie es die
Lehrkraft in HTML-Share täte:

    POST /_test/confirm   {"email": "…"}      → Verbindung „confirmed“
    GET  /_test/state                          → Seiten, Versionen, Verbindungen (ohne Inhalte)

Kein Ersatz für den Test gegen ein echtes HTML-Share.
"""
from __future__ import annotations

import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = os.environ.get("FAKE_PARTNER_KEY", "")
PORT = int(os.environ.get("FAKE_PORT", "9000"))
MAX_MB = int(os.environ.get("FAKE_MAX_MB", "200"))
ACTIONS = ["scorm:create", "scorm:update"]

links: dict[str, dict] = {}
pages: dict[int, dict] = {}


class Handler(BaseHTTPRequestHandler):
    server_version = "FakeHtmlShare/1"

    def log_message(self, fmt, *args):  # nur Methode, Pfad, Status – nie Kopfzeilen oder Inhalte
        print(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}", flush=True)

    def _send(self, status: int, payload: dict | None = None) -> None:
        body = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(status)
        if body:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ok(self, status: int, data: dict) -> None:
        self._send(status, {"data": data})

    def _err(self, status: int, code: str, message: str = "x") -> None:
        self._send(status, {"error": {"code": code, "message": message}})

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _handle(self) -> None:
        path = self.path.split("?")[0]
        if path == "/_test/confirm" and self.command == "POST":
            email = json.loads(self._body() or b"{}").get("email")
            hit = [link for link in links.values() if link["email"] == email and link["status"] == "pending"]
            for link in hit:
                link["status"] = "confirmed"
            return self._ok(200, {"confirmed": len(hit)})
        if path == "/_test/state":
            return self._ok(200, {"links": [{"status": link["status"]} for link in links.values()],
                                  "pages": [{"page_id": pid, **{k: v for k, v in p.items() if k != "ref"}}
                                            for pid, p in pages.items()]})
        if not path.startswith("/api/v1/partner"):
            return self._err(404, "NOT_FOUND")
        path = path.removeprefix("/api/v1/partner")
        if not KEY or self.headers.get("Authorization") != f"Bearer {KEY}":
            return self._err(401, "PARTNER_KEY_INVALID")
        if path == "/whoami":
            return self._ok(200, {"name": "Scormit Handtest", "key_prefix": KEY[:16],
                                  "expires_at": "2099-01-01T00:00:00+00:00", "actions": ACTIONS, "scorm_enabled": True})
        if path == "/links" and self.command == "POST":
            email = json.loads(self._body())["email"]
            for ref, link in links.items():
                if link["email"] == email and link["status"] == "pending":
                    return self._ok(202, {"ref": ref, "status": "pending"})
            ref = f"ref{len(links) + 1:04d}abcdef"
            links[ref] = {"email": email, "status": "pending"}
            return self._ok(202, {"ref": ref, "status": "pending"})
        m = re.match(r"^/links/(\w+)$", path)
        if m:
            link = links.get(m.group(1))
            if link is None:
                return self._err(404, "NOT_FOUND")
            if self.command == "DELETE":
                link["status"] = "disconnected"
                return self._send(204)
            return self._ok(200, {"ref": m.group(1), "status": link["status"]})
        # Ab hier: personenbezogen
        ref = self.headers.get("X-Partner-User")
        if not ref:
            return self._err(400, "PARTNER_USER_MISSING")
        link = links.get(ref)
        if link is None:
            return self._err(403, "PARTNER_LINK_INVALID")
        if link["status"] == "pending":
            return self._err(403, "PARTNER_LINK_PENDING")
        if link["status"] != "confirmed":
            return self._err(403, "PARTNER_LINK_DISCONNECTED")
        if path == "/limits":
            return self._ok(200, {"scorm_enabled": True, "scorm_max_upload_mb": MAX_MB, "max_upload_mb": 100,
                                  "quota_mb": 500, "used_mb": 0, "free_mb": 500, "actions": ACTIONS})
        body = self._body()
        if b"imsmanifest.xml" not in body or b"PK\x03\x04" not in body:
            return self._err(422, "SCORM_INVALID", "Kein SCORM-Paket.")
        if path == "/pages" and self.command == "POST":
            page_id = len(pages) + 1
            found = re.search(rb'name="title"\r\n\r\n([^\r]*)', body)
            title = found.group(1).decode() if found else "Kurs"
            pages[page_id] = {"ref": ref, "versions": 1, "title": title, "public": False, "bytes": len(body)}
            return self._ok(201, {"page_id": page_id, "version": 1, "title": title, "kind": "scorm", "sco_count": 1,
                                  "size_bytes": len(body), "manage_url": "https://share.invalid/dashboard"})
        m = re.match(r"^/pages/(\d+)/versions$", path)
        if m and self.command == "POST":
            page = pages.get(int(m.group(1)))
            if page is None or page["ref"] != ref:
                return self._err(404, "NOT_FOUND", "Seite nicht gefunden.")
            page["versions"] += 1
            page["bytes"] = len(body)
            return self._ok(201, {"page_id": int(m.group(1)), "version": page["versions"], "sco_count": 1,
                                  "size_bytes": len(body)})
        return self._err(404, "NOT_FOUND")

    do_GET = do_POST = do_DELETE = _handle


if __name__ == "__main__":
    if not KEY:
        raise SystemExit("FAKE_PARTNER_KEY fehlt")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
