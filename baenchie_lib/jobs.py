"""Läufe aus dem Browser starten: Statusprüfung und ein Hintergrund-Job zur Zeit.

Der Job ist ein normaler Aufruf von baenchie.py als eigener Prozess (eigene Prozessgruppe), seine Ausgabe
landet in results/jobs/<zeit>-<befehl>.log. Alle Eingaben werden gegen feste Listen geprüft, es wird nie
eine Shell benutzt.
"""
import datetime
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request

from . import aufgaben as A
from .aufgaben.sandbox import IMAGE
from .common import DEFAULT_MODELS, ROOT, read_mib

JOBS = ROOT / "results" / "jobs"
BEFEHLE = ["aufgaben", "giraffe", "parcours", "korrektheit"]
MODEL_RE = re.compile(r"^[\w .:+/()-]{1,80}$")
CONFIG = {"container": "llamav2", "llama_port": 8080}

_lock = threading.Lock()
_job = None  # dict: proc, befehl, argv, log, start, ende, rc, gestoppt


def _owner_fix(path):
    """Unter sudo gestartet: neue Dateien dem eigentlichen Benutzer geben."""
    if os.environ.get("SUDO_UID") and hasattr(os, "chown"):
        try:
            os.chown(path, int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
        except OSError:
            pass


# ---------- Status ----------

def _get(url, timeout=3):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.status, r.read()


def _docker(*args):
    try:
        r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=10)
        # bei Fehlern schreibt docker oft eine Leerzeile nach stdout und die Meldung nach stderr
        out = r.stdout.strip() if r.returncode == 0 else (r.stderr.strip() or r.stdout.strip())
        return r.returncode, out
    except FileNotFoundError:
        return 127, "docker nicht gefunden"
    except subprocess.TimeoutExpired:
        return 124, "docker antwortet nicht"


def status() -> dict:
    base = f"http://127.0.0.1:{CONFIG['llama_port']}"
    s = {"llama": {"url": base}, "docker": {}, "gpu": {}, "sandbox": {}, "models": []}
    try:
        code, _ = _get(base + "/health")
        s["llama"].update(ok=code == 200, text="erreichbar" if code == 200 else f"HTTP {code}")
    except Exception as e:
        s["llama"].update(ok=False, text=f"nicht erreichbar ({type(e).__name__}: {str(e)[:120]})")
    if s["llama"].get("ok"):
        try:
            _, body = _get(base + "/v1/models")
            data = json.loads(body).get("data", [])
            s["models"] = [m["id"] for m in data if "id" in m]
            loaded = [m["id"] for m in data if isinstance(m.get("status"), dict)
                      and m["status"].get("value") in ("loaded", "loading")]
            s["llama"]["geladen"] = loaded
        except Exception as e:
            s["llama"]["models_fehler"] = str(e)[:120]

    rc, out = _docker("inspect", "--format", "{{.State.Status}}|{{.Config.Image}}", CONFIG["container"])
    if rc == 0 and "|" in out:
        state, image = out.split("|", 1)
        backend = next((b for b in ("vulkan", "rocm") if image.endswith(f"server-{b}")), "?")
        s["docker"] = {"ok": state == "running", "text": f"Container {CONFIG['container']}: {state}",
                       "image": image, "backend": backend}
    elif "permission denied" in out.lower():
        s["docker"] = {"ok": False, "text": "kein Zugriff auf Docker: serve mit sudo starten oder den Benutzer "
                                            "in die Gruppe docker aufnehmen"}
    else:
        s["docker"] = {"ok": False, "text": out[:200] or f"docker inspect Fehler {rc}"}
    rc, out = _docker("image", "inspect", "--format", "{{.Id}}", IMAGE)
    if rc == 0:
        s["sandbox"] = {"ok": True, "text": f"{IMAGE} vorhanden"}
    elif "no such" in out.lower():
        s["sandbox"] = {"ok": False, "text": f"{IMAGE} fehlt (wird beim ersten Aufgabenlauf geladen)"}
    else:
        s["sandbox"] = {"ok": False, "text": f"{IMAGE} nicht prüfbar: {out[:150]}"}

    try:
        from .common import find_amd_device
        dev = find_amd_device()
        used, total = read_mib(dev / "mem_info_vram_used"), read_mib(dev / "mem_info_vram_total")
        s["gpu"] = {"ok": True, "text": f"VRAM {used / 1024:.1f} / {total / 1024:.1f} GB belegt"}
    except (SystemExit, OSError) as e:
        s["gpu"] = {"ok": False, "text": f"keine AMD-GPU lesbar ({e})"}
    known = list(dict.fromkeys(s["models"] + DEFAULT_MODELS))
    s["auswahl"] = {"models": known, "backends": ["vulkan", "rocm"], "profile": list(A.PROFILES),
                    "bereiche": A.BEREICHE, "befehle": BEFEHLE}
    s["job"] = job_info(tail=0)
    return s


# ---------- Job ----------

def _int(v, lo, hi, name):
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} muss eine ganze Zahl sein")
    if not lo <= v <= hi:
        raise ValueError(f"{name} muss zwischen {lo} und {hi} liegen")
    return v


def build_argv(p: dict) -> list:
    """Aus den Formularwerten die Argumente für baenchie.py bauen (nur bekannte Werte)."""
    befehl = p.get("befehl")
    if p.get("selbsttest"):
        return ["aufgaben", "--selbsttest"]
    if befehl not in BEFEHLE:
        raise ValueError("Unbekannter Befehl")
    models = p.get("models") or []
    if not models or not all(isinstance(m, str) and MODEL_RE.match(m) for m in models):
        raise ValueError("Bitte mindestens ein gültiges Modell wählen")
    backends = p.get("backends") or []
    if not backends or any(b not in ("vulkan", "rocm") for b in backends):
        raise ValueError("Bitte Vulkan und/oder ROCm wählen")
    argv = [befehl, "--models", *models, "--backends", *backends]
    if befehl == "aufgaben":
        if p.get("profil") not in A.PROFILES:
            raise ValueError("Unbekanntes Profil")
        bereiche = p.get("bereiche") or A.BEREICHE
        if any(b not in A.BEREICHE for b in bereiche):
            raise ValueError("Unbekannter Bereich")
        argv += ["--profil", p["profil"], "--bereiche", *bereiche,
                 "--seed", str(_int(p.get("seed", 1), 0, 1_000_000, "Seed"))]
        if p.get("greedy"):
            argv.append("--greedy")
        if p.get("ohne_neustart"):
            argv.append("--ohne-neustart")
    elif befehl == "parcours":
        argv += ["--runs", str(_int(p.get("runs", 3), 1, 10, "Wiederholungen"))]
    argv += ["--container", CONFIG["container"], "--port", str(CONFIG["llama_port"])]
    return argv


def running() -> bool:
    return _job is not None and _job["proc"].poll() is None


def start(p: dict) -> dict:
    global _job
    with _lock:
        if running():
            raise ValueError("Es läuft schon ein Job. Erst abwarten oder stoppen.")
        argv = build_argv(p)
        JOBS.mkdir(parents=True, exist_ok=True)
        _owner_fix(JOBS)
        now = datetime.datetime.now()
        log = JOBS / f"{now:%Y%m%d-%H%M%S}-{'selbsttest' if p.get('selbsttest') else argv[0]}.log"
        fh = open(log, "w", encoding="utf-8")
        fh.write(f"$ baenchie.py {' '.join(argv)}\n\n")
        fh.flush()
        _owner_fix(log)
        kw = {"start_new_session": True} if os.name == "posix" else {}
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.Popen([sys.executable, "-u", str(ROOT / "baenchie.py"), *argv], cwd=str(ROOT),
                                stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, **kw)
        fh.close()
        _job = {"proc": proc, "argv": argv, "log": log, "start": time.time(), "ende": None, "gestoppt": False}
        return job_info()


def stop(force=False) -> dict:
    with _lock:
        if not running():
            raise ValueError("Kein laufender Job")
        _job["gestoppt"] = True
        proc = _job["proc"]
        if os.name == "posix":
            # SIGINT zuerst: der Lauf räumt auf (Standard-Backend wiederherstellen, Bericht schreiben)
            os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGINT)
        else:
            proc.kill() if force else proc.terminate()
        return job_info()


def job_info(tail=200) -> dict:
    if _job is None:
        return {"status": "keiner"}
    rc = _job["proc"].poll()
    if rc is not None and _job["ende"] is None:
        _job["ende"] = time.time()
    lines = []
    if tail:
        try:
            lines = _job["log"].read_text(encoding="utf-8", errors="replace").splitlines()[-tail:]
        except OSError:
            pass
    st = "läuft" if rc is None else ("gestoppt" if _job["gestoppt"] else "fertig" if rc == 0 else f"Fehler ({rc})")
    ergebnis = None
    for ln in reversed(lines):
        m = re.search(r"results[/\\](\w+)[/\\](\d{8}-[\d-]+)", ln)
        if m:
            ergebnis = f"/{m.group(1)}/{m.group(2)}/" + ("" if m.group(1) == "giraffe" else "index.html")
            break
    return {"status": st, "befehl": " ".join(_job["argv"]), "rc": rc, "log": _job["log"].name,
            "dauer_s": round((_job["ende"] or time.time()) - _job["start"]), "zeilen": lines, "ergebnis": ergebnis}
