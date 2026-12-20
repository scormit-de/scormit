---
titel: Häufige Fragen
rolle: admin
routen: []
nur_superadmin: false
stand: 2026-11-20
---

## Was ist der Unterschied zwischen Admin und Superadmin?

Admins verwalten Konten: einladen, sperren, Passwörter und Zwei-Faktor zurücksetzen, Einladungscodes, HTML-Share-Konten, Audit-Log. Superadmins dürfen zusätzlich alle Einstellungen der Instanz ändern. Siehe [Rollen und Rechte](rollen-und-rechte.md).

## Kann ich als Admin in die Kurse der Lehrkräfte schauen?

Nein, nicht automatisch. Auf einen Kurs hat nur Zugriff, wen die Besitzer:in unter „Mitarbeit“ dazuholt. Das gilt auch für Admins.

## Eine Lehrkraft hat ihr Passwort vergessen.

Benutzerverwaltung → **…** → **Passwort-Reset**. Ohne Mailversand zeigt Scormit den Link zum Kopieren. Siehe [Benutzer verwalten](benutzer.md).

## Eine Lehrkraft verlässt die Schule.

Erst klären, wer ihre Kurse übernimmt: Die Lehrkraft macht unter „Mitarbeit“ eine Kollegin zur Besitzer:in oder lädt eine Sicherung herunter. Danach das Konto **deaktivieren** oder **löschen**. Gelöschte Konten verschwinden nach 30 Tagen endgültig.

## Brauchen wir IServ?

Nein. Ohne IServ lädst du Lehrkräfte per Mail ein. Mit IServ melden sie sich mit dem Schulkonto an und brauchen kein zweites Passwort. Siehe [Konfiguration](konfiguration.md).

## Wie kommen die Kurse zu den Schüler:innen?

Über HTML-Share. Damit Lehrkräfte direkt senden können, braucht es die HTML-Share-Verbindung unter Konfiguration und je Konto eine freigegebene Zuordnung unter [HTML-Share-Konten](html-share-konten.md). Ohne Verbindung laden Lehrkräfte das ZIP herunter und in HTML-Share hoch.

## Speichert Scormit Schülerdaten?

Nein. Scormit hat keine Schülerkonten; Ergebnisse entstehen erst in HTML-Share. Siehe [Datenschutz](datenschutz.md).

## Wie groß dürfen Videos sein?

Standard sind 100 MB je Datei, einstellbar unter Konfiguration → **Funktionen**. Der Reverse Proxy muss mindestens so große Uploads erlauben. Mit **Umwandeln** werden Videos meist 3- bis 10-mal kleiner.

## Lehrkräfte wollen einen KI-Assistenten nutzen.

Unter Konfiguration → **API-Tokens** den **MCP-Endpunkt für KI-Assistenten** einschalten (API-Tokens müssen erlaubt sein). Kursinhalte gehen dann auf Wunsch der Lehrkraft an den KI-Anbieter; Admin-Rechte bekommt ein Assistent nie. Kläre das vorher mit der oder dem Datenschutzbeauftragten.

## Wie sichere ich die Instanz?

Mit `sh scripts/backup.sh`, am besten jede Nacht per cron. Die `.env` getrennt aufbewahren. Siehe [Backup und Update](backup-und-update.md).

## Wie kündige ich eine Wartung an?

Admin → **Wartung & Banner** → Text, Start und Ende eintragen. Siehe [Wartung und Banner](wartung.md).

## Wo finde ich die Version?

Admin → **Wartung & Banner** oder `https://<eure Adresse>/healthz`.
