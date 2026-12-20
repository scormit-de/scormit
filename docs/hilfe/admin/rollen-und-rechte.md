---
titel: Rollen und Rechte
rolle: admin
routen: ["/admin/permissions", "/admin/bestaetigen"]
nur_superadmin: false
stand: 2026-12-01
---

Scormit kennt drei Rollen für Konten und drei Rollen je Kurs. Die Seite **Berechtigungen** (nur Superadmin) regelt zusätzlich, was API-Tokens je Rolle dürfen.

## Rollen der Konten

| | Lehrkraft | Admin | Superadmin |
|---|---|---|---|
| Kurse bauen, exportieren, an HTML-Share senden | ✓ | ✓ | ✓ |
| Profil, Konto-Sicherung, eigene API-Tokens | ✓ | ✓ | ✓ |
| Hilfe für Lehrkräfte | ✓ | ✓ | ✓ |
| Hilfe für die Administration | – | ✓ | ✓ |
| Benutzer einladen, sperren, Passwort- und 2FA-Reset | – | ✓ | ✓ |
| Einladungscodes, HTML-Share-Konten, Audit-Log | – | ✓ | ✓ |
| Einstellungen, Berechtigungen, H5P-Inhaltstypen | – | – | ✓ |
| Nutzungsbedingungen, Wartung & Banner | – | – | ✓ |
| Superadmins anlegen oder ändern | – | – | ✓ |

Admins sehen oben das Menü **Admin**; die unteren fünf Einträge darin sieht nur der Superadmin. Es gibt immer mindestens einen aktiven Superadmin; das letzte Superadmin-Konto lässt sich weder herabstufen noch löschen.

**Kurse anderer** sieht auch ein Admin nicht automatisch: Den Zugriff auf einen Kurs regeln allein die Kursrollen.

## Rollen je Kurs

| Kursrolle | Darf |
|---|---|
| **Besitzer:in** | alles im Kurs, auch Mitglieder verwalten |
| **Mitautor:in** | Inhalte und Einstellungen ändern, Versionen, Export |
| **Ansehen** | nur lesen, Vorschau, Kurs prüfen |

Wer einen Kurs anlegt, besitzt ihn. Jeder Kurs braucht mindestens eine Besitzer:in. Details für Lehrkräfte stehen in deren Hilfe unter „Mitarbeit“.

## Zwei-Faktor-Anmeldung für den Admin-Bereich

Die Zwei-Faktor-Anmeldung (2FA) verlangt beim Betreten des Admin-Bereichs zusätzlich einen sechsstelligen Code aus einer Authenticator-App auf dem Handy (z. B. Aegis, 2FAS, Google oder Microsoft Authenticator). Ob sie aus, freiwillig oder Pflicht ist, stellt der Superadmin unter [Konfiguration](konfiguration.md) ein.

**Einrichten** (jede:r Admin selbst):

1. **Profil** → Karte **Zwei-Faktor-Anmeldung** → Passwort zur Bestätigung eingeben → **Einrichten**.
2. In der Authenticator-App den QR-Code scannen (oder den **Schlüssel zum Abtippen** eingeben).
3. Den **Code aus der App** eintragen und **Bestätigen**.
4. Die zehn **Wiederherstellungscodes** herunterladen oder kopieren und getrennt vom Handy aufbewahren. Sie werden nur jetzt angezeigt; jeder gilt einmal.

Beim nächsten Klick in den Admin-Bereich erscheint **Admin-Bereich bestätigen**: Code eingeben, fertig. Die Bestätigung gilt so lange, wie unter Konfiguration eingestellt, und verlängert sich, solange du dort arbeitest. Nach fünf falschen Codes ist 15 Minuten Pause.

**Handy verloren?** Mit einem Wiederherstellungscode anmelden (**Wiederherstellungscode verwenden**) und im Profil neu einrichten. Ohne Codes setzt ein anderer Admin die 2FA in der [Benutzerverwaltung](benutzer.md) zurück.

## Berechtigungen für API-Tokens (Superadmin)

Unter Admin → **Berechtigungen** legst du fest, welche Rolle welche **Scopes** nutzen darf. Ein Scope ist ein einzelnes Recht für API-Tokens und KI-Assistenten, z. B. „Kurse exportieren“.

![Seite „Berechtigungen“ mit Tabelle aus Scopes und den Spalten admin, superadmin und teacher](../bilder/admin/rollen-und-rechte-1.png)

| Scope | Bedeutung | Vorgabe |
|---|---|---|
| `courses:read` | Kurse auflisten & lesen | alle Rollen |
| `courses:write` | Kurse, Lektionen, Blöcke anlegen und ändern | alle Rollen |
| `courses:export` | Kurse exportieren (SCORM, Offline-HTML) | alle Rollen |
| `media:write` | Bilder und Medien hochladen | alle Rollen |
| `backups:write` | Konto-Sicherung: Stand lesen, anfordern, Automatik | alle Rollen |
| `audit:read` | Audit-Log einsehen | Admin, Superadmin |
| `users:admin` | Nutzerverwaltung (Einladen, Sperren, Rollen) | Admin, Superadmin |
| `settings:admin` | Systemeinstellungen ändern | nur Superadmin |

- Die Spalte **superadmin** ist gesperrt: Der Superadmin behält immer alle Scopes. `settings:admin` gibt es nur für ihn, Scopes mit „admin only“ nie für Lehrkräfte.
- Häkchen setzen oder entfernen wirkt sofort, auch für Tokens, die schon ausgegeben sind. Betrifft ein Entzug aktive Tokens, fragt Scormit vorher nach.
- Scopes mit „admin only“ gibt es nur für Admin-Rollen. Tokens mit solchen Scopes verlangen eine eingerichtete 2FA und gelten höchstens 30 Tage. Über KI-Assistenten (MCP) sind sie nie nutzbar.
- Jede Änderung steht im [Audit-Log](audit-log.md) (`permission.changed`).
