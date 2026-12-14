# Reiter „Modelle“ und Import von Hugging Face

## Warum
Neue Modelle kommen bisher nur über Handarbeit in der `models.ini` in BearMetal, und die Modellkarten unter
„Berichte“ zeigen nur Modelle, die schon Ergebnisse haben. Ziel: ein Ort, an dem jedes verfügbare Modell zu sehen
ist, und ein Weg, neue Modelle ohne Handarbeit hinzuzufügen und direkt zu testen.

## Ziele
- Neuer Hauptreiter **Modelle**; die Modellkarten ziehen von „Berichte“ dorthin um.
- Gelistet wird **jedes gefundene Modell**: alle Abschnitte der `models.ini` (ohne `[*]`) und alle Einträge,
  die llama-server über `/v1/models` meldet (also auch HF-Cache-Einträge `org/repo:quant`), auch ohne Ergebnisse.
- Je Modell ein **Schalter „in Testauswahl“**. Ausgeblendete Modelle erscheinen nicht in der Modellauswahl der
  Lauf-Seite und nicht im Assistenten. Standard: Einträge der `models.ini` an, reine HF-Cache-Einträge aus.
- **Modell hinzufügen:** HF-Suche (nur GGUF-Repos, nach Downloads), Quantisierung wählen mit Größe und
  „passt in 32 GB“, vorgeschlagener, bearbeitbarer Eintrag (Name, `hf=`, `ctx-size`, Sampling, `mmproj`, MTP).
- **Übernehmen als Job** in der Warteschlange: wartet, bis kein Test läuft; sichert die `models.ini`
  (`models.ini.bak-JJJJMMTT-HHMMSS`), hängt den Eintrag an, startet den llama-Container neu, optional vorladen
  (einmal über llama-server laden, Download in dessen Cache), danach Link zum Assistenten.

## Nicht-Ziele
- Bestehende Einträge der `models.ini` bearbeiten oder löschen (nur anhängen).
- Testpreset und A/B-Vergleich (Stufe 3 der Modell-Info) – später, nutzt aber dasselbe Schreibrecht.
- Rangliste und Empfehlungen ändern: der Schalter wirkt nur auf die Testauswahl (meine Entscheidung; gemessene
  Modelle bleiben vergleichbar).

## Anti-Ziele
- Eine kaputte `models.ini` oder ein llama-Container, der nicht mehr startet.
- Ein Neustart von llama mitten in einem laufenden Test.

## Rahmen
- Python, bestehende Seitenbausteine (ui.py, serve.py), keine neuen Abhängigkeiten.
- Schreibrecht: in Dockhand das `:ro` am Modellordner entfernen. Fehlt es, zeigt der Import einen Hinweis und
  bietet den Eintrag zum Kopieren an.
- Neustart des llama-Containers wie bisher über `compose` (wie der Korrektheitstest).

## Ansätze
1. **Import als Warteschlangen-Job (gewählt):** wartet auf laufende Tests, Log und Fehler wie jeder Job, Rückfall
   auf die Sicherung bei Fehlstart.
2. Sofort schreiben und neu starten aus der Webseite: einfacher, aber kann einen laufenden Test abbrechen.
3. Nur kopieren: ändert nichts am Server, verfehlt aber den Wunsch nach direktem Schreiben.

## Schutzregeln
- Doppelte Abschnittsnamen werden abgelehnt.
- Vor dem Schreiben Sicherung; nach dem Neustart Prüfung, ob der neue Name in `/v1/models` erscheint. Wenn nicht:
  Sicherung zurück, erneut neu starten, Job als Fehler.
- Schalterzustand liegt im Datenordner (`results/modelle/auswahl.json`).

## Dem Builder überlassen
Seitenaufbau im Detail, Heuristik für Quantisierungs-Vorauswahl (Q4_K_M / UD-Q4_K_XL), VRAM-Schätzung für
den Kontext, Wiederverwendung der Modell-Info für Sampling, mmproj und MTP.
