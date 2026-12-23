"""Gemeinsame Helfer: GPU-Sensoren (amdgpu/sysfs), Docker-Compose-Steuerung, HTTP, Argumente."""
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Daten (Ergebnisse, eigene Fälle, Downloads) liegen ohne Docker im Projektordner. Im Container zeigt
# BEARMETAL_DATA auf ein Volume, das unter demselben Pfad wie auf dem Host eingebunden ist, damit
# Bind-Mounts für die Sandbox-Container (docker run -v ...) auf dem Host den richtigen Ordner finden.
DATA = pathlib.Path(os.environ.get("BEARMETAL_DATA") or ROOT).resolve()
RESULTS = DATA / "results"
if os.environ.get("BEARMETAL_DATA") and not os.environ.get("TMPDIR"):
    # Arbeitsordner für Sandbox und Werkstatt ebenfalls im Volume, sonst findet docker run -v sie auf dem Host nicht
    (DATA / "tmp").mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(DATA / "tmp")  # gilt auch für Kindprozesse (Jobs)
    tempfile.tempdir = str(DATA / "tmp")

DEFAULT_MODELS = [
    "Qwen3.6",
    "Qwen4",
    "Qwen4 - Fast",
    "Inkling-2-Mini",
    "Inkling-2-Mini - Fast",
    "Inkling-2-Mini - Q8",
    "gemma-chat",
    "qwen-thinking",
    "image-prompt",
    "Qwen3.8-27B",
    "Qwen3.8-27B - Fast",
]


# ---------- GPU-Sensoren ----------

def find_amd_device() -> pathlib.Path:
    for card in sorted(pathlib.Path("/sys/class/drm").glob("card[0-9]*")):
        dev = card / "device"
        try:
            if (dev / "vendor").read_text().strip() == "0x1002" and (dev / "mem_info_vram_used").exists():
                return dev
        except OSError:
            continue
    sys.exit("Keine AMD-GPU mit mem_info_vram_used gefunden.")


def find_power_file(dev: pathlib.Path):
    for name in ("power1_average", "power1_input"):
        for f in dev.glob(f"hwmon/hwmon*/{name}"):
            return f
    return None


def read_mib(path: pathlib.Path) -> float:
    return int(path.read_text()) / 1048576


class Sampler(threading.Thread):
    """Misst VRAM, GTT und GPU-Leistung im Hintergrund (Spitzenwerte und Energie)."""

    def __init__(self, dev: pathlib.Path, interval: float = 0.25):
        super().__init__(daemon=True)
        self.dev, self.interval = dev, interval
        self.power_file = find_power_file(dev)
        self.peak_vram = self.peak_gtt = self.peak_power = 0.0
        self.energy_j = 0.0
        self._halt = threading.Event()

    def run(self):
        last = time.monotonic()
        while not self._halt.is_set():
            self.peak_vram = max(self.peak_vram, read_mib(self.dev / "mem_info_vram_used"))
            self.peak_gtt = max(self.peak_gtt, read_mib(self.dev / "mem_info_gtt_used"))
            now = time.monotonic()
            if self.power_file:
                watts = int(self.power_file.read_text()) / 1e6
                self.peak_power = max(self.peak_power, watts)
                self.energy_j += watts * (now - last)
            last = now
            self._halt.wait(self.interval)

    def stop(self):
        self._halt.set()
        self.join()


# ---------- Docker Compose ----------

def detect_compose(container: str):
    """Liest Projektname, Arbeitsordner und Compose-Dateien aus den Labels des laufenden Containers."""
    fmt = ('{{ index .Config.Labels "com.docker.compose.project" }}|'
           '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}|'
           '{{ index .Config.Labels "com.docker.compose.project.config_files" }}')
    r = subprocess.run(["docker", "inspect", "--format", fmt, container], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"Container '{container}' nicht gefunden: {r.stderr.strip()}\n"
                 "Mit --container den Namen angeben oder --compose-dir/--compose-file setzen.")
    project, workdir, files = r.stdout.strip().split("|")
    if not project or not files:
        sys.exit(f"Container '{container}' wurde nicht mit docker compose gestartet.")
    return project, workdir, [f for f in files.split(",") if f]


def compose(args, backend, *cmd: str, check: bool = True):
    base = ["docker", "compose", "-p", args.project]
    for f in args.compose_files:
        base += ["-f", f]
    env = dict(os.environ)
    if backend:
        env["LLAMA_BACKEND"] = f"server-{backend}"  # hat Vorrang vor .env
    subprocess.run([*base, *cmd], cwd=args.compose_dir, env=env, check=check, stdout=subprocess.DEVNULL)


def resolve_compose(args):
    args.project, workdir, files = detect_compose(args.container)
    if args.compose_file:
        files = [os.path.abspath(os.path.expanduser(args.compose_file))]
        workdir = os.path.dirname(files[0])
    elif args.compose_dir:
        workdir = os.path.abspath(os.path.expanduser(args.compose_dir))
        files = []  # docker compose sucht compose.yml / docker-compose.yml selbst
    args.compose_dir, args.compose_files = workdir, files
    print(f"Compose: Projekt={args.project}  Ordner={workdir}  Dateien={files or '(automatisch)'}")


def wait_health(base: str, timeout: int = 300):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=5) as r:
                if r.status == 200:
                    return
        except (urllib.error.URLError, ConnectionError, OSError):
            pass
        time.sleep(2)
    raise TimeoutError("llama-server wurde nicht gesund")


def restart_backend(args, backend: str):
    """Container frisch mit dem gewünschten Backend starten und warten, bis er antwortet."""
    compose(args, backend, "up", "-d", "--force-recreate")
    image = subprocess.run(["docker", "inspect", "--format", "{{.Config.Image}}", args.container],
                           capture_output=True, text=True).stdout.strip()
    if not image.endswith(f"server-{backend}"):
        sys.exit(f"Container läuft mit '{image}' statt server-{backend}. Steht in der compose.yml "
                 "image: ghcr.io/ggml-org/llama.cpp:${LLAMA_BACKEND:-server-vulkan} ?")
    wait_health(f"http://127.0.0.1:{args.port}")
    time.sleep(2)


def finish(args):
    """Standard-Backend aus .env wiederherstellen, Ergebnisse dem sudo-Benutzer zurückgeben."""
    compose(args, None, "up", "-d", "--force-recreate", check=False)
    give_back(args.out)


LOCK_FILE = RESULTS / ".lauf.lock"
_lock_fh = None


def lock_holder():
    """PID des laufenden Benchmarks, sonst None (nur Linux; anderswo immer None)."""
    try:
        import fcntl
    except ImportError:
        return None
    if not LOCK_FILE.exists():
        return None
    with open(LOCK_FILE, encoding="utf-8") as fh:  # nur lesen: nach einem Lauf mit sudo gehört die Datei root
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.seek(0)
            return fh.read().strip() or "?"
        fcntl.flock(fh, fcntl.LOCK_UN)
    return None


def bench_lock():
    """Sicherstellen, dass nur ein Benchmark zur Zeit die GPU und den Container benutzt.
    Die Sperre hält, bis der Prozess endet (auch bei Absturz). Teilläufe eines Vergleichs erben die Sperre des
    Vergleichs (BEARMETAL_LOCK_GEERBT) und verlangen sie nicht neu."""
    global _lock_fh
    if os.environ.get("BEARMETAL_LOCK_GEERBT") or _lock_fh is not None:  # geerbt oder schon selbst geholt
        return
    try:
        import fcntl
    except ImportError:
        return
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_FILE, "a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.seek(0)
        sys.exit(f"Es läuft schon ein Benchmark (PID {fh.read().strip() or '?'}). Erst abwarten, oder über "
                 "die Warteschlange in serve (/lauf) einreihen.")
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    _lock_fh = fh
    ids = owner_ids()
    if ids:
        try:
            os.chown(LOCK_FILE, *ids)
        except OSError:
            pass


def stopp_ignorieren():
    """Vor dem Aufräumen: Ein zweiter Stopp darf es nicht mitten im Zurückspielen abbrechen."""
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except ValueError:
        pass  # nicht im Hauptthread (Tests)


def owner_ids():
    """Eigentlicher Benutzer für neue Dateien: SUDO_UID/SUDO_GID von sudo, im Container BEARMETAL_UID/BEARMETAL_GID.
    None, wenn nichts gesetzt ist (dann bleibt alles, wie es ist)."""
    uid = os.environ.get("SUDO_UID") or os.environ.get("BEARMETAL_UID")
    gid = os.environ.get("SUDO_GID") or os.environ.get("BEARMETAL_GID") or uid
    return (int(uid), int(gid)) if uid and hasattr(os, "chown") else None


def give_back(path):
    """Unter sudo (oder als root im Container) erzeugte Ergebnisse dem eigentlichen Benutzer zurückgeben."""
    ids = owner_ids()
    if ids:
        uid, gid = ids
        for p in [pathlib.Path(path), *pathlib.Path(path).rglob("*")]:
            os.chown(p, uid, gid)


# ---------- Sonstiges ----------

def add_common_args(ap, results_name: str):
    ap.add_argument("--container", default="llamav2",
                    help="laufender llama-Container; daraus werden Compose-Projekt und -Datei gelesen")
    ap.add_argument("--compose-dir", help="Ordner mit compose.yml (überschreibt Erkennung)")
    ap.add_argument("--compose-file", help="Pfad zur compose.yml (überschreibt Erkennung)")
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS, help="Preset-Namen aus models.ini")
    ap.add_argument("--backends", nargs="+", default=["vulkan", "rocm"], choices=["vulkan", "rocm"])
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--timeout", type=int, default=3600, help="Sekunden pro Anfrage")
    ap.add_argument("--out", default=str(RESULTS / results_name),
                    help=f"Ergebnisordner (Standard: results/{results_name} im Projekt)")


def token_limits(args) -> dict:
    """Token-Grenze je Modell: n-predict aus der models.ini, wenn dort gesetzt (Thinking-Modelle brauchen mehr
    als schnelle). Ohne lesbare models.ini gilt für alle der Standard."""
    try:
        from .korrektheit import ContainerInfo, load_presets
        presets = load_presets(ContainerInfo(args.container).preset_file())
    except Exception as e:  # kein Docker, anderer Container, Datei nicht lesbar
        print(f"Token-Grenze: models.ini nicht lesbar ({str(e)[:80]}), überall {args.max_tokens}")
        return {}
    out = {}
    for m, p in presets.items():
        try:
            n = int(p.get("n-predict", p.get("n_predict", 0)))
        except ValueError:
            continue
        if n > 0:
            out[m] = n
    return out


def limit(args, model) -> int:
    return getattr(args, "limits", {}).get(model, args.max_tokens)


def json_lesen(pfad: pathlib.Path, leer):
    """Inhalt einer Ergebnisdatei; leer, wenn sie fehlt oder (Absturz beim Schreiben, volle Platte) nicht lesbar ist.
    Eine kaputte Datei soll nur ihren Lauf kosten, nicht alle Seiten."""
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return leer
    return daten if isinstance(daten, type(leer)) else leer


def json_schreiben(pfad: pathlib.Path, daten):
    """Über eine temporäre Datei daneben, damit niemand eine halb geschriebene liest."""
    tmp = pfad.with_name(f".{pfad.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(daten, indent=2, ensure_ascii=False), encoding="utf-8", errors="replace")
        os.replace(tmp, pfad)
    finally:
        tmp.unlink(missing_ok=True)


_AUSFALL = re.compile(r"proxy error|HTTP 50[234]|Connection (refused|reset|aborted)|Remote end closed|IncompleteRead", re.I)


def llama_ausfall(fehler) -> bool:
    """Ist llama abgestürzt oder nicht erreichbar? Dann sagt der Fehler (Ausnahme oder Text) nichts über das Modell.
    Zeitlimits und Fehler, die llama selbst meldet, gehören dagegen zum Ergebnis."""
    return isinstance(fehler, ConnectionError) or bool(_AUSFALL.search(str(fehler)))


def slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
