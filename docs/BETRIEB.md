# Installation und Betrieb

## Voraussetzungen

- Linux-Server mit AMD-GPU und amdgpu-Treiber (sysfs mit `mem_info_vram_used`). Entwickelt auf Ubuntu 24.04,
  Radeon AI PRO R9700 (gfx1201, 32 GB), Kernel 7.0.
- Docker mit Compose. Der llama.cpp-Container muss mit `docker compose` gestartet sein (auch über Dokploy
  oder Portainer), weil baenchie Projekt und Compose-Datei aus den Container-Labels liest.
- Python 3.10 oder neuer. Es werden keine Pakete installiert.

## Einrichtung

```bash
git clone https://github.com/redzacmx3/BearMetal.git ~/baenchie
cd ~/baenchie
python3 baenchie.py --version
```

Die Compose-Datei muss das Backend über eine Variable wählen:

```yaml
services:
  llamav2:
    image: ghcr.io/ggml-org/llama.cpp:${LLAMA_BACKEND:-server-vulkan}
    command: >
      --models-preset /models/models.ini
      --jinja
```

- Der Containername ist standardmäßig `llamav2`, sonst `--container <name>` angeben.
- `--jinja` ist für die Werkzeug-Aufgaben (`agent`, `werkstatt`) nötig.
- Die `.env` des Compose-Projekts legt das Standard-Backend fest. baenchie stellt es nach jedem Lauf wieder her.

### models.ini

baenchie liest die Presets aus der `models.ini` des Containers:

- **`ctx-size`** bestimmt, welche Kontext-Stufen laufen. Für die 120k-Stufe braucht ein Modell 131072.
- **`n-predict`** ist die Token-Grenze je Modell. Ohne Eintrag gilt 32768.
- **`cache-type-k` / `cache-type-v`** beeinflussen VRAM und Genauigkeit bei langem Kontext. `korrektheit`
  misst den Unterschied.
- Sampling-Werte (`temp`, `top-p` …) gelten auch für die Aufgaben, außer bei `--greedy`.

Die Datei erst ändern, wenn kein Lauf aktiv ist: Der Container liest sie bei jedem Modellwechsel neu.

## Benutzen

Benchmarks brauchen Docker-Rechte, also `sudo` oder die Gruppe `docker`:

```bash
sudo python3 baenchie.py aufgaben --selbsttest
sudo python3 baenchie.py aufgaben --models "Qwen4" --profil schnell --backends vulkan
python3 baenchie.py rangliste --empfehlung
python3 baenchie.py serve
```

Bequemer ist die Weboberfläche: `sudo python3 baenchie.py serve` starten und `http://<server>:8090/lauf`
öffnen. Dort lassen sich Läufe einreihen, verfolgen und stoppen. Die Oberfläche hat keine Anmeldung und gehört
nur ins Heimnetz.

Für längere Sitzungen auf dem Server lohnt `tmux`:

```bash
tmux new -s baenchie        # neue Sitzung
tmux attach -t baenchie     # wieder hinein
# Strg+b, dann d            # hinaus, alles läuft weiter
```

## Typischer Ablauf

1. **Neues Modell** in die `models.ini` eintragen.
2. Auf `/lauf` zuerst `aufgaben` im Profil `schnell` laufen lassen, um zu sehen, ob alles funktioniert.
3. Dann Profil `voll` auf einem Backend. Vulkan und ROCm unterscheiden sich in der Qualität bisher nicht
   messbar, wohl aber im Tempo; dafür reicht `parcours` auf beiden Backends.
4. Die Box „Lücken“ auf `/lauf` zeigt, welche Bereiche je Modell in der aktuellen Version fehlen.
5. Rangliste und Empfehlungen unter `/rangliste` ansehen.

## Ergebnisse sichern

`results/` ist nicht im Repository. Wer Läufe aufbewahren oder auf einen anderen Rechner holen will, sichert
den Ordner getrennt, z. B. mit `rsync`. Einzelne Dateien eines Laufs sind auch über die Weboberfläche
erreichbar, etwa `http://<server>:8090/aufgaben/<lauf>/results.json`.

## Fehlersuche

| Meldung / Beobachtung | Ursache und Abhilfe |
|---|---|
| „zu lang“ im Kontext-Bericht | `ctx-size` des Presets kleiner als die Stufe. In der `models.ini` erhöhen, wenn VRAM frei ist. |
| viele „Token-Limit“ | Modell denkt länger als `n-predict`. Grenze erhöhen oder eine Variante ohne Thinking nutzen. |
| „Token-Grenze: models.ini nicht lesbar“ | baenchie findet die Datei des Containers nicht; dann gilt die Standardgrenze für alle Modelle. |
| Werkzeug-Aufgaben scheitern sofort | `--jinja` fehlt beim llama-server. |
| „Es läuft schon ein Benchmark (PID …)“ | ein anderer Benchmark hält die Sperre `results/.lauf.lock`. Abwarten oder den Job auf `/lauf` stoppen. |
| Sandbox-Fehler | Docker-Rechte prüfen; Image `python:3.12-alpine` muss ladbar sein. `aufgaben --selbsttest` hilft. |
