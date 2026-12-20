---
titel: Benutzer verwalten
rolle: admin
routen: ["/admin/users"]
nur_superadmin: false
stand: 2026-11-20
---

Unter Admin → **Benutzer** lädst du Lehrkräfte ein und verwaltest alle Konten der Instanz.

![Seite „Benutzer“ mit Filterauswahl, Knopf „Einladen“ und Tabelle mit erfundenen Konten](../bilder/admin/benutzer-1.png)

## Die Liste

Oben rechts filterst du über die Auswahl nach **Alle**, **Aktiv**, **Inaktiv**, **Einladung offen**, **Ohne Zugangsdaten** und **Gelöscht**. Die Spalte **Status** zeigt Kennzeichen wie „aktiv“, „Einladung offen“, „ohne Zugangsdaten“ (Konto über Einladungscode ohne E-Mail), „IServ“ (mit IServ verknüpft) oder „2FA“.

Auch auf dem Handy erreichst du die Benutzerverwaltung über das Menü (☰) → **Admin**:

![Benutzerverwaltung auf dem Handy mit Filtern und Kontenliste](../bilder/admin/benutzer-mobil-1.png)

## Lehrkraft einladen

1. **Einladen** antippen.
2. **Vorname**, **Nachname**, **E-Mail** eintragen.
3. **Rolle** wählen: **Lehrkraft**, **Admin (Nutzerverwaltung)** oder – nur als Superadmin – **Superadmin (alles)**.
4. **Einladung senden**.

Die Person bekommt eine Mail mit einem Link, legt dort ihr Passwort fest und ist danach angemeldet. Der Link gilt standardmäßig 7 Tage (einstellbar unter [Konfiguration](konfiguration.md)). Ist kein Mailversand eingerichtet oder schlägt er fehl, zeigt Scormit den Link zum Kopieren an – gib ihn auf sicherem Weg weiter.

![Fenster „Lehrkraft einladen“ mit Vorname, Nachname, E-Mail und Rolle](../bilder/admin/benutzer-2.png)

Mit IServ geht es auch ohne Einladung: Ist „Lehrkräfte ohne Konto automatisch anlegen“ eingeschaltet, entsteht das Konto beim ersten Anmelden.

## Aktionen je Konto

Das Menü **…** in jeder Zeile:

| Aktion | Was passiert |
|---|---|
| **Bearbeiten** | Name, E-Mail (Anmeldename) und Rolle ändern |
| **Rolle wechseln** | schaltet zwischen Lehrkraft und Admin um |
| **Deaktivieren** / **Aktivieren** | Gesperrte Konten können sich nicht anmelden; ihre Kurse bleiben. Das eigene Konto lässt sich nicht sperren. |
| **Passwort-Reset** | schickt einen Link zum Zurücksetzen. Bei Konten ohne E-Mail heißt der Eintrag **Anmelde-Link erzeugen**: Scormit zeigt Link und QR-Code, damit die Person wieder hineinkommt und Zugangsdaten festlegt. |
| **Einladung erneut** | bei offener Einladung |
| **2FA Pflicht** / **2FA Pflicht aufheben** | nur bei Admin-Konten |
| **2FA zurücksetzen** | wenn jemand sein Handy verloren hat; die Person richtet die 2FA danach neu ein |
| **IServ-Verknüpfung lösen** | nur bei Konten mit IServ: Die Anmeldung läuft danach wieder über E-Mail und Passwort. Konten ohne Passwort lassen sich nicht lösen – schick zuerst einen Passwort-Reset. |
| **Löschen** | Das Konto wird sofort unbrauchbar und nach 30 Tagen endgültig gelöscht, samt Sitzungen, Tokens und Kursmitgliedschaften. Das lässt sich nicht zurücknehmen. |

> **Vor dem Löschen:** Kurse, an denen sonst niemand mitarbeitet, sind danach für niemanden mehr erreichbar. Was weiterleben soll, gibt die Person vorher unter „Mitarbeit“ an eine Kollegin ab (Rolle Besitzer:in), oder sie lädt eine Sicherung herunter. Wer nur pausiert, wird besser **deaktiviert**.

## Schutzregeln

- Admins können Superadmin-Konten nicht ändern und niemanden zum Superadmin machen.
- Es bleibt immer mindestens ein aktiver Superadmin.
- Jede E-Mail-Adresse gibt es nur einmal („E-Mail bereits vergeben.“).
- Alle Aktionen stehen im [Audit-Log](audit-log.md).
