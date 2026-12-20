---
titel: H5P-Inhaltstypen
rolle: admin
routen: ["/admin/h5p"]
nur_superadmin: true
stand: 2026-11-20
---

H5P-Inhalte (Drag and Drop, Lückentexte, interaktive Videos …) bestehen aus *Inhaltstypen*: kleinen Programmpaketen, die der H5P-Dienst von Scormit bereithält. Lehrkräfte können nur Typen nutzen, die **freigegeben** und **installiert** sind. So bestimmst du, welcher fremde Code in den Kursen läuft.

## Freigeben

Unter [Konfiguration](konfiguration.md) → **Funktionen** → **Freigegebene H5P-Typen** steht die Freigabeliste, ein Typ pro Zeile. Voreingestellt sind elf verbreitete Typen:

`H5P.MultiChoice`, `H5P.TrueFalse`, `H5P.Blanks`, `H5P.DragQuestion`, `H5P.DragText`, `H5P.MarkTheWords`, `H5P.InteractiveVideo`, `H5P.Accordion`, `H5P.Dialogcards`, `H5P.ImageHotspots`, `H5P.QuestionSet`

Entfernst du einen Typ von der Liste, können Lehrkräfte ihn nicht mehr neu anlegen, und „Kurs prüfen“ meldet vorhandene Inhalte dieses Typs als Fehler.

## Installieren und aktualisieren

Admin → **H5P-Inhaltstypen** zeigt alle freigegebenen Typen mit ihrem Stand:

![Seite „H5P-Inhaltstypen“ mit freigegebenen Typen, installierten Versionen und den Knöpfen Installieren und Aktuell](../bilder/admin/h5p-inhaltstypen-1.png)

- **Installieren** lädt den Typ samt allem, was er braucht, aus dem offiziellen H5P-Hub (`api.h5p.org`). Danach steht dort „… ist installiert.“
- **Aktualisieren** erscheint, wenn es eine neuere Fassung gibt („neu: …“). Vorhandene Inhalte laufen weiter.
- **Aktuell** heißt: nichts zu tun.

Steht oben „Der H5P-Hub ist gerade nicht erreichbar.“, kommt der H5P-Dienst nicht ins Internet. Prüfe die ausgehende Verbindung des Servers (siehe [Fehlersuche](fehlersuche.md)).

> **Hochgeladene .h5p-Dateien bringen keine neuen Typen mit.** Eine Lehrkraft kann nur `.h5p`-Dateien hochladen, deren Typ hier schon installiert ist. So gelangt kein ungeprüfter Code auf den Server.
