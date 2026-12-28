"""Fassungen der Modelldateien: Welche Datei hat ein Modell gerade, seit wann, und gibt es auf Hugging Face eine neuere?

Anbieter tauschen GGUF-Dateien unter gleichem Namen aus. Größe und Name sagen darüber nichts, deshalb zählt die SHA-256.
Dateien im HF-Cache heißen nach ihr; für andere wird sie einmal berechnet (nur, wenn kein Job läuft) und gemerkt.

Messwerte gehören zu der Fassung, die beim Start ihres Laufs galt. Die der früheren zählen, bis es neue gibt, und werden
nie mit ihnen gemittelt (rangliste.fassung_waehlen).
"""
import contextlib
import hashlib
import pathlib
import re
import struct
import threading
import time
import urllib.error
import urllib.parse

from . import modellinfo
from .common import RESULTS, json_lesen, json_schreiben

TAG_S, NOCHMAL_S = 86400, 1800  # täglich; nach einer unvollständigen Prüfung in einer halben Stunde
ZEIT = "%Y%m%d-%H%M%S"
_SHA = re.compile(r"[0-9a-f]{64}")
_TEIL = re.compile(r"-\d{5}-of-\d{5}(?=\.gguf$)", re.I)
_lock = threading.Lock()
DRAFTER = {"draft-mtp": "MTP", "draft-dspark": "DSpark", "draft-dflash2": "DFlash"}


def _datei() -> pathlib.Path:
    return RESULTS / "modelle" / "fassungen.json"


def laden() -> dict:
    """{"dateien": {Schlüssel: sha}, "modelle": {Name: {"stand": [{"ab", "sha"}], "hf": {…}}},
    "geprueft": Zeit der letzten vollständigen Prüfung, "versucht": Zeit, "offen": {Name: Grund}}"""
    d = json_lesen(_datei(), {})
    return {"dateien": d.get("dateien") or {}, "modelle": d.get("modelle") or {}, "geprueft": d.get("geprueft") or 0,
            "versucht": d.get("versucht") or 0, "offen": d.get("offen") or {}}


@contextlib.contextmanager
def _allein():
    """serve und der Job schreiben dieselbe Datei: Sperre über Prozesse hinweg (unter Windows nur im Prozess)."""
    with _lock:
        _datei().parent.mkdir(parents=True, exist_ok=True)
        try:
            import fcntl
        except ImportError:
            yield
            return
        with open(_datei().with_name(".fassungen.lock"), "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            yield


def _aendern(f) -> None:
    with _allein():
        d = laden()
        f(d)
        json_schreiben(_datei(), d)


# ---------- Prüfsummen ----------

def _schluessel(p: pathlib.Path) -> str:
    st = p.stat()
    return f"{st.st_size}-{st.st_mtime_ns}-{st.st_ino}"


def _rechnen(p: pathlib.Path, darf=lambda: True):
    """SHA-256 der Datei; None, wenn darf() unterwegs verneint (ein Job hat angefangen)."""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            if not darf():
                return None
            block = f.read(64 * 2 ** 20)
            if not block:
                return h.hexdigest()
            h.update(block)


def sha_datei(p: pathlib.Path, darf=lambda: True):
    """Prüfsumme aus dem Namen im HF-Cache, aus dem Gedächtnis oder frisch berechnet; sonst None."""
    echt = p.resolve()
    if _SHA.fullmatch(echt.name):
        return echt.name
    k = _schluessel(echt)
    sha = laden()["dateien"].get(k) or _rechnen(echt, darf)
    if sha:
        sha_merken(echt, sha)
    return sha


def sha_bekannt(p: pathlib.Path):
    return laden()["dateien"].get(_schluessel(p.resolve()))


def sha_merken(p: pathlib.Path, sha: str) -> None:
    k = _schluessel(p.resolve())
    if laden()["dateien"].get(k) != sha:
        _aendern(lambda d: d["dateien"].__setitem__(k, sha))


def kennung(shas: list):
    """Eine Prüfsumme für alle Teile einer Datei; None, wenn eine fehlt."""
    if not shas or not all(shas):
        return None
    return shas[0] if len(shas) == 1 else hashlib.sha256("".join(sorted(shas)).encode()).hexdigest()


# ---------- Stand je Modell ----------

def _eintraege(container):
    """(Name, Preset) aller Modelle aus models.ini und HF-Cache."""
    from . import jobs, korrektheit as K
    presets, base, _ = modellinfo.presets(container)
    namen = list(presets) + [m for m in jobs.live_models() if m not in presets]
    return [(m, p) for m in namen if m != "*" and (p := K.preset_fuer(m, presets, base))]


def dateien(preset, container="llamav2") -> list:
    from . import loeschen
    return loeschen._dateien_von(preset, modellinfo.container_info(container))


def lokal_pruefen(container="llamav2", darf=lambda: True) -> None:
    """Merkt sich je Modell, welche Datei es hat. Ein Wechsel gilt ab der Zeit der neuen Datei, frühestens aber, seit die
    alte zuletzt gesehen wurde."""
    jetzt, gesehen = time.time(), []
    for model, preset in _eintraege(container):
        try:
            teile = dateien(preset, container)
            sha = kennung([sha_datei(p, darf) for p in teile])
            if not sha:
                continue
            zeit = max(p.resolve().stat().st_mtime for p in teile)
        except OSError:  # Datei gerade weg oder nicht lesbar: nächstes Mal
            continue
        gesehen.append((model, preset, sha, zeit))

    def f(d):
        heute = modellinfo.presets(container)[0]  # hat ein Job inzwischen umgestellt, ist das Gesehene überholt
        for model, preset, sha, zeit in gesehen:
            if model in heute and any(heute[model].get(k) != preset.get(k) for k in ("model", "hf")):
                continue
            e = d["modelle"].setdefault(model, {})
            if e.get("stand") and e["stand"][-1]["sha"] != sha:
                zeit = max(zeit, e.get("gesehen") or 0)
            _anhaengen(e, sha, time.strftime(ZEIT, time.localtime(zeit)))
            e["gesehen"] = jetzt
    _aendern(f)


def _anhaengen(e: dict, sha: str, ab: str) -> None:
    stand = e.setdefault("stand", [])
    if not stand or stand[-1]["sha"] != sha:
        stand.append({"ab": ab, "sha": sha})


def vermerken(modelle: list, sha: str, ab: str) -> None:
    """Diese Einträge haben ab jetzt (ab) diese Datei."""
    def f(d):
        for m in modelle:
            e = d["modelle"].setdefault(m, {})
            _anhaengen(e, sha, ab)
            e["gesehen"] = time.time()
    _aendern(f)


def sha_im_lauf(model, container="llamav2"):
    """Für Ergebniszeilen: Prüfsumme der eben geladenen Datei, wenn sie ohne Rechnen zu haben ist. Bei „hf = …“ kann llama
    die Datei erst im Lauf geholt haben, dann reicht dessen Startzeit nicht."""
    try:
        preset, _ = modellinfo.preset_von(model, container)
        return kennung([sha_datei(p, lambda: False) for p in dateien(preset, container)])
    except (Exception, SystemExit):  # noqa: BLE001 – die Messung geht vor
        return None


AKTUELL = "aktuell"


def zuordnung():
    """f(Modell, Name des Laufs, gemerkte Prüfsumme) -> AKTUELL oder Kennung der früheren Fassung (None: unbekannt)."""
    modelle = laden()["modelle"]

    def fassung(model, lauf, sha=None):
        stand = (modelle.get(model) or {}).get("stand")
        if not stand:
            return AKTUELL
        if not sha:
            sha = next((s["sha"] for s in reversed(stand) if s["ab"][:13] <= str(lauf)[:13]), None)
        return AKTUELL if sha == stand[-1]["sha"] else sha
    return fassung


def pruefer():
    """Wie zuordnung, aber nur: Gehört das Ergebnis zu einer früheren Fassung?"""
    f = zuordnung()
    return lambda *a: f(*a) != AKTUELL


# ---------- Hugging Face ----------

def fern(repo: str, revision: str = None) -> tuple:
    """(Revision, [{"pfad", "bytes", "sha"}]) aller GGUF-Dateien eines Repos."""
    r = revision or modellinfo._hole(f"{modellinfo.HF}/api/models/{repo}")["sha"]
    baum = modellinfo._hole(f"{modellinfo.HF}/api/models/{repo}/tree/{r}?recursive=true")
    return r, [{"pfad": x["path"], "bytes": x["lfs"]["size"], "sha": x["lfs"]["oid"]} for x in baum
               if x.get("type") == "file" and x.get("lfs") and x["path"].lower().endswith(".gguf")]


def passende(erst: pathlib.PurePath, liste: list) -> list:
    """Dateien im Repo, die der eigenen entsprechen: gleicher Name ohne Teilnummer. Gibt es ihn in mehreren Ordnern, zählt
    der gleichnamige; bleibt es mehrdeutig, keine."""
    stamm = _TEIL.sub("", erst.name).lower()
    treffer = [x for x in liste if _TEIL.sub("", x["pfad"].rsplit("/", 1)[-1]).lower() == stamm]
    ordner = {x["pfad"].rpartition("/")[0] for x in treffer}
    if len(ordner) > 1:
        eigener = re.sub(r"-\d{8}(-\d+)?$", "", erst.parent.name)
        treffer = [x for x in treffer if x["pfad"].rpartition("/")[0].rsplit("/", 1)[-1] == eigener]
        if len({x["pfad"].rpartition("/")[0] for x in treffer}) > 1:
            return []
    return sorted(treffer, key=lambda x: x["pfad"])


class Mehrdeutig(ValueError):
    pass


def _anbieter(erst: pathlib.Path) -> str:
    """Wer die Datei laut ihrem Kopf quantisiert hat."""
    try:
        kv = modellinfo.gguf_kopf(erst)
        return f"{kv.get('general.repo_url', '')} {kv.get('general.quantized_by', '')}".lower()
    except (OSError, ValueError, KeyError, struct.error):
        return ""


def repo_finden(model, preset, erst: pathlib.Path, shas: list, liste_von=fern):
    """(Repo, Revision, alle Dateien, passende) oder None. Unter demselben Namen veröffentlichen mehrere Anbieter
    verschiedene Dateien. Es zählt das Repo, das die eigene Datei enthält oder früher enthielt, sonst der Anbieter laut
    Dateikopf, sonst das einzige passende. Bleiben mehrere: Mehrdeutig."""
    funde = []
    for repo in modellinfo.repos_fuer(model, preset)[:8]:
        revision, liste = liste_von(repo)
        if dort := passende(erst, liste):
            funde.append((repo, revision, liste, dort))
    treffer = [f for f in funde if any(x["sha"] in shas for x in f[3])]
    if not treffer:
        gemerkt = (laden()["modelle"].get(model) or {}).get("repo") or {}
        treffer = [f for f in funde if f[0] == gemerkt.get("name") and gemerkt.get("sha") == kennung(shas)]
    if not treffer and len(funde) > 1:
        wer = _anbieter(erst)
        treffer = [f for f in funde if f[0].split("/")[0].lower() in wer
                   or f[0].startswith("unsloth/") and erst.name.find("UD-") >= 0]
    treffer = treffer or funde
    if not treffer:
        return None
    if len(treffer) > 1 and not any(x["sha"] in shas for x in treffer[0][3]):
        raise Mehrdeutig(", ".join(f[0] for f in treffer))
    return treffer[0]


def _datum(repo, revision, neue) -> str:
    """Tag der letzten Änderung an den neuen Dateien; leer, wenn Hugging Face ihn nicht nennt."""
    ordner = neue[0]["pfad"].rpartition("/")[0]
    try:
        baum = modellinfo._hole(f"{modellinfo.HF}/api/models/{repo}/tree/{revision}"
                                + (f"/{urllib.parse.quote(ordner)}" if ordner else "") + "?expand=true")
        pfade = {x["pfad"] for x in neue}
        return max((x["lastCommit"]["date"][:10] for x in baum if x.get("path") in pfade and x.get("lastCommit")), default="")
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        return ""


def hf_pruefen(container="llamav2", darf=lambda: True) -> None:
    """Vergleicht jede Modelldatei mit dem Repo. Übertragen wird nur der Name des Repos. Was nicht
    geprüft werden konnte, behält den letzten Stand und steht in „offen“; dann gilt die Prüfung als nicht erledigt."""
    repos, funde, ergebnis, offen = {}, {}, {}, {}

    def liste_von(repo):
        if repo not in repos:
            repos[repo] = fern(repo)
        return repos[repo]

    for model, preset in _eintraege(container):
        try:
            teile = dateien(preset, container)
            shas = [sha_datei(p, darf) for p in teile]
            if not teile:  # „hf = …“: noch nicht heruntergeladen
                if "model" in preset:
                    offen[model] = "Modelldatei nicht gefunden"
                continue
            if not all(shas):
                offen[model] = "ein Job läuft"
                continue
            schluessel = str(teile[0])
            if schluessel not in funde:
                funde[schluessel] = repo_finden(model, preset, teile[0], shas, liste_von)
            if not funde[schluessel]:
                continue
            repo, revision, liste, dort = funde[schluessel]
            neue = [x for x in dort if x["sha"] not in shas]
            dr = modellinfo.drafter([x["pfad"] for x in liste])
            ergebnis[model] = {
                "repo": repo, "revision": revision, "fuer": kennung(shas), "neu": bool(neue),
                "bytes": sum(x["bytes"] for x in neue), "datum": _datum(repo, revision, neue) if neue else "",
                "drafter": DRAFTER.get(dr["spec-type"]) if dr and "spec-type" not in preset else None,
                "selbst": "hf" in preset, "dateien": dort, "bekannt": any(x["sha"] in shas for x in dort)}
        except Mehrdeutig as e:
            ergebnis[model] = {"repo": "", "revision": "", "fuer": kennung(shas), "neu": False, "bytes": 0, "datum": "", "drafter": None,
                               "selbst": False, "mehrdeutig": str(e).split(", ")}
        except urllib.error.HTTPError as e:
            offen[model] = f"Hugging Face meldet {e.code}"
        except (OSError, urllib.error.URLError):
            offen[model] = "Hugging Face nicht erreichbar"
        except (ValueError, KeyError, TypeError) as e:
            offen[model] = f"Antwort unlesbar ({type(e).__name__})"

    def f(d):
        d["versucht"], d["offen"] = time.time(), offen
        if not offen:
            d["geprueft"] = d["versucht"]
        for m, h in ergebnis.items():
            e = d["modelle"].setdefault(m, {})
            e["hf"] = h
            if h.pop("bekannt", False):
                e["repo"] = {"name": h["repo"], "sha": h["fuer"]}
    _aendern(f)


def hinweis(model, stand: dict = None):
    """Letztes Ergebnis für dieses Modell; None, wenn es noch keins gibt oder die Datei seitdem gewechselt hat."""
    e = (stand or laden())["modelle"].get(model) or {}
    h = e.get("hf")
    return h if h and (not e.get("stand") or e["stand"][-1]["sha"] == h["fuer"]) else None


# ---------- Täglicher Lauf in serve ----------

_laeuft = threading.Lock()


def _frei() -> bool:
    """Rechnen nur, wenn weder Job noch Konsolenlauf messen."""
    from . import jobs
    from .common import lock_holder
    return not any(j["status"] == "läuft" for j in jobs._load()["jobs"]) and not lock_holder()


def pruefen(container="llamav2", hf=True) -> bool:
    """Beide Prüfungen; False, wenn schon eine läuft."""
    if not _laeuft.acquire(blocking=False):
        return False
    try:
        from . import jobs
        lokal_pruefen(container, _frei)
        if hf:
            hf_pruefen(container, _frei)
        for p in (_datei().parent, _datei()):
            if p.exists():
                jobs._owner_fix(p)
        return True
    finally:
        _laeuft.release()


def laeuft() -> bool:
    return _laeuft.locked()


def dauerlauf(container="llamav2") -> None:
    """Alle fünf Minuten die eigenen Dateien, einmal täglich Hugging Face."""
    time.sleep(30)
    while True:
        try:
            d, jetzt = laden(), time.time()
            pruefen(container, hf=jetzt - d["geprueft"] > TAG_S and jetzt - d["versucht"] > NOCHMAL_S)
        except (Exception, SystemExit) as e:  # noqa: BLE001 – der Thread darf nicht sterben
            print(f"Fassungen prüfen: {e}", flush=True)
        time.sleep(300)
