# Modelle löschen – Implementierungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Im Reiter Modelle ein Modell löschen: models.ini-Eintrag, auf Wunsch Ergebnisse (Papierkorb, 30 Tage), auf Wunsch die Modelldatei (mit Warnung).

**Architecture:** Neues Modul `bearmetal_lib/loeschen.py` (Planung, Ausführung, Papierkorb) nach dem Muster von `hf_import.py`; Ausführung als Warteschlangen-Job `bearmetal.py loeschen`. Die Seite fragt `/api/loeschen/plan` ab, zeigt den Dialog und reiht per `POST /api/loeschen` ein.

**Tech Stack:** Python 3 Standardbibliothek, unittest, vorhandenes UI (`ui.py`, `modelle_page.py`).

**Spec:** `docs/superpowers/specs/2026-12-14-modell-loeschen-design.md`

## Global Constraints
- Papierkorb: `results/papierkorb/<YYYYMMDD-HHMMSS>-<sicherer Name>/` mit `manifest.json`; Aufräumen nach **30 Tagen**.
- Sicherung der models.ini wie beim Import: `models.ini.bak-YYYYMMDD-HHMMSS`.
- Ergebnisse/Dateien erst löschen, wenn llama nach dem Entfernen läuft (`/health` 200) und der Name aus `/v1/models` verschwunden ist; sonst Sicherung zurück, nichts weiter löschen, Exit 1.
- Dateilöschung nur mit eingetipptem Modellnamen (Server prüft `bestaetigung == model`).
- mmproj-/MTP-Dateien nie löschen.

## Review Focus
1. Abschnitt mit Kommentar-/Leerzeilen vor der nächsten Kopfzeile: diese bleiben bei der nächsten Sektion.
2. Modellname mit Leerzeichen/Sonderzeichen („Qwen4 - Fast“, „unsloth/…:Q4_K_XL“): Ergebnisdateien `vs_Qwen4_-_Fast.html` und `<Modell>.md` werden gefunden; Papierkorbordner ist ein sicherer Name.
3. Geteilte Datei: Mitbenutzer aus models.ini **und** HF-Cache-Einträgen werden genannt (gleicher aufgelöster Blob).
4. Split-GGUF (`-00001-of-00002`): alle Teile zählen zur Größe und werden gelöscht.
5. Wiederherstellen, nachdem der Lauf seither neue Zeilen bekam: neuere Zeilen anderer Modelle bleiben erhalten.

---

### Task 1: Abschnitt entfernen und Ergebnisse finden

**Files:** Create `bearmetal_lib/loeschen.py`; Test `tests/test_loeschen.py`

**Interfaces – Produces:**
- `abschnitt_entfernen(text: str, name: str) -> str` (ValueError, wenn nicht vorhanden)
- `ergebnisse(model: str, base: Path = None) -> list[dict]` je Treffer `{lauf: "lachsfang/2026…", art: "zeilen"|"datei", pfad, anzahl}`
- `umfang(treffer) -> {"laeufe": int, "zeilen": int, "bewertungen": int, "dateien": int}`

- [ ] Tests: Entfernen lässt andere Abschnitte byte-gleich (inkl. CRLF, Kommentar vor nächster Kopfzeile); unbekannter Name → ValueError. `ergebnisse` findet Zeilen in `results.json`/`summary.json`/`attempts.json` (Listen mit `model`), Bewertungen in `ratings.json` (Schlüssel `model|…`), CSV-Zeilen (`results.csv`, `runs.csv`), Dateien `vulkan/<Modell>.md`, `vs_<Modell mit _ statt Leerzeichen>.html`, `antworten/*/<Modell>*`, `texte/*/<Modell>*`, `logs/<Modell>_*`, sowie `modellinfo/<Modell>.json`.
- [ ] Tests laufen rot, implementieren, grün; Commit.

### Task 2: Modelldatei ermitteln

**Interfaces – Produces:** `modelldateien(model: str, presets, live: list) -> {"dateien": [Path], "gb": float, "hf_cache": bool, "mitbenutzer": [str]}`

- [ ] Tests mit nachgebautem Modellordner: `hf=repo:quant` → Snapshot-Symlink(s) + Blob(s); `model=/models/gguf/...` → Host-Pfad (über `korrektheit.ContainerInfo`-Mapping), alle Split-Teile; Mitbenutzer = andere Einträge, deren aufgelöste Blobs/Pfade sich überschneiden (models.ini und Cache-IDs aus `live`); mmproj/MTP nicht enthalten; fehlende Datei → leere Liste.
- [ ] rot → grün; Commit.

### Task 3: Papierkorb

**Interfaces – Produces:** `in_papierkorb(model, treffer) -> Path`, `wiederherstellen(ordner: Path)`, `papierkorb_liste() -> list[dict]`, `aufraeumen(tage=30) -> int`

- [ ] Tests: Zeilen/Bewertungen werden entfernt, Originale samt Manifest liegen im Papierkorb; Wiederherstellen fügt die entfernten Zeilen wieder ein (neuere fremde Zeilen bleiben) und verschiebt Dateien zurück; `aufraeumen` löscht nur Ordner älter als 30 Tage.
- [ ] rot → grün; Commit.

### Task 4: Job `bearmetal.py loeschen`

**Interfaces – Produces:** `main(argv)` mit `--model NAME [--ini] [--ergebnisse] [--datei]`; Reihenfolge: compose auflösen → Sicherung + Abschnitt entfernen → Neustart → warten bis Name weg und health 200 (sonst zurück + Exit 1) → Ergebnisse in Papierkorb → Dateien löschen → `modelle.auswahl.json`-Eintrag entfernen.
- [ ] Tests mit gemocktem Neustart/`_live`: Erfolg; Neustart scheitert → ini zurück, keine Ergebnisse angefasst; nur `--ergebnisse` ohne ini → kein Neustart. Eintrag in `COMMANDS`.
- [ ] rot → grün; Commit.

### Task 5: API und Dialog

**Files:** `serve.py`, `jobs.py` (`enqueue_loeschen`), `modelle_page.py`, `ui.py`-CSS falls nötig, Docs (ARCHITEKTUR, BETRIEB, CHANGELOG 0.4.0).
- `GET /api/loeschen/plan?model=` → `{ini: bool, umfang, datei: {gb, hf_cache, mitbenutzer}, schreibbar}`
- `POST /api/loeschen` `{model, ini, ergebnisse, datei, bestaetigung}` → 400 wenn `datei` und `bestaetigung != model` oder nichts gewählt.
- `GET /api/papierkorb`, `POST /api/papierkorb/wiederherstellen` `{ordner}` (nur Ordnernamen aus der Liste).
- Karte: Knopf „Löschen…“; Dialog mit drei Häkchen, Umfangstext, rote Warnung mit Mitbenutzern, Eingabefeld für den Namen; Papierkorb-Abschnitt unten im Reiter. `aufraeumen()` beim Start von serve und täglich.
- [ ] Tests für die API-Prüfungen (rot → grün); Browserprüfung mit Datenkopie; Commit.
