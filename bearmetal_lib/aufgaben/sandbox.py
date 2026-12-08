"""Modell-Code abgeschottet ausführen.

Standard ist ein Wegwerf-Container (python:3.12-alpine) ohne Netz, mit schreibgeschütztem Dateisystem,
Speicher-, Prozess- und Zeitlimit, als Benutzer nobody. "lokal" startet nur einen Python-Unterprozess mit
Zeitlimit und ist für Tests auf dem eigenen Rechner gedacht, nicht für fremden Code auf dem Server.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

IMAGE = "python:3.12-alpine"

HARNESS = r'''
import json, math, sys
def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(b, float) or isinstance(a, float):
        try:
            return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-6)
        except (TypeError, ValueError):
            return False
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(same(a[k], b[k]) for k in a)
    return a == b
spec = json.load(open("spec.json", encoding="utf-8"))
ns = {"__name__": "loesung"}
try:
    exec(compile(open("loesung.py", encoding="utf-8").read(), "loesung.py", "exec"), ns)
    f = ns[spec["name"]]
except Exception as e:
    print(json.dumps({"passed": 0, "total": len(spec["cases"]), "fehler": f"{type(e).__name__}: {e}"[:300]}))
    sys.exit()
passed, first = 0, None
for args, exp in spec["cases"]:
    try:
        got = f(*args)
        got = json.loads(json.dumps(got))
        ok = same(got, exp)
    except Exception as e:
        ok, got = False, f"{type(e).__name__}: {e}"
    passed += ok
    if not ok and first is None:
        first = {"eingabe": args, "erwartet": exp, "erhalten": got}
print(json.dumps({"passed": passed, "total": len(spec["cases"]), "erster_fehler": first}, default=str)[:2000])
'''


class Sandbox:
    def __init__(self, mode: str = "docker", timeout: int = 20):
        self.mode, self.timeout = mode, timeout

    def prepare(self):
        if self.mode == "docker":
            have = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0
            if not have:
                print(f"Lade {IMAGE} für die Code-Prüfung ...", flush=True)
                subprocess.run(["docker", "pull", "-q", IMAGE], check=True)

    def shell(self, workdir, befehl: str, timeout: int = None) -> dict:
        """Befehl in einem Arbeitsordner ausführen (Werkstatt). Docker: Wegwerf-Container ohne Netz, nur der
        Ordner ist beschreibbar. Ergebnis: exit und gekürzte Ausgabe (stdout und stderr zusammen)."""
        timeout = timeout or self.timeout
        if self.mode == "docker":
            cmd = ["docker", "run", "--rm", "--network", "none", "--read-only", "--user", "65534:65534",
                   "--memory", "512m", "--pids-limit", "64", "--cpus", "2", "--cap-drop", "ALL",
                   "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:size=32m", "-e", "HOME=/tmp",
                   "-e", "PYTHONDONTWRITEBYTECODE=1", "-v", f"{workdir}:/w", "-w", "/w", IMAGE,
                   "timeout", str(timeout), "sh", "-c", "umask 000; " + befehl]
            kw, limit = {}, timeout + 30
        else:  # lokal nur zum Testen: Shell des eigenen Rechners
            cmd, kw, limit = befehl, {"shell": True, "cwd": workdir}, timeout
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=limit, encoding="utf-8", errors="replace",
                               env=None if self.mode == "docker" else {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                               **kw)
        except subprocess.TimeoutExpired:
            return {"exit": 124, "ausgabe": f"Zeitlimit von {timeout} s überschritten"}
        out = (r.stdout or "") + (r.stderr or "")
        if r.returncode in (124, 137) and self.mode == "docker":
            out += f"\n(Zeit- oder Speicherlimit, exit {r.returncode})"
        return {"exit": r.returncode, "ausgabe": out[-4000:] if len(out) > 4000 else out}

    def python(self) -> str:
        """Python-Aufruf für shell(): im Container python3, lokal der laufende Interpreter."""
        return "python3" if self.mode == "docker" else f'"{sys.executable}"'

    def run_tests(self, code: str, name: str, cases: list) -> dict:
        with tempfile.TemporaryDirectory(prefix="bearmetal-") as d:
            p = pathlib.Path(d)
            (p / "loesung.py").write_text(code, encoding="utf-8")
            (p / "spec.json").write_text(json.dumps({"name": name, "cases": cases}), encoding="utf-8")
            (p / "harness.py").write_text(HARNESS, encoding="utf-8")
            for f in p.iterdir():
                f.chmod(0o644)
            p.chmod(0o755)
            if self.mode == "docker":
                cmd = ["docker", "run", "--rm", "--network", "none", "--read-only", "--user", "65534:65534",
                       "--memory", "512m", "--pids-limit", "64", "--cpus", "2", "--cap-drop", "ALL",
                       "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:size=16m",
                       "-v", f"{p}:/w:ro", "-w", "/w", IMAGE,
                       "timeout", str(self.timeout), "python3", "-I", "harness.py"]
                limit = self.timeout + 30
            else:
                cmd, limit = [sys.executable, "-I", "harness.py"], self.timeout
            try:
                r = subprocess.run(cmd, cwd=p, capture_output=True, text=True, timeout=limit)
            except subprocess.TimeoutExpired:
                return {"passed": 0, "total": len(cases), "fehler": "Zeitlimit überschritten"}
            try:
                return json.loads(r.stdout.strip().splitlines()[-1])
            except (IndexError, json.JSONDecodeError):
                err = (r.stderr or r.stdout).strip()[-300:]
                if r.returncode in (124, 137):
                    err = "Zeitlimit oder Speicherlimit überschritten"
                return {"passed": 0, "total": len(cases), "fehler": err or f"Exit {r.returncode}"}
