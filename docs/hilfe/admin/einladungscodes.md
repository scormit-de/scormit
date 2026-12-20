---
titel: Einladungscodes
rolle: admin
routen: ["/admin/einladungen", "/admin/einladungen/{invite_id}/druck"]
nur_superadmin: false
stand: 2026-11-20
---

Mit Einladungscodes legen sich Personen selbst ein Konto an – ohne dass du jedes einzeln einlädst. Das passt für Fortbildungen oder eine Instanz zum Ausprobieren. Für die Schulinstanz mit IServ brauchst du das meist nicht.

Die Codes funktionieren nur, wenn der Superadmin unter [Konfiguration](konfiguration.md) → **Registrierung & Rechtliches** die **Selbstregistrierung per Einladungscode** erlaubt hat. Sonst ist **Neue Einladung** gesperrt.

## Zwei Arten

- **Stapel**: mehrere Codes, jeder legt genau ein Konto an. Als Druckbogen zum Ausschneiden und Verteilen.
- **Kontingent-Code**: ein Code für mehrere Personen, z. B. fürs Beamerbild in einer Fortbildung. Gilt höchstens 30 Tage.

## Neue Einladung anlegen

1. **Neue Einladung**.
2. **Stapel** oder **Kontingent-Code** wählen.
3. **Bezeichnung**, z. B. „Fortbildung Lernmodule 12.11.“.
4. **Anzahl Codes** (Stapel, 1–100) bzw. **Max. Registrierungen** (Kontingent, 1–200).
5. **Gültig bis**: beim Stapel optional (leer = unbegrenzt), beim Kontingent Pflicht.
6. **Anlegen** – der Druckbogen bzw. das Beamerbild öffnet sich in einem neuen Tab. **Drucken** oder am Beamer zeigen.

![Seite „Einladungscodes“ mit einem Stapel und einem Kontingent-Code samt Nutzung, Gültigkeit und Status](../bilder/admin/einladungscodes-1.png)

## Was die Teilnehmenden tun

1. QR-Code scannen oder die Adresse `…/auth/join` öffnen und den Code eintippen.
2. **Vorname** und **Nachname** eintragen. E-Mail und Passwort sind freiwillig.
3. Nutzungsbedingungen bestätigen, **Konto anlegen und loslegen**.

> **Ohne E-Mail und Passwort** bleibt das Konto nur in diesem Browser angemeldet, bis zu 30 Tage nach der letzten Nutzung. Weise in der Fortbildung darauf hin, die Zugangsdaten im Profil nachzutragen. Wer sich ausgesperrt hat, bekommt von dir über die [Benutzerverwaltung](benutzer.md) einen **Anmelde-Link** (Filter „Ohne Zugangsdaten“).

## Überblick und Zurückziehen

Die Tabelle zeigt je Einladung, wie viele Codes **genutzt** sind und ob sie noch **gültig**, **abgelaufen**, **aufgebraucht** oder **zurückgezogen** ist. Ein Klick auf die Bezeichnung zeigt die einzelnen Codes mit **Link kopieren** und die **Registrierten Konten**.

Zurückziehen macht alle Codes der Einladung (oder einen einzelnen Code) sofort ungültig. Konten, die schon angelegt sind, bleiben bestehen.
