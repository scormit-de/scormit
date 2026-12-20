---
titel: Profil und Anmeldung
rolle: lehrkraefte
routen: ["/profil", "/", "/anmelden", "/auth/invite/{token}", "/auth/reset/{token}", "/auth/join", "/auth/join/{code}"]
stand: 2026-11-20
---

Im **Profil** (oben rechts auf deinen Namen → **Profil**) verwaltest du dein Konto: Name, Passwort, IServ, die Verbindung zu HTML-Share, deine [Sicherung](sicherung.md) und die Darstellung.

![Profilseite mit den Karten Stammdaten, Passwort wechseln und HTML-Share](../bilder/lehrkraefte/profil-1.png)

## Anmelden

- **Mit IServ anmelden** – wenn deine Schule das eingerichtet hat, ist das der einfachste Weg. Beim ersten Mal fragt IServ nach deiner Zustimmung. Manche Schulen schalten die Anmeldung mit E-Mail und Passwort für Lehrkräfte ab; dann meldet Scormit „Lehrkräfte melden sich hier mit IServ an.“
- **E-Mail und Passwort** – wenn dir der Admin eine Einladung geschickt hat. Im Link der Einladung legst du dein Passwort fest (mindestens 10 Zeichen) und bist danach direkt angemeldet. Die Einladung gilt in der Regel 7 Tage.
- **Einladungscode** – auf manchen Instanzen, etwa bei Fortbildungen, legst du dir mit **Ich habe einen Einladungscode** selbst ein Konto an. E-Mail und Passwort sind dabei freiwillig; ohne sie kommst du aber nach dem Abmelden oder in einem anderen Browser nicht wieder in dein Konto. Im Profil kannst du sie unter **Zugangsdaten nachtragen** jederzeit ergänzen.

Beim ersten Anmelden und nach Änderungen bestätigst du die **Nutzungsbedingungen**. Ohne Zustimmung lässt sich Scormit nicht nutzen.

Eine Anmeldung gilt 72 Stunden; danach meldest du dich neu an. Konten ohne E-Mail und Passwort bleiben bis zu 30 Tage nach der letzten Nutzung angemeldet.

## Stammdaten und Passwort

- **Vorname** und **Nachname** änderst du selbst (**Speichern**). Die **E-Mail** ist dein Anmeldename; ändern kann sie nur der Admin.
- **Passwort wechseln**: aktuelles Passwort, zweimal das neue (mindestens 10 Zeichen), **Speichern**.
- **Passwort vergessen?** Frag den Admin. Er schickt dir einen Link zum Zurücksetzen.

## IServ-Konto verknüpfen

Hast du schon ein Konto mit E-Mail und Passwort, verbindest du es unter **IServ-Konto** mit **Mit IServ verknüpfen**. Danach genügt der IServ-Knopf auf der Anmeldeseite; dein Passwort bleibt daneben gültig. **Verknüpfung lösen** macht das rückgängig.

## HTML-Share-Verbindung

Die Karte **HTML-Share** zeigt, ob du Kurse direkt aus dem Export an HTML-Share senden kannst (siehe [Export und HTML-Share](export.md)):

- **Verbunden mit dem HTML-Share-Konto …** – alles bereit.
- **Die Verbindung wartet auf die Freigabe durch den HTML-Share-Admin.** – der Admin hat die Verbindung vorgeschlagen, in HTML-Share fehlt noch die Freigabe.
- **Nicht verbunden.** – Die Verbindung richtet der Admin ein; frag ihn danach.

Mit **Verbindung trennen** beendest du sie selbst. Deine Seiten in HTML-Share bleiben dort erhalten.

## Darstellung

**Hell** oder **Dunkel** – gilt für dein Konto auf allen Geräten. Schnell umschalten geht auch mit dem Knopf mit dem halben Kreis oben rechts.

## Zwei-Faktor-Anmeldung

Für Lehrkräfte gibt es keine Zwei-Faktor-Anmeldung; sie schützt nur den Admin-Bereich. Wer API-Tokens mit Admin-Rechten anlegen will, braucht sie – das betrifft aber nur Admins.
