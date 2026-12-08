# Änderungen

## 0.2.0 · 08.12.2026: BearMetal

- **Neuer Name:** aus `baenchie` wird **BearMetal** (`bearmetal.py`, Paket `bearmetal_lib`). Maskottchen ist
  Bainchy, der Bär.
- **Neue Optik** „Mystic Dark-Tech“: dunkel als Standard (hell umschaltbar), Cyan für Messwerte, Bernstein für
  Empfehlungen, Zahlen in Monospace, Backends als Etikett, Lauf-Status in der Kopfzeile. Ältere Berichte
  bekommen die neue Optik beim Ansehen.
- **Neue Startseite:** Bainchy sagt, welches Modell er für fast alles empfiehlt und wo ein anderes vorne liegt;
  Auswahl nach Einsatzgebiet mit Empfehlungskarte und Messwert-Kacheln, Warnungen („lohnt sich nicht“, fehlende
  aktuelle Messungen), laufender Benchmark, Kurz-Bestenliste. Die bisherige Übersicht heißt jetzt **Berichte**.
- **Docker-Image** `ghcr.io/redzacmx3/bearmetal`, gebaut nur von Hand über GitHub Actions; Vorlage
  `deploy/compose.yml`. Daten liegen im Ordner aus `BEARMETAL_DATA` (Ergebnisse, eigene Fälle, Downloads);
  neue Dateien gehören `BEARMETAL_UID`/`BEARMETAL_GID` statt root.
- **Lachsfang statt Giraffe:** neuer Szenen-Test `lachsfang` (ein Bär fängt am Wasserfall springende Lachse,
  Three.js), eigene Sternskala, zählt wie bisher die Giraffe 0,5 und bestimmt „Kreativ & Visuell“. Die
  Giraffen-Läufe bleiben als Archiv unter `/giraffe/` ansehbar und bewertbar, zählen aber nicht mehr in
  Rangliste und Empfehlungen. `rate --test giraffe` bewertet das Archiv.

## 07.12.2026

- **Werkstatt v2:** Projekt mit elf Modulen, sechs Fälle (zwei leicht, vier schwer: Ursache in einem Helfer, Fehler
  an zwei Stellen, Falle bei der naheliegenden Korrektur, kleines Feature), bis 40 Schritte. Erwartete Werte rechnet
  der Generator mit dem richtigen Code aus. Der Selbsttest prüft zusätzlich, dass die sichtbaren Tests mit dem Fehler
  grün und die versteckten rot sind und dass bekannte Teil-Korrekturen 0 Punkte ergeben.
- Rangliste: Einträge mit wenig Abdeckung stehen auch bei Effizienz und in den Empfehlungen hinten; der Hinweis
  „nicht gewertet“ nennt das Backend.
- `abgleich.json` mit öffentlichen Werten (Artificial Analysis Intelligence Index v5, LiveBench 2.0).
- Projektdoku: Architektur, Methodik, Betrieb, bisherige Erkenntnisse, dieses Änderungsprotokoll.

## 06.12.2026: Aufgabensatz v3

- **Neue Bereiche:**
  - `anweisungen`: Texte mit prüfbaren Formvorgaben
  - `werkstatt`: Fehler in einem kleinen Projekt per Shell beheben, fail-to-pass und pass-to-pass
- **Agent v3:** Kundendienst nach Richtlinie (Kulanz, Storno); ein Regelverstoß gibt 0.
- **Extraktion v3:** unordentliche Dokumente; fehlende Felder sind `null`, Erfundenes ist falsch.
- **Kontext v3:** eine unbeantwortbare Frage, eine erfundene Zahl kostet einen Punkt.
- **Eigene Fälle:** als JSON im Ordner `eigene/`, optional.
- **Rangliste:** gewichteter Qualitäts-Index mit Abdeckung.
- **Neuer Befehl `abgleich`:** vergleicht mit öffentlichen Ranglisten.

## 06.12.2026: Grundlagen

- Neue Optik für alle Seiten (Hell/Dunkel, Handy-tauglich).
- Version je Bereich; Satz v2 eingefroren und mit `--satz v2` weiter messbar.
- Schwankung (±), Konstanz und gepaarter Vergleich Vulkan gegen ROCm.
- Token-Grenze je Modell aus `n-predict` der `models.ini`.
- Lücken-Anzeige auf `/lauf`.
- Job-Warteschlange auf `/lauf` und eine gemeinsame Benchmark-Sperre.
- Echte Docker-Fehlermeldungen im Status.

## 06.12.2026: Aufgabensatz v2

- Strengere Extraktion, schwere Code-Aufgaben, Kontext mit Korrekturketten.
- Neuer Bereich `agent` (Werkzeug-Aufrufe).
- Empfehlungen je Einsatzgebiet; Läufe aus dem Browser starten.

## 05.12.2026

- Erste Version mit den Befehlen `giraffe` und `parcours`.
- `korrektheit` (Perplexity), Sterne mit `rate`, `stats` und Weboberfläche `serve`.
- `rangliste` mit Filtern.
- `aufgaben`: automatisch geprüfte Qualitätsaufgaben (code, extraktion, kontext).
