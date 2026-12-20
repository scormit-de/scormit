# ADR 0004 — MCP als Endpunkt im Backend statt eigenem Server

Datum: 2026-11-07
Status: **angenommen** (2026-11-07, F1: Pfad in der Scormit-App; Scormit bleibt völlig eigenständig)

## Kontext

Der erste Entwurf plante einen eigenen MCP-Server mit dem offiziellen SDK, der ausschließlich die REST-API mit einem API-Schlüssel anspricht.

HTML-Share hat am 2026-11-05 dieselbe Frage entschieden (dort ADR 0007): eigener kleiner JSON-RPC-Handler in FastAPI unter `POST /api/v1/mcp`, beide Protokoll-Ären (2026-07-28 und 2025-11-25 ff.), Bearer-`sk_`-Token **und** OAuth 2.1 für claude.ai- und ChatGPT-Connectors. Das läuft.

Ein getrennter MCP-Server hätte zwei Nachteile:

- Für claude.ai-Connectors braucht er OAuth 2.1. Den Authorization Server müsste er entweder selbst sein (zweite Anmeldung) oder an `app` delegieren – dann steckt die Logik doch im Backend.
- Er wäre ein vierter Laufzeit-Dienst mit eigenem Port oder eigenem Proxy-Pfad.

## Entscheidung

- MCP läuft **in `app`** unter `POST /api/v1/mcp`. Router und OAuth aus HTML-Share werden übernommen (`app/routers/mcp.py`, `app/routers/oauth.py`, `app/services/oauth.py`).
- Die Werkzeuge rufen **dieselben Service-Funktionen** wie die REST-Router auf. „UI und API können dasselbe“ gilt damit auch für MCP, ohne dass HTTP im Kreis läuft.
- Jedes Werkzeug prüft den Scope seines REST-Gegenstücks; kein eigener Scope `mcp:*`. Schalter `mcp_enabled` (Standard aus).
- Werkzeugliste und Grenzen: [../mcp-werkzeuge.md](../mcp-werkzeuge.md). H5P-Inhalte erzeugen gehört zur selben Stufe (F11).
- Admin-Werkzeuge gibt es über MCP nicht (F4).

## Alternativen

| Alternative | Verworfen weil |
|---|---|
| Eigener Container mit offiziellem SDK (erster Entwurf) | OAuth-Frage (siehe oben), vierter Dienst; HTML-Share hat den Weg geprüft und verworfen |
| Offizielles Python-SDK im Backend | async gegen synchronen DB-Zugriff, eigene Auth-Hooks neben `require_scope`; Wechsel bleibt möglich, er tauscht nur den Router |

## Folgen

- Kein Dienst `mcp` im Compose.
- Spec-Änderungen des MCP ziehen wir nach – in HTML-Share und hier. Das spricht dafür, den Router später in ein gemeinsames Paket zu ziehen (F2: jetzt kopieren, später teilen).
