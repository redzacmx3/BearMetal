# Reiter „Modelle“ und HF-Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Neuer Reiter „Modelle“ mit allen gefundenen Modellen (models.ini + /v1/models) und Schalter für die
Testauswahl, dazu Suche und Import von Hugging Face, der als Warteschlangen-Job direkt in die models.ini schreibt.

**Architecture:** Zwei neue Module: `modelle.py` (Liste und Schalter) und `hf_import.py` (Suche, Vorschlag,
Schreiben, CLI-Befehl `import`). `modelle_page.py` rendert den Reiter; serve.py bekommt die Routen. Der Import
läuft wie jeder Test über `bearmetal.py import …` in der Warteschlange, damit er nie in einen laufenden Test fällt.

**Tech Stack:** Python 3 stdlib (urllib, configparser-freies Lesen wie bisher), vorhandene ui.py-Bausteine, unittest.

**Spec:** `docs/superpowers/specs/2026-12-14-modelle-tab-import-design.md`

## Global Constraints

- Keine neuen Abhängigkeiten; Tests mit `unittest` unter `tests/`, Lauf: `python -m unittest discover -s tests`.
- Texte auf Deutsch, Stil wie die übrigen Seiten.
- Bestehende Abschnitte der models.ini werden nie verändert, nur angehängt.
- Sicherung vor jedem Schreiben: `models.ini.bak-JJJJMMTT-HHMMSS` neben der Datei.
- Schalter-Standard: Einträge der models.ini an, reine `/v1/models`-Einträge (HF-Cache) aus.
- Der Schalter wirkt nur auf die Testauswahl (Lauf-Seite, Assistent), nicht auf Rangliste und Empfehlungen.
- Gespeichert in `RESULTS / "modelle" / "auswahl.json"`; Import-Entwürfe in `RESULTS / "modelle" / "import"`.

## Review Focus

- models.ini ohne Schreibrecht (`:ro`): Import-Dialog sagt es vor dem Einreihen und zeigt den Eintrag zum Kopieren.
- Abschnittsname, der schon existiert (auch nur in anderer Groß-/Kleinschreibung) → abgelehnt mit Meldung.
- llama startet nach dem Anhängen nicht oder der Name fehlt in /v1/models nach 180 s → Sicherung zurück, Neustart, Job „Fehler“.
- HF nicht erreichbar oder Repo ohne GGUF → verständliche Meldung statt Traceback, Seite bleibt bedienbar.
- Eingeschleuste Zeilen im Entwurf (`[x]`, Zeilenumbruch im Wert, unbekannte Schlüssel) → abgelehnt.

---

### Task 1: Modellliste und Schalter (`modelle.py`)

**Files:**
- Create: `bearmetal_lib/modelle.py`
- Test: `tests/test_modelle.py`

**Interfaces:**
- Produces:
  - `alle(ini_namen: list[str], live: list[str]) -> list[dict]` – Einträge `{"model": str, "quelle": "ini"|"cache", "in_auswahl": bool}`, sortiert ohne Groß/Klein; ini-Namen zuerst als `"ini"`, live-Namen, die nicht in der ini stehen, als `"cache"`.
  - `ini_namen() -> list[str]` – Abschnitte der models.ini ohne `*` (über `modellinfo._presets()`), leer wenn nicht lesbar.
  - `setzen(model: str, an: bool) -> None` – schreibt `auswahl.json`.
  - `in_auswahl(model: str, quelle: str) -> bool` – gespeicherter Wert, sonst Standard (ini an, cache aus).
  - `testauswahl(live: list[str]) -> list[str]` – Namen aus `alle(ini_namen(), live)` mit `in_auswahl`.

- [ ] **Step 1: Failing tests** – `test_alle_mischt_quellen`: `alle(["Qwen4","gemma-chat"], ["Qwen4","unsloth/x:Q4"])` ergibt drei Einträge, `unsloth/x:Q4` mit `quelle=="cache"` und `in_auswahl is False`, `Qwen4` mit `quelle=="ini"` und `True`. `test_setzen_ueberschreibt_standard`: nach `setzen("unsloth/x:Q4", True)` liefert `in_auswahl("unsloth/x:Q4","cache")` `True`; `RESULTS` per `mock.patch` auf ein temporäres Verzeichnis.
- [ ] **Step 2:** `python -m unittest tests.test_modelle -v` → FAIL (Modul fehlt).
- [ ] **Step 3:** Implementieren wie in Interfaces.
- [ ] **Step 4:** Tests → PASS.

### Task 2: Reiter „Modelle“ und Schalter-API

**Files:**
- Create: `bearmetal_lib/modelle_page.py`
- Modify: `bearmetal_lib/ui.py` (TABS: `("modelle", "Modelle", "/modelle")` zwischen Rangliste und Lauf)
- Modify: `bearmetal_lib/serve.py` (`_modellkarten()` und Legende nach `modelle_page.py`; `berichte()` ohne Karten; `GET /modelle`; `POST /api/modelle/auswahl` mit `{"model","an"}`)
- Modify: `bearmetal_lib/assistent.py` (`karten(modelle: list[str] | None = None)`: Modelle ohne Daten bekommen eine Karte mit beiden Backends, alle Zellen `offen`; `plan()` nur für `modelle.testauswahl(live)`)
- Modify: `bearmetal_lib/jobs.py` (`status()["auswahl"]["models"]` = `modelle.testauswahl(s["models"])`)
- Modify: `bearmetal_lib/modell_page.py` (`bekannte_modelle()` = alle Namen aus `modelle.alle(...)`)
- Test: `tests/test_modelle_page.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `modelle_page.page(live: list[str]) -> str`; Karten tragen `data-model` und einen Schalter `<input type=checkbox class=auswahl>`; Kopf mit Knopf „+ Modell hinzufügen“ (Dialog aus Task 4); ungetestete Karten zeigen „Tests einreihen“ → `/lauf#assistent`.

- [ ] **Step 1: Failing tests** – `test_ungetestetes_modell_hat_karte`: `assistent.karten(["Neu"])` enthält `"Neu"` mit `fertig == 0`. `test_page_listet_cache_mit_schalter_aus`: `page(["unsloth/x:Q4"])` enthält `unsloth/x:Q4` und eine Checkbox ohne `checked`. Daten per Patch auf leeres `RESULTS`.
- [ ] **Step 2:** Tests → FAIL.
- [ ] **Step 3:** Implementieren; Karten in zwei Gruppen: „models.ini“ und „Nur im HF-Cache“ (zugeklappt).
- [ ] **Step 4:** Tests → PASS; `python bearmetal.py serve` lokal mit Datenkopie, `/modelle` und `/berichte` im Browser prüfen, Schalter umschalten und Lauf-Seite neu laden: ausgeblendetes Modell fehlt dort.

### Task 3: HF-Suche, Quantisierungen und Vorschlag (`hf_import.py`, lesend)

**Files:**
- Create: `bearmetal_lib/hf_import.py`
- Modify: `bearmetal_lib/serve.py` (`GET /api/hf/suche?q=`, `GET /api/hf/quants?repo=`, `GET /api/hf/vorschlag?repo=&quant=`)
- Test: `tests/test_hf_import.py`

**Interfaces:**
- Consumes: `modellinfo._hole(url, als_json=True)`, `modellinfo._sampling_aus_text(text)`.
- Produces:
  - `suche(begriff: str) -> list[dict]` – `{"repo","downloads","geaendert"}` über `/api/models?search=…&filter=gguf&sort=downloads&limit=20`; bekannte Quantisierer (`unsloth`, `bartowski`, `ggml-org`, `lmstudio-community`) bei gleicher Größenordnung zuerst.
  - `quantisierungen(repo: str) -> list[dict]` – aus `/api/models/{repo}?blobs=true` die `.gguf`-Dateien gruppiert nach Quant-Kürzel (Teil-Dateien `-0000N-of-…` zusammengezählt): `{"quant","gb","passt","standard"}`; `passt` = `gb <= 32 - 4` (4 GB für Kontext); `standard` für den ersten Treffer aus `["UD-Q4_K_XL","Q4_K_M","Q4_K_L","Q4_K_S"]`. `mmproj`/`mtp` als eigene Felder des Repos, nicht als Quantisierung.
  - `vorschlag(repo: str, quant: str, vorhandene: list[str]) -> dict` – `{"name": str, "zeilen": dict[str,str]}` mit `hf = repo:quant`, `ctx-size` (32768, wenn `gb > 22` sonst 65536), Sampling aus der Modellkarte, `mmproj` falls vorhanden; `name` = Repo-Name ohne `-GGUF`, bei Kollision mit ` - 2` usw.
  - `abschnitt(name: str, zeilen: dict[str,str]) -> str`.

- [ ] **Step 1: Failing tests** mit gepatchtem `_hole` (feste JSON-Antworten): `test_quants_fasst_teile_zusammen` (zwei Teile à 10 GB → ein Eintrag `gb == 20`, `passt is True`); `test_standard_ist_ud_q4_k_xl`; `test_vorschlag_name_kollision` (`vorhandene=["Nanbeige4.3-33B"]` → `"Nanbeige4.3-33B - 2"`); `test_hf_fehler_meldung` (`_hole` wirft `OSError` → `suche` wirft `ValueError` mit „Hugging Face nicht erreichbar“).
- [ ] **Step 2:** Tests → FAIL.
- [ ] **Step 3:** Implementieren; API-Routen geben bei `ValueError` `400 {"error": …}`.
- [ ] **Step 4:** Tests → PASS; einmal gegen das echte HF mit „Nanbeige“ prüfen.

### Task 4: Import-Dialog, Job und Schreiben

**Files:**
- Modify: `bearmetal_lib/hf_import.py` (Prüfen, Anhängen, CLI `main`)
- Modify: `bearmetal.py` (`COMMANDS["import"] = hf_import.main`)
- Modify: `bearmetal_lib/jobs.py` (`enqueue_import(text: str, vorladen: bool) -> dict`: prüft, schreibt Entwurf nach `RESULTS/modelle/import/<id>.ini`, argv `["import", "--datei", pfad] + (["--vorladen"] if vorladen else [])`, Name „import · <name>“)
- Modify: `bearmetal_lib/serve.py` (`POST /api/import` mit `{"text","vorladen"}`; `GET /api/import/schreibbar` → `{"ok": bool, "datei": str}`)
- Modify: `bearmetal_lib/modelle_page.py` (Dialog: Suche → Quantisierung → bearbeitbarer Eintrag → „Übernehmen“ / „Kopieren“; ohne Schreibrecht nur „Kopieren“ plus Hinweis auf Dockhand)
- Modify: `deploy/compose.yml` (`${MODELS_DIR}:${MODELS_DIR}` ohne `:ro`), `docs/BETRIEB.md`, `README.md`, `CHANGELOG.md` (0.3.9)
- Test: `tests/test_hf_import.py` (erweitern)

**Interfaces:**
- Consumes: Task 3 `abschnitt`; `common.resolve_compose`, `common.compose`; `jobs.CONFIG`.
- Produces:
  - `pruefen(text: str, vorhandene: list[str]) -> str` – gibt den Namen zurück; `ValueError` bei: nicht genau ein Abschnitt, Name leer/`*`/vorhanden (ohne Groß/Klein), Schlüssel außerhalb `ERLAUBT = {"hf","model","mmproj","ctx-size","n-predict","temp","top-k","top-p","min-p","presence-penalty","repeat-penalty","cache-type-k","cache-type-v","spec-type","hf-draft","model-draft","n-gpu-layers","jinja","reasoning-budget"}`, Werte mit Zeilenumbruch.
  - `anhaengen(ini: pathlib.Path, text: str) -> pathlib.Path` – Sicherung schreiben, mit Leerzeile anhängen, Sicherungspfad zurück.
  - `main(argv)` – `--datei`, `--vorladen`, `--container` (Standard `jobs.CONFIG["container"]`): anhängen → `compose up -d --force-recreate` → bis 180 s auf den Namen in `/v1/models` warten; sonst Sicherung zurück, erneut neu starten, `sys.exit(1)`. Mit `--vorladen` eine Chat-Anfrage mit `max_tokens: 1` an das neue Modell (Timeout 3600 s, lädt die Datei herunter); Ende mit Zeile `Assistent: /lauf#assistent`.

- [ ] **Step 1: Failing tests** – `test_pruefen_lehnt_doppelt_ab` (`"[qwen4]\nhf = a/b:Q4"` gegen `["Qwen4"]`); `test_pruefen_lehnt_zweiten_abschnitt_ab`; `test_pruefen_lehnt_unbekannten_schluessel_ab` (`"[Neu]\nfoo = 1"`); `test_anhaengen_sichert_und_haengt_an` (temporäre ini: Original unverändert in `.bak-*`, neue Datei endet mit dem Abschnitt, alte Abschnitte byte-gleich); `test_main_rollt_zurueck` (`compose` gepatcht, `/v1/models` liefert den Namen nie, Wartezeit auf 0 gepatcht → ini wieder gleich der Sicherung, `SystemExit` mit Code 1).
- [ ] **Step 2:** Tests → FAIL.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** Tests → PASS; im Browser mit Datenkopie: Suche, Vorschlag, „Übernehmen“ bei angehaltener Warteschlange reiht „import · …“ ein; Doppelname zeigt Fehlermeldung; ohne Schreibrecht nur „Kopieren“.
- [ ] **Step 5:** Commit nur nach Freigabe durch den Nutzer (Vorgabe: vor Commits fragen).
