# Einstellungen vergleichen (Stufe 3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Job misst mehrere Werte einer Einstellung eines Modells gegen die jetzige Einstellung und zeigt das Ergebnis als Bericht mit Empfehlung und „Übernehmen“.

**Architecture:** Neues Modul `bearmetal_lib/vergleich.py` mit reinen Funktionen (Varianten, Auswertung, Testeintrag) und dem Befehl `bearmetal.py vergleichen`. Der Befehl schreibt je Variante einen vorübergehenden Abschnitt in die models.ini (Bausteine aus `hf_import`/`loeschen`) und startet `parcours`/`aufgaben` als Unterprozess mit `--out` in den Vergleichsordner. `jobs.py`/`serve.py` reihen ein und übernehmen; `modell_page.py` und die Berichte-Seite zeigen an.

**Tech Stack:** Python 3.12 Standardbibliothek, unittest, bestehende Seiten-Helfer in `ui.py`.

**Spec:** `docs/superpowers/specs/2026-12-20-einstellungen-vergleichen-design.md`

## Global Constraints

- Nur Standardbibliothek; Tests: `python -m unittest discover -s tests -t .` (CI führt sie vor jedem Image aus).
- models.ini nur über `hf_import.sicherung`, `hf_import.schreiben`/`anhaengen`, `loeschen.abschnitt_entfernen`; Neustart über `hf_import._neu_starten`, Warten über `hf_import._warte_auf`.
- Testeintrag-Name: `f"{model} · Test {n}"` (Mittelpunkt U+00B7), n ab 1; Referenz ist Variante 0 und nutzt den echten Eintrag.
- Höchstens 4 Werte plus Referenz; ein Wert gleich dem jetzigen fällt weg.
- Gleichauf: Tempo/Energie < 5 % Abstand; Sterne: Abstand ≤ max(± beider). VRAM nie gleichauf.
- Zeitgrenze je Variante: max(2 × Referenzdauer desselben Backends, 900 s); Referenz: max(2 × Schätzung, 900 s), ohne Schätzung keine.
- Reserve für Kontext-Sieger: VRAM-Spitze ≤ Kartengröße − 1,5 GB (`modellinfo.RESERVE_GB`).
- Ausgabe unter `RESULTS / "vergleich" / f"{zeit}-{slug(model)}"`; `"vergleich"` in `loeschen.NICHT_DURCHSUCHEN`.
- UI-Texte deutsch, im Stil der bestehenden Seiten; JS muss den Syntax-Test (`tests/test_js_syntax.py`) bestehen.

## Review Focus

1. Stopp mitten in einer Variante (SIGINT während `parcours` läuft) → Testeintrag weg, llama neu gestartet, Bericht mit fertigen Varianten, Job „gestoppt“. (Test in Task 4)
2. Modellname mit „/“ oder Leerzeichen (HF-Name wäre ausgeschlossen, aber `Qwen4 - Fast`) → Ordner- und Abschnittsnamen korrekt, `abschnitt_entfernen` trifft nur den Testabschnitt. (Test in Task 3)
3. Wert gleich der Referenz oder doppelt eingegeben → wird verworfen, keine zwei identischen Varianten. (Test in Task 1)
4. Eine Variante scheitert beim Laden (VRAM voll, ungültiger Wert) → als abgebrochen markiert, nächste Variante läuft, kein Sieger daraus. (Test in Task 2 und 4)
5. `/api/vergleich/uebernehmen` mit manipulierter Varianten-Nummer oder fremdem Bericht → abgelehnt; Werte kommen nur aus `vergleich.json`. (Test in Task 5)

---

### Task 1: Einstellungen und Varianten

**Files:**
- Create: `bearmetal_lib/vergleich.py`
- Test: `tests/test_vergleich.py`

**Interfaces:**
- Produces:
  - `EINSTELLUNGEN: dict[str, dict]` – Schlüssel `ubatch`, `ctx`, `mtp`, `draft`, `kv`, `temp`, `top-p`, `top-k`, `effort`, `reasoning`; je Eintrag `titel: str`, `art: "tempo"|"qualitaet"`, `schluessel: list[str]` (ini-Schlüssel), `haupt: str` (`"pp"`, `"ctx"`, `"gen"`, `"sterne"`).
  - `verfuegbar(preset: dict) -> list[str]` – Einstellungen für diesen Eintrag (`mtp`/`draft` nur mit `spec-type`).
  - `werte_vorschlag(einstellung: str, preset: dict, ctx_passt: list[int] | None = None) -> list[str]`
  - `varianten(einstellung: str, werte: list[str], preset: dict) -> list[dict]` – `[{"nr": 0, "werte": {}}, {"nr": 1, "werte": {ini_schluessel: wert|None}} …]`; `None` heißt „Zeile entfernen“ (MTP aus).
  - `testname(model: str, nr: int) -> str`, `ist_testname(name: str) -> bool`

- [ ] **Step 1: Write the failing tests** in `tests/test_vergleich.py`, class `Varianten`:

```python
P = {"hf": "a/b:Q4", "ubatch-size": "2048", "batch-size": "2048", "ctx-size": "65536",
     "spec-type": "draft-mtp", "cache-type-k": "q8_0", "cache-type-v": "q8_0"}

def test_ubatch_setzt_beide(self):
    v = V.varianten("ubatch", ["1024", "4096"], P)
    self.assertEqual([x["nr"] for x in v], [0, 1, 2])
    self.assertEqual(v[1]["werte"], {"ubatch-size": "1024", "batch-size": "1024"})

def test_referenzwert_und_doppelte_fallen_weg(self):
    v = V.varianten("ubatch", ["2048", "1024", "1024"], P)
    self.assertEqual([x["werte"].get("ubatch-size") for x in v[1:]], ["1024"])

def test_hoechstens_vier(self):
    with self.assertRaises(ValueError):
        V.varianten("top-k", ["1", "2", "3", "4", "5"], P)

def test_mtp_aus_entfernt_zeile(self):
    v = V.varianten("mtp", ["aus"], P)
    self.assertEqual(v[1]["werte"], {"spec-type": None, "spec-draft-n-max": None})

def test_mtp_nur_mit_spec_type(self):
    self.assertNotIn("mtp", V.verfuegbar({"hf": "a/b:Q4"}))
    self.assertIn("mtp", V.verfuegbar(P))

def test_kv_setzt_k_und_v(self):
    self.assertEqual(V.varianten("kv", ["f16"], P)[1]["werte"], {"cache-type-k": "f16", "cache-type-v": "f16"})

def test_ctx_vorschlag_nur_was_passt(self):
    self.assertEqual(V.werte_vorschlag("ctx", P, ctx_passt=[32768, 65536]), ["32768"])

def test_ungueltiger_wert(self):
    with self.assertRaises(ValueError):
        V.varianten("ubatch", ["viel"], P)

def test_testname(self):
    self.assertEqual(V.testname("Qwen4 - Fast", 2), "Qwen4 - Fast · Test 2")
    self.assertTrue(V.ist_testname("Qwen4 - Fast · Test 2"))
    self.assertFalse(V.ist_testname("Qwen4 - Fast"))
```

- [ ] **Step 2: Run** `python -m unittest tests.test_vergleich -v` – Expected: FAIL, `ModuleNotFoundError: bearmetal_lib.vergleich`.

- [ ] **Step 3: Implement** in `bearmetal_lib/vergleich.py` per Spec-Tabelle „Einstellungen“. Werte prüfen: ubatch/ctx/top-k/draft ganze Zahlen > 0; temp 0–2, top-p 0–1 (Zahl); kv ∈ {f16, q8_0, q4_0}; effort ∈ {low, medium, high, xhigh}; reasoning ∈ {on, off}; mtp ∈ {an, aus} (an = `spec-type` des Eintrags, wenn er fehlt `draft-mtp`). Referenzvergleich zahlenweise (`"1.0" == "1"`), wie `modellinfo` es bei Vorschlägen tut. temp-Vorschlag: jetziger Wert ±0,3, auf [0, 2] begrenzt, ohne Duplikate.

- [ ] **Step 4: Run** `python -m unittest tests.test_vergleich -v` – Expected: PASS.

- [ ] **Step 5: Commit** `git add bearmetal_lib/vergleich.py tests/test_vergleich.py && git commit -m "Vergleich: Einstellungen und Varianten"`

---

### Task 2: Auswertung und Sieger

**Files:**
- Modify: `bearmetal_lib/vergleich.py`
- Test: `tests/test_vergleich.py` (class `Auswertung`)

**Interfaces:**
- Consumes: `EINSTELLUNGEN` (Task 1)
- Produces:
  - `messwerte(parcours_summary: dict | None, aufgaben_rows: list | None) -> dict` – Schlüssel `gen`, `pp`, `antwort_s`, `vram_gb`, `energie_wh`, `sterne`, `sterne_pm`, `ctx`, `fehler: list[str]`, `abgebrochen: str | None`.
  - `gleichauf(mass: str, a: dict, b: dict) -> bool`
  - `sieger(einstellung: str, ergebnisse: dict[int, dict[str, dict]], karte_gb: float) -> dict` – `ergebnisse[nr][backend] = messwerte`; Rückgabe `{"nr": int | None, "grund": str}`.

- [ ] **Step 1: Write the failing tests**

```python
def m(gen=40, pp=900, sterne=None, pm=None, vram=20, fehler=(), ab=None, ctx=65536):
    return {"gen": gen, "pp": pp, "antwort_s": 30, "vram_gb": vram, "energie_wh": 10, "sterne": sterne,
            "sterne_pm": pm, "ctx": ctx, "fehler": list(fehler), "abgebrochen": ab}

def test_messwerte_aus_parcours(self):
    s = {"chat": {"tg_tok_s": 40}, "gen": {"tg_tok_s": 41.5}, "pp16384": {"pp_tok_s": 950},
         "agent": {"total_s": 12}, "vram_peak_mib": 20480, "energy_wh": 3.2, "ctx": 65536, "errors": []}
    w = V.messwerte(s, None)
    self.assertEqual((w["gen"], w["pp"], w["vram_gb"], w["antwort_s"]), (41.5, 950, 20.0, 12))

def test_messwerte_sterne_gewichtet(self):
    rows = [{"bereich": "agent", "stars_auto": 5.0, "ci95": 0.2}, {"bereich": "kontext", "stars_auto": 4.0, "ci95": 0.4}]
    w = V.messwerte(None, rows)
    self.assertAlmostEqual(w["sterne_pm"], 0.3)

def test_gleichauf_tempo_fuenf_prozent(self):
    self.assertTrue(V.gleichauf("gen", m(gen=40), m(gen=41.9)))
    self.assertFalse(V.gleichauf("gen", m(gen=40), m(gen=42.1)))

def test_gleichauf_sterne_mit_streuung(self):
    self.assertTrue(V.gleichauf("sterne", m(sterne=4.5, pm=0.3), m(sterne=4.7, pm=0.1)))
    self.assertFalse(V.gleichauf("sterne", m(sterne=4.2, pm=0.1), m(sterne=4.7, pm=0.1)))

def test_vram_nie_gleichauf(self):
    self.assertFalse(V.gleichauf("vram_gb", m(vram=20), m(vram=20.1)))

def test_sieger_muss_alle_backends_schlagen(self):
    e = {0: {"vulkan": m(pp=900), "rocm": m(pp=900)}, 1: {"vulkan": m(pp=1200), "rocm": m(pp=910)}}
    self.assertIsNone(V.sieger("ubatch", e, 32)["nr"])

def test_sieger_klar(self):
    e = {0: {"vulkan": m(pp=900)}, 1: {"vulkan": m(pp=1200)}, 2: {"vulkan": m(pp=1000)}}
    self.assertEqual(V.sieger("ubatch", e, 32)["nr"], 1)

def test_abgebrochen_nie_sieger(self):
    e = {0: {"vulkan": m(pp=900)}, 1: {"vulkan": m(pp=1200, ab="VRAM voll")}}
    self.assertIsNone(V.sieger("ubatch", e, 32)["nr"])

def test_kein_sieger_heisst_behalten(self):
    e = {0: {"vulkan": m(gen=40)}, 1: {"vulkan": m(gen=40.5)}}
    self.assertIn("behalten", V.sieger("draft", e, 32)["grund"])

def test_ctx_groesster_der_passt(self):
    e = {0: {"vulkan": m(ctx=65536, vram=22)}, 1: {"vulkan": m(ctx=131072, vram=26)},
         2: {"vulkan": m(ctx=262144, vram=31)}}
    self.assertEqual(V.sieger("ctx", e, 32)["nr"], 1)  # 31 > 32 - 1.5

def test_qualitaet_sterne_klar_schlechter_verliert(self):
    e = {0: {"vulkan": m(sterne=4.8, pm=0.1)}, 1: {"vulkan": m(sterne=4.2, pm=0.1)}}
    self.assertIsNone(V.sieger("kv", e, 32)["nr"])
```

- [ ] **Step 2: Run** `python -m unittest tests.test_vergleich -v` – Expected: FAIL (`AttributeError: messwerte`).

- [ ] **Step 3: Implement.** Sterne über `rangliste._gewichtet({bereich: stars_auto})`, `sterne_pm` = Mittel der vorhandenen `ci95`. `abgebrochen`: Parcours mit `load:`-Fehler → „Laden fehlgeschlagen“; Fehler und VRAM-Spitze ≥ Karte − `modellinfo.VOLL_GB` → „VRAM voll“; sonst erster Fehler gekürzt. Höher-ist-besser für `gen`, `pp`, `sterne`; niedriger für `antwort_s`, `energie_wh`.

- [ ] **Step 4: Run** – Expected: PASS.

- [ ] **Step 5: Commit** `git commit -am "Vergleich: Auswertung und Sieger"` (plus neue Testklasse).

---

### Task 3: Testeintrag und Reste

**Files:**
- Modify: `bearmetal_lib/vergleich.py`, `bearmetal_lib/loeschen.py` (`NICHT_DURCHSUCHEN` um `"vergleich"`)
- Test: `tests/test_vergleich.py` (class `Testeintrag`)

**Interfaces:**
- Consumes: `testname`, `ist_testname` (Task 1); `loeschen.abschnitt_entfernen(text, name)`, `hf_import.werte_setzen(text, name, werte)`
- Produces:
  - `testabschnitt(ini_text: str, model: str, nr: int, werte: dict) -> str` – Abschnittstext `[<testname>]` mit den Zeilen des Modell-Abschnitts, geänderte Werte ersetzt, `None`-Werte entfernt.
  - `reste(ini_text: str) -> list[str]` – Namen liegengebliebener Testabschnitte.

- [ ] **Step 1: Write the failing tests**

```python
INI = "[*]\nctx-size = 8192\n\n[Qwen4 - Fast]\nhf = a/b:Q4\nspec-type = draft-mtp\ntemp = 0.7\n\n[Andere]\nmodel = /m/a.gguf\n"

def test_kopie_mit_werten(self):
    t = V.testabschnitt(INI, "Qwen4 - Fast", 1, {"temp": "1.0", "spec-type": None})
    self.assertTrue(t.startswith("[Qwen4 - Fast · Test 1]\n"))
    self.assertIn("temp = 1.0", t)
    self.assertNotIn("spec-type", t)
    self.assertIn("hf = a/b:Q4", t)

def test_neuer_schluessel_wird_ergaenzt(self):
    self.assertIn("top-k = 40", V.testabschnitt(INI, "Qwen4 - Fast", 1, {"top-k": "40"}))

def test_reste(self):
    text = INI + "\n[Qwen4 - Fast · Test 3]\nhf = a/b:Q4\n"
    self.assertEqual(V.reste(text), ["Qwen4 - Fast · Test 3"])

def test_entfernen_trifft_nur_testabschnitt(self):
    text = INI + "\n[Qwen4 - Fast · Test 1]\nhf = a/b:Q4\n"
    rest = L.abschnitt_entfernen(text, "Qwen4 - Fast · Test 1")
    self.assertEqual(rest.strip(), INI.strip())

def test_vergleich_ordner_wird_beim_loeschen_nicht_durchsucht(self):
    self.assertIn("vergleich", L.NICHT_DURCHSUCHEN)
```

- [ ] **Step 2: Run** – Expected: FAIL.
- [ ] **Step 3: Implement** `testabschnitt` mit `hf_import.werte_setzen` auf einer Kopie, bei `None` die Zeile streichen; Abschnittsname über `testname`. Den Text durch `hf_import.pruefen(text, vorhandene)` schicken, bevor er zurückgegeben wird.
- [ ] **Step 4: Run** `python -m unittest discover -s tests -t .` – Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -am "Vergleich: Testeintrag und Reste"`.

---

### Task 4: Befehl `vergleichen`

**Files:**
- Modify: `bearmetal_lib/vergleich.py`, `bearmetal.py` (Befehl `"vergleichen": vergleich.main`)
- Test: `tests/test_vergleich_job.py`

**Interfaces:**
- Consumes: Tasks 1–3; `hf_import.sicherung/anhaengen/schreiben/_compose_args/_neu_starten/_warte_auf/_ini_pfad`; `loeschen.abschnitt_entfernen`
- Produces:
  - CLI `bearmetal.py vergleichen --model=M --einstellung=E --werte W [W …] --backends B [B …] [--code] [--container] [--port]` und `bearmetal.py vergleichen --aufraeumen`.
  - Ausgabe `RESULTS/vergleich/<YYYYMMDD-HHMM>-<slug>/vergleich.json`: `{"model", "einstellung", "backends", "varianten": [{"nr", "werte", "ergebnisse": {backend: messwerte}}], "sieger": {...}, "start", "ende", "gestoppt": bool}` und `index.html`.
  - Die letzte Logzeile nennt `results/vergleich/<ordner>/`, damit `jobs._ergebnis` den Link findet (`index.html` anhängen, `vergleich` nicht in der Ausnahmeliste).
  - `_teillauf(art: str, args: list[str], grenze_s: float | None) -> tuple[int, bool]` – startet `bearmetal.py <art> …` als Unterprozess, gibt (rc, zeit_ueberschritten) zurück; bei Überschreitung SIGINT, nach 60 s SIGKILL.

- [ ] **Step 1: Write the failing tests.** Fixture wie `tests/test_loeschen.Job` (temp `BEARMETAL_MODELS_INI`, `RESULTS`, gemockte `_compose_args`, `_neu_starten`, `_warte_auf` → True, `time.sleep`). `_teillauf` gemockt: schreibt eine passende `summary.json` bzw. `results.json` in das übergebene `--out` und gibt `(0, False)` zurück.

```python
def test_ablauf_referenz_dann_varianten_ini_wie_vorher(self):
    vorher = self.ini.read_bytes()
    V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "4096", "--backends", "vulkan"])
    self.assertEqual(self.ini.read_bytes(), vorher)
    j = json.loads(next(self.results.glob("vergleich/*/vergleich.json")).read_text("utf-8"))
    self.assertEqual([v["nr"] for v in j["varianten"]], [0, 1, 2])
    self.assertEqual(self.teil.call_args_list[0].args[1][self.teil.call_args_list[0].args[1].index("--models") + 1], "Qwen4")
    self.assertIn("Qwen4 · Test 1", str(self.teil.call_args_list[1]))

def test_qualitaet_startet_auch_aufgaben(self):
    V.main(["--model=Qwen4", "--einstellung=kv", "--werte", "f16", "--backends", "vulkan"])
    arten = [c.args[0] for c in self.teil.call_args_list]
    self.assertEqual(arten.count("aufgaben"), 2)
    aufg = next(c.args[1] for c in self.teil.call_args_list if c.args[0] == "aufgaben")
    self.assertNotIn("code", aufg)

def test_stopp_raeumt_auf(self):
    self.teil.side_effect = [(0, False), KeyboardInterrupt()]
    vorher = self.ini.read_bytes()
    with self.assertRaises((KeyboardInterrupt, SystemExit)):
        V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
    self.assertEqual(self.ini.read_bytes(), vorher)
    j = json.loads(next(self.results.glob("vergleich/*/vergleich.json")).read_text("utf-8"))
    self.assertTrue(j["gestoppt"])

def test_variante_laedt_nicht_naechste_laeuft(self):
    # Variante 1 erscheint nie in /v1/models
    self.warte.side_effect = [True, False, True]
    V.main(["--model=Qwen4", "--einstellung=ubatch", "--werte", "1024", "4096", "--backends", "vulkan"])
    j = json.loads(next(self.results.glob("vergleich/*/vergleich.json")).read_text("utf-8"))
    self.assertEqual(j["varianten"][1]["ergebnisse"]["vulkan"]["abgebrochen"], "Laden fehlgeschlagen")
    self.assertIn("vulkan", j["varianten"][2]["ergebnisse"])

def test_aufraeumen_entfernt_reste(self):
    self.ini.write_text(self.ini.read_text("utf-8") + "\n[Qwen4 · Test 2]\nhf = a/b:Q4\n", "utf-8")
    V.main(["--aufraeumen"])
    self.assertNotIn("· Test", self.ini.read_text("utf-8"))
    self.assertEqual(self.neu.call_count, 1)

def test_nur_eigener_eintrag(self):
    with self.assertRaises(SystemExit):
        V.main(["--model=unsloth/x:Q4", "--einstellung=ubatch", "--werte", "1024", "--backends", "vulkan"])
```

- [ ] **Step 2: Run** `python -m unittest tests.test_vergleich_job -v` – Expected: FAIL.
- [ ] **Step 3: Implement `main`.** Reihenfolge je Variante: (Variante ≥ 1) Sicherung, `anhaengen(testabschnitt)`, `_neu_starten`, `_warte_auf(testname)`; scheitert das Warten → `abgebrochen = "Laden fehlgeschlagen"` für alle Backends dieser Variante. Dann je Backend `_teillauf("parcours", [--models N, --backends B, --pp 4096 16384, --out <ordner>/v<nr>/parcours, --container, --port], grenze)` und bei Qualität `_teillauf("aufgaben", [--models N, --backends B, --profil schnell, --bereiche agent anweisungen extraktion kontext werkstatt (+ code), --out <ordner>/v<nr>/aufgaben, …], grenze)`. Danach Testabschnitt entfernen (`schreiben(ini, abschnitt_entfernen(...))`). Zeitgrenze laut Global Constraints; Referenzschätzung aus Task 5 (`dauer_schaetzung`) – bis Task 5 existiert, `None`. `finally`: Testabschnitt entfernen falls vorhanden, `_neu_starten` nur wenn ein Testabschnitt angehängt war, `vergleich.json` + `index.html` schreiben (Tabelle je Backend, Spalten laut Spec „Auswertung“, Sieger-Satz), Pfad als letzte Zeile ausgeben. `bench_lock()` wie `parcours` – die Teilläufe dürfen ihn nicht erneut verlangen: `_teillauf` setzt `BEARMETAL_LOCK_GEERBT=1`, und `common.bench_lock` kehrt bei gesetzter Variable sofort zurück (mit Test in `tests/test_vergleich_job.py`: `test_lock_wird_vererbt`).
- [ ] **Step 4: Run** `python -m unittest discover -s tests -t .` – Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -am "Vergleich: Befehl vergleichen mit Aufräumen"` (plus neue Testdatei).

---

### Task 5: Einreihen, Dauer, Übernehmen, Reste beim Start

**Files:**
- Modify: `bearmetal_lib/vergleich.py`, `bearmetal_lib/jobs.py`, `bearmetal_lib/serve.py`
- Test: `tests/test_vergleich_api.py`

**Interfaces:**
- Consumes: Tasks 1–4; `modellinfo.preset_von`, `jobs._einreihen`, `jobs.import_schreibbar`
- Produces:
  - `vergleich.dauer_schaetzung(model: str, art: str, backends: list, anzahl: int, code: bool) -> float | None` (Sekunden) – aus den letzten `parcours`- und `aufgaben`-Läufen des Modells je Backend (`wall_s` bzw. Summe der Bereiche).
  - `jobs.enqueue_vergleich(model: str, einstellung: str, werte: list, backends: list, code: bool) -> dict`
  - `jobs.enqueue_vergleich_uebernehmen(ordner: str) -> dict` – reiht `anpassen --model=M --setzen=k=v …` aus `vergleich.json["sieger"]` ein; bei `None`-Werten (MTP aus) bricht es mit „bitte von Hand entfernen“ ab **(meine Wahl: `anpassen` kann keine Zeilen löschen)**.
  - `vergleich.liste(model: str | None = None) -> list[dict]` – Berichte, neueste zuerst.
  - API: `GET /api/vergleich/plan?model=&einstellung=` → `{"verfuegbar", "werte", "art", "dauer_s"}`; `POST /api/vergleich` (model, einstellung, werte, backends, code); `POST /api/vergleich/uebernehmen` (ordner).
  - Beim Start von serve (`jobs.start_worker`): steht in der models.ini ein Testabschnitt und läuft kein `vergleichen`-Job, wird `vergleichen --aufraeumen` eingereiht.

- [ ] **Step 1: Write the failing tests**

```python
def test_nur_eigener_eintrag(self):  # preset_von → eigen=False
    with self.assertRaises(ValueError):
        jobs.enqueue_vergleich("unsloth/x:Q4", "ubatch", ["1024"], ["vulkan"], False)

def test_ein_vergleich_je_modell(self):
    jobs.enqueue_vergleich("Qwen4", "ubatch", ["1024"], ["vulkan"], False)
    with self.assertRaises(ValueError):
        jobs.enqueue_vergleich("Qwen4", "kv", ["f16"], ["vulkan"], False)

def test_argv(self):
    j = jobs.enqueue_vergleich("Qwen4", "kv", ["f16"], ["vulkan", "rocm"], True)
    self.assertEqual(j["befehl"].split()[0], "vergleichen")
    self.assertIn("--code", j["befehl"])

def test_uebernehmen_werte_aus_bericht(self):
    ordner = schreibe_bericht(self.results, sieger={"nr": 1}, varianten=[{"nr": 0, "werte": {}}, {"nr": 1, "werte": {"ubatch-size": "1024", "batch-size": "1024"}}])
    j = jobs.enqueue_vergleich_uebernehmen(ordner)
    self.assertIn("--setzen=ubatch-size=1024", j["befehl"])

def test_uebernehmen_ohne_sieger_oder_fremder_pfad(self):
    ordner = schreibe_bericht(self.results, sieger={"nr": None}, varianten=[{"nr": 0, "werte": {}}])
    with self.assertRaises(ValueError):
        jobs.enqueue_vergleich_uebernehmen(ordner)
    with self.assertRaises(ValueError):
        jobs.enqueue_vergleich_uebernehmen("../modelle")

def test_dauer_ohne_vorlauf(self):
    self.assertIsNone(vergleich.dauer_schaetzung("Neu", "tempo", ["vulkan"], 3, False))

def test_reste_beim_start_eingereiht(self):
    self.ini.write_text(INI + "\n[Qwen4 · Test 1]\nhf = a/b:Q4\n", "utf-8")
    jobs.reste_pruefen()
    self.assertEqual(jobs._state["jobs"][-1]["argv"], ["vergleichen", "--aufraeumen"])
```

- [ ] **Step 2: Run** `python -m unittest tests.test_vergleich_api -v` – Expected: FAIL.
- [ ] **Step 3: Implement.** `ordner` nur als bloßer Ordnername unter `RESULTS/vergleich` akzeptieren (`re.fullmatch(r"\d{8}-\d{4}-[\w.-]+", ordner)`), sonst ValueError. `enqueue_vergleich` prüft Werte über `vergleich.varianten` vor dem Einreihen und verlangt `import_schreibbar()["ok"]`. `jobs.reste_pruefen()` in `start_worker` aufrufen.
- [ ] **Step 4: Run** `python -m unittest discover -s tests -t .` – Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -am "Vergleich: einreihen, Dauer, übernehmen, Reste beim Start"`.

---

### Task 6: Oberfläche und Doku

**Files:**
- Modify: `bearmetal_lib/modell_page.py`, `bearmetal_lib/serve.py` (Berichte-Liste), `docs/ROADMAP.md`, `CHANGELOG.md`, `README.md`
- Test: `tests/test_vergleich_page.py`; `tests/test_js_syntax.py` deckt die Modellseite schon ab

**Interfaces:**
- Consumes: `/api/vergleich/plan`, `/api/vergleich`, `/api/vergleich/uebernehmen`, `vergleich.liste` (Task 5)
- Produces: Knopf „Einstellungen vergleichen…“ mit Dialog (Einstellung, Werte als Textfelder vorbelegt, Backends, „Code mitmessen“ nur bei Qualität, Dauer-Schätzung, „Einreihen“); Abschnitt „Letzte Vergleiche“ (Datum, Einstellung, Sieger-Satz, Link, „Übernehmen“ wenn Sieger); Liste „Vergleiche“ in Berichte (zugeklappt, letzte 5 wie die anderen Listen).

- [ ] **Step 1: Write the failing tests**

```python
def test_knopf_nur_mit_eigenem_eintrag(self):
    html = modell_page.page("Qwen4")            # eigener Eintrag
    self.assertIn("Einstellungen vergleichen", html)
    html = modell_page.page("unsloth/x:Q4")     # nur HF-Cache
    self.assertIn("erst über Import anlegen", html)

def test_letzte_vergleiche(self):
    schreibe_bericht(self.results, model="Qwen4", sieger={"nr": 1, "grund": "Einlesen +25 %"}, varianten=[{"nr": 0, "werte": {}}, {"nr": 1, "werte": {"ubatch-size": "1024", "batch-size": "1024"}}])
    html = modell_page.page("Qwen4")
    self.assertIn("Letzte Vergleiche", html)
    self.assertIn("Einlesen +25 %", html)

def test_berichte_liste(self):
    schreibe_bericht(self.results, model="Qwen4", sieger={"nr": None, "grund": "Kein klarer Sieger"}, varianten=[{"nr": 0, "werte": {}}, {"nr": 1, "werte": {"ubatch-size": "1024", "batch-size": "1024"}}])
    self.assertIn("Vergleiche", serve.berichte())
```

`schreibe_bericht(results, model="Qwen4", sieger=…, varianten=…) -> str` ist ein Test-Helfer in `tests/test_vergleich_api.py` (Task 5), der `vergleich.json` in `results/vergleich/<ordner>/` schreibt und den Ordnernamen zurückgibt; Task 6 importiert ihn von dort.

- [ ] **Step 2: Run** – Expected: FAIL.
- [ ] **Step 3: Implement.** Doku: Roadmap-Eintrag kürzen auf „Version 2: Quantisierung“ (offene Punkte aus Q15 bleiben), CHANGELOG-Abschnitt `## 0.5.0 · unveröffentlicht`, README-Satz unter „Modelle“.
- [ ] **Step 4: Run** `python -m unittest discover -s tests -t .` – Expected: all PASS (inkl. JS-Syntax).
- [ ] **Step 5: Browser-Prüfung** mit lokaler Kopie der Serverdaten (wie bei 0.3.9): Dialog öffnen, Werte für Qwen4 und Glimmer prüfen, Einreihen mit gemocktem Job-Start (kein echter Lauf), Bericht mit Testdaten ansehen.
- [ ] **Step 6: Commit** `git commit -am "Vergleich: Modellseite, Berichte, Doku"`.

---

## Abschluss

- `python -m unittest discover -s tests -t .` lokal und auf dem Server (tar-Kopie nach `/tmp`, wie bisher) – Expected: alle grün.
- Danach ein echter Vergleich erst nach Rücksprache (Version bauen, Container neu erstellen): Vorschlag `Qwen4`, Einstellung `ubatch`, Werte 1024 und 4096, nur Vulkan, etwa 20 Minuten.
