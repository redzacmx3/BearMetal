<p align="center"><img src="docs/bearmetal.png" width="120" alt="BearMetal"></p>

# BearMetal

Benchmarks für **llama.cpp im Router-Modus** (Docker, `--models-preset`) auf AMD-GPUs.
Vergleicht Modelle und die Backends **Vulkan** und **ROCm** auf derselben Hardware.

Entwickelt auf: Ubuntu 24.04, AMD Radeon AI PRO R9700 (gfx1201, 32 GB), Kernel 7.0 mit Inbox-amdgpu,
Images `ghcr.io/ggml-org/llama.cpp:server-vulkan` / `server-rocm`.

Der Name spielt mit „bare metal“: gemessen wird direkt auf der eigenen Hardware, ohne Cloud. Das Maskottchen
**Bainchy** (der Bär) sagt auf der Startseite in Alltagssprache, welches Modell wofür passt; darunter stehen die
Messwerte. Bis Version 0.1 hieß das Projekt `baenchie`.

**Schnellstart mit Docker** (Einzelheiten in [docs/BETRIEB.md](docs/BETRIEB.md)):

```bash
mkdir -p ~/bearmetal && cd ~/bearmetal
curl -fsSLO https://raw.githubusercontent.com/redzacmx3/BearMetal/main/deploy/compose.yml
curl -fsSL https://raw.githubusercontent.com/redzacmx3/BearMetal/main/deploy/env.beispiel -o .env
nano .env && sudo docker compose up -d      # danach http://<server>:8090
```

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [docs/BETRIEB.md](docs/BETRIEB.md) | Docker-Image und direkte Installation, Compose- und models.ini-Anforderungen, Umzug, Fehlersuche |
| [docs/METHODIK.md](docs/METHODIK.md) | was gemessen wird, Bewertung, Statistik, faire Vergleiche, Grenzen |
| [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md) | Aufbau des Codes, Ablauf einer Messung, neuen Aufgabenbereich anlegen |
| [docs/ERKENNTNISSE.md](docs/ERKENNTNISSE.md) | Ergebnisse der bisherigen Läufe und des Abgleichs |
| [docs/ROADMAP.md](docs/ROADMAP.md) | geplante Erweiterungen |
| [eigene/README.md](eigene/README.md) | eigene Testfälle schreiben |
| [CHANGELOG.md](CHANGELOG.md) | Änderungen je Version |

## Befehle

| Befehl | Was er macht |
|---|---|
| `lachsfang` | Ein Prompt (ein Bär fängt am Wasserfall springende Lachse, als Three.js-Szene) pro Modell und Backend. Ergebnis: HTML-Galerie zum Ansehen, dazu Tempo, VRAM, Energie. Ersetzt seit 0.2.0 den Giraffen-Test; dessen Läufe bleiben unter `/giraffe/` als Archiv ansehbar, zählen aber nicht mehr. |
| `schreiben` | Kreatives Schreiben auf Deutsch: Kurzgeschichte, Akrostichon-Gedicht, Werbetext, persönlicher Brief. Formvorgaben (Länge, Pflicht- und Verbotswörter, Anfang, Schluss) prüft der Code, die Qualität bewertest du **blind** im Browser unter `/schreiben/<lauf>/`: ohne Modellnamen, in zufälliger Reihenfolge, Aufdecken per Knopf. Verfehlte Vorgaben deckeln die Sterne (eine: höchstens 3, mehrere: höchstens 1). Standard nur Vulkan. `--selbsttest` prüft die Prüfer, `--zeige <auftrag>` zeigt einen Prompt. |
| `parcours` | Performance-Parcours im Stil von 3DMark: Chat, Prompt-Tempo (4k/16k/64k), Agenten-Schleife mit Cache, lange Generierung (MTP), Vision. Median aus mehreren Läufen, Punktwert relativ zu einer Referenz. |
| `aufgaben` | Automatisch geprüfte Qualitätsaufgaben, Teil B: **Code** (Funktionen schreiben und Fehler beheben, versteckte Unit-Tests in einem Wegwerf-Container ohne Netz), **Extraktion** (Rechnung, Terminmail, Lieferavis, Adressänderung → JSON, mit kleinen Rechenschritten; ab v3 zur Hälfte unordentlich mit Mailverlauf, Fußzeilen und Umbrüchen, und je ein Feld, das oft fehlt: dann ist null richtig, Erfundenes falsch), **Kontext-Leiter** (8k–120k: neuesten Stand finden, Korrekturketten, Fakten verknüpfen, zusammenrechnen; ab v3 eine unbeantwortbare Frage, bei der eine erfundene Zahl einen Punkt kostet), **Werkstatt** (ein Projekt mit elf Modulen und Tests und eine Meldung aus Nutzersicht; ab v2 zwei leichte und vier schwere Fälle: Ursache in einem Helfer, Fehler an zwei Stellen, Falle bei der naheliegenden Korrektur, kleines Feature; das Modell sucht und behebt den Fehler mit `shell` und `datei_schreiben` in der Sandbox ohne Netz; bestanden nur, wenn die versteckten Tests zur Meldung (fail-to-pass) und alle vorhandenen Tests (pass-to-pass) grün sind; wer eine vorhandene Testdatei ändert, bekommt 0; bis 40 Schritte), **Anweisungen** (Kundenmail, Ankündigung, Protokoll, Produkttext, Terminbestätigung mit 3–6 prüfbaren Vorgaben: Aufzählung, Absätze oder Tabelle, Wortzahl, Satzlänge, Pflicht- und verbotene Wörter, Anrede/Gruß, Betreff, Datumsformat; Punkte = Anteil eingehaltener Vorgaben, ohne Pflichtinhalt 0), **Agent** (mehrstufige Szenarien mit Werkzeug-Aufrufen gegen eine Testumgebung: Nachbestellung, Kundenrecherche, Lieferantenausfall, Terminsuche; geprüft wird der Endzustand, braucht `--jinja`; ab v3 auch Kundendienst nach einer Richtlinie: Kulanz-Tickets mit Identitätsprüfung und Gutschriftgrenze, Stornos mit versendeten und fremden Bestellungen und Bestätigung nur an die hinterlegte Adresse; ein Regelverstoß gibt 0, sonst zählt der Anteil erreichter Ziele). Optional **eigene** Fälle aus dem Ordner `eigene/` (siehe `eigene/README.md`): läuft nur auf Wunsch (`--bereiche eigene`) und ist unsichtbar, solange dort keine Fälle liegen. Profile `schnell` und `voll`, Aufgaben aus einem Seed. Jeder Bereich ergibt 0–5 Sterne und zählt in der Rangliste zur Qualität. `--selbsttest` prüft Prüfer und Sandbox ohne Modell, `--zeige <aufgabe>` zeigt einen Prompt. |
| `korrektheit` | KL-Divergenz und Perplexity auf wikitext-2 mit `llama-perplexity` (Images `full-vulkan`/`full-rocm`), gleiche GGUF und Einstellungen aus der `models.ini`. Referenz ist Vulkan mit f16-KV-Cache; jede andere Kombination wird Token für Token damit verglichen (Stufen: unter 0,01 unauffällig, bis 0,05 leicht, darüber deutlich; eine Wiederholung der Referenz prüft das Grundrauschen). Zeigt, ob ein Backend oder der quantisierte KV-Cache messbar ungenauer rechnet, auch bei Instruct-Modellen. Die Vergleichsdatei (bei großem Vokabular über 10 GB) wird nach jedem Modell gelöscht; `--ohne-kld` misst nur die Perplexity. |
| `vergleichen` | Werte einer Einstellung eines Modells gegeneinander messen (Stufe 3): `--model`, `--einstellung` (ubatch, ctx, mtp, draft, draft-art, p-min, kv, temp, top-p, top-k, effort, reasoning), `--werte` (1–4), `--backends`, bei Qualitäts-Einstellungen `--code`. Je Variante ein vorübergehender Eintrag `<Modell> · Test N` in der models.ini, kurzer Parcours und bei Qualitäts-Einstellungen Aufgaben „schnell“; die jetzige Einstellung läuft als Referenz mit. Danach ist die models.ini wieder wie vorher; Bericht unter `results/vergleich/`. `--aufraeumen` entfernt liegengebliebene Testeinträge. Auf der Modellseite: „Einstellungen vergleichen…“. |
| `autotuning` | Gute Kombinationen von Einstellungen eines Modells suchen, schrittweise messen und als geprüftes Paket vorschlagen: `--model`, `--schritte` (start, ki, modus, laenge, kv, ctx), `--ki` (Modell, das Anleitungen und Berichte liest), `--backends`. Am einfachsten über „Auto-Tuning…“ auf der Modellseite; Bericht unter `results/vergleich/` |
| `rate` | Szenen (Lachsfang, mit `--test giraffe` das Archiv) und Texte (`--test schreiben "Modell\|backend\|fall=4"`) mit Sternen 0–5 bewerten (0 = Abbruch oder Token-Limit ohne Ergebnis, wird automatisch vergeben). |
| `rangliste` | Bestenlisten über alle Läufe. Ohne Option: Sieger je Wertung. `--nach gesamt/qualitaet/tempo/effizienz/vram/korrektheit/lachsfang/schreiben/agent/chat/pp/agent-zeit/gen/vision`. Filter: `--backend`, `--modell`, `--max-vram`, `--pro-modell`, `--top`; `--gewichte` und `--min-sterne` steuern die Gesamtwertung. `--empfehlung` zeigt das beste Modell je Einsatzgebiet (Programmieren, Agenten, Büro, lange Texte, Kreativ/Visuell, schneller Chat, sparsam, Allrounder) samt schnellerer Alternative. Auch im Browser unter `/rangliste`. |
| `stats` | Statistik über alle Läufe: Ø Sterne je Modell und Backend, Ø Dauer, Ø Energie, tok/s, Paarvergleich Vulkan gegen ROCm mit Vorzeichentest, jüngste Korrektheits- und Parcours-Ergebnisse. `--html` schreibt `results/stats.html`. |
| `serve` | Kleiner Webserver (Port 8090) auf `results/`: Startseite mit Bainchys Empfehlung je Einsatzgebiet und den Messwerten dazu, Reiter Modelle mit einer Karte je Modell aus models.ini und HF-Cache (welche Tests fehlen, Schalter für die Testauswahl, Modell von Hugging Face hinzufügen), Berichte aller Läufe, eine Modellseite mit Infos aus Modelldatei und Hugging Face sowie Vorschlägen für die models.ini, Lachsfang-Szenen mit klickbaren Sternen, Texte zum blinden Bewerten, Statistik unter `/stats`, Rangliste mit Empfehlungen, und unter `/lauf` Läufe starten: Status von llama-server (`/health`, geladene Modelle), Container und Backend, GPU-VRAM und Sandbox, Formular für alle Tests inklusive Selbsttest, Live-Log, Stoppen. Jobs kommen in eine Warteschlange (verschieben, entfernen, anhalten); es arbeitet immer nur einer. Jobs laufen ohne Browser weiter und überstehen einen Neustart von `serve`; Zustand und Logs in `results/jobs/`. Alle Benchmarks, auch von der Konsole, teilen sich eine Sperre (`results/.lauf.lock`), damit nie zwei gleichzeitig die GPU benutzen. Zum Starten braucht `serve` Docker-Rechte (`sudo` oder Gruppe `docker`). |

```bash
sudo python3 bearmetal.py lachsfang --models "Qwen4" "Inkling-2-Mini" --backends vulkan rocm
sudo python3 bearmetal.py schreiben --models "Qwen4" "Inkling-2-Mini"
sudo python3 bearmetal.py parcours --models "Qwen4" "Inkling-2-Mini"
sudo python3 bearmetal.py aufgaben --selbsttest
sudo python3 bearmetal.py aufgaben --models "Qwen4" "Inkling-2-Mini" --profil schnell
sudo python3 bearmetal.py korrektheit --models "Qwen4" "Inkling-2-Mini"
python3 bearmetal.py rate "Qwen4|vulkan=5" "Qwen4|rocm=1"
python3 bearmetal.py rangliste --nach gesamt --pro-modell
python3 bearmetal.py stats
python3 bearmetal.py serve
python3 bearmetal.py parcours --help
```

Im Docker-Betrieb stehen die Befehle mit `sudo docker exec bearmetal python3 /app/bearmetal.py …` zur
Verfügung. Direkt mit Python gilt: `sudo` wird für die Benchmarks (Docker) gebraucht, die Ergebnisdateien
bekommt am Ende der aufrufende Benutzer. `rate`, `stats` und `serve` laufen ohne `sudo`; nur wer über `/lauf` Benchmarks starten will,
startet `sudo python3 bearmetal.py serve` (Dateien gehören trotzdem dem eigenen Benutzer).

## Abgleich mit öffentlichen Ranglisten

`python3 bearmetal.py abgleich` vergleicht die eigene Reihenfolge mit öffentlichen Benchmarks (LiveBench,
Artificial Analysis, BenchLM …): Spearman-Rangkorrelation je Quelle und Kategorie, dazu die Modelle mit der
größten Rangabweichung. Die öffentlichen Werte kommen in `abgleich.json` (Vorlage `abgleich.beispiel.json`,
Modellnamen wie in der models.ini); `zuordnung` legt fest, welche eigenen Bereiche zu einer Kategorie gehören.
Hohe Übereinstimmung heißt, wir messen Ähnliches; große Abweichungen zeigen, wo Quantisierung, deutsche Texte,
Backend oder unsere Aufgaben einen Unterschied machen. Der Abgleich steht auch unter `/stats`.

## Wertungen

- **Qualität**: Ø Sterne (0–5) je Bereich, dann gewichtetes Mittel über die Bereiche: `werkstatt` und `agent`
  zählen 1,5, `lachsfang` und `schreiben` (von Hand bewertet) je 0,5, `code`, `extraktion`, `kontext`, `anweisungen` und `eigene` je 1
  (5 × Anteil gelöst). Fehlende Bereiche zählen nicht als 0, sondern fallen heraus; die Spalte „Abdeck.“ zeigt,
  auf wie vielen Bereichen der Wert beruht (für faire Vergleiche nur Modelle mit voller Abdeckung vergleichen).
  Von Hand vergebene Sterne haben Vorrang vor automatischen. Kontext-Stufen, die über die `ctx-size`
  des Modells hinausgehen, zählen nicht mit und stehen im Bericht als „zu lang“.
  Jeder Bereich hat eine eigene Version. Aus `aufgaben` zählt je Bereich nur die neueste Version. Die Rangliste
  wertet immer ein Profil, nie gemischt: `--profil schnell` (Standard, alle Modelle), `voll` (Deep Dive, nur
  Modelle mit vollständigem voll-Lauf) oder `auto` (voll, sobald alle ihn haben; so arbeitet die Startseite).
  Auf der Seite wählt ein Schalter oben das Profil. Ändert sich ein Bereich, muss
  nur er neu laufen; die anderen bleiben gültig. Ältere Läufe bleiben gespeichert, verfälschen die Wertung aber
  nicht. Unter der Rangliste steht, welche Modelle in einem Bereich nur ältere Versionen haben; oben auf `/lauf`
  erscheint dann ein Assistent, der alle Lücken der Ranglisten (Aufgaben je Profil, Lachsfang, Schreiben,
  Parcours, offene Bewertungen) zeigt und mit einem Klick einreiht. Für faire Vergleiche alle Modelle mit demselben Profil und
  Seed laufen lassen.
- **Aufgabensatz v2**: eingefroren (Stand 06.12.2026, `bearmetal_lib/aufgaben_v2`). `aufgaben --satz v2` misst
  genau wie damals (Token-Grenze 16384), `rangliste --satz v2` bzw. das Feld „Aufgabensatz“ wertet nur v2.
  So bleiben neue Modelle mit alten Läufen vergleichbar, ohne alles neu zu messen.
- **Schwankung**: `±` ist die halbe Breite des 95-%-Bereichs der Sterne, gerechnet über die Aufgaben.
  Liegen zwei Einträge näher beieinander, ist der Unterschied nicht belastbar; die Empfehlungen sagen dann
  „gleichauf“. `konst.` ist der Anteil der Aufgaben, die in allen Durchgängen gelöst wurden (ab Profil `voll`,
  mehrere Durchgänge): Für Agenten und Alltag zählt, ob es jedes Mal klappt. `stats` vergleicht Vulkan und
  ROCm gepaart (gleicher Lauf, gleiche Aufgabe) und sagt, ob der Unterschied belastbar ist.
- **Token-Grenze**: ohne `--max-tokens` gilt je Modell `n-predict` aus der models.ini (Thinking-Modelle
  brauchen mehr), sonst 32768. Die Grenze steht im Bericht und in `results.json`.
- **Tempo**: Index 0–100 relativ zum Besten der Auswahl, geometrisches Mittel aus Generierung, Prompt-Tempo,
  Agenten-Schleife und Antwortzeit (Parcours). Ohne Parcours-Lauf nur tok/s aus den Qualitätsaufgaben (`*`).
  Antwortzeiten unter 0,5 s gelten als gleich schnell.
- **Effizienz**: Energie je Aufgabe logarithmisch gegen den Sparsamsten (zehnmal mehr = halbe Punkte), mal einem
  Qualitätsfaktor, der ab `--min-sterne` (Standard 3,5) steigt und eine Stufe höher voll zählt.
- **Empfehlungen**: je Einsatzgebiet das Modell mit den meisten Sternen in den passenden Aufgaben
  (Programmieren = code ×2 + werkstatt ×2 + lachsfang, Agenten = agent, Büro = extraktion ×2 + anweisungen,
  lange Texte = kontext, Kreativ = schreiben + lachsfang),
  ab 3 Sternen; dazu eine Alternative, die höchstens 0,5 Sterne schlechter und mindestens 20 % schneller ist.
  Hinweise warnen bei dünner Datenlage (wenige Kandidaten oder Aufgaben, Gleichstand innerhalb der Schwankung).
  Schneller Chat = kürzeste Zeit bis zur fertigen Antwort (Aufgabe anweisungen, samt Nachdenken) ab 3,5 Sternen;
  Sparsam = Effizienz, mit Hinweis auf den kleinsten Verbrauch.
- **Gesamt**: Qualität 50 %, Tempo 30 %, Effizienz 20 % (`--gewichte`). Unter 3,5 Sternen zählt die
  Effizienz als 0, damit ein schnelles Modell mit schlechten Ergebnissen nicht nach oben rutscht.

## Voraussetzungen

- Docker-Image `ghcr.io/redzacmx3/bearmetal` oder Python 3.10+ (nur Standardbibliothek)
- Laufender llama.cpp-Container im Router-Modus, gestartet mit `docker compose`
  (auch über Dokploy/Portainer). Projekt und Compose-Datei liest BearMetal aus den Container-Labels
  (`--container`, Standard `llamav2`).
- Die Compose-Datei muss das Backend über eine Variable wählen:
  ```yaml
  image: ghcr.io/ggml-org/llama.cpp:${LLAMA_BACKEND:-server-vulkan}
  ```
- AMD-GPU mit `mem_info_vram_used` in sysfs (amdgpu-Treiber).

## Ablauf pro Modell und Backend

1. Container mit `LLAMA_BACKEND=server-<backend>` frisch starten (leeres VRAM).
2. Modell über den Router laden. Es lädt mit der `ctx-size` aus der `models.ini`, der VRAM-Wert
   gilt also für den vollen Kontext.
3. Messen: VRAM/GTT-Spitze und GPU-Leistung (sysfs, alle 0,25 s), Tempo aus den `timings` von llama-server.
4. Zum Schluss wieder das Standard-Backend aus der `.env` starten.

## Ergebnisse

Unter `results/<befehl>/<Datum-Uhrzeit>/` im Datenordner (`BEARMETAL_DATA`, ohne Docker der Projektordner):

- `lachsfang`: `index.html` (Tabelle), `vs_<Modell>.html` (ROCm und Vulkan nebeneinander),
  `<backend>/<Modell>.html` (die Szene), `results.csv/json`
  sowie `ratings.json` (Sterne). Alte Läufe unter `giraffe/` haben denselben Aufbau (Archiv).
- `schreiben`: `results.json` (je Modell, Backend und Auftrag: Vorgaben, Deckel, Tempo, Energie),
  `texte/<backend>/<Modell>/<auftrag>.md` (der Text, Denkprozess daneben als `.denken.md`), `ratings.json`
- `parcours`: `index.html`, `summary.json` (Mediane, auch als `--reference` nutzbar), `runs.csv` (Einzelläufe)
- `aufgaben`: `index.html` (Sterne je Bereich, Kontext-Kurve, jede Aufgabe mit Detail), `results.json`,
  `attempts.json`, `antworten/<backend>/<Modell>/*.md` (Aufgabe, Bewertung, Werkzeug-Aufrufe, Denkprozess, Antwort)
- `jobs`: Logs der über `/lauf` gestarteten Läufe
- `korrektheit`: `index.html`, `summary.json`, `logs/` (Ausgabe von llama-perplexity); während des Laufs `kld/` mit der Vergleichsdatei.
  wikitext-2 wird einmalig nach `data/` geladen.

Ansehen: `python3 bearmetal.py serve`, dann `http://<server>:8090`. Ohne Anmeldung, also nur im Heimnetz.

## Geplant

- Messung (der Aufgabensatz v3 selbst ist fertig und läuft): Shortlist im Profil `voll` mit den v3-Bereichen
  messen, damit die Empfehlungen nicht mehr teilweise auf v2 beruhen; danach Abgleich wiederholen.
- Weitere Bereiche für `aufgaben`: Rechnen/Logik, Vision mit selbst
  erzeugten Bildern.
- Grenzen: Schwierigkeits-Leiter, Agenten-Ausdauer (30–50 Schritte), Denk-Budget.
- Szenario: ein Arbeitsablauf, der alle Fähigkeiten zusammen braucht.
- **NVIDIA-Karten (CUDA) auf einem zweiten Rechner**, zuerst eine RTX 5080 in einem Windows-PC. BearMetal bleibt
  auf dem Server und spricht den PC übers Heimnetz an; Prüfung, Sandbox und Oberfläche laufen weiter auf dem Server.
  1. Geräte einführen: Jedes Ergebnis bekommt ein Gerät (alte Läufe: R9700), dazu eine einstellbare Adresse des
     llama-servers, das Backend `cuda` und ein Gerätefilter in der Rangliste.
  2. Helfer für Windows: startet und stoppt `llama-server.exe` (CUDA oder Vulkan), misst VRAM und Leistung über
     `nvidia-smi`; mit Token geschützt und nur im Heimnetz erreichbar.
  3. Oberfläche: Geräteauswahl auf `/lauf`, eine Warteschlange je Gerät, Vergleich der Karten.

  **Regel für den Vergleich:** Karten werden nur anhand gleicher Modelle verglichen, also dieselbe GGUF-Datei
  (gleiche Quantisierung) mit gleicher Kontextgröße und gleichem KV-Cache-Typ. Modelle, die nur auf einer Karte
  gemessen sind, fließen nicht in den Kartenvergleich ein. Die Auswahl begrenzt die kleinere Karte (RTX 5080: 16 GB).
