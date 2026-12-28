"""Modelle von Hugging Face finden und als Abschnitt in die models.ini übernehmen.

Lesend: Suche nach GGUF-Repos, Quantisierungen mit Größe und „passt in 32 GB“, vorgeschlagener Eintrag.
Schreibend (Befehl `import`, läuft als Job in der Warteschlange): Sicherung, Abschnitt anhängen, llama neu starten,
prüfen, ob das Modell erscheint, sonst Sicherung zurück.
"""
import os
import math
import re
import urllib.error
import urllib.parse

from . import modellinfo
from .common import bench_lock, stopp_ignorieren

HF = modellinfo.HF
BEKANNT = ("unsloth", "bartowski", "ggml-org", "lmstudio-community")
VRAM_GIB, KONTEXT_RESERVE_GIB = 32, 4
STANDARD = ["UD-Q4_K_XL", "Q4_K_M", "Q4_K_L", "Q4_K_S"]
_TEIL = re.compile(r"-\d{5}-of-\d{5}$")
_QUANT = re.compile(r"(?:^|[-_.])((?:UD-)?(?:I?Q\d[\w]*?|F16|BF16|F32|MXFP4(?:_MOE)?|NVFP4))$", re.I)
# Reihenfolge der Zeilen in neuen Einträgen
SAMPLING = {"temperature": "temp", "top_p": "top-p", "top_k": "top-k", "min_p": "min-p",
            "presence_penalty": "presence-penalty", "repetition_penalty": "repeat-penalty"}


def _hole(url, als_json=True):
    try:
        return modellinfo._hole(url, als_json)
    except (OSError, ValueError, urllib.error.URLError) as e:
        raise ValueError(f"Hugging Face nicht erreichbar oder Antwort unlesbar: {e}") from None


def suche(begriff: str) -> list:
    begriff = (begriff or "").strip()
    if not begriff:
        raise ValueError("Bitte einen Suchbegriff eingeben")
    treffer = _hole(f"{HF}/api/models?search={urllib.parse.quote(begriff)}&filter=gguf&sort=downloads&limit=20")
    out = [{"repo": t["id"], "downloads": t.get("downloads") or 0, "geaendert": t.get("lastModified") or t.get("createdAt")}
           for t in treffer if isinstance(t, dict) and t.get("id")]
    # bekannte Quantisierer zuerst, aber nur bei gleicher Größenordnung der Downloads
    out.sort(key=lambda t: (-int(math.log10(t["downloads"] + 1)), t["repo"].split("/")[0] not in BEKANNT, -t["downloads"]))
    return out


def _quant_von(dateiname: str):
    stamm = _TEIL.sub("", dateiname.rsplit("/", 1)[-1][:-5])
    m = _QUANT.search(stamm)
    return m.group(1).upper() if m else None


def quantisierungen(repo: str) -> dict:
    """{"quants": [{"quant","gb","passt","standard"}], "mmproj": bool, "mtp": bool}"""
    api = _hole(f"{HF}/api/models/{repo}?blobs=true")
    groessen, mmproj, mtp = {}, False, False
    for s in api.get("siblings", []):
        n = s.get("rfilename", "")
        basis = n.rsplit("/", 1)[-1].lower()
        if not basis.endswith(".gguf"):
            continue
        if basis.startswith("mmproj"):
            mmproj = True
            continue
        if basis.startswith("mtp") or "/mtp/" in n.lower() or "imatrix" in basis:
            mtp = mtp or basis.startswith("mtp") or "/mtp/" in n.lower()
            continue
        if basis.startswith(("dflash", "dspark")):  # Drafter, wie mtp
            continue
        q = _quant_von(n)
        if q:
            groessen[q] = groessen.get(q, 0) + (s.get("size") or 0)
    if not groessen:
        raise ValueError(f"{repo} enthält keine GGUF-Dateien")
    std = next((q for q in STANDARD if q in groessen), None)
    quants = [{"quant": q, "gb": round(b / 1e9, 1), "passt": b <= (VRAM_GIB - KONTEXT_RESERVE_GIB) * 2 ** 30,
               "standard": q == std} for q, b in sorted(groessen.items(), key=lambda x: x[1])]
    b = (api.get("cardData") or {}).get("base_model")
    basis = b[0] if isinstance(b, list) and b else b if isinstance(b, str) else None
    return {"quants": quants, "mmproj": mmproj, "mtp": mtp, "basis": basis}


def _zahl(x: float, ganz=False) -> str:
    return str(int(x)) if ganz else (f"{x:g}" if x % 1 else f"{x:.1f}")


def vorschlag(repo: str, quant: str, vorhandene: list) -> dict:
    """{"name", "zeilen": {schlüssel: wert}} für einen neuen Abschnitt."""
    info = quantisierungen(repo)
    q = next((x for x in info["quants"] if x["quant"] == quant), None)
    if not q:
        raise ValueError(f"Quantisierung {quant} gibt es in {repo} nicht")
    basis = re.sub(r"-GGUF$", "", repo.split("/")[-1], flags=re.I)
    if repo.split("/")[0] == "bartowski" and "_" in basis:  # bartowski/Org_Modell-GGUF
        basis = basis.split("_", 1)[1]
    klein = {v.lower() for v in vorhandene}
    name, i = basis, 2
    while name.lower() in klein:
        name, i = f"{basis} - {i}", i + 1
    zeilen = {"hf": f"{repo}:{quant}", "ctx-size": "32768" if q["gb"] > 22 else "65536"}
    if info["mtp"]:
        zeilen.update({"spec-type": "draft-mtp", "spec-draft-n-max": "2"})
    karte = {}
    for r in (repo, info.get("basis")):  # GGUF-Karten nennen das Sampling oft nicht, die des Basismodells schon
        if r and not karte:
            try:
                karte = modellinfo._sampling_aus_text(_hole(f"{HF}/{r}/raw/main/README.md", False))
            except ValueError:
                pass
    for k, schluessel in SAMPLING.items():
        if k in karte:
            zeilen[schluessel] = _zahl(karte[k]["erste"], ganz=k == "top_k")
    return {"name": name, "zeilen": zeilen, "gb": q["gb"], "passt": q["passt"]}


def abschnitt(name: str, zeilen: dict) -> str:
    return f"[{name}]\n" + "".join(f"{k} = {v}\n" for k, v in zeilen.items())


# ---------- Schreiben (Befehl `import`, als Job) ----------

WARTEN_S = 180
_ABSCHNITT = re.compile(r"^\[([^\[\]\n]+)\]\s*$")
_ZEILE = re.compile(r"^[a-z][a-z0-9-]*\s*=\s*[^\n]*$")


def pruefen(text: str, vorhandene: list) -> str:
    """Prüft einen Abschnitt und gibt seinen Namen zurück; ValueError bei allem, was die models.ini gefährdet."""
    text = (text or "").replace("\r\n", "\n")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f\x85\u2028\u2029]", text):
        raise ValueError("Der Eintrag enthält Steuerzeichen (z. B. einzelne Zeilenumbrüche \\r)")
    if len(text) > 5000:
        raise ValueError("Der Eintrag ist zu lang (höchstens 5000 Zeichen)")
    zeilen = [z.rstrip() for z in text.split("\n")]
    namen = [m.group(1) for z in zeilen if (m := _ABSCHNITT.match(z.strip()))]
    if len(namen) != 1 or not _ABSCHNITT.match(next(z for z in zeilen if z.strip()).strip()):
        raise ValueError("Der Eintrag muss genau einen Abschnitt [Name] haben, ganz oben")
    name = namen[0]
    if not name.strip() or name.strip() == "*" or len(name) > 80:
        raise ValueError("Ungültiger Name")
    if name != name.strip():  # llama und configparser lesen den Namen mit den Leerzeichen
        raise ValueError("Der Name darf nicht mit Leerzeichen beginnen oder enden")
    from .jobs import MODEL_RE
    from .vergleich import ist_testname
    if not MODEL_RE.match(name) and not ist_testname(name):
        raise ValueError("Mit diesem Namen lassen sich keine Tests starten: nur Buchstaben, Ziffern, Leerzeichen und "
                         ". : + / ( ) _ -, am Anfang kein -")
    if name.lower() in {v.lower() for v in vorhandene}:
        raise ValueError(f"Ein Modell „{name}“ gibt es schon")
    for z in zeilen[zeilen.index(next(z for z in zeilen if z.strip())) + 1:]:
        if z.strip() and z[0] in " \t":
            raise ValueError(f"Zeile ist eingerückt (würde als Fortsetzung der Zeile davor gelesen): {z.strip()[:60]}")
        if z.strip() and not z.lstrip().startswith(("#", ";")) and not _ZEILE.match(z.strip()):
            raise ValueError(f"Zeile nicht im Format „schlüssel = wert“: {z.strip()[:60]}")
    if not any(re.match(r"^(hf|model)\s*=", z.strip()) for z in zeilen):
        raise ValueError("Es fehlt hf = … oder model = …")
    return name


SICHERUNGEN = 10  # so viele models.ini.bak-* bleiben liegen


def sicherung(ini):
    """Sicherung neben der models.ini schreiben; ältere als die zehn neuesten löschen."""
    import datetime
    import shutil
    bak = ini.with_name(f"{ini.name}.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}")
    i = 2
    while bak.exists():
        bak, i = ini.with_name(f"{ini.name}.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}-{i}"), i + 1
    shutil.copy2(ini, bak)
    eigene = re.compile(re.escape(ini.name) + r"\.bak-\d{8}-\d{6}(-\d+)?$")  # nur von BearMetal angelegte
    alle = sorted((p for p in ini.parent.glob(f"{ini.name}.bak-*") if eigene.match(p.name)), key=lambda p: p.name)
    for alt in alle[:-SICHERUNGEN]:
        if alt != bak:
            alt.unlink(missing_ok=True)
    return bak


_KOPF = re.compile(r"^\[(.*)\]\s*$")


def werte_setzen(text: str, name: str, werte: dict) -> str:
    """Schlüssel im Abschnitt [name] ändern (vorhandene Zeile ersetzen) oder nach der letzten Einstellung ergänzen;
    alles andere bleibt byte-gleich."""
    if name == "*":
        raise ValueError("Die globalen Einstellungen [*] ändert BearMetal nicht")
    z = text.splitlines(keepends=True)
    kopf = [i for i, x in enumerate(z) if _KOPF.match(x.rstrip("\r\n"))]
    start = next((i for i in kopf if _KOPF.match(z[i].rstrip("\r\n")).group(1) == name), None)
    if start is None:
        raise ValueError(f"[{name}] steht nicht in der models.ini")
    ende = next((i for i in kopf if i > start), len(z))
    nl = "\r\n" if "\r\n" in text else "\n"
    rest = dict(werte)
    for i in range(start + 1, ende):
        m = re.match(r"^\s*([^#;=\s][^=]*?)\s*=", z[i])
        if m and m.group(1) in rest:
            z[i] = f"{m.group(1)} = {rest.pop(m.group(1))}{nl}"
    letzte = max((i for i in range(start, ende) if z[i].strip() and not z[i].lstrip().startswith(("#", ";"))),
                 default=start)
    if not z[letzte].endswith(("\n", "\r")):
        z[letzte] += nl
    z[letzte + 1:letzte + 1] = [f"{k} = {v}{nl}" for k, v in rest.items()]
    return "".join(z)


def schreiben(ini, daten: bytes):
    """models.ini ersetzen, ohne sie je halb geschrieben stehen zu lassen: temporäre Datei daneben, dann os.replace.
    Rechte und Eigentümer der alten Datei bleiben (der llama-Container und der Host-Benutzer lesen sie)."""
    import pathlib
    ini = pathlib.Path(ini)
    tmp = ini.with_name(f".{ini.name}.tmp-{os.getpid()}")
    try:
        tmp.write_bytes(daten)
        try:
            st = ini.stat()
            os.chmod(tmp, st.st_mode & 0o7777)
            if hasattr(os, "chown"):
                os.chown(tmp, st.st_uid, st.st_gid)
        except OSError:
            pass
        os.replace(tmp, ini)
    finally:
        tmp.unlink(missing_ok=True)


def zurueckspielen(ini, bak):
    """Sicherung zurückschreiben, aber nur, wenn sich die models.ini wirklich geändert hat."""
    if ini.read_bytes() != bak.read_bytes():
        schreiben(ini, bak.read_bytes())


def anhaengen(ini, text: str, bak=None):
    """Abschnitt anhängen; ohne bak wird vorher eine Sicherung geschrieben. Gibt den Pfad der Sicherung zurück."""
    bak = bak or sicherung(ini)
    alt = ini.read_bytes()
    nl = b"\r\n" if b"\r\n" in alt else b"\n"
    trenner = b"" if alt.endswith(nl * 2) or not alt else (nl if alt.endswith(nl) else nl * 2)
    schreiben(ini, alt + trenner + text.strip("\n").replace("\n", nl.decode()).encode("utf-8") + nl)
    return bak


def _ini_pfad(container):
    return modellinfo.presets(container)[2]


def _compose_args(container):
    """Compose-Projekt einmal vorab auflösen: scheitert das, bleibt die models.ini unberührt."""
    import argparse
    from .common import resolve_compose
    args = argparse.Namespace(container=container, compose_dir=None, compose_file=None)
    resolve_compose(args)
    return args


def _neu_starten(args):
    from .common import compose
    compose(args, None, "up", "-d", "--force-recreate")


def _live(port):
    from . import jobs
    jobs._live = (0.0, [])
    jobs.CONFIG["llama_port"] = port
    return jobs.live_models()


def _warte_auf(name, port) -> bool:
    import time
    ende = time.time() + WARTEN_S
    while True:
        if name in _live(port):
            return True
        if time.time() >= ende:
            return False
        time.sleep(3)


def _vorladen(name, port):
    import json
    import urllib.request
    body = json.dumps({"model": name, "max_tokens": 1, "messages": [{"role": "user", "content": "Hallo"}]}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", body,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3600) as r:
        r.read()


def umstellen(ini, werte: dict, cargs, port, laden=None) -> bool:
    """Werte je Eintrag setzen ({Name: {Schlüssel: Wert}}), llama neu starten und warten, bis alle Einträge wieder da sind;
    mit laden= das Modell zur Probe laden. Klappt etwas nicht, kommt die Sicherung zurück (False)."""
    from .korrektheit import load_presets
    alt = load_presets(ini)
    bak, ok, gestartet = None, False, False
    try:
        text = ini.read_bytes().decode("utf-8")
        for name, w in werte.items():
            text = werte_setzen(text, name, w)
        bak = sicherung(ini)
        schreiben(ini, text.encode("utf-8"))
        for name, w in werte.items():
            print(f"[{name}]: " + ", ".join(f"{k} = {v}" for k, v in w.items()) + f" (Sicherung {bak.name})", flush=True)
        neu = load_presets(ini)
        if set(neu) != set(alt) or any(neu[k] != v for k, v in alt.items() if k not in werte) \
                or any(neu[n].get(k) != v for n, w in werte.items() for k, v in w.items()):
            raise ValueError("Die models.ini liest sich nach dem Ändern anders als erwartet")
        gestartet = True
        _neu_starten(cargs)
        fehlt = [n for n in werte if not _warte_auf(n, port)]
        if fehlt:
            print(f"{', '.join(fehlt)} erscheint nach {WARTEN_S} s nicht in /v1/models.", flush=True)
        elif laden:
            print(f"Lade {laden} zur Probe …", flush=True)
            _vorladen(laden, port)
        ok = not fehlt
    except BaseException as e:
        print(f"Ändern fehlgeschlagen: {type(e).__name__}: {e}", flush=True)
        ok = False
    finally:
        if not ok and bak is not None:
            stopp_ignorieren()
            print("Sicherung wird zurückgespielt.", flush=True)
            zurueckspielen(ini, bak)
            try:
                if gestartet:  # vorher lief llama noch mit der alten models.ini
                    _neu_starten(cargs)
            except BaseException as e:
                print(f"llama konnte nicht neu gestartet werden ({e}); Container von Hand starten.", flush=True)
    return ok


def anpassen_main(argv=None):
    """Befehl `anpassen`: Werte im Abschnitt eines Modells setzen (Vorschläge der Modellseite), mit Sicherung,
    llama-Neustart und Rücksicherung, wenn das Modell danach nicht mehr erscheint."""
    import argparse
    import sys
    from . import jobs
    from .korrektheit import load_presets
    ap = argparse.ArgumentParser(prog="bearmetal.py anpassen", description="Werte in der models.ini setzen")
    ap.add_argument("--model", required=True)
    ap.add_argument("--setzen", action="append", default=[], help="schlüssel=wert, mehrfach")
    ap.add_argument("--container", default=jobs.CONFIG["container"])
    ap.add_argument("--port", type=int, default=jobs.CONFIG["llama_port"])
    a = ap.parse_args(argv)
    werte = {}
    for s in a.setzen:
        k, _, v = s.partition("=")
        if not k.strip() or not v.strip() or any(c in s for c in "\r\n[]"):
            print(f"Ungültig: {s}", flush=True)
            sys.exit(1)
        werte[k.strip()] = v.strip()
    bench_lock()
    ini = _ini_pfad(a.container)
    try:
        if not werte or a.model not in load_presets(ini):
            raise ValueError("Nichts zu setzen" if not werte else f"[{a.model}] steht nicht in der models.ini")
        werte_setzen(ini.read_bytes().decode("utf-8"), a.model, werte)
        cargs = _compose_args(a.container)
    except (ValueError, SystemExit) as e:
        print(f"Abgebrochen, models.ini unverändert: {e}", flush=True)
        sys.exit(1)
    if not umstellen(ini, {a.model: werte}, cargs, a.port):
        sys.exit(1)
    print("Übernommen. Zum Prüfen einen kurzen Lauf starten (Parcours und Aufgaben „schnell“).", flush=True)


def main(argv=None):
    import argparse
    import pathlib
    import sys
    from . import jobs
    ap = argparse.ArgumentParser(prog="bearmetal.py import", description="Abschnitt an die models.ini anhängen")
    ap.add_argument("--datei", required=True, help="Entwurf mit genau einem Abschnitt")
    ap.add_argument("--vorladen", action="store_true", help="Modell danach einmal laden (lädt die Datei herunter)")
    ap.add_argument("--container", default=jobs.CONFIG["container"])
    ap.add_argument("--port", type=int, default=jobs.CONFIG["llama_port"])
    a = ap.parse_args(argv)
    bench_lock()
    text = pathlib.Path(a.datei).read_text(encoding="utf-8")
    ini = _ini_pfad(a.container)
    from .korrektheit import load_presets
    alt = load_presets(ini)
    try:
        name = pruefen(text, list(alt))
        cargs = _compose_args(a.container)
    except (ValueError, SystemExit) as e:  # vor dem Schreiben: models.ini bleibt unberührt
        print(f"Abgebrochen, models.ini unverändert: {e}", flush=True)
        sys.exit(1)
    bak, ok, gestartet = None, False, False
    try:
        bak = sicherung(ini)  # zuerst: scheitert das Schreiben, gibt es etwas zum Zurückspielen
        anhaengen(ini, text, bak)
        print(f"{name}: an {ini} angehängt, Sicherung {bak.name}", flush=True)
        neu = load_presets(ini)
        if set(neu) != set(alt) | {name} or any(neu[k] != v for k, v in alt.items()):
            raise ValueError("Die models.ini liest sich nach dem Anhängen anders als erwartet")
        gestartet = True
        _neu_starten(cargs)
        ok = _warte_auf(name, a.port)
        if not ok:
            print(f"{name} erscheint nach {WARTEN_S} s nicht in /v1/models.", flush=True)
    except BaseException as e:  # auch Stopp (SIGINT) und sys.exit aus compose: nichts Halbes stehen lassen
        print(f"Import fehlgeschlagen: {type(e).__name__}: {e}", flush=True)
        ok = False
    finally:
        if not ok and bak is not None:
            stopp_ignorieren()
            print("Sicherung wird zurückgespielt (Änderungen an der models.ini seit dem Anhängen gehen verloren).",
                  flush=True)
            zurueckspielen(ini, bak)
            try:
                if gestartet:
                    _neu_starten(cargs)
            except BaseException as e:
                print(f"llama konnte nicht neu gestartet werden ({type(e).__name__}: {e}). models.ini ist "
                      "zurückgesetzt; Container von Hand starten.", flush=True)
    if not ok:
        sys.exit(1)
    print(f"{name} ist in /v1/models.", flush=True)
    if a.vorladen:
        print("Vorladen (beim ersten Mal wird die Datei heruntergeladen) …", flush=True)
        try:
            _vorladen(name, a.port)
            print("Geladen.", flush=True)
        except Exception as e:  # Eintrag bleibt; Laden kann der erste Test nachholen
            print(f"Vorladen fehlgeschlagen: {e}", flush=True)
            sys.exit(1)
    print("Assistent: /lauf#assistent", flush=True)
