# Installation und Betrieb

## Voraussetzungen

- Linux-Server mit AMD-GPU und amdgpu-Treiber (sysfs mit `mem_info_vram_used`). Entwickelt auf Ubuntu 24.04,
  Radeon AI PRO R9700 (gfx1201, 32 GB), Kernel 7.0.
- Docker mit Compose. Der llama.cpp-Container muss mit `docker compose` gestartet sein (auch über Dokploy
  oder Portainer), weil BearMetal Projekt und Compose-Datei aus den Container-Labels liest.
- Ohne Docker-Image: Python 3.10 oder neuer. Es werden keine Pakete installiert.

## llama-Container vorbereiten

Die Compose-Datei des llama-Containers muss das Backend über eine Variable wählen:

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
- Die `.env` des Compose-Projekts legt das Standard-Backend fest. BearMetal stellt es nach jedem Lauf wieder her.

### models.ini

BearMetal liest die Presets aus der `models.ini` des Containers:

- **`ctx-size`** bestimmt, welche Kontext-Stufen laufen. Für die 120k-Stufe braucht ein Modell 131072.
- **`n-predict`** ist die Token-Grenze je Modell. Ohne Eintrag gilt 32768.
- **`cache-type-k` / `cache-type-v`** beeinflussen VRAM und Genauigkeit bei langem Kontext. `korrektheit`
  misst den Unterschied (KLD von Vulkan mit diesem KV-Cache gegenüber f16).
- Sampling-Werte (`temp`, `top-p` …) gelten auch für die Aufgaben, außer bei `--greedy`.

Die Datei erst ändern, wenn kein Lauf aktiv ist: Der Container liest sie bei jedem Modellwechsel neu.

## Variante A: Docker-Image (empfohlen)

Das Image liegt auf `ghcr.io/redzacmx3/bearmetal`. Es wird **nicht** bei jedem Push gebaut, sondern nur auf
Anweisung: GitHub → Actions → „Docker-Image“ → „Run workflow“, optional mit einer Versionsnummer als
zusätzlichem Tag. Über die Kommandozeile geht dasselbe mit

```bash
gh workflow run image.yml -f version=0.2.0
```

Jeder Bau bekommt die Tags `latest` und `sha-<commit>`, mit Versionsnummer zusätzlich diese.

### Einrichten

```bash
mkdir -p ~/bearmetal && cd ~/bearmetal
# compose.yml und env.beispiel aus dem Ordner deploy/ des Repositorys holen
curl -fsSLO https://raw.githubusercontent.com/redzacmx3/BearMetal/main/deploy/compose.yml
curl -fsSL https://raw.githubusercontent.com/redzacmx3/BearMetal/main/deploy/env.beispiel -o .env
nano .env    # Pfade anpassen, siehe unten
sudo docker compose pull && sudo docker compose up -d
```

In der `.env`:

| Variable | Bedeutung |
|---|---|
| `BEARMETAL_DATA` | Datenordner auf dem Server, frei wählbar: `results/`, `eigene/`, Downloads, Arbeitsordner der Sandbox. Im Container `/data` |
| `MODELS_DIR` | Modellordner des llama-Containers auf dem Server (mit `models.ini` und `hf_cache`). Im Container `/models`. Ohne `:ro` einbinden, damit „Modell hinzufügen“ in die `models.ini` schreiben kann |
| `LLAMA_COMPOSE_DIR` | Ordner der Compose-Datei des llama-Containers, siehe unten |
| `BEARMETAL_UID` / `BEARMETAL_GID` | Besitzer neuer Dateien (`id -u`, `id -g`), damit nichts root gehört |
| `BEARMETAL_TAG` | `latest` oder ein fester Stand ab `0.7.0` |

Den Compose-Ordner des llama-Containers verrät Docker:

```bash
docker inspect llamav2 --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}'
```

**Ordner:** Im Container heißen sie immer `/data` und `/models`. BearMetal startet über den Docker-Socket weitere
Container (Sandbox, `llama-perplexity`), und dafür braucht Docker den Pfad auf dem Server. BearMetal liest deshalb seine
eigenen Einbindungen und übersetzt die Pfade. Nur `LLAMA_COMPOSE_DIR` muss innen und außen gleich heißen, weil Docker und
Dokploy das Projekt darüber wiederfinden. Der Container läuft im Host-Netz, damit der llama-server unter
`127.0.0.1:8080` erreichbar ist.

**Sicherheit:** Wer den Docker-Socket hat, kann auf dem Host praktisch alles. Die Oberfläche hat keine
Anmeldung und gehört nur ins Heimnetz.

### Aktualisieren

```bash
cd ~/bearmetal && sudo docker compose pull && sudo docker compose up -d
```

Ein laufender Benchmark bricht dabei ab. Erst aktualisieren, wenn auf `/lauf` nichts läuft.

### Umstieg auf feste Ordner (ab 0.7.0)

Eine ältere `compose.yml`, in der die Ordner innen und außen gleich heißen, läuft unverändert weiter. Zum Umstellen reicht es,
sie durch die neue `deploy/compose.yml` zu ersetzen. Die `.env` bleibt, wie sie ist, Daten werden nicht verschoben. Danach
einmal prüfen:

```bash
sudo docker compose pull && sudo docker compose up -d
sudo docker exec bearmetal python3 /app/bearmetal.py aufgaben --selbsttest
```

### Befehle im Container

Alle Befehle gehen über `docker exec`:

```bash
sudo docker exec bearmetal python3 /app/bearmetal.py aufgaben --selbsttest
sudo docker exec bearmetal python3 /app/bearmetal.py rangliste --empfehlung
```

### Umzug vom alten `~/baenchie`

Die Ergebnisse wandern einmal in den neuen Datenordner, danach läuft nur noch der Container:

```bash
tmux kill-session -t baenchie                 # altes serve beenden (oder Strg+C in der Sitzung)
mkdir -p ~/bearmetal-data
cp -a ~/baenchie/results ~/bearmetal-data/
cp -a ~/baenchie/eigene ~/bearmetal-data/ 2>/dev/null || true
cd ~/bearmetal && sudo docker compose up -d
```

Alte Berichte bekommen beim Ansehen automatisch die neue Optik. `~/baenchie` kann danach weg.

Ist das GitHub-Repository privat, ist auch das Image privat. Dann einmal mit einem Token (Recht
`read:packages`) anmelden: `echo <token> | sudo docker login ghcr.io -u redzacmx3 --password-stdin`.

## Variante B: direkt mit Python

```bash
git clone https://github.com/redzacmx3/BearMetal.git ~/bearmetal-code
cd ~/bearmetal-code
python3 bearmetal.py --version
```

Benchmarks brauchen Docker-Rechte, also `sudo` oder die Gruppe `docker`:

```bash
sudo python3 bearmetal.py aufgaben --selbsttest
sudo python3 bearmetal.py aufgaben --models "Qwen4" --profil schnell --backends vulkan
python3 bearmetal.py rangliste --empfehlung
sudo python3 bearmetal.py serve
```

Ohne `BEARMETAL_DATA` liegen die Daten im Projektordner (`results/`, `eigene/`, `data/`). Für längere
Sitzungen lohnt `tmux`:

```bash
tmux new -s bearmetal        # neue Sitzung
tmux attach -t bearmetal     # wieder hinein
# Strg+b, dann d             # hinaus, alles läuft weiter
```

## Typischer Ablauf

1. **Neues Modell** in die `models.ini` eintragen.
2. Auf `/lauf` zuerst `aufgaben` im Profil `schnell` laufen lassen, um zu sehen, ob alles funktioniert.
3. Dann Profil `voll` auf einem Backend. Vulkan und ROCm unterscheiden sich in der Qualität bisher nicht
   messbar, wohl aber im Tempo; dafür reicht `parcours` auf beiden Backends.
4. Die Box „Lücken“ auf `/lauf` zeigt, welche Bereiche je Modell in der aktuellen Version fehlen.
5. Die Startseite zeigt Bainchys Empfehlung je Einsatzgebiet, `/rangliste` alle Zahlen.

## Ergebnisse sichern

Die Ergebnisse liegen im Datenordner (`results/`), nicht im Repository und nicht im Image. Zum Sichern den
Ordner kopieren, z. B. mit `rsync`. Einzelne Dateien eines Laufs sind auch über die Weboberfläche erreichbar,
etwa `http://<server>:8090/aufgaben/<lauf>/results.json`.

## Fehlersuche

| Meldung / Beobachtung | Ursache und Abhilfe |
|---|---|
| „zu lang“ im Kontext-Bericht | `ctx-size` des Presets kleiner als die Stufe. In der `models.ini` erhöhen, wenn VRAM frei ist. |
| viele „Token-Limit“ | Modell denkt länger als `n-predict`. Grenze erhöhen oder eine Variante ohne Thinking nutzen. |
| „Token-Grenze: models.ini nicht lesbar“ | BearMetal findet die Datei des Containers nicht; im Docker-Betrieb fehlt meist `MODELS_DIR`. Dann gilt die Standardgrenze für alle Modelle. |
| „Die models.ini ist nur lesbar eingebunden“ | Beim Modellordner steht `:ro`. Entfernen und den Container neu erstellen; bis dahin bietet der Import nur „Kopieren“. |
| Lösch-Job „Fehler“: „Keine Berechtigung zum Löschen“ | Die Modelldatei gehört root (vom llama-Container heruntergeladen), BearMetal läuft ohne root. models.ini und Ergebnisse sind dann schon erledigt; die Datei auf dem Server mit `sudo rm` löschen. |
| Lösch-Job „Fehler“: „llama läuft nach 180 s nicht wieder“ | Ohne den Eintrag startet llama nicht sauber. BearMetal hat die Sicherung zurückgespielt; Ergebnisse und Dateien sind unberührt. |
| Import-Job „Fehler“: „erscheint nach 180 s nicht in /v1/models“ | llama-server hat den neuen Eintrag nicht angenommen (Tippfehler, unbekannte Option, Datei nicht gefunden). BearMetal hat die Sicherung zurückgespielt und llama neu gestartet; die Sicherungen liegen als `models.ini.bak-…` neben der Datei (die zehn neuesten). |
| „… ist im BearMetal-Container nicht sichtbar“ | `MODELS_DIR` bindet nur einen Teil des Modellordners ein, etwa nur den Ordner der `models.ini`. Auf den ganzen Ordner mit `hf_cache` und den Modelldateien setzen. |
| Backend-Wechsel scheitert im Container | `LLAMA_COMPOSE_DIR` fehlt oder zeigt auf den falschen Ordner. |
| Sandbox-Fehler im Container, Dateien „nicht gefunden“ | Neue `compose.yml` mit einem Image vor 0.7.0: `BEARMETAL_TAG` auf `latest` oder mindestens `0.7.0` setzen. |
| „… ist nicht vom Server eingebunden“ | In der `compose.yml` fehlt der Datenordner unter `volumes`. |
| Werkzeug-Aufgaben scheitern sofort | `--jinja` fehlt beim llama-server. |
| „Es läuft schon ein Benchmark (PID …)“ | ein anderer Benchmark hält die Sperre `results/.lauf.lock`. Abwarten oder den Job auf `/lauf` stoppen. |
| Sandbox-Fehler | Docker-Rechte prüfen; Image `python:3.12-alpine` muss ladbar sein. `aufgaben --selbsttest` hilft. |
