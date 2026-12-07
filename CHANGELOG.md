# Änderungen

Das Projekt wird in **BearMetal** umbenannt. Die Umbenennung im Code folgt zusammen mit den UI-Änderungen;
bis dahin heißt alles noch `baenchie`.

## 07.12.2026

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
