"""Befehl `aktualisieren`: neue Fassung einer Modelldatei von Hugging Face laden und die models.ini darauf umstellen.

Geladen wird in einen neuen Ordner, die alte Datei bleibt. Erst wenn alle Prüfsummen stimmen, ändert sich die models.ini
(mit Sicherung). Lädt llama das Modell danach nicht, kommt die Sicherung zurück. Ein abgebrochener Download geht beim
nächsten Mal weiter.
"""
import argparse
import datetime
import errno
import glob
import hashlib
import os
import pathlib
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import fassungen as F, modellinfo
from .common import bench_lock

HF = modellinfo.HF
RESERVE = 10 * 10 ** 9  # so viel bleibt auf der Platte frei
VERSUCHE, PAUSE_S = 6, 10
REVISION = re.compile(r"[0-9a-f]{40}")
_NAME = re.compile(r"[\w.+-]+\.gguf", re.I)
_DATIERT = re.compile(r"-\d{8}(-\d+)?$")


def _heute() -> str:
    return f"{datetime.datetime.now():%Y%m%d}"


def _ablage(erst: pathlib.PurePath) -> tuple:
    """(übergeordneter Ordner, Quant) für neue Fassungen: neben dem Quant-Ordner, sonst im Ordner der Datei."""
    name = _DATIERT.sub("", erst.parent.name)
    if modellinfo._QUANT.fullmatch(name) or name == "fassung" != erst.parent.name:
        return erst.parent.parent, name
    m = list(modellinfo._QUANT.finditer(erst.stem))
    return erst.parent, m[-1].group(0) if m else "fassung"


def zielordner(erst: pathlib.PurePath, tag: str, belegt=lambda z: False) -> pathlib.PurePath:
    """<Quant>-<Tag>, bei Bedarf mit Nummer; nie der Ordner der jetzigen Datei oder einer anderen fertigen Fassung."""
    basis, name = _ablage(erst)
    ziel, i = basis / f"{name}-{tag}", 2
    while ziel == erst.parent or belegt(ziel):
        ziel, i = basis / f"{name}-{tag}-{i}", i + 1
    return ziel


def _name(x) -> str:
    return x["pfad"].rsplit("/", 1)[-1]


def teilname(name: str, sha: str) -> str:
    """Name während des Downloads, mit Prüfsumme: Fortgesetzt wird nur dieselbe Datei."""
    return f"{name}.{sha[:12]}.teil"


def _bedarf(erst: pathlib.Path, dort: list, eigene) -> tuple:
    """(Zielordner, noch zu ladende Bytes). Ein angefangener oder fertiger Download von einem früheren Tag wird benutzt."""
    def fertig(z, x):
        return (z / _name(x)).exists() and F.sha_bekannt(z / _name(x)) == x["sha"]

    def belegt(z):
        return any((z / _name(x)).exists() and not fertig(z, x) and x["sha"] not in eigene for x in dort)

    def da(z, x):
        t = z / teilname(_name(x), x["sha"])
        return x["bytes"] if fertig(z, x) else t.stat().st_size if t.exists() else 0
    neue = [x for x in dort if x["sha"] not in eigene]
    basis, name = _ablage(erst)
    alte = [z for z in sorted(basis.glob(f"{glob.escape(name)}-????????*"), reverse=True)
            if z.is_dir() and z != erst.parent and not belegt(z) and any(da(z, x) for x in neue)]
    ziel = alte[0] if alte else zielordner(erst, _heute(), belegt)
    return ziel, sum(x["bytes"] - da(ziel, x) for x in neue)


def _mitbenutzer(erst: pathlib.Path, container) -> list:
    """Einträge der models.ini, deren „model“ auf dieselbe Datei zeigt."""
    out = []
    for name, p in modellinfo.presets(container)[0].items():
        d = F.dateien(p, container) if "model" in p else []
        if d and d[0].resolve() == erst.resolve():
            out.append(name)
    return out


def plan(model: str, container="llamav2") -> dict:
    """Was die Rückfrage zeigt. ValueError, wenn es nichts zu laden gibt."""
    h = F.hinweis(model)
    if not h or not h["neu"]:
        raise ValueError(f"Für {model} ist keine neue Fassung bekannt; bitte neu prüfen")
    out = {k: h[k] for k in ("repo", "revision", "bytes", "datum")} | {"model": model, "laden": not h["selbst"]}
    if h["selbst"]:
        return out
    teile = F.dateien(modellinfo.preset_von(model, container)[0], container)
    if not teile:
        raise ValueError("Die Modelldatei ist nicht zu finden")
    frei = shutil.disk_usage(teile[0].parent).free
    ziel, offen = _bedarf(teile[0], h["dateien"], {F.sha_datei(p, lambda: False) for p in teile})
    return out | {"bytes": offen, "frei": frei, "platz_ok": frei - offen >= RESERVE, "eintraege": _mitbenutzer(teile[0], container),
                  "alt": str(teile[0].parent), "ordner": ziel.name}


def laden(url: str, ziel: pathlib.Path, groesse: int, sha: str) -> None:
    """Datei holen, bei Abbruch ab der letzten Stelle weiter; erst nach geprüfter Summe bekommt sie ihren Namen."""
    teil = ziel.with_name(teilname(ziel.name, sha))
    h = hashlib.sha256()
    if teil.exists():
        print(f"{ziel.name}: setze bei {teil.stat().st_size / 1e9:.1f} GB fort", flush=True)
        with open(teil, "rb") as f:
            while block := f.read(16 * 2 ** 20):
                h.update(block)
    fehler, versuche, gemeldet = None, 0, -1
    da = teil.stat().st_size if teil.exists() else 0  # so viel steckt auch in der Prüfsumme
    while da < groesse:
        if versuche >= VERSUCHE:
            raise ValueError(f"{ziel.name}: Download gescheitert ({fehler})")
        if versuche:
            time.sleep(PAUSE_S)
        try:
            req = urllib.request.Request(url, headers={**modellinfo.UA, **({"Range": f"bytes={da}-"} if da else {})})
            with urllib.request.urlopen(req, timeout=60) as r:
                if da and r.status != 206:  # Server kann nicht fortsetzen
                    da, h = 0, hashlib.sha256()
                with open(teil, "ab" if da else "wb") as f:
                    while block := r.read(8 * 2 ** 20):
                        f.write(block)
                        h.update(block)
                        da += len(block)
                        versuche = 0  # nur Versuche ohne Fortschritt zählen
                        if (p := int(da * 20 / groesse)) > gemeldet:
                            gemeldet = p
                            print(f"{ziel.name}: {p * 5} % von {groesse / 1e9:.1f} GB", flush=True)
            fehler = "Verbindung zu früh beendet"
        except (OSError, urllib.error.URLError) as e:
            if getattr(e, "errno", None) == errno.ENOSPC:
                raise ValueError("Die Platte ist voll") from None
            fehler = e
        finally:
            if teil.exists() and teil.stat().st_size != da:  # halb geschriebener Block
                os.truncate(teil, da)
        versuche += 1
    if da != groesse or h.hexdigest() != sha:
        teil.unlink()
        raise ValueError(f"{ziel.name}: Prüfsumme stimmt nicht, Datei verworfen")
    os.replace(teil, ziel)


def _besitzer(pfad: pathlib.Path, vorbild: pathlib.Path) -> None:
    """Im Container schreibt root; die Dateien sollen dem gehören, dem der Modellordner gehört."""
    try:
        st = vorbild.stat()
        if hasattr(os, "chown"):
            os.chown(pfad, st.st_uid, st.st_gid)
    except OSError:
        pass


def _holen(model, revision, container) -> tuple:
    """(erste neue Datei, Kennung, Einträge). Gleiche Teile werden verlinkt statt geladen."""
    preset, eigen = modellinfo.preset_von(model, container)
    if not eigen or "model" not in preset:
        raise ValueError(f"[{model}] hat keine eigene Datei (model = …) in der models.ini")
    teile = F.dateien(preset, container)
    if not teile:
        raise ValueError("Die Modelldatei ist nicht zu finden")
    repo = (F.hinweis(model) or {}).get("repo") or next(iter(F.repo_finden(model, preset, teile[0], [F.sha_datei(p) for p in teile]) or ()), None)
    if not repo:
        raise ValueError("Kein Repo auf Hugging Face gefunden, das diese Datei enthält")
    dort = F.passende(teile[0], F.fern(repo, revision)[1])
    namen = [_name(x) for x in dort]
    if not dort or not all(_NAME.fullmatch(n) for n in namen):
        raise ValueError(f"{repo} enthält {teile[0].name} nicht")
    eigene = {F.sha_datei(p): p for p in teile}
    if all(x["sha"] in eigene for x in dort):
        raise ValueError("Die Datei ist schon aktuell")
    ziel, offen = _bedarf(teile[0], dort, eigene)
    if shutil.disk_usage(teile[0].parent).free - offen < RESERVE:
        raise ValueError(f"Zu wenig Platz: {offen / 1e9:.1f} GB nötig, {RESERVE / 1e9:.0f} GB sollen frei bleiben")
    print(f"{repo} · {offen / 1e9:.1f} GB nach {ziel}", flush=True)
    ziel.mkdir(exist_ok=True)
    _besitzer(ziel, teile[0].parent)
    for x, n in zip(dort, namen):
        datei = ziel / n
        if datei.exists() and F.sha_datei(datei) == x["sha"]:
            continue
        if x["sha"] in eigene:
            datei.unlink(missing_ok=True)
            try:
                os.link(eigene[x["sha"]].resolve(), datei)
            except OSError:  # anderes Dateisystem
                shutil.copy2(eigene[x["sha"]], datei)
        else:
            laden(f"{HF}/{repo}/resolve/{revision}/{urllib.parse.quote(x['pfad'])}", datei, x["bytes"], x["sha"])
            F.sha_merken(datei, x["sha"])
        _besitzer(datei, teile[0].parent)
    return ziel / namen[0], F.kennung([x["sha"] for x in dort]), _mitbenutzer(teile[0], container)


def main(argv=None):
    from . import hf_import as H, jobs
    ap = argparse.ArgumentParser(prog="bearmetal.py aktualisieren", description="Neue Fassung einer Modelldatei laden")
    ap.add_argument("--model", required=True)
    ap.add_argument("--revision", required=True, help="Stand des Repos (40 Zeichen), wie in der Rückfrage gezeigt")
    ap.add_argument("--container", default=jobs.CONFIG["container"])
    ap.add_argument("--port", type=int, default=jobs.CONFIG["llama_port"])
    a = ap.parse_args(argv)
    bench_lock()
    try:
        if not REVISION.fullmatch(a.revision):
            raise ValueError("Ungültige Revision")
        cargs = H._compose_args(a.container)
        datei, sha, eintraege = _holen(a.model, a.revision, a.container)
        pfad = modellinfo.container_info(a.container).to_container(datei)
    except KeyboardInterrupt:
        print("Gestoppt, models.ini unverändert. Der Download geht beim nächsten Mal weiter.", flush=True)
        sys.exit(130)
    except (ValueError, KeyError, OSError, urllib.error.URLError, SystemExit) as e:
        print(f"Abgebrochen, models.ini unverändert: {e}", flush=True)
        sys.exit(1)
    if not H.umstellen(H._ini_pfad(a.container), {n: {"model": pfad} for n in eintraege}, cargs, a.port, laden=a.model):
        print(f"Die neue Datei bleibt in {datei.parent} liegen.", flush=True)
        sys.exit(1)
    F.vermerken(eintraege, sha, time.strftime(F.ZEIT))
    print(f"Übernommen für {', '.join(eintraege)}. Die alte Datei ist noch da. Bisherige Messwerte gelten als frühere "
          "Fassung; der Assistent auf der Lauf-Seite reiht neue Läufe ein.", flush=True)
