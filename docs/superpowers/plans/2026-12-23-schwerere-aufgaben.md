# 0.8.0 Schwerere Aufgaben – Bauplan

**Spec:** docs/superpowers/specs/2026-12-23-schwerere-aufgaben-design.md (freigegeben am 23.12.2026)

**Ziel:** Satz v4 mit 28 Aufgaben, je zweimal, Qualität nur auf Vulkan, Rangliste startet leer.

**Aufbau:** Die Module in `bearmetal_lib/aufgaben/` werden ersetzt, Ablauf, Sandbox und Berichte bleiben. Die Rangliste wertet
feste Versionen je Satz (`aktuell`, `v3`, `v2`).

## Vorgaben

- Nur Python-Standardbibliothek. `aufgaben_v2` bleibt unverändert. Arbeit auf `main`, Commit und Push erst nach Rückfrage.
- Versionen: code 3, extraktion 4, kontext 4, agent 4, anweisungen 2, werkstatt 3.
- Jede Aufgabe: Referenz ergibt 1, mindestens zwei typische Fehler ergeben weniger als 1, für die Seeds 1 bis 20.

## Schnittstellen

- `Task.falsche`: `[(name, antwort)]`, bei Werkzeug-Aufgaben `[(name, aufrufe, antwort | funktion(world))]`.
- `PROFILES[p][bereich]` ist immer eine Liste von Namen (Kontext: Längen). `anzahl(profil, bereich)` zählt sie.
- `Sandbox.run_tests` meldet einen Fehler, wenn die Funktion ihre Eingaben verändert.
- `rangliste.SAETZE = {"aktuell", "v3", "v2"}`; `collect(satz=…)`.
- `results.json`: neues Feld `punkte` (Einzelpunkte), Status „Zeitlimit“ in `attempts.json`.

## Schritte (jeweils Test zuerst)

- [x] 1. Gerüst: Versionen, Profile, `Task.falsche`, Selbsttest mit Falschlösungen und `--seeds`, Eingabevergleich. Test: `tests/test_satz_v4.py`
- [x] 2. code.py: ausdruck, tabelle, arbeitszeit, vorlage, verbindung, drei_fehler
- [x] 3. extraktion.py: bestellverlauf, feststand, sammelrechnung, abgleich
- [x] 4. kontext.py: sechs Fragen; `12.0` ist 12
- [x] 5. anweisungen.py: geaendert, zwei_fassungen, uebersicht, bedingt
- [x] 6. agent.py: nachschub, terminrunde, kulanz, storno_verlauf, nur_nachsehen, mahnlauf
- [x] 7. werkstatt.py: fehlvermutung, zwischenspeicher, rundung, teilretoure, ablage; absolute Pfade
- [x] 8. Zeitgrenzen 900 s je Antwort, 1800 s je Werkzeug-Aufgabe; v2 unverändert. Test: hängender Server, Zeit wird gespeichert
- [x] 9. Rangliste: Sätze, leerer Start, Übertrag auf ROCm mit Schätzung. Test: Faktor aus `runs.csv`, ohne Angaben kein „Gesamt“
- [x] 10. Assistent, Modellkarten, Lauf-Seite, Startseite, Vergleich und Auto-Tuning
- [x] 11. Prüffehler bei Schreiben und eigenen Fällen
- [x] 12. METHODIK, CHANGELOG, ROADMAP, README; alle Tests unter Windows und Linux

## Worauf die Prüfung achten soll

1. Modell antwortet mit Liste statt Objekt oder Zahl als Text: falsch, kein Absturz.
2. Antwort hält ein anderes, gleichwertiges Format ein (`12.0`, `1.234,50`): richtig.
3. Modell ohne Vulkan-Ergebnis, nur mit ROCm: erscheint trotzdem.
4. Abbruch durch Zeitgrenze mitten in einem Werkzeug-Aufruf: Protokoll und Zeit bleiben erhalten.
5. Alte Läufe im Ordner: keine Seite stürzt ab, v3 zeigt dieselben Werte wie 0.7.0.
