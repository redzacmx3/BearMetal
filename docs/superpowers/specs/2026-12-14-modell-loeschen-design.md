# Modelle löschen

## Warum
Mit dem Import kommen schnell Modelle hinzu; es fehlt der Weg zurück. Ein Modell soll sich im Reiter „Modelle“
sauber entfernen lassen: Eintrag in der models.ini, auf Wunsch seine Ergebnisse, auf Wunsch die Datei auf der SSD.

## Ziele
- Knopf **„Löschen…“** auf jeder Karte im Reiter Modelle; Dialog mit drei Häkchen:
  1. **Eintrag aus der models.ini entfernen** (vorausgewählt; nur bei Einträgen der models.ini).
  2. **Benchmark-Ergebnisse löschen** – mit Umfang („Zeilen in N Läufen, M Sternebewertungen“). Gelöschtes wandert
     in einen **Papierkorb** und lässt sich wiederherstellen; Einträge älter als **30 Tage** werden automatisch geleert.
  3. **Modelldatei von der SSD löschen** (mit Größe) – rote Warnung; nennt alle anderen Einträge (models.ini und
     HF-Cache), die dieselbe Datei nutzen und danach nicht mehr funktionieren; bei Dateien außerhalb des HF-Caches
     zusätzlich „lässt sich nicht automatisch neu laden“. Bestätigung durch Eintippen des Modellnamens.
- Reine HF-Cache-Einträge: nur Häkchen 2 und 3.
- Ausführung als **Job in der Warteschlange** (wie der Import): wartet auf laufende Tests; bei Häkchen 1 Sicherung
  der models.ini, Abschnitt entfernen, llama neu starten, prüfen, dass llama läuft und der Name verschwunden ist;
  sonst Sicherung zurück und **nichts** weiter löschen. Erst danach Ergebnisse (Papierkorb) und Dateien.
- Papierkorb im Reiter Modelle: Liste mit Datum, Modell, Umfang, Knopf „Wiederherstellen“.

## Nicht-Ziele
- Modelldateien in den Papierkorb legen (zu groß) – Dateilöschung ist endgültig, deshalb die Warnung.
- Vorab gerenderte Berichtsseiten (`index.html` alter Läufe) umschreiben; Rangliste, Statistik, Startseite und
  Karten lesen die JSON-Daten und zeigen das Modell danach nicht mehr.
- mmproj- und MTP-Dateien löschen (werden oft geteilt).

## Anti-Ziele
- Andere Abschnitte der models.ini verändern, auch nicht ihre Kommentare.
- Ergebnisse oder Dateien löschen, obwohl llama nach dem Entfernen nicht sauber startet.
- Eine Datei löschen, ohne dass alle Mitbenutzer genannt wurden.

## Ansätze
1. **Job in der Warteschlange, Ergebnisse in Papierkorb, Dateien endgültig (gewählt).**
2. Sofort löschen aus der Webseite: einfacher, kann aber einen laufenden Test treffen.
3. Ergebnisse nur ausblenden statt löschen: verlustfrei, aber der Nutzer wollte echtes Löschen mit Nachfrage.

## Regeln im Detail
- Ein Abschnitt reicht von seiner Kopfzeile bis vor die nächste; Kommentar- und Leerzeilen direkt vor der nächsten
  Kopfzeile gehören zur nächsten. Nach dem Entfernen: alle übrigen Abschnitte unverändert, sonst Abbruch.
- Ergebnisse: in jeder Laufdatei mit Zeilen (`results.json`, `summary.json`, `attempts.json`, `ratings.json`) die
  Zeilen bzw. Bewertungen dieses Modells entfernen; Dateien, die nur dieses Modell betreffen (Antworten, Szenen,
  Logs, `vs_<Modell>.html`), verschieben; dazu `modellinfo/<Modell>.json` und der Schalter in `auswahl.json`.
  Vorher die Originale unter `results/papierkorb/<Zeit>-<Modell>/` mit Manifest ablegen.
- Wiederherstellen fügt die entfernten Zeilen und Bewertungen wieder ein (seither neue bleiben erhalten) und verschiebt Dateien zurück; existiert eine Datei inzwischen wieder, wird sie übersprungen.

## Dem Builder überlassen
Dateiermittlung je Eintrag (Teile, HF-Cache-Symlink und Blob), Format des Manifests, Aufräumzeitpunkt (Start von
serve und einmal täglich im Warteschlangen-Thread).
