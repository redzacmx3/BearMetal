# Architektur

## Grundidee

BearMetal misst llama.cpp **so, wie es im Alltag läuft**: ein llama-server im Router-Modus in Docker, die
Modelle als Presets in einer `models.ini`, angesprochen über die OpenAI-kompatible API. Gemessen wird nicht
ein nachgebauter Testaufbau, sondern der echte Container mit den echten Einstellungen. BearMetal startet ihn
dafür je Backend (Vulkan oder ROCm) neu, lädt das Modell, misst und stellt am Ende den Ausgangszustand wieder her.

Alles ist reines Python (3.10+, nur Standardbibliothek). Es gibt keine Abhängigkeiten außer Docker.

## Aufbau

```
bearmetal.py                 Einstieg: verteilt die Befehle an die Module
bearmetal_lib/
  common.py                 Datenordner (BEARMETAL_DATA), GPU-Sensoren (sysfs), Docker-Compose-Steuerung,
                            Health-Check, Benchmark-Sperre
  ui.py                     gemeinsame Optik aller HTML-Seiten (Farben, Logo, Tabs, Lauf-Status, Dunkel/Hell)
  assets/                   Logo und Bilder von Bainchy (von serve unter /assets/ ausgeliefert)

  schreiben.py              Befehl schreiben: vier Schreibaufträge, Formvorgaben per Code, Sterne von Hand (blind)
  szene.py                  Befehl lachsfang: ein kreativer Prompt, Ergebnis als Galerie, Sterne von Hand;
                            Register SZENEN, darin die archivierte Giraffe (zählt nicht mehr)
  parcours.py               Befehl parcours: Tempo-Messung (Chat, Prompt-Tempo, Agenten-Schleife, Generierung, Vision)
  korrektheit.py            Befehl korrektheit: KL-Divergenz und Perplexity mit llama-perplexity, Vulkan gegen ROCm
  aufgabenlauf.py           Befehl aufgaben: führt die Qualitätsaufgaben aus und schreibt Berichte
  aufgaben/                 aktueller Aufgabensatz (ein Modul je Bereich, siehe unten)
  aufgaben_v2/              eingefrorener Satz v2 (nicht mehr ändern)

  ratings.py                Befehl rate: Sterne von Hand
  rangliste.py              Befehl rangliste: sammelt alle Läufe, Versionen, Wertungen, Empfehlungen
  streuung.py               Schwankung (95-%-Bereich), Konstanz, gepaarter Backend-Vergleich
  stats.py                  Befehl stats: Statistik über alle Läufe
  abgleich.py               Befehl abgleich: Spearman gegen öffentliche Ranglisten (abgleich.json)

  serve.py                  Befehl serve: Webserver auf results/ (Port 8090)
  start.py                  Startseite: Bainchys Empfehlung je Einsatzgebiet, Messwerte, Warnungen
  lauf_page.py              Seite /lauf: Formular, Warteschlange, Lücken, Log
  status_page.py            Seite /status: BearMetal-Version, llama-server, Docker, GPU, Code-Sandbox
  jobs.py                   Warteschlange: ein Job zur Zeit, übersteht Neustarts, Logs in results/jobs/
abgleich.json               öffentliche Vergleichswerte (Vorlage: abgleich.beispiel.json)
Dockerfile                  Image: Python plus Docker-CLI mit Compose-Plugin
deploy/                     compose.yml und env.beispiel für den Server
.github/workflows/image.yml Image bauen und nach ghcr.io schieben, nur von Hand gestartet

im Datenordner (BEARMETAL_DATA, ohne Docker der Projektordner):
eigene/                     optionale eigene Testfälle (JSON), siehe eigene/README.md
results/                    alle Messergebnisse (nicht im Repo)
data/                       heruntergeladene Daten, z. B. wikitext-2 (nicht im Repo)
tmp/                        Arbeitsordner von Sandbox und Werkstatt (nur im Container)
```

## Ablauf einer Messung

1. **Sperre holen** (`common.bench_lock`, Datei `results/.lauf.lock`). Konsole und Weboberfläche teilen sie,
   damit nie zwei Benchmarks gleichzeitig die GPU benutzen.
2. **Compose-Projekt finden.** Projektordner und Compose-Datei liest BearMetal aus den Labels des laufenden
   Containers (`--container`, Standard `llamav2`).
3. **Backend starten.** `docker compose up` mit `LLAMA_BACKEND=server-vulkan` bzw. `server-rocm`, danach auf
   `/health` warten. Ein frischer Start sorgt für leeres VRAM.
4. **Modell laden** über den Router. Es lädt mit der `ctx-size` aus der `models.ini`; der VRAM-Wert gilt also
   für den vollen Kontext.
5. **Messen.** Ein `Sampler` liest alle 0,25 s VRAM, GTT und Leistung aus sysfs. Tempo kommt aus den
   `timings` von llama-server, Energie aus der Leistung über die Zeit.
6. **Aufräumen.** Zum Schluss startet wieder das Standard-Backend aus der `.env`. Ergebnisdateien bekommt der
   aufrufende Benutzer, auch wenn mit `sudo` gestartet wurde.

## Qualitätsaufgaben (`aufgaben/`)

Jeder Bereich ist ein Modul mit `generate(profil, seed) -> [Task]`. Alle Daten entstehen aus einem
Zufallsgenerator mit festem Seed: gleicher Seed, gleiche Aufgaben; neuer Seed, neue Namen und Zahlen. Ein Modell
kann die Lösungen also nicht auswendig kennen, und jeder Lauf ist wiederholbar.

Eine `Task` enthält:

| Feld | Bedeutung |
|---|---|
| `id`, `bereich` | z. B. `code/tabelle`, `code` |
| `prompt` | Text an das Modell |
| `check(antwort, umgebung)` | gibt `(punkte 0..1, detail)` zurück |
| `reference` | eine richtige Antwort, für den Selbsttest |
| `falsche` | typische falsche Lösungen; der Selbsttest verlangt weniger als volle Punkte |
| `max_tokens`, `meta` | optionale Grenzen, z. B. `meta["max_schritte"]` |
| `tools`, `world_factory`, `reference_calls` | nur für Werkzeug-Aufgaben (Agent, Werkstatt) |

Werkzeug-Aufgaben bekommen je Versuch eine frische Umgebung (`world_factory(sandbox=...)`). Das Modell ruft
Werkzeuge im OpenAI-Format auf, geprüft wird der Endzustand der Umgebung, nicht der Text der Antwort.

Code des Modells läuft in `sandbox.py`: ein Wegwerf-Container `python:3.12-alpine` ohne Netz. Für Tests ohne
Docker gibt es `--sandbox lokal` (nur auf dem eigenen Rechner verwenden).

### Einen neuen Bereich anlegen

1. Modul `bearmetal_lib/aufgaben/<bereich>.py` mit `generate(profil, seed)` schreiben. Jede Aufgabe braucht
   eine `reference`, die ihren eigenen `check` besteht, und mindestens zwei `falsche`, die ihn nicht bestehen.
2. In `aufgaben/__init__.py`: Bereich in `BEREICHE`, `VERSIONEN` (Start mit `"1"`), `generate()` und beiden
   `PROFILES` eintragen.
3. In `rangliste.py`: Gewicht in `GEWICHTE`, bei Bedarf in die Empfehlungen (`EINSATZ`) aufnehmen.
4. In `abgleich.py`: bei Bedarf in `STANDARD_ZUORDNUNG`.
5. `python3 bearmetal.py aufgaben --selbsttest` muss grün sein.

### Versionen

Jeder Bereich hat eine eigene Version (`VERSIONEN`). Sie steigt nur, wenn sich Aufgaben oder Bewertung dieses
Bereichs ändern. Die Rangliste wertet je Bereich nur diese Version (ältere Stände: `rangliste.SAETZE`); Ergebnisse unveränderter
Bereiche bleiben gültig. Der Satz v2 liegt eingefroren in `aufgaben_v2/` und ist mit `--satz v2` weiter
messbar. Er darf nicht mehr geändert werden, sonst sind alte und neue v2-Ergebnisse nicht mehr vergleichbar.

## Ergebnisse und Auswertung

Jeder Lauf schreibt nach `results/<befehl>/<JJJJMMTT-HHMM>/`. Für `aufgaben` sind das:

- `results.json`: eine Zeile je Modell, Backend und Bereich (Sterne, Kurve, Tempo, VRAM, Energie, Version)
- `attempts.json`: jeder einzelne Versuch (Status, Punkte, Detail, Tokens, Zeit)
- `antworten/<backend>/<modell>/*.md`: Prompt, Bewertung, Werkzeug-Aufrufe, Denkprozess, Antwort
- `index.html`: Bericht

`rangliste.collect()` liest alle Läufe, filtert nach Version und Profil und liefert je Modell und Backend einen
Eintrag. Darauf bauen Rangliste, Empfehlungen, Statistik und Abgleich auf. Es gibt keine Datenbank: die
Ergebnisordner sind die Wahrheit, alles andere wird bei Bedarf neu berechnet.

## Weboberfläche

`serve.py` ist ein `http.server` ohne Anmeldung, gedacht nur fürs Heimnetz. Seiten: Startseite mit
Bainchys Empfehlung (`start.py`), `/berichte` (alle Läufe), Lachsfang mit Sternen (`/lachsfang/<lauf>/`, Archiv unter `/giraffe/`), Texte blind bewerten (`/schreiben/<lauf>/`), `/rangliste`, `/stats`, `/lauf`, `/status`
sowie die Ergebnisordner selbst. Die Startseite rechnet mit denselben Funktionen wie die Rangliste
(`rangliste.empfehlungen`) und fügt nur die Sätze von Bainchy und die Warnungen hinzu („lohnt sich nicht“: ein
anderes Modell ist mindestens so gut und braucht höchstens 40 % des Stroms; empfohlene Modelle sind
ausgenommen). Ältere Berichte bekommen beim Ausliefern die aktuelle Optik (`ui.inject`). Der Assistent
(`assistent.py`, `/api/assistent`) sammelt, was den Ranglisten fehlt (Aufgaben, Lachsfang, Schreiben,
Parcours, offene Bewertungen), zieht ab, was wartende oder laufende Jobs schon abdecken, und reiht den Rest als
wenige Jobs ein. Die Lauf-Seite zeigt ihn oben, nur wenn etwas fehlt; Start- und Ranglistenseite verlinken ihn. Dieselbe
Auswertung liefert die Modellkarten im Reiter `/modelle` (`modelle_page.py`, `assistent.karten`): je Modell und
Backend, welche Tests gemessen, teilweise, offen, eingereiht oder noch ohne Sterne sind.

**Löschen:** `loeschen.py` entfernt einen Abschnitt aus der models.ini (Kommentare direkt darüber gehören dazu,
alle anderen Zeilen bleiben byte-gleich), findet die Ergebnisse eines Modells (Zeilen in `results.json`,
`summary.json`, `attempts.json`, CSV-Dateien, Bewertungen in `ratings.json`, eigene Dateien und Ordner nach
`slug(Modell)`, Korrektheits-Logs, `modellinfo/<Modell>.json`) und die Modelldatei (alle Teile, im HF-Cache Symlink
und Blob) samt Einträgen, die dieselbe Datei nutzen. Der Job `loeschen` ändert die models.ini wie der Import mit
Sicherung und Rücksicherung; erst wenn llama läuft und das Modell nicht mehr anbietet, wandern Ergebnisse nach
`results/papierkorb/<Zeit>-<Modell>/` (mit `manifest.json`) und Dateien werden gelöscht.

**Modelle und Import:** `modelle.py` listet jedes Modell aus der models.ini und aus `/v1/models` (HF-Cache) und
speichert den Schalter „in Testauswahl“ in `results/modelle/auswahl.json` (Standard: models.ini an, HF-Cache aus).
Er wirkt auf die Modellauswahl der Lauf-Seite und den Assistenten, nicht auf Rangliste und Empfehlungen.
`hf_import.py` sucht GGUF-Repos auf huggingface.co, listet Quantisierungen mit Größe (passt, wenn höchstens 28 GiB)
und schlägt einen Abschnitt vor (`hf=`, Kontext, MTP, Sampling aus der Modellkarte). „Übernehmen“ reiht den Befehl
`import` als Job ein: Er wartet wie jeder Test, sichert die models.ini als `models.ini.bak-<Zeit>`, hängt den
Abschnitt an, startet llama per compose neu und prüft 180 s lang, ob der Name in `/v1/models` erscheint; sonst
spielt er die Sicherung zurück. Optional lädt er das Modell einmal (Download in den Cache von llama-server).

**Modell-Info** (`modellinfo.py`, Seite `modell_page.py`): liest den Kopf der GGUF-Datei (eigener kleiner Leser,
ohne Abhängigkeiten) und fragt huggingface.co nach Repo-Daten, Modellkarte und `generation_config.json` des
Basismodells. Bei Unsloth-Repos liest er dazu die in der Modellkarte verlinkte Anleitung auf unsloth.ai (Sampling und
die Optionen in `DOKU_OPTIONEN`, nie Pfade oder Ports). Das Ergebnis liegt in `modellinfo/<Modell>.json` im Datenordner und wird nur auf Knopfdruck neu
geholt. `vorschlaege()` vergleicht Preset, Info und eigene Messungen (Korrektheit, Token-Abbrüche, VRAM aus dem
Parcours) nach festen Regeln; die Seite zeigt Grund, Quelle und Zeilen zum Kopieren. Die models.ini wird nur
gelesen.

Läufe aus dem Browser gehen in eine Warteschlange (`jobs.py`). Ein Wächter-Prozess startet immer nur einen
Job, schreibt Zustand und Log nach `results/jobs/` und arbeitet auch weiter, wenn `serve` neu startet.

## Auto-Tuning

`autotuning.py` sucht Kombinationen, `vergleich.py` liefert Testeinträge, Messung, Regeln für „klar besser“ und den Bericht.
`schritte()` baut den Plan aus `modellinfo.vorschlaege()`, `suchen()` arbeitet ihn ab und kennt weder Server noch Dateien
(sie bekommt eine Messfunktion), `_Stand` misst über Testeinträge in der models.ini. Die Quellen für die KI sind fremde
Texte und können Anweisungen enthalten: `ki_auswerten()` lässt deshalb nur Werte aus `OPTIONEN` mit wörtlichem Zitat durch.
Neue llama.cpp-Optionen für die KI gehören in diese Liste, nie Pfade, Adressen oder Dateinamen.
