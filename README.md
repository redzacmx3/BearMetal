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

```bash
sudo python3 baenchie.py giraffe  --models "Qwen4" "Inkling-2-Mini" --backends vulkan rocm
sudo python3 baenchie.py parcours --models "Qwen4" "Inkling-2-Mini"
python3 baenchie.py parcours --help
```

`sudo` wird für Docker gebraucht. Die Ergebnisdateien bekommt am Ende der aufrufende Benutzer.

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
- `parcours`: `index.html`, `summary.json` (Mediane, auch als `--reference` nutzbar), `runs.csv` (Einzelläufe)

Ansehen: `cd results && python3 -m http.server 8090`

## Geplant

- Teil B des Parcours: Qualitätsaufgaben mit automatischer Prüfung (OpenSCAD rendern und vermessen,
  Unit-Tests, Tool-Aufrufe, Blindvergleich).
