# Rechte von API-Tokens (Scopes)

Alles, was die Oberfläche kann, geht auch über die REST-API
(`api/openapi.yaml`, in jeder Instanz unter `/docs`). Programme und
KI-Assistenten melden sich mit einem Token an (`Authorization: Bearer sk_…`).
Ein Token legt jede Person selbst an: **Profil → API-Tokens**.

## Die Rechte

| Scope | Erlaubt | Wer ihn vergeben kann |
|---|---|---|
| `courses:read` | Kurse auflisten und lesen | Lehrkraft, Admin, Superadmin |
| `courses:write` | Kurse, Lektionen und Blöcke anlegen und ändern | Lehrkraft, Admin, Superadmin |
| `courses:export` | Kurse exportieren (SCORM, Offline-HTML) | Lehrkraft, Admin, Superadmin |
| `media:write` | Bilder und Medien hochladen | Lehrkraft, Admin, Superadmin |
| `backups:write` | Konto-Sicherung: Stand lesen, anfordern, Automatik | Lehrkraft, Admin, Superadmin |
| `audit:read` | Audit-Log einsehen | Admin, Superadmin |
| `users:admin` | Nutzerverwaltung (Einladen, Sperren, Rollen) | Admin, Superadmin |
| `settings:admin` | Systemeinstellungen ändern | nur Superadmin |

Die Tabelle zeigt die Vorgabe. Welche Rolle welchen Scope nutzen darf, stellt
der Superadmin unter **Admin → Rechte** ein. Die Quelle im Code ist
`app/services/scopes.py`; ein Test hält diese Seite damit gleich.

## Regeln

- **Nie mehr als die Rolle.** Ein Token darf höchstens, was die Person selbst
  darf. Wirksam ist die Schnittmenge aus den Scopes des Tokens und den Rechten
  der Rolle, bei jeder Anfrage neu berechnet. Verliert die Rolle ein Recht,
  verliert es auch jedes schon ausgegebene Token.
- **Nur eigene Kurse.** Ein Token sieht dieselben Kurse wie die Person: eigene
  und solche, bei denen sie mitarbeitet oder mitliest.
- **Admin-Scopes** (`audit:read`, `users:admin`, `settings:admin`) gibt es nur
  für Konten mit Zwei-Faktor-Anmeldung, und solche Tokens gelten höchstens
  30 Tage (Vorgabe; der Superadmin kann die Grenze ändern).
- **Über MCP gibt es keine Admin-Rechte.** Der MCP-Endpunkt (`/api/v1/mcp`)
  bietet nur Werkzeuge für Kurse, Medien, Export und die eigene Sicherung
  (`docs/mcp-werkzeuge.md`).
- **Manches geht nur im Browser:** Passwort und Zwei-Faktor-Anmeldung ändern,
  Tokens verwalten, eine Sicherung herunterladen oder einspielen, die
  Rechte-Matrix ändern, ein Update der Instanz starten (Admin → Updates,
  nur Superadmin mit frischem Code).
- Ein Token wird nur einmal angezeigt. Gespeichert ist ein Hash; ein
  verlorenes Token lässt sich nicht wiederherstellen, nur widerrufen und neu
  anlegen.
- Jede Nutzung steht mit Zeitpunkt am Token; Anlegen, Widerrufen und Ablaufen
  stehen im Audit-Log.

## Beispiel

```sh
curl -H "Authorization: Bearer sk_DEIN_TOKEN" https://scormit.example.org/api/v1/courses
```

Antworten haben immer dieselbe Form: bei Erfolg `{"data": …, "meta": …}`, bei
einem Fehler `{"error": {"code": …, "message": …, "field": …}}`.
