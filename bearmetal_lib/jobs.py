"""Läufe aus dem Browser starten: Statusprüfung und eine Warteschlange, die immer nur einen Job arbeiten lässt.

Ein Job ist ein normaler Aufruf von bearmetal.py als eigener Prozess (eigene Prozessgruppe), seine Ausgabe
landet in results/jobs/<id>-<befehl>.log. Jobs laufen unabhängig vom Browser weiter und überstehen auch einen
Neustart von serve. Alle Eingaben werden gegen feste Listen geprüft, es wird nie eine Shell benutzt.
"""
import datetime
import itertools
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request

from . import __version__
from . import aufgaben as A
from .aufgaben.sandbox import IMAGE
from .common import DEFAULT_MODELS, RESULTS, ROOT, lock_holder, owner_ids, read_mib, slug

JOBS = RESULTS / "jobs"
BEFEHLE = ["aufgaben", "lachsfang", "schreiben", "parcours", "korrektheit"]
MODEL_RE = re.compile(r"^(?!-)[\w .:+/()-]{1,80}$")  # nicht mit „-“: sonst wird der Name zur Option von bearmetal.py
SAETZE = ["aktuell", "v2"]
MAX_TOKENS = [8192, 16384, 32768, 65536]
STANDARD = {"container": "llamav2", "llama_port": 8080}  # davon gehen auch die Befehle ohne Angabe aus
CONFIG = dict(STANDARD)

_lock = threading.Lock()


def _owner_fix(path):
    """Unter sudo oder im Container gestartet: neue Dateien dem eigentlichen Benutzer geben."""
    ids = owner_ids()
    if ids:
        try:
            os.chown(path, *ids)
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


_live = (0.0, [])


def live_models() -> list:
    """Modellnamen aus /v1/models (30 s zwischengespeichert); leer, wenn llama-server nicht erreichbar ist."""
    global _live
    if time.time() - _live[0] < 30:
        return _live[1]
    try:
        _, body = _get(f"http://127.0.0.1:{CONFIG['llama_port']}/v1/models")
        ids = [m["id"] for m in json.loads(body).get("data", []) if "id" in m]
    except Exception:
        ids = []
    _live = (time.time(), ids)
    return ids


def status() -> dict:
    base = f"http://127.0.0.1:{CONFIG['llama_port']}"
    s = {"version": __version__, "llama": {"url": base}, "docker": {}, "gpu": {}, "sandbox": {}, "models": []}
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
    from . import modelle
    known = modelle.testauswahl(s["models"])
    if known is None:  # weder models.ini noch llama-server lesbar
        known = list(dict.fromkeys(s["models"] + DEFAULT_MODELS))
    s["auswahl"] = {"models": known, "backends": ["vulkan", "rocm"], "profile": list(A.PROFILES),
                    "bereiche": A.bereiche_alle(), "standard": A.BEREICHE, "befehle": BEFEHLE, "saetze": SAETZE, "max_tokens": MAX_TOKENS,
                    "versionen": A.VERSIONEN}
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
    """Aus den Formularwerten die Argumente für bearmetal.py bauen (nur bekannte Werte)."""
    befehl = p.get("befehl")
    satz = p.get("satz") or "aktuell"
    if satz not in SAETZE:
        raise ValueError("Unbekannter Aufgabensatz")
    if p.get("selbsttest"):
        return ["aufgaben", "--selbsttest", "--satz", satz]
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
        if any(b not in A.bereiche_alle() for b in bereiche):
            raise ValueError("Unbekannter Bereich")
        argv += ["--satz", satz, "--profil", p["profil"], "--bereiche", *bereiche,
                 "--seed", str(_int(p.get("seed", 1), 0, 1_000_000, "Seed"))]
        if p.get("max_tokens"):
            if int(p["max_tokens"]) not in MAX_TOKENS:
                raise ValueError("Unbekanntes Token-Limit")
            argv += ["--max-tokens", str(int(p["max_tokens"]))]
        if p.get("greedy"):
            argv.append("--greedy")
        if p.get("ohne_neustart"):
            argv.append("--ohne-neustart")
    elif befehl == "parcours":
        argv += ["--runs", str(_int(p.get("runs", 3), 1, 10, "Wiederholungen"))]
    argv += ["--container", CONFIG["container"], "--port", str(CONFIG["llama_port"])]
    return argv



# ---------- Warteschlange ----------
# Zustand in results/jobs/queue.json, damit er einen Neustart von serve übersteht. Ein Arbeits-Thread startet
# immer nur einen Job; ein Job wartet außerdem, solange ein anderer Benchmark die Sperre hält (z. B. von der
# Konsole gestartet). Jeder Job läuft über einen kleinen Wächter-Prozess, der den Rückgabewert in eine Datei
# schreibt; so ist das Ergebnis auch bekannt, wenn serve zwischendurch neu gestartet wurde.

QUEUE = JOBS / "queue.json"
WAECHTER = r"""
import os, signal, subprocess, sys
log, rcf, cmd = sys.argv[1], sys.argv[2], sys.argv[3:]
kw = {}
if os.name == "posix":
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Wächter überlebt Stopp, damit er den Rückgabewert schreibt
    kw["preexec_fn"] = lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)
with open(log, "a", encoding="utf-8") as fh:
    rc = subprocess.call(cmd, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
with open(rcf, "w") as f:
    f.write(str(rc))
"""
FERTIG = {"fertig", "Fehler", "gestoppt", "abgebrochen"}
_procs = {}  # id -> Popen (nur für Jobs, die dieser serve-Prozess gestartet hat)
_state = None


def _load():
    global _state
    if _state is None:
        try:
            _state = json.loads(QUEUE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _state = {"jobs": [], "angehalten": False}
    return _state


def _save():
    JOBS.mkdir(parents=True, exist_ok=True)
    _owner_fix(JOBS)
    tmp = QUEUE.with_suffix(".tmp")
    tmp.write_text(json.dumps(_state, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, QUEUE)
    _owner_fix(QUEUE)


def _ist_job(pid: int, jid: str, proc=pathlib.Path("/proc")) -> bool:
    """Gehört die Prozessnummer noch zu diesem Job? Nach einem Neustart des Rechners kann sie ein anderes Programm
    haben. Der Wächter trägt die Log-Datei mit der Job-Nummer in seiner Befehlszeile."""
    try:
        return jid.encode() in (proc / str(pid) / "cmdline").read_bytes()
    except OSError:
        return False


def _alive(j) -> bool:
    p = _procs.get(j["id"])
    if p is not None:
        return p.poll() is None
    if os.name != "posix" or not j.get("pid"):
        return False
    return _ist_job(j["pid"], j["id"])


def _finish(j):
    rcf = JOBS / f"{j['id']}.rc"
    rc = None
    try:
        rc = int(rcf.read_text().strip())
    except (OSError, ValueError):
        pass
    j["rc"], j["ende"] = rc, time.time()
    j["status"] = ("fertig" if rc == 0 else "gestoppt" if j.get("stopp") else
                   "Fehler" if rc is not None else "abgebrochen")
    j["ergebnis"] = _ergebnis(j)
    _procs.pop(j["id"], None)


def _ergebnis(j):
    try:
        lines = (JOBS / j["log"]).read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
    except OSError:
        return None
    for ln in reversed(lines):
        m = re.search(r"results[/\\](\w+)[/\\](\d{8}-[\w.-]+)", ln)  # Vergleiche: <Zeit>-<Modell>
        if m:
            return f"/{m.group(1)}/{m.group(2)}/" + ("" if m.group(1) in ("lachsfang", "giraffe", "schreiben") else "index.html")
    return None


def _launch(j):
    log, rcf = JOBS / j["log"], JOBS / f"{j['id']}.rc"
    with open(log, "w", encoding="utf-8") as fh:
        fh.write(f"$ bearmetal.py {' '.join(j['argv'])}\n\n")
    _owner_fix(log)
    kw = {"start_new_session": True} if os.name == "posix" else {}
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    cmd = [sys.executable, "-u", str(ROOT / "bearmetal.py"), *j["argv"]]
    p = subprocess.Popen([sys.executable, "-c", WAECHTER, str(log), str(rcf), *cmd], cwd=str(ROOT),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, **kw)
    _procs[j["id"]] = p
    j.update(status="läuft", pid=p.pid, start=time.time())


def tick():
    """Einmal aufräumen und ggf. den nächsten Job starten (vom Arbeits-Thread alle 2 s aufgerufen)."""
    with _lock:
        st, changed = _load(), False
        for j in st["jobs"]:
            if j["status"] == "läuft" and not _alive(j):
                _finish(j)
                changed = True
        if not st["angehalten"] and not any(j["status"] == "läuft" for j in st["jobs"]):
            nxt = next((j for j in st["jobs"] if j["status"] == "wartet"), None)
            if nxt:
                holder = lock_holder() if nxt["argv"][0] != "aufgaben" or "--selbsttest" not in nxt["argv"] else None
                nxt["blockiert"] = f"anderer Benchmark läuft (PID {holder})" if holder else None
                if not holder:
                    try:
                        _launch(nxt)
                    except Exception as e:  # noqa: BLE001 – ein Job, der nicht startet, darf die Warteschlange nicht blockieren
                        nxt.update(status="Fehler", ende=time.time(), fehler=f"Start fehlgeschlagen: {e}")
                changed = True
        if changed:
            _save()


def _worker():
    while True:
        try:
            tick()
        except Exception as e:  # der Thread darf nicht sterben
            print("Warteschlange:", e, file=sys.stderr)
        time.sleep(2)


def start_worker():
    try:
        reste_pruefen()
    except Exception as e:  # noqa: BLE001 – der Server soll trotzdem starten
        print("Testeinträge prüfen:", e, file=sys.stderr)
    threading.Thread(target=_worker, daemon=True, name="warteschlange").start()


def reste_pruefen():
    """Liegengebliebene Testeinträge eines Vergleichs (etwa nach Stromausfall): Aufräum-Job einreihen."""
    from . import modellinfo, vergleich
    ini = modellinfo.presets(CONFIG["container"])[2]
    if not vergleich.reste(pathlib.Path(ini).read_text(encoding="utf-8")):
        return
    # Ein noch lebender Vergleich räumt selbst auf; ein „läuft“ ohne Prozess (Stromausfall) zählt nicht.
    # Wartende Vergleiche entfernen alte Testeinträge vor dem Start selbst, blockieren hier also auch nicht.
    if any(j["argv"][:2] == ["vergleichen", "--aufraeumen"] and j["status"] == "wartet" for j in _load()["jobs"]):
        return
    if any(j["argv"][0] in ("vergleichen", "autotuning") and j["status"] == "läuft" and _alive(j) for j in _load()["jobs"]):
        return
    _einreihen(["vergleichen", "--aufraeumen"], "vergleichen · aufräumen")


def enqueue_vergleich(model: str, einstellung: str, werte: list, backends: list, code: bool) -> dict:
    """Vergleich einreihen; Werte und Backends werden vorher geprüft."""
    from . import modellinfo, vergleich
    if not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    preset, eigen = modellinfo.preset_von(model, CONFIG["container"])
    if not eigen:
        raise ValueError("Kein eigener Eintrag in der models.ini; erst über Import anlegen")
    if not backends or any(b not in ("vulkan", "rocm") for b in backends):
        raise ValueError("Backends: vulkan und/oder rocm")
    try:
        base = modellinfo.presets(CONFIG["container"])[1]
    except Exception:  # noqa: BLE001 – der Job prüft es selbst noch einmal
        base = {}
    vergleich.varianten(einstellung, [str(w) for w in werte], preset, modellinfo.drafter_fuer(model), base)  # ValueError bei ungültigen Werten
    with _import_lock:
        for j in _load()["jobs"]:
            if j["argv"][:2] == ["vergleichen", f"--model={model}"] and j["status"] in ("wartet", "läuft"):
                raise ValueError(f"Für {model} ist schon ein Vergleich eingereiht")
        argv = ["vergleichen", f"--model={model}", f"--einstellung={einstellung}", "--werte",
                *[str(w).strip() for w in werte], "--backends", *backends]
        if code and vergleich.EINSTELLUNGEN[einstellung]["art"] == "qualitaet":
            argv.append("--code")
        return _einreihen(argv, f"vergleichen · {model}")


def enqueue_autotuning(model: str, schritte: list, backends: list, ki: str) -> dict:
    """Auto-Tuning einreihen; ki: Modell, das die Quellen liest (nur mit dem Schritt „ki“)."""
    from . import autotuning, modellinfo
    if not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    if not modellinfo.preset_von(model, CONFIG["container"])[1]:
        raise ValueError("Kein eigener Eintrag in der models.ini; erst über Import anlegen")
    if not backends or any(b not in ("vulkan", "rocm") for b in backends):
        raise ValueError("Backends: vulkan und/oder rocm")
    if not schritte or any(s not in autotuning.SCHRITTE for s in schritte):
        raise ValueError("Mindestens einen Schritt auswählen")
    if "ki" in schritte and ki not in autotuning.ki_modelle(CONFIG["container"]):
        raise ValueError("Für die KI-Vorschläge ein Modell mit genug Kontext wählen")
    with _import_lock:
        if any(j["argv"][:2] == ["autotuning", f"--model={model}"] and j["status"] in ("wartet", "läuft")
               for j in _load()["jobs"]):
            raise ValueError(f"Für {model} ist schon ein Auto-Tuning eingereiht")
        argv = ["autotuning", f"--model={model}", "--backends", *backends, "--schritte", *schritte]
        return _einreihen(argv + ([f"--ki={ki}"] if "ki" in schritte else []), f"autotuning · {model}")


def enqueue_vergleich_uebernehmen(ordner: str) -> dict:
    """Sieger eines Vergleichs übernehmen; die Werte stammen aus dem gespeicherten Bericht."""
    from . import modellinfo, vergleich
    b = vergleich.bericht_laden(ordner)
    nr = (b.get("sieger") or {}).get("nr")
    v = next((x for x in b.get("varianten", []) if x.get("nr") == nr), None) if nr else None
    if not v or not v.get("werte"):
        raise ValueError("Dieser Vergleich hat keinen Sieger")
    if any(w is None for w in v["werte"].values()):
        raise ValueError("Der Sieger entfernt Zeilen (" + ", ".join(k for k, w in v["werte"].items() if w is None)
                         + "); bitte von Hand aus der models.ini löschen")
    model = b["model"]
    if not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    if not modellinfo.preset_von(model, CONFIG["container"])[1]:
        raise ValueError("Kein eigener Eintrag in der models.ini mehr")
    with _import_lock:
        for j in _load()["jobs"]:
            if j["argv"][:2] == ["anpassen", f"--model={model}"] and j["status"] in ("wartet", "läuft"):
                raise ValueError(f"Für {model} ist schon eine Änderung eingereiht")
        return _einreihen(["anpassen", f"--model={model}"] + [f"--setzen={k}={w}" for k, w in v["werte"].items()],
                          f"anpassen · {model}")


_import_lock = threading.Lock()


def import_schreibbar() -> dict:
    """Darf BearMetal die models.ini schreiben? (Im Docker-Betrieb: MODELS_DIR ohne :ro)"""
    from . import modellinfo
    try:
        f = modellinfo.presets(CONFIG["container"])[2]
    except Exception as e:
        return {"ok": False, "datei": "", "grund": f"models.ini nicht lesbar ({str(e)[:100]})"}
    ok = os.access(f, os.W_OK) and os.access(f.parent, os.W_OK)
    return {"ok": ok, "datei": str(f), "grund": "" if ok else "Die models.ini ist nur lesbar eingebunden. In Dockhand "
            "beim Modellordner (MODELS_DIR) das :ro entfernen und den Container neu erstellen."}


def enqueue_import(text: str, vorladen: bool) -> dict:
    """Import-Job einreihen: Entwurf prüfen und ablegen; der Job hängt ihn an, wenn kein Test mehr läuft."""
    from . import hf_import, modelle
    if not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    import uuid
    vorhanden = [e["model"] for e in modelle.alle(modelle.ini_namen(), live_models())]
    with _import_lock:  # Prüfen, Ablegen und Einreihen am Stück, sonst rutschen zwei gleiche Namen durch
        for j in _load()["jobs"]:  # noch wartende Importe zählen als vorhanden
            if j["argv"][0] == "import" and j["status"] in ("wartet", "läuft"):
                vorhanden.append(j.get("name", "").removeprefix("import · "))
        name = hf_import.pruefen(text, vorhanden)
        f = RESULTS / "modelle" / "import" / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.ini"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text.strip("\n") + "\n", encoding="utf-8")
        return _einreihen(["import", "--datei", str(f)] + (["--vorladen"] if vorladen else []), f"import · {name}")


def loeschen_plan(model: str) -> dict:
    """Was ein Löschen dieses Modells umfassen würde (für den Dialog im Reiter Modelle)."""
    from . import loeschen, modelle, modellinfo
    eintraege = {e["model"]: e for e in modelle.alle(modelle.ini_namen(), live_models())}
    if model not in eintraege:
        raise ValueError("Unbekanntes Modell")
    out = {"model": model, "ini": eintraege[model]["quelle"] == "ini", "schreibbar": import_schreibbar(),
           "umfang": loeschen.umfang(loeschen.ergebnisse(model, weitere=list(eintraege))),
           "kollisionen": loeschen.kollisionen(model, weitere=list(eintraege))}
    try:
        presets, base, _ = modellinfo.presets(CONFIG["container"])
        d = loeschen.modelldateien(model, presets, base, live_models(), modellinfo.container_info(CONFIG["container"]))
        out["datei"] = {"vorhanden": bool(d["dateien"]), "gb": round(d["gb"], 1), "hf_cache": d["hf_cache"],
                        "mitbenutzer": d["mitbenutzer"]}
    except Exception as e:  # Container fehlt, Datei nicht sichtbar: Datei-Häkchen bleibt aus
        out["datei"] = {"vorhanden": False, "fehler": str(e)[:200]}
    return out


def enqueue_loeschen(model: str, ini: bool, ergebnisse: bool, datei: bool, bestaetigung: str) -> dict:
    """Lösch-Job einreihen; er wartet, bis kein Test mehr läuft."""
    from . import modelle
    eintraege = {e["model"]: e for e in modelle.alle(modelle.ini_namen(), live_models())}
    if model not in eintraege:
        raise ValueError("Unbekanntes Modell")
    if not (ini or ergebnisse or datei):
        raise ValueError("Nichts zum Löschen gewählt")
    if ini and eintraege[model]["quelle"] != "ini":
        raise ValueError(f"{model} steht nicht in der models.ini")
    if datei and eintraege[model]["quelle"] == "ini" and not ini:
        raise ValueError("Die Modelldatei nur zusammen mit dem Eintrag aus der models.ini löschen")
    if datei and bestaetigung != model:
        raise ValueError("Zum Löschen der Modelldatei den Modellnamen genau eintippen")
    if (ini or datei) and not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    with _import_lock:
        for j in _load()["jobs"]:
            if j["argv"][:2] == ["loeschen", f"--model={model}"] and j["status"] in ("wartet", "läuft"):
                raise ValueError(f"Für {model} ist schon ein Lösch-Job eingereiht")
        argv = ["loeschen", f"--model={model}"] + ["--ini"] * ini + ["--ergebnisse"] * ergebnisse + ["--datei"] * datei
        return _einreihen(argv, f"löschen · {model}")


def enqueue_anpassen(model: str, art: str, titel: str) -> dict:
    """Vorschlag der Modellseite übernehmen: die Werte holt der Server selbst aus dem Vorschlag."""
    from . import modellinfo
    if not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    _, eigen = modellinfo.preset_von(model, CONFIG["container"])
    if not eigen:
        raise ValueError("Kein eigener Eintrag in der models.ini; zuerst einen anlegen")
    vs = [v for v in modellinfo.vorschlaege(model, modellinfo.gespeichert(model), CONFIG["container"])
          if v["art"] == art and v["titel"] == titel]
    if len(vs) != 1:
        raise ValueError("Diesen Vorschlag gibt es nicht (mehr); Seite neu laden")
    setzen = []
    if not vs[0]["zeilen"]:
        raise ValueError("Dieser Hinweis hat nichts zum Übernehmen")
    for z in vs[0]["zeilen"]:
        k, sep, v = z.partition("=")
        if not sep or "<" in z or not k.strip() or not v.strip():
            raise ValueError("Dieser Vorschlag braucht eine Angabe von dir; bitte von Hand eintragen")
        setzen.append(f"--setzen={k.strip()}={v.strip()}")
    with _import_lock:
        for j in _load()["jobs"]:
            if j["argv"][:2] == ["anpassen", f"--model={model}"] and j["status"] in ("wartet", "läuft"):
                raise ValueError(f"Für {model} ist schon eine Änderung eingereiht")
        return _einreihen(["anpassen", f"--model={model}"] + setzen, f"anpassen · {model}")


def enqueue_aktualisieren(model: str, revision: str) -> dict:
    """Neue Fassung laden. revision ist die aus der Rückfrage: Hat sich das Repo seitdem geändert, wird neu gefragt."""
    from . import aktualisieren
    if not import_schreibbar()["ok"]:
        raise ValueError(import_schreibbar()["grund"])
    p = aktualisieren.plan(model, CONFIG["container"])
    if not p["laden"]:
        raise ValueError("Diese Datei lädt llama selbst neu (hf = …)")
    if p["revision"] != revision:
        raise ValueError("Inzwischen gibt es einen anderen Stand; bitte Seite neu laden")
    if not p["platz_ok"]:
        raise ValueError("Zu wenig freier Platz auf der Platte")
    with _import_lock:
        for j in _load()["jobs"]:
            if j["argv"][0] == "aktualisieren" and j["status"] in ("wartet", "läuft") \
                    and j["argv"][1].removeprefix("--model=") in p["eintraege"]:
                raise ValueError("Diese Datei ist schon eingereiht")
        return _einreihen(["aktualisieren", f"--model={model}", f"--revision={revision}"], f"neue Fassung · {model}")


def papierkorb_wiederherstellen(ordner: str) -> list:
    from . import loeschen
    if ordner not in {e["ordner"] for e in loeschen.papierkorb_liste()}:
        raise ValueError("Unbekannter Eintrag im Papierkorb")
    with _import_lock:
        return loeschen.wiederherstellen(loeschen._korb() / ordner)


def enqueue(p: dict) -> dict:
    argv = build_argv(p)
    return _einreihen(argv, "selbsttest" if p.get("selbsttest") else argv[0])


def _einreihen(argv: list, name: str) -> dict:
    if CONFIG != STANDARD and "--container" not in argv and "--selbsttest" not in argv:
        argv = argv + ["--container", CONFIG["container"], "--port", str(CONFIG["llama_port"])]
    with _lock:
        st = _load()
        jid = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        while any(j["id"] == jid for j in st["jobs"]):
            jid += "x"
        j = {"id": jid, "argv": argv, "name": name, "status": "wartet", "erstellt": time.time(),
             "log": f"{jid}-{slug(name) or argv[0]}.log"}  # Modellnamen enthalten „/“ (org/repo:quant)
        st["jobs"].append(j)
        # nur die letzten 50 beendeten behalten; „anpassen“ immer: modellinfo liest daraus, seit wann eine Einstellung gilt
        alte = [x for x in st["jobs"] if x["status"] in FERTIG and x["argv"][0] != "anpassen"]
        if len(alte) > 50:
            weg = {x["id"] for x in alte[:-50]}
            st["jobs"] = [x for x in st["jobs"] if x["id"] not in weg]
        _save()
    tick()
    return job_view(j["id"])


def stop(jid: str, force=False) -> dict:
    with _lock:
        st = _load()
        j = next((x for x in st["jobs"] if x["id"] == jid), None)
        if j is None:
            raise ValueError("Unbekannter Job")
        if j["status"] == "wartet":
            j.update(status="abgebrochen", ende=time.time())
        elif j["status"] == "läuft":
            j["stopp"] = True
            if os.name == "posix" and _alive(j):  # sonst träfe das Signal womöglich ein fremdes Programm
                # SIGINT zuerst: der Lauf räumt auf (Standard-Backend wiederherstellen, Bericht schreiben)
                try:
                    os.killpg(j["pid"], signal.SIGKILL if force else signal.SIGINT)
                except ProcessLookupError:
                    pass  # gerade von selbst beendet; tick() trägt das Ergebnis ein
            elif jid in _procs:
                _procs[jid].kill()
        else:
            raise ValueError("Job ist schon beendet")
        _save()
    return job_view(jid)


def move(jid: str, richtung: int):
    """Wartenden Job in der Reihenfolge nach vorn (-1) oder hinten (+1) schieben."""
    with _lock:
        jobs = _load()["jobs"]
        wait = [i for i, j in enumerate(jobs) if j["status"] == "wartet"]
        pos = next((k for k, i in enumerate(wait) if jobs[i]["id"] == jid), None)
        if pos is None:
            raise ValueError("Nur wartende Jobs lassen sich verschieben")
        other = pos + richtung
        if 0 <= other < len(wait):
            a, b = wait[pos], wait[other]
            jobs[a], jobs[b] = jobs[b], jobs[a]
            _save()


def pause(an: bool):
    with _lock:
        _load()["angehalten"] = bool(an)
        _save()


def _liste(argv, opt) -> list:
    """Werte einer Option mit mehreren Argumenten, z. B. --models A B C."""
    if opt not in argv:
        return []
    i = argv.index(opt) + 1
    return list(itertools.takewhile(lambda a: not a.startswith("--"), argv[i:]))


def _view(j, tail=0):
    end = j.get("ende") or time.time()
    v = {k: j.get(k) for k in ("id", "name", "status", "rc", "log", "ergebnis", "blockiert")}
    v["befehl"] = " ".join(j["argv"])
    v["modelle"], v["backends"] = _liste(j["argv"], "--models"), _liste(j["argv"], "--backends")
    v["profil"] = " ".join(_liste(j["argv"], "--profil"))
    v["bereiche"] = _liste(j["argv"], "--bereiche")
    v["dauer_s"] = round(end - j["start"]) if j.get("start") else None
    v["erstellt"] = datetime.datetime.fromtimestamp(j["erstellt"]).strftime("%d.%m. %H:%M")
    if tail:
        try:
            v["zeilen"] = (JOBS / j["log"]).read_text(encoding="utf-8", errors="replace").splitlines()[-tail:]
        except OSError:
            v["zeilen"] = []
    return v


def job_view(jid=None, tail=200) -> dict:
    with _lock:
        jobs = _load()["jobs"]
        j = (next((x for x in jobs if x["id"] == jid), None) if jid else
             next((x for x in jobs if x["status"] == "läuft"), None) or (jobs[-1] if jobs else None))
        return _view(j, tail) if j else {"status": "keiner"}


def queue_view() -> dict:
    with _lock:
        st = _load()
        return {"angehalten": st["angehalten"], "jobs": [_view(j) for j in reversed(st["jobs"][-40:])]}
