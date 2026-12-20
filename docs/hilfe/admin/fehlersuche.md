---
titel: Fehlersuche
rolle: admin
routen: []
nur_superadmin: false
stand: 2026-11-20
---

Wenn etwas nicht klappt, sieh zuerst hier nach. Die Befehle laufen auf dem Server im Ordner der Instanz (z. B. `/opt/scormit`).

## Erste Hilfe auf dem Server

```sh
curl -fsS http://127.0.0.1:8000/healthz
```

Fragt die App direkt auf dem Server ab (Port aus der `.env`). Antwortet sie mit `{"status":"ok", …}`, läuft Scormit; das Problem liegt dann eher beim Reverse Proxy, beim DNS-Eintrag oder beim Zertifikat.

```sh
docker compose -p scormit --env-file .env ps
```

Zeigt die drei Container `app`, `h5p` und `db` und ob sie laufen („healthy“). `scormit` ist der Projektname aus der `.env` (`COMPOSE_PROJECT_NAME`).

```sh
docker compose -p scormit --env-file .env logs --tail 100 app
```

Zeigt die letzten 100 Zeilen aus dem Protokoll der App. Fehler erkennst du an „ERROR“ oder „Traceback“. Statt `app` geht auch `h5p` oder `db`.

## Wenn … dann prüfe …

| Wenn … | dann prüfe … |
|---|---|
| die Seite gar nicht lädt | `healthz` auf dem Server (oben). Läuft die App, liegt es am Reverse Proxy, am DNS-Eintrag oder am Zertifikat. |
| nach einem Update nichts geht | die letzte Zeile von `deploy.sh`. Bei „zurückgerollt“ läuft wieder der alte Stand; sonst siehe [Backup und Update](backup-und-update.md). |
| Einladungen nicht ankommen | Konfiguration → SMTP → **Test senden**. Kommt nichts an: Spam-Ordner, Absenderadresse, Port und Verschlüsselung. Notfalls den Link in der Benutzerverwaltung kopieren und selbst weitergeben. |
| der IServ-Knopf fehlt | Konfiguration → IServ: alles ausgefüllt und **Anmeldung über IServ einschalten** an? **Verbindung prüfen** nennt, was fehlt. |
| IServ „nicht als Lehrkraft gekennzeichnet“ meldet | ob die IServ-Gruppe oder -Rolle eines der **Kennzeichen für Lehrkräfte** enthält. |
| IServ meldet, es gebe noch kein Konto | ob **Lehrkräfte ohne Konto automatisch anlegen** an ist – oder die Lehrkraft meldet sich einmal mit E-Mail und Passwort an und verknüpft im Profil. |
| große Videos oder Sicherungen beim Hochladen abbrechen | `client_max_body_size` im Reverse Proxy und die Grenzen unter Konfiguration → **Funktionen**. Beide müssen zusammenpassen. |
| „H5P-Inhalt anlegen“ fehlt | Konfiguration → **H5P-Block** an? `H5P_SERVICE_TOKEN` in der `.env`? Container `h5p` läuft? Typen installiert? |
| der H5P-Hub „nicht erreichbar“ ist | ob der Server `api.h5p.org` erreicht (Firewall, Proxy). |
| „Speichern fehlgeschlagen“ im H5P-Editor | ob der Typ freigegeben **und** installiert ist ([H5P-Inhaltstypen](h5p-inhaltstypen.md)). |
| Videos lange „Wartet aufs Umwandeln …“ zeigen | das Protokoll der App. Es wird immer nur ein Video gleichzeitig umgewandelt; lange Videos dauern. |
| „An HTML-Share senden“ fehlt | Konfiguration → HTML-Share → **Verbindung prüfen**, und unter [HTML-Share-Konten](html-share-konten.md), ob das Konto „verbunden“ ist. |
| der Git-Spiegel „fehlgeschlagen“ meldet | Adresse und Token des Remotes und ob das Token Schreibrechte hat. |
| sich ein Admin mit der 2FA ausgesperrt hat | Ein anderer Admin wählt in der Benutzerverwaltung **2FA zurücksetzen**. |
| nach einer Wiederherstellung Mail, IServ oder HTML-Share nicht mehr gehen | ob `ENCRYPTION_KEY` in der `.env` derselbe wie beim Sichern ist. Sonst die Geheimnisse unter Konfiguration neu eintragen. |

## Superadmin kommt nicht mehr hinein

Superadmin-Konten kann nur ein Superadmin ändern. Leg deshalb früh einen **zweiten Superadmin** als Vertretung an. Gibt es keinen, hilft nur der Weg über den Server; bitte dafür die Person, die Scormit technisch betreut.

## Einen Fehler melden

Notier Version und Commit (Admin → **Wartung & Banner**), was du getan hast, was passiert ist, und die passenden Zeilen aus dem Protokoll. Entferne darin E-Mail-Adressen und Namen, bevor du sie weitergibst.
