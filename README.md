# baenchie

Benchmarks für **llama.cpp im Router-Modus** (Docker, `--models-preset`) auf AMD-GPUs.
Vergleicht Modelle und die Backends **Vulkan** und **ROCm** auf derselben Hardware.

Entwickelt auf: Ubuntu 24.04, AMD Radeon AI PRO R9700 (gfx1201, 32 GB), Kernel 7.0 mit Inbox-amdgpu,
Images `ghcr.io/ggml-org/llama.cpp:server-vulkan` / `server-rocm`.

## Befehle

| Befehl | Was er macht |
|---|---|
| `giraffe` | Ein Prompt („laufende Giraffe in Three.js“, angelehnt an giraffebench.net) pro Modell und Backend. Ergebnis: HTML-Galerie zum Ansehen, dazu Tempo, VRAM, Energie. |
| `parcours` | Performance-Parcours im Stil von 3DMark: Chat, Prompt-Tempo (4k/16k/64k), Agenten-Schleife mit Cache, lange Generierung (MTP), Vision. Median aus mehreren Läufen, Punktwert relativ zu einer Referenz. |
| `korrektheit` | Perplexity auf wikitext-2 mit `llama-perplexity` (Images `full-vulkan`/`full-rocm`), gleiche GGUF und Einstellungen aus der `models.ini`. Zeigt, ob ein Backend messbar ungenauer rechnet (Abweichung > 1 % gilt als auffällig). `--kv preset f16` trennt den Einfluss des quantisierten KV-Caches. |
| `rate` | Giraffen mit Sternen 0–5 bewerten (0 = Abbruch oder Token-Limit ohne Ergebnis, wird automatisch vergeben). |
| `rangliste` | Bestenlisten über alle Läufe. Ohne Option: Sieger je Wertung. `--nach gesamt/qualitaet/tempo/effizienz/vram/korrektheit/giraffe/chat/pp/agent/gen/vision`. Filter: `--backend`, `--modell`, `--max-vram`, `--pro-modell`, `--top`; `--gewichte` und `--min-sterne` steuern die Gesamtwertung. Auch im Browser unter `/rangliste`. |
| `stats` | Statistik über alle Läufe: Ø Sterne je Modell und Backend, Ø Dauer, Ø Energie, tok/s, Paarvergleich Vulkan gegen ROCm mit Vorzeichentest, jüngste Korrektheits- und Parcours-Ergebnisse. `--html` schreibt `results/stats.html`. |
| `serve` | Kleiner Webserver (Port 8090) auf `results/`: Übersicht, Giraffen mit klickbaren Sternen, Statistik unter `/stats`. |

```bash
sudo python3 baenchie.py giraffe  --models "Qwen4" "Inkling-2-Mini" --backends vulkan rocm
sudo python3 baenchie.py parcours --models "Qwen4" "Inkling-2-Mini"
sudo python3 baenchie.py korrektheit --models "Qwen4" "Inkling-2-Mini"
python3 baenchie.py rate "Qwen4|vulkan=5" "Qwen4|rocm=1"
python3 baenchie.py rangliste --nach gesamt --pro-modell
python3 baenchie.py stats
python3 baenchie.py serve
python3 baenchie.py parcours --help
```

`sudo` wird für die Benchmarks (Docker) gebraucht, die Ergebnisdateien bekommt am Ende der aufrufende
Benutzer. `rate`, `stats` und `serve` laufen ohne `sudo`.

## Wertungen

- **Qualität**: Ø Sterne (0–5) je Qualitätsaufgabe, dann Mittel über die Aufgaben, jede Aufgabe zählt gleich.
  Bisher gibt es nur die Giraffe. Künftige Aufgaben (Teil B) landen als eigener Ordner unter `results/`
  mit `results.json` und `ratings.json` und fließen automatisch ein. Automatisch geprüfte Aufgaben
  rechnen ihr Ergebnis ebenfalls in 0–5 um.
- **Tempo**: Index 0–100 relativ zum Besten der Auswahl, geometrisches Mittel aus Generierung, Prompt-Tempo,
  Agenten-Schleife und Antwortzeit (Parcours). Ohne Parcours-Lauf nur tok/s aus den Qualitätsaufgaben (`*`).
- **Effizienz**: Energie je Aufgabe relativ zum Sparsamsten, nur für Kombinationen ab `--min-sterne` (Standard 3).
- **Gesamt**: Qualität 50 %, Tempo 30 %, Effizienz 20 % (`--gewichte`). Unter der Mindestqualität zählt die
  Effizienz als 0, damit ein schnelles Modell mit schlechten Ergebnissen nicht nach oben rutscht.

## Voraussetzungen

- Python 3.10+ (nur Standardbibliothek)
- Laufender llama.cpp-Container im Router-Modus, gestartet mit `docker compose`
  (auch über Dokploy/Portainer). Projekt und Compose-Datei liest baenchie aus den Container-Labels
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

Unter `results/<befehl>/<Datum-Uhrzeit>/`:

- `giraffe`: `index.html` (Tabelle), `vs_<Modell>.html` (ROCm und Vulkan nebeneinander),
  `<backend>/<Modell>.html` (die Giraffe), `results.csv/json`
  sowie `ratings.json` (Sterne)
- `parcours`: `index.html`, `summary.json` (Mediane, auch als `--reference` nutzbar), `runs.csv` (Einzelläufe)
- `korrektheit`: `index.html`, `summary.json`, `logs/` (Ausgabe von llama-perplexity).
  wikitext-2 wird einmalig nach `data/` geladen.

Ansehen: `python3 baenchie.py serve`, dann `http://<server>:8090`. Ohne Anmeldung, also nur im Heimnetz.

## Geplant

- Teil B des Parcours: Qualitätsaufgaben mit automatischer Prüfung (OpenSCAD rendern und vermessen,
  Unit-Tests, Tool-Aufrufe, Blindvergleich).
