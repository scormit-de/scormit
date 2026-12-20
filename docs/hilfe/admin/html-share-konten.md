---
titel: HTML-Share-Konten
rolle: admin
routen: ["/admin/htmlshare"]
nur_superadmin: false
stand: 2026-11-20
---

Lehrkräfte können ihre Kurse direkt aus dem Export an HTML-Share senden – wenn ihr Scormit-Konto mit ihrem HTML-Share-Konto verbunden ist. Diese Verbindung schlägst du unter Admin → **HTML-Share-Konten** vor; gültig wird sie erst, wenn der Admin von HTML-Share sie dort freigibt. So kann niemand ungefragt Seiten in ein fremdes HTML-Share-Konto schieben.

Voraussetzung: Der Superadmin hat unter [Konfiguration](konfiguration.md) → **HTML-Share** Adresse und Partner-Schlüssel eingetragen. Sonst steht hier „HTML-Share ist noch nicht eingerichtet.“

![Seite „HTML-Share-Konten“ mit Suchfeld und erfundenen Konten in den Zuständen verbunden, wartet auf Freigabe und nicht verbunden](../bilder/admin/html-share-konten-1.png)

## Verbindung vorschlagen

1. Konto über das Suchfeld (**Name oder E-Mail …**) finden.
2. **Vorschlagen** – Scormit schickt die E-Mail-Adresse des Kontos an HTML-Share. Der Status wird **wartet auf Freigabe**.
3. In HTML-Share gibt der dortige Admin die Verbindung frei. Danach zeigt **Status prüfen** hier **verbunden**.

Die Lehrkraft sieht den Stand im Profil unter „HTML-Share“ und im Export-Fenster.

## Status und Trennen

| Status | Bedeutung |
|---|---|
| **nicht verbunden** | noch nichts vorgeschlagen |
| **wartet auf Freigabe** | vorgeschlagen, in HTML-Share noch nicht freigegeben |
| **verbunden** | Senden funktioniert |
| **abgelehnt** | in HTML-Share abgelehnt, z. B. weil die E-Mail dort nicht existiert |
| **getrennt** | von einer Seite beendet |

**Trennen** beendet die Verbindung auf beiden Seiten. Seiten, die schon in HTML-Share liegen, bleiben dort. Die Lehrkraft kann die Verbindung im Profil auch selbst trennen. Das Konto des Superadmins kann nur der Superadmin zuordnen.
