"""Modelle von Hugging Face finden und als Abschnitt in die models.ini übernehmen.

Lesend: Suche nach GGUF-Repos, Quantisierungen mit Größe und „passt in 32 GB“, vorgeschlagener Eintrag.
Schreibend (Befehl `import`, läuft als Job in der Warteschlange): Sicherung, Abschnitt anhängen, llama neu starten,
prüfen, ob das Modell erscheint, sonst Sicherung zurück.
"""
import math
import re
import urllib.error
import urllib.parse

from . import modellinfo

HF = modellinfo.HF
BEKANNT = ("unsloth", "bartowski", "ggml-org", "lmstudio-community")
VRAM_GIB, KONTEXT_RESERVE_GIB = 32, 4
STANDARD = ["UD-Q4_K_XL", "Q4_K_M", "Q4_K_L", "Q4_K_S"]
_TEIL = re.compile(r"-\d{5}-of-\d{5}$")
_QUANT = re.compile(r"(?:^|[-_.])((?:UD-)?(?:I?Q\d[\w]*?|F16|BF16|F32|MXFP4(?:_MOE)?|NVFP4))$", re.I)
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
    return m.group(1).upper().replace("UD-", "UD-") if m else None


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
    return str(int(x)) if ganz else (f"{x:.2f}".rstrip("0").rstrip(".") if x % 1 else f"{x:.1f}")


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
    namen = [m.group(1).strip() for z in zeilen if (m := _ABSCHNITT.match(z.strip()))]
    if len(namen) != 1 or not _ABSCHNITT.match(next(z for z in zeilen if z.strip()).strip()):
        raise ValueError("Der Eintrag muss genau einen Abschnitt [Name] haben, ganz oben")
    name = namen[0]
    if not name or name == "*" or len(name) > 80:
        raise ValueError("Ungültiger Name")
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


def anhaengen(ini, text: str):
    """Sicherung neben der Datei schreiben und den Abschnitt anhängen; gibt den Pfad der Sicherung zurück."""
    import datetime
    import shutil
    bak = ini.with_name(f"{ini.name}.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(ini, bak)
    alt = ini.read_bytes()
    nl = b"\r\n" if b"\r\n" in alt else b"\n"
    trenner = b"" if alt.endswith(nl * 2) or not alt else (nl if alt.endswith(nl) else nl * 2)
    ini.write_bytes(alt + trenner + text.strip("\n").replace("\n", nl.decode()).encode("utf-8") + nl)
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
    bak, ok = None, False
    try:
        bak = anhaengen(ini, text)
        print(f"{name}: an {ini} angehängt, Sicherung {bak.name}", flush=True)
        neu = load_presets(ini)
        if set(neu) != set(alt) | {name} or any(neu[k] != v for k, v in alt.items()):
            raise ValueError("Die models.ini liest sich nach dem Anhängen anders als erwartet")
        _neu_starten(cargs)
        ok = _warte_auf(name, a.port)
        if not ok:
            print(f"{name} erscheint nach {WARTEN_S} s nicht in /v1/models.", flush=True)
    except BaseException as e:  # auch Stopp (SIGINT) und sys.exit aus compose: nichts Halbes stehen lassen
        print(f"Import fehlgeschlagen: {type(e).__name__}: {e}", flush=True)
        ok = False
    finally:
        if not ok and bak is not None:
            print("Sicherung wird zurückgespielt (Änderungen an der models.ini seit dem Anhängen gehen verloren).",
                  flush=True)
            ini.write_bytes(bak.read_bytes())
            try:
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
