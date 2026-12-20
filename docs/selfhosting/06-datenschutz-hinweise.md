# Hinweise zum Datenschutz

> Das ist **keine Rechtsberatung**. Die Seite nennt, was ein Betreiber klären
> muss, und was Scormit speichert. Entscheiden müssen die Verantwortlichen vor
> Ort, beraten von der oder dem Datenschutzbeauftragten der Schule.

## Keine Daten über Lernende

**Scormit speichert keine Daten über Schüler:innen.** Es gibt keine Konten für
Lernende, keine Klassenlisten, keine Ergebnisse und keine Freigabe-Links für
Klassen. Scormit ist nur das Werkzeug, mit dem Lehrkräfte Kurse bauen.

Daten über Lernende entstehen erst dort, wo ein exportierter Kurs abgespielt
wird: in einer Lernplattform oder in HTMLShare. Dafür gelten die Regeln und
die Datenschutzerklärung dieses Systems, nicht die von Scormit. Die
exportierten Pakete laden nichts von fremden Servern nach: Schriften,
Formelsatz und Player stecken im Paket.

Eine Ausnahme liegt in der Hand der Lehrkräfte: Was sie selbst in einen Kurs
schreiben oder hochladen, steht dort. Fotos oder Namen von Schüler:innen
gehören nicht in Kursmaterial. Das regelt ihr am besten in den
Nutzungsbedingungen der Instanz.

## Wer verantwortlich ist

Wer eine Instanz betreibt, ist für die Daten darin verantwortlich, im Sinn
der DSGVO meist die Schule oder der Schulträger. Das Projekt und seine
Entwickler sind es nicht: Sie sehen keine Daten der Instanz und betreiben
nichts für sie.

## Welche Daten über Lehrkräfte Scormit speichert

| Was | Wozu | Wo |
|---|---|---|
| Vor- und Nachname, E-Mail-Adresse, Rolle, Status des Kontos | Konto, Anmeldung, Einladungen | Datenbank |
| Passwort | Anmeldung; nur als Argon2id-Hash, nicht zurückrechenbar | Datenbank |
| IServ-Kennung, Zeitpunkt der Verknüpfung und der letzten Anmeldung über IServ | Anmeldung über IServ | Datenbank |
| Zwei-Faktor-Geheimnis | Schutz des Admin-Bereichs; verschlüsselt, Wiederherstellungscodes nur als Hash | Datenbank |
| Sitzungen: Browser-Kennung, IP-Adresse nur als Hash | angemeldet bleiben | Datenbank |
| Zustimmung zu den Nutzungsbedingungen (Zeit, Version) | Nachweis | Datenbank |
| Kurse, Versionen, Mitgliedschaften in Kursen; wer etwas angelegt oder hochgeladen hat | die eigentliche Arbeit | Datenbank, Git-Spiegel |
| Hochgeladene Bilder, Videos, Audios, H5P-Inhalte | Kursinhalte | Volumes `data` und `h5p-data` |
| API-Tokens und Verbindungen zu KI-Assistenten (Name, Zahl und Zeit der Nutzung) | Werkzeuge; Tokens nur als Hash | Datenbank |
| Verbindung zu HTMLShare: eine Kennung der Zuordnung und ihr Status | Kurse an HTMLShare senden | Datenbank |
| Audit-Log: wer, was, wann, IP-Adresse als Hash, Browser-Kennung, bei Fehlanmeldungen die eingegebene E-Mail-Adresse | Nachvollziehbarkeit, Sicherheit | Datenbank |
| Konto-Sicherungen der Lehrkräfte | auf Wunsch der Lehrkraft | Volume `data`, 1 bis 60 Tage (Vorgabe 7) |
| Sicherungen des Servers | Wiederherstellung | `BACKUP_DIR`, `BACKUP_KEEP_DAYS` Tage (Vorgabe 14); Volume `db-backups`, 30 Tage |

Bilder verlieren beim Hochladen versteckte Angaben wie Aufnahmeort und
Kameramodell (EXIF). Die Protokolle der Container (`docker compose logs`)
enthalten die IP-Adressen der Aufrufe im Klartext; wie lange Docker sie
aufbewahrt, stellst du am Host ein.

Fristen, nach denen Scormit von selbst löscht, und die Wege für Auskunft und
Löschung stehen in der Hilfe
[`../hilfe/admin/datenschutz.md`](../hilfe/admin/datenschutz.md).

## Wohin Daten fließen

Scormit ruft von sich aus nur diese fremden Adressen auf:

| Wohin | Wann | Was |
|---|---|---|
| Mailserver | wenn Mailversand eingerichtet ist | Einladungen, Passwort-Links, Erinnerungen an die Konto-Sicherung |
| IServ | wenn die Anmeldung über IServ eingeschaltet ist | Scormit erhält Name, E-Mail-Adresse und Rollen oder Gruppen |
| HTMLShare | wenn angebunden und nur auf Wunsch | beim Vorschlagen einer Verbindung die E-Mail-Adresse des Kontos, beim Senden das Kurspaket |
| H5P-Hub (`api.h5p.org`) | wenn ein Superadmin Inhaltstypen ansieht oder installiert | keine Personendaten |
| Git-Server | wenn ein Remote für den Git-Spiegel eingetragen ist | alle Kursversionen |
| Anbieter eines KI-Assistenten | wenn MCP eingeschaltet ist und eine Lehrkraft selbst einen Assistenten verbindet | die Kursinhalte, an denen der Assistent arbeitet |

Beim Aufruf der Oberfläche lädt der Browser nichts von Dritten: Schriften,
Skripte und Icons liegen in der App selbst.

## Was vor dem Start zu klären ist

1. **Verzeichnis von Verarbeitungstätigkeiten:** Die Tabellen oben und die
   Hilfe [`../hilfe/admin/datenschutz.md`](../hilfe/admin/datenschutz.md)
   liefern die Angaben zur Software. Zweck, Rechtsgrundlage und Fristen legt
   die Schule fest.
2. **Vertrag zur Auftragsverarbeitung** mit jedem, der Daten im Auftrag
   verarbeitet: dem Anbieter des Servers, dem Speicher für die Sicherung außer
   Haus, dem Mailanbieter. Steht der Server im eigenen Haus, fällt der erste weg.
3. **Datenschutzbeauftragte:r** der Schule einbeziehen, bevor Lehrkräfte
   eingeladen werden: Rechtsgrundlage, Löschfristen, Information der
   Betroffenen, Nutzungsordnung. Auch der Personalrat kann zu beteiligen sein,
   weil das Audit-Log Handlungen von Beschäftigten festhält.
4. **Impressum und Datenschutzerklärung** der Instanz im Admin-Bereich
   eintragen (Admin → **Einstellungen**, Karte „Registrierung & Rechtliches“).
   Ohne Text gibt es keine Seite und keinen Link. Die Texte schreibt der
   Betreiber; das Projekt liefert keine fertigen.
5. **Nutzungsbedingungen** anpassen, denen Lehrkräfte vor der Arbeit zustimmen
   ([`../hilfe/admin/nutzungsbedingungen.md`](../hilfe/admin/nutzungsbedingungen.md)).
6. **Frist für das Audit-Log** setzen (Admin → **Einstellungen**, Karte
   „Audit-Log“). Die Vorgabe ist „nie löschen“.

Angaben für die Datenschutzerklärung, die nur der Betreiber kennt:

| Angabe | Wert |
|---|---|
| Verantwortliche Stelle | `<SCHULE ODER SCHULTRÄGER>` |
| Kontakt der oder des Datenschutzbeauftragten | `<DSB-KONTAKT>` |
| Anbieter des Servers und Standort | `<ANBIETER, LAND>` |
| Mailanbieter | `<ANBIETER>` |
| Speicher der Sicherung außer Haus | `<ANBIETER, LAND>` |

## Was die Software dazu beiträgt

- Passwörter als Argon2id-Hash, Geheimnisse in der Datenbank mit AES-256-GCM
  verschlüsselt (Schlüssel: `ENCRYPTION_KEY`), IP-Adressen in Sitzungen und
  Audit-Log nur als Hash.
- Löschfristen: Gelöschte Konten und Kurse verschwinden nach 30 Tagen
  endgültig, Exporte nach 7 Tagen, Konto-Sicherungen nach der eingestellten
  Frist.
- Funktionen, die Daten an andere schicken, sind aus, bis ein Admin sie
  einschaltet oder einrichtet: Mail, IServ, HTMLShare, Git-Remote, KI-Assistenten
  über MCP. Wer sie einschaltet, ergänzt die Datenschutzerklärung.
- Die Vorschau eines Kurses läuft abgeschottet von der Anmeldung: Code aus
  H5P-Inhalten kommt nicht an die Sitzung der Lehrkraft.

Denk daran, dass Sicherungen des Servers und der Git-Spiegel gelöschte Daten
noch eine Weile enthalten.

Die Liste ersetzt keine eigene Prüfung. Lücken und Fehler meldest du dem
Projekt wie in `SECURITY.md` beschrieben.
