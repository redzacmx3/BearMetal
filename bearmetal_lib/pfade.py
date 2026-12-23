"""Pfade zwischen BearMetal-Container und Server übersetzen.

Im Container heißen die Ordner /data und /models, auf dem Server beliebig. `docker run -v` wertet aber der Docker-Dienst des
Servers aus, und die Einbindungen des llama-Containers nennen ebenfalls Server-Pfade. BearMetal liest deshalb seine eigenen
Einbindungen. Ohne Container, oder wenn die Ordner innen und außen gleich heißen, ändert sich an den Pfaden nichts.
"""
import functools
import json
import pathlib
import re
import subprocess

_ID = re.compile(r"/containers/([0-9a-f]{64})/")


def _mountinfo() -> str:
    try:
        return pathlib.Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def container_id(mountinfo: str):
    """Eigene Container-ID, sonst None. Der Hostname taugt nicht (im Host-Netz ist es der des Servers), aber Docker bindet
    /etc/hostname und /etc/hosts aus dem Ordner des Containers ein."""
    for zeile in mountinfo.splitlines():
        teile = zeile.split()
        if len(teile) > 4 and teile[4] in ("/etc/hostname", "/etc/hosts", "/etc/resolv.conf"):
            m = _ID.search(teile[3])
            if m:
                return m.group(1)
    return None


@functools.lru_cache(maxsize=1)
def eigene_mounts():
    """[(Pfad auf dem Server, Pfad im Container)], ohne Container None. Einbindungen ändern sich nur mit einem neuen
    Container, darum reicht einmal Nachsehen; ein Docker-Fehler wird nicht gemerkt."""
    cid = container_id(_mountinfo())
    if cid is None:
        return None
    r = subprocess.run(["docker", "inspect", "--format", "{{json .Mounts}}", cid], capture_output=True, text=True, check=True)
    return [(m["Source"], m["Destination"]) for m in json.loads(r.stdout) or []]


def _uebersetzen(pfad: str, paare):
    """Den Anfang des Pfads ersetzen (der genaueste Ordner gewinnt); None, wenn keiner passt."""
    for von, nach in sorted(paare, key=lambda p: -len(p[0])):
        von = von.rstrip("/")
        if pfad == von or pfad.startswith(von + "/"):
            return nach.rstrip("/") + pfad[len(von):]
    return None


def nach_innen(pfad) -> str:
    """Server-Pfad → Pfad, unter dem BearMetal die Datei sieht. Nicht eingebunden: unverändert."""
    pfad = str(pfad)
    return _uebersetzen(pfad, eigene_mounts() or []) or pfad


def nach_aussen(pfad) -> str:
    """Eigener Pfad → Pfad auf dem Server. Nicht eingebunden: unverändert."""
    pfad = str(pfad)
    return _uebersetzen(pfad, [(innen, aussen) for aussen, innen in eigene_mounts() or []]) or pfad


def fuer_docker(pfad) -> str:
    """Wie nach_aussen, für `docker run -v`. Fehlt die Einbindung, ist das ein Fehler: Docker legte sonst auf dem Server still
    einen leeren Ordner an."""
    paare = eigene_mounts()
    if paare is None:
        return str(pfad)
    aussen = _uebersetzen(str(pfad), [(i, a) for a, i in paare])
    if aussen is None:
        raise RuntimeError(f"{pfad} ist nicht vom Server eingebunden. In der compose.yml von BearMetal muss der Datenordner "
                           "unter volumes stehen (siehe deploy/compose.yml).")
    return aussen
