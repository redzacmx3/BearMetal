"""Modell-Info und Vorschläge für die models.ini.

Stufe 1, Info: aus dem Kopf der GGUF-Datei (ohne Internet) Architektur, Größe, trainierte Kontextlänge,
Experten und ob das Chat-Template Reasoning kennt; von Hugging Face die Modellkarte, die Dateien des Repos
(z. B. MTP- oder mmproj-Datei), die Lizenz und die Sampling-Werte aus generation_config.json des Basismodells
und aus der Modellkarte. Alles wird im Datenordner zwischengespeichert (modellinfo/) und nur auf Wunsch neu
geholt.

Stufe 2, Vorschläge: feste, nachvollziehbare Regeln, die Preset, Modell-Info und eigene Messungen vergleichen
(Sampling, Kontextlänge, KV-Cache laut Korrektheit, Token-Grenze, MTP, eigener Eintrag). Jeder Vorschlag nennt
Grund und Quelle und eine Zeile zum Kopieren. BearMetal ändert die models.ini nie selbst.

Welches Hugging-Face-Repo zu einem Modell gehört: bei hf= und bei Modellen aus dem HF-Cache steht es im Namen,
bei model= wird es aus dem GGUF-Kopf (Basismodell) und dem Ordnernamen gesucht. Eine falsche Zuordnung lässt sich
in modellinfo/zuordnung.json korrigieren: {"Modellname": "org/repo"}.

Zum Testen ohne Docker: BEARMETAL_MODELS_INI (Pfad der models.ini), BEARMETAL_MODELS_MAP („/models=/pfad“) und
BEARMETAL_LLAMA_CACHE (HF-Cache im Container, Standard /models/hf_cache).
"""
import json
import os
import pathlib
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request

from . import korrektheit as K
from .common import DATA, RESULTS

CACHE = DATA / "modellinfo"
ZUORDNUNG = CACHE / "zuordnung.json"
HF = "https://huggingface.co"
UA = {"User-Agent": "BearMetal-Modellinfo"}
TIMEOUT = 8
# llama.cpp-Standardwerte, wenn weder Preset noch [*] etwas setzen
LLAMA_STANDARD = {"temp": 0.8, "top-p": 0.95, "top-k": 40, "min-p": 0.05, "repeat-penalty": 1.0, "presence-penalty": 0.0}
# Name in generation_config.json bzw. Modellkarte -> Schlüssel in der models.ini
SAMPLING = {"temperature": "temp", "top_p": "top-p", "top_k": "top-k", "min_p": "min-p",
            "repetition_penalty": "repeat-penalty", "presence_penalty": "presence-penalty"}


# ---------- models.ini und Dateien ----------

class _Lokal:
    """Ersatz für ContainerInfo beim Testen ohne Docker."""

    def __init__(self):
        self.env = {"LLAMA_CACHE": os.environ.get("BEARMETAL_LLAMA_CACHE", "/models/hf_cache")}
        a, _, b = os.environ.get("BEARMETAL_MODELS_MAP", "/models=/models").partition("=")
        self.mounts = [(b, a)]

    to_host = K.ContainerInfo.to_host
    to_container = K.ContainerInfo.to_container

    def preset_file(self):
        return pathlib.Path(os.environ["BEARMETAL_MODELS_INI"])


_info = {}


def container_info(container="llamav2"):
    if os.environ.get("BEARMETAL_MODELS_INI"):
        return _Lokal()
    if container not in _info or time.time() - _info[container][0] > 60:
        _info[container] = (time.time(), K.ContainerInfo(container))
    return _info[container][1]


def presets(container="llamav2"):
    """(Presets, globale Einstellungen [*], Pfad der models.ini)."""
    info = container_info(container)
    f = info.preset_file()
    return K.load_presets(f), K.load_presets_base(f), f


def preset_von(model, container="llamav2"):
    """(Preset, eigener Eintrag?) – Modelle aus dem HF-Cache haben keinen Eintrag, nur [*] und hf=."""
    p, base, _ = presets(container)
    if model in p:
        return p[model], True
    return K.preset_fuer(model, p, base), False


def modelldatei(preset, container="llamav2"):
    info = container_info(container)
    datei = info.to_host(K.resolve_model(preset, info))
    if not datei.exists() and not datei.parent.is_dir():
        raise K.nicht_sichtbar(datei.parent)
    return datei


# ---------- GGUF-Kopf ----------

_GROESSE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_FORMAT = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def gguf_kopf(pfad: pathlib.Path) -> dict:
    """Schlüssel-Wert-Paare aus dem Kopf einer GGUF-Datei (Version 2/3). Listen werden übersprungen, nur ihre
    Länge bleibt; Texte über 2000 Zeichen werden gekürzt (das Chat-Template bleibt vollständig)."""
    out = {}
    with open(pfad, "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("keine GGUF-Datei")
        version, = struct.unpack("<I", f.read(4))
        if version < 2:
            raise ValueError(f"GGUF-Version {version} wird nicht unterstützt")
        _, n = struct.unpack("<QQ", f.read(16))

        def text():
            ln, = struct.unpack("<Q", f.read(8))
            return f.read(ln).decode("utf-8", "replace")

        def wert(t):
            if t == 8:
                return text()
            if t == 9:
                et, cnt = struct.unpack("<IQ", f.read(12))
                if et == 8:
                    for _ in range(cnt):
                        ln, = struct.unpack("<Q", f.read(8))
                        f.seek(ln, 1)
                else:
                    f.seek(_GROESSE[et] * cnt, 1)
                return {"liste": cnt}
            return struct.unpack(_FORMAT[t], f.read(_GROESSE[t]))[0]

        for _ in range(n):
            k = text()
            t, = struct.unpack("<I", f.read(4))
            v = wert(t)
            if isinstance(v, str) and len(v) > 2000 and k != "tokenizer.chat_template":
                v = v[:2000]
            out[k] = v
    return out


def gguf_info(pfad: pathlib.Path) -> dict:
    kv = gguf_kopf(pfad)
    arch = kv.get("general.architecture", "")

    def a(k):
        return kv.get(f"{arch}.{k}")
    tpl = kv.get("tokenizer.chat_template") or ""
    quant = re.search(r"(UD-)?(I?Q\d[\w]*|F16|BF16|F32)", pfad.name, re.I)
    teile = sorted(pfad.parent.glob(re.sub(r"-00001-of-(\d+)", r"-*-of-\1", pfad.name))) or [pfad]
    return {
        "datei": pfad.name, "groesse_gb": round(sum(p.stat().st_size for p in teile) / 1e9, 1),
        "architektur": arch, "name": kv.get("general.name"), "groesse": kv.get("general.size_label"),
        "quant": quant.group(0) if quant else None,
        "kontext_trainiert": a("context_length"), "schichten": a("block_count"),
        "experten": a("expert_count"), "experten_aktiv": a("expert_used_count"),
        "kv_koepfe": a("attention.head_count_kv"), "koepfe": a("attention.head_count"),
        "reasoning": bool(re.search(r"think|reasoning", tpl, re.I)),
        "lizenz": kv.get("general.license"),
        "basismodell": kv.get("general.base_model.0.repo_url") or kv.get("general.base_model.0.organization"),
    }


# ---------- Hugging Face ----------

def _hole(url, als_json=True):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        data = r.read(2_000_000)
    return json.loads(data) if als_json else data.decode("utf-8", "replace")


_QUANT = re.compile(r"(UD-)?(I?Q\d\w*|F16|BF16|F32|MXFP4\w*|NVFP4)", re.I)


def _repo_aus_url(u):
    m = re.match(r"https?://huggingface\.co/([\w.-]+/[\w.-]+)", u or "")
    return m.group(1) if m else None


def _ordner_im_repo(preset) -> str:
    """Ordner, der wie das Repo heißt; Unterordner nach Quantisierung (…/Qwen4-35B-A3B-GGUF/UD-Q4_K_M/datei.gguf, auch
    UD-Q4_K_M-20261228) werden übersprungen."""
    def zwischen(name):
        ohne = re.sub(r"-\d{8}(-\d+)?$", "", name)
        return not name or _QUANT.fullmatch(ohne) or ohne == "fassung" != name
    return next((o.name for o in pathlib.PurePosixPath(preset["model"]).parents if not zwischen(o.name)), "")


def repos_fuer(model, preset) -> list:
    """Alle Repos, die zum Modell passen können, das wahrscheinlichste zuerst. „UD“ im Dateinamen steht für Unsloth. Netzfehler gehen an
    den Aufrufer."""
    try:
        eigene = json.loads(ZUORDNUNG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        eigene = {}
    if model in eigene:
        return [eigene[model]]
    if preset.get("hf"):
        return [preset["hf"].split(":")[0]]
    if "model" not in preset:
        return []
    ordner = _ordner_im_repo(preset)
    treffer = _hole(f"{HF}/api/models?search={urllib.parse.quote(ordner)}&limit=20")
    ids = [t["id"] for t in treffer if t["id"].split("/")[-1].lower() == ordner.lower()]
    ud = re.search(r"\bUD-", preset["model"])
    return sorted(ids, key=lambda i: (not (ud and i.startswith("unsloth/")),
                                      i.split("/")[0] not in ("unsloth", "bartowski", "ggml-org"), i))


def repo_fuer(model, preset, gguf):
    """(GGUF-Repo, Basismodell-Repo, Herkunft der Zuordnung)."""
    basis = _repo_aus_url((gguf or {}).get("basismodell"))
    try:
        repo = next(iter(repos_fuer(model, preset)), None)
    except (OSError, ValueError, urllib.error.URLError):
        repo = None
    if preset.get("hf") and repo == preset["hf"].split(":")[0]:
        return repo, basis, "hf= in der models.ini"
    if "model" not in preset:
        return repo, basis, "zuordnung.json" if repo else "unbekannt"
    try:
        if model in json.loads(ZUORDNUNG.read_text(encoding="utf-8")):
            return repo, basis, "zuordnung.json"
    except (OSError, ValueError):
        pass
    ordner = _ordner_im_repo(preset)
    return repo, basis, f"Suche nach Ordner {ordner}" if repo else f"kein Repo zum Ordner {ordner} gefunden"


def drafter(dateien, doku=None) -> dict:
    """Zeilen für die models.ini, wenn es zum Modell einen Drafter für Speculative Decoding gibt; sonst None. Was die
    Unsloth-Anleitung nennt (doku_optionen), geht der Dateiliste vor. llama.cpp lädt die Datei bei „hf = …“ selbst."""
    if (doku or {}).get("spec-type"):
        return {k: doku[k] for k in ("spec-type", "spec-draft-n-max") if k in doku}
    namen = [d.lower().rsplit("/", 1)[-1] for d in dateien or [] if d.lower().endswith(".gguf")]
    if any(n.startswith("dspark") for n in namen):
        return {"spec-type": "draft-dspark", "spec-draft-n-max": "2"}
    if any(n.startswith("dflash") for n in namen):
        return {"spec-type": "draft-dflash2", "spec-draft-n-max": "7"}
    if any(n.startswith("mtp") for n in namen):
        return {"spec-type": "draft-mtp", "spec-draft-n-max": "2"}
    return None


def drafter_fuer(model) -> dict:
    """Drafter laut zuletzt gespeicherter Modellinfo."""
    hf = (gespeichert(model) or {}).get("hf") or {}
    return drafter(hf.get("dateien"), hf.get("doku_optionen"))


# ---------- Unsloth-Doku ----------

DOKU = "https://unsloth.ai/docs/models/"
# Nur Optionen, die das Verhalten oder Tempo des Modells betreffen; Pfade, Ports und Aliasse nie
DOKU_OPTIONEN = {"spec-type": "spec-type", "spec-draft-n-max": "spec-draft-n-max", "load-mode": "load-mode",
                 "lazy-mode": "lazy-mode", "override-tensor": "override-tensor", "ot": "override-tensor",
                 "reasoning-effort": "reasoning-effort"}


def doku_link(karte: str) -> str:
    """Unsloth-Anleitung, auf die die Modellkarte am häufigsten verweist (ohne Unterseiten zum Training)."""
    links = [u.rstrip("/.") for u in re.findall(r"https://unsloth\.ai/docs/models/[A-Za-z0-9._/-]+", karte or "")]
    links = [u for u in links if u != DOKU.rstrip("/") and not re.search(r"train|fine-tun", u.rsplit("/", 1)[-1])
             and "/.." not in u]
    return max(dict.fromkeys(links), key=links.count) if links else None


def doku_optionen(text: str) -> dict:
    """llama.cpp-Optionen aus den Befehlen der Anleitung (erste Nennung zählt)."""
    aus = {}
    for block in re.findall(r"```[^\n]*\n(.*?)```", text or "", re.S):
        for befehl in re.sub(r"\\\s*\n", " ", block).splitlines():
            if not re.search(r"llama-(cli|server)\b", befehl):
                continue
            for k, v in re.findall(r"(?<!\S)--?([a-z][a-z-]*)[ =]([A-Za-z0-9._=,*|-]+)", befehl):
                if k in DOKU_OPTIONEN and not v.startswith("-"):
                    aus.setdefault(DOKU_OPTIONEN[k], v)
    return aus


# Was kein plausibler Sampling-Wert ist (z. B. „Top-P 66,3 %“ aus einer Genauigkeitstabelle), zählt nicht
SAMPLING_BEREICH = {"temperature": (0, 2), "top_p": (0, 1), "min_p": (0, 1), "top_k": (0, 1000),
                    "presence_penalty": (-2, 2), "repetition_penalty": (0.5, 2)}


def _sampling_name(name: str) -> str:
    """„Top-P“, „top p“ und „TopP“ → top_p."""
    k = re.sub(r"[ -]", "_", name.lower())
    k = re.sub(r"^(top|min)([pk])$", r"\1_\2", k)
    return re.sub(r"^(presence|repetition)penalty$", r"\1_penalty", k)


def _sampling_aus_text(text):
    """Sampling-Angaben aus einer Modellkarte: erste Angabe je Wert und alle verschiedenen Werte."""
    funde = {}
    for m in re.finditer(r"(temperature|top[_ -]?p|top[_ -]?k|min[_ -]?p|presence[_ -]?penalty|repetition[_ -]?penalty)"
                         r"[`*\"']*\s*(?:=|:|of|to)\s*[`*\"']*\s*([0-9]+(?:\.[0-9]+)?)", text, re.I):
        k = _sampling_name(m.group(1))
        funde.setdefault(k, []).append(float(m.group(2)))
    # Tabellen: | Szenario | Temperature | Top_p | … | mit einer Zeile je Einsatz
    kopf, tabelle = None, {}
    for zeile in text.splitlines():
        zellen = [z.strip().strip("`*") for z in zeile.strip().strip("|").split("|")] if "|" in zeile else None
        if not zellen:
            kopf = None
            continue
        namen = [_sampling_name(z) for z in zellen]
        zahlen = [m.group(0) for z in zellen[1:] if (m := re.match(r"-?[0-9]+(?:\.[0-9]+)?(?=\s*(?:\(|$))", z))]
        if namen[0] in SAMPLING and zahlen:  # eine Zeile je Wert, Spalten sind die Modi
            tabelle.setdefault(namen[0], []).extend(float(z) for z in zahlen)
            continue
        if any(n in SAMPLING for n in namen):
            kopf = namen
        elif kopf and not all(re.fullmatch(r":?-+:?", z) for z in zellen if z):
            for n, z in zip(kopf, zellen):
                if n in SAMPLING and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", z):
                    funde.setdefault(n, []).append(float(z))
    alle = {k: tabelle.get(k, []) + funde.get(k, []) for k in [*funde, *(t for t in tabelle if t not in funde)]}
    alle = {k: [x for x in v if SAMPLING_BEREICH[k][0] <= x <= SAMPLING_BEREICH[k][1]] for k, v in alle.items()}
    return {k: {"erste": v[0], "alle": sorted(set(v))} for k, v in alle.items() if v}


def hf_info(repo, basis):
    out, fehler = {"repo": repo, "basis": basis}, []
    if repo:
        try:
            api = _hole(f"{HF}/api/models/{repo}")
            out["dateien"] = [s["rfilename"] for s in api.get("siblings", [])]
            card = api.get("cardData") or {}
            out["lizenz"] = card.get("license")
            b = card.get("base_model")
            # Die Karte des GGUF-Repos nennt das feinabgestimmte Modell; der GGUF-Kopf oft das vortrainierte „-Base“
            out["basis"] = (b[0] if isinstance(b, list) and b else b if isinstance(b, str) else None) or out["basis"]
            out["downloads"] = api.get("downloads")
            out["tags"] = [t for t in api.get("tags", []) if not t.startswith(("region:", "license:", "arxiv:"))][:12]
        except (OSError, ValueError, urllib.error.URLError) as e:
            fehler.append(f"Repo {repo}: {e}")
        try:
            karte = _hole(f"{HF}/{repo}/raw/main/README.md", False)
            out["karte_sampling"] = _sampling_aus_text(karte)
            out["doku_quelle"] = doku_link(karte) if repo.lower().startswith("unsloth/") else None
        except (OSError, urllib.error.URLError) as e:
            fehler.append(f"Modellkarte {repo}: {e}")
    if out.get("doku_quelle"):
        try:
            doku = _hole(out["doku_quelle"] + ".md", False)
            out["doku_optionen"] = doku_optionen(doku)
            out["doku_sampling"] = _sampling_aus_text(doku)
        except (OSError, urllib.error.URLError) as e:
            fehler.append(f"Unsloth-Anleitung {out['doku_quelle']}: {e}")
    basis = out.get("basis")
    if basis:
        try:
            gc = _hole(f"{HF}/{basis}/raw/main/generation_config.json")
            out["generation_config"] = {k: gc[k] for k in SAMPLING if k in gc}
        except (OSError, ValueError, urllib.error.URLError) as e:
            fehler.append(f"generation_config.json von {basis}: {e}")
        if "karte_sampling" not in out or not out["karte_sampling"]:
            try:
                out["karte_sampling"] = _sampling_aus_text(_hole(f"{HF}/{basis}/raw/main/README.md", False))
                out["karte_quelle"] = basis
            except (OSError, urllib.error.URLError) as e:
                fehler.append(f"Modellkarte {basis}: {e}")
    out["fehler"] = fehler
    return out


# ---------- Zwischenspeicher ----------

def _datei(model):
    return CACHE / (re.sub(r"[^A-Za-z0-9._-]+", "_", model) + ".json")


def gespeichert(model):
    try:
        return json.loads(_datei(model).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sammeln(model, container="llamav2") -> dict:
    """Info neu zusammentragen (GGUF-Kopf und Hugging Face) und speichern."""
    info = {"model": model, "zeit": time.strftime("%Y-%m-%d %H:%M"), "fehler": []}
    try:
        preset, eigen = preset_von(model, container)
    except Exception as e:  # noqa: BLE001  (Docker oder models.ini nicht lesbar)
        preset, eigen = None, False
        info["fehler"].append(f"models.ini: {e}")
    info["eigener_eintrag"] = eigen
    gguf = None
    if preset:
        try:
            gguf = gguf_info(modelldatei(preset, container))
        except Exception as e:  # noqa: BLE001
            info["fehler"].append(f"Modelldatei: {e}")
    info["gguf"] = gguf
    repo, basis, herkunft = repo_fuer(model, preset or {}, gguf)
    info["zuordnung"] = herkunft
    info["hf"] = hf_info(repo, basis)
    info["fehler"] += info["hf"].pop("fehler", [])
    CACHE.mkdir(parents=True, exist_ok=True)
    _datei(model).write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
    return info


# ---------- eigene Messungen ----------

STANDARD_GRENZE = 32768  # Token-Grenze der Tests ohne n-predict


# Schlüssel, die den VRAM-Bedarf ändern: nach einer übernommenen Änderung zählen nur neuere Parcours-Läufe
VRAM_SCHLUESSEL = ("ctx-size", "cache-type-k", "cache-type-v", "batch-size", "ubatch-size", "n-gpu-layers",
                   "parallel", "mmproj", "model", "hf", "spec-type", "spec-draft-n-max")


def _letzte_aenderung(model, schluessel=VRAM_SCHLUESSEL):
    """Zeitpunkt (epoch) des letzten fertigen Jobs „anpassen“, der für dieses Modell einen der Schlüssel setzte."""
    from . import jobs
    try:
        q = json.loads(jobs.QUEUE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    zeit = None
    for j in q.get("jobs", []):
        a = j.get("argv") or []
        if a[:1] != ["anpassen"] or j.get("status") != "fertig" or f"--model={model}" not in a:
            continue
        if any(x.startswith("--setzen=") and x[9:].split("=", 1)[0].strip() in schluessel for x in a):
            zeit = max(zeit or 0, j.get("ende") or 0)
    return zeit


def _messungen(model, grenze=STANDARD_GRENZE, aktuell_ctx=None):
    """Token-Abbrüche (nur Läufe mit der heutigen Grenze), KV-Genauigkeit (Korrektheit) und VRAM-Spitze."""
    m = {"abbrueche": 0, "laeufe": 0, "kv": {}, "vram_gb": None}
    for f in (RESULTS / "aufgaben").glob("*/results.json"):
        try:
            for r in json.loads(f.read_text(encoding="utf-8")):
                if r.get("model") == model and (_zahl(r.get("max_tokens")) or 0) >= grenze:
                    m["laeufe"] += int(float(r.get("n") or 0))
                    m["abbrueche"] += int(float(r.get("token_limit") or 0))
        except (OSError, ValueError):
            continue
    for kind in ("lachsfang", "schreiben"):
        for f in (RESULTS / kind).glob("*/results.json"):
            try:
                for r in json.loads(f.read_text(encoding="utf-8")):
                    if r.get("model") == model and (_zahl(r.get("max_tokens")) or 0) >= grenze:
                        m["laeufe"] += 1
                        m["abbrueche"] += r.get("finish") == "length"
            except (OSError, ValueError):
                continue
    for f in sorted((RESULTS / "korrektheit").glob("*/summary.json")):
        try:
            rows = [r for r in json.loads(f.read_text(encoding="utf-8")) if r.get("model") == model and "ppl" in r]
        except (OSError, ValueError):
            continue
        for b in {r["backend"] for r in rows}:
            p = {r["kv"]: r for r in rows if r["backend"] == b}
            if "preset" not in p or "f16" not in p or p["preset"].get("ctk") == "f16":
                continue
            if "kld" in p["preset"] and (p["f16"].get("kld_ref") or "kld" in p["f16"]):
                # Referenz ist Vulkan f16: auf Vulkan ist die KLD von preset der reine KV-Effekt
                if b == "vulkan":
                    m["kv"][b] = {"typ": p["preset"].get("ctk"), "kld": p["preset"]["kld"],
                                  "rauschen": p["preset"].get("rauschen")}
            elif p["f16"]["ppl"] <= 100:
                m["kv"][b] = {"typ": p["preset"].get("ctk"), "delta": (p["preset"]["ppl"] / p["f16"]["ppl"] - 1) * 100}
    # VRAM-Spitzen je Backend und Kontextgröße. Läufe vor einer anderen VRAM-relevanten Änderung zählen nicht.
    seit = _letzte_aenderung(model, tuple(k for k in VRAM_SCHLUESSEL if k != "ctx-size"))
    verlauf = _ctx_verlauf(model)
    m["vram"], m["vram_veraltet"], m["abbruch"] = {}, False, {}
    ok_zeit = {}
    for f in (RESULTS / "parcours").glob("*/summary.json"):
        try:
            zeit = f.stat().st_mtime
            if seit and zeit < seit:
                m["vram_veraltet"] = m["vram_veraltet"] or any(
                    s.get("model") == model for s in json.loads(f.read_text(encoding="utf-8")))
                continue
            for s in json.loads(f.read_text(encoding="utf-8")):
                if s.get("model") != model or not s.get("vram_peak_mib"):
                    continue
                c = _zahl(s.get("ctx")) or _ctx_zur_zeit(verlauf, zeit, aktuell_ctx)
                if s.get("errors"):  # Abbruch: keine VRAM-Spitze, aber merken (der neueste je Backend)
                    alt = m["abbruch"].get(s["backend"])
                    if c and (alt is None or alt["zeit"] < zeit):
                        m["abbruch"][s["backend"]] = {"ctx": int(c), "vram": s["vram_peak_mib"] / 1024, "zeit": zeit,
                                                      "fehler": s["errors"]}
                    continue
                if c:
                    ok_zeit[(s["backend"], int(c))] = max(ok_zeit.get((s["backend"], int(c)), 0), zeit)
                    pro = m["vram"].setdefault(s["backend"], {})
                    pro[int(c)] = max(pro.get(int(c), 0), s["vram_peak_mib"] / 1024)
        except (OSError, ValueError, TypeError):
            continue
    m["vram_gb"] = max((v for b in m["vram"].values() for v in b.values()), default=None)
    m["abbruch"] = {b: a for b, a in m["abbruch"].items() if ok_zeit.get((b, a["ctx"]), 0) < a["zeit"]}
    return m


def _ctx_verlauf(model):
    """[(ende, alt, neu)] der fertigen Jobs „anpassen“, die ctx-size setzten; alt aus der Sicherung des Jobs."""
    from . import jobs
    try:
        q = json.loads(jobs.QUEUE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    try:
        ini = presets(jobs.CONFIG["container"])[2]
        baks = sorted(ini.parent.glob(f"{ini.name}.bak-*"), key=lambda p: p.name)
    except Exception:  # noqa: BLE001
        baks = []
    out = []
    for j in q.get("jobs", []):
        a = j.get("argv") or []
        neu = next((_zahl(x.split("=", 2)[2]) for x in a if x.startswith("--setzen=ctx-size=")), None)
        if a[:1] != ["anpassen"] or j.get("status") != "fertig" or f"--model={model}" not in a or not neu:
            continue
        alt = None
        for b in baks:  # Sicherung, die dieser Job geschrieben hat: Name mit Zeit zwischen Start und Ende
            try:
                bz = time.mktime(time.strptime(b.name.split(".bak-", 1)[1][:15], "%Y%m%d-%H%M%S"))
            except ValueError:
                continue
            if (j.get("start") or 0) - 5 <= bz <= (j.get("ende") or 0) + 5:
                alt = _zahl((K.load_presets(b).get(model) or {}).get("ctx-size"))
                break
        out.append((j.get("ende") or 0, alt, neu))
    return sorted(out)


def _ctx_zur_zeit(verlauf, zeit, aktuell):
    """Kontextgröße, mit der zu diesem Zeitpunkt gemessen wurde (None, wenn unbekannt)."""
    vorher = [neu for ende, _, neu in verlauf if ende <= zeit]
    if vorher:
        return vorher[-1]
    danach = [alt for ende, alt, _ in verlauf if ende > zeit]
    return danach[0] if danach else aktuell


RESERVE_GB = 1.5  # so viel VRAM bleibt nach der Hochrechnung frei


def _hochrechnen(punkte, ziel):
    """VRAM in GB bei Kontext ziel aus {ctx: GB}; braucht zwei Kontextgrößen, sonst None."""
    if ziel in punkte:
        return punkte[ziel]
    if len(punkte) < 2:
        return None
    (c1, v1), (c2, v2) = sorted(punkte.items())[-2:]
    return v2 + max(0.0, (v2 - v1) / (c2 - c1)) * (ziel - c2)


def _vram_gesamt():
    try:
        from .common import find_amd_device, read_mib
        return read_mib(find_amd_device() / "mem_info_vram_total") / 1024
    except (Exception, SystemExit):  # noqa: BLE001  (find_amd_device beendet ohne GPU das Programm)
        return None


# ---------- Vorschläge ----------

def _zahl(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _gb(x):
    return f"{x:.1f}".replace(".", ",")


VOLL_GB = 1.0  # VRAM-Spitze so nah am Maximum: ein Abbruch kam vermutlich vom vollen Speicher


def _kontext_regel(ctx, train, vram, gesamt, abbruch=None, ubatch=None):
    """Kontext-Vorschläge aus den VRAM-Spitzen je Backend ({backend: {ctx: GB}}) und abgebrochenen Läufen."""
    if not ctx or not gesamt:
        return []
    voll = {b: a for b, a in (abbruch or {}).items() if a["ctx"] == ctx and a["vram"] >= gesamt - VOLL_GB}
    if voll:
        was = "; ".join(f"{b} {_gb(a['vram'])} GB, Fehler: {', '.join(f.split(':')[0] for f in a['fehler'])}"
                        for b, a in sorted(voll.items()))
        return [{"art": "kontext", "titel": "VRAM voll, Parcours abgebrochen",
                 "text": f"Mit {ctx} Tokens Kontext war der Speicher voll ({was}; die Karte hat {gesamt:.0f} GB). "
                         "Vermutlich ist llama-server abgestürzt. Weniger Kontext oder ein kleinerer KV-Cache "
                         "(cache-type-k/v = q8_0) schafft Luft; danach einen Parcours auf allen Backends laufen lassen.",
                 "zeilen": [f"ctx-size = {ctx // 2}"], "quelle": "Parcours"}]
    if not vram:
        return []
    grenze = gesamt - RESERVE_GB
    jetzt = {b: _hochrechnen(p, ctx) for b, p in vram.items()}
    gemessen = {b for b, p in vram.items() if ctx in p}
    # 1. Passt die jetzige Einstellung laut Hochrechnung auf einem Backend nicht?
    zu_gross = {b: v for b, v in jetzt.items() if b not in gemessen and v is not None and v > grenze}
    if zu_gross:
        kandidaten = sorted({c for p in vram.values() for c in p if c < ctx}, reverse=True)
        passt = next((c for c in kandidaten
                      if all(c in p or (_hochrechnen(p, c) or 0) <= grenze for p in vram.values())), None)
        was = ", ".join(f"{b} etwa {_gb(v)} GB" for b, v in sorted(zu_gross.items()))
        return [{"art": "kontext", "titel": "Kontext passt vermutlich nicht in den VRAM",
                 "text": f"Bei {ctx} Tokens brauchen laut Hochrechnung aus deinen Parcours-Läufen: {was}, die Karte hat "
                         f"{gesamt:.0f} GB. Die models.ini gilt für beide Backends; dort würde das Modell nicht laden."
                         + (f" Zuletzt passend gemessen: {passt}." if passt else ""),
                 "zeilen": [f"ctx-size = {passt}"] if passt else [], "quelle": "Parcours, hochgerechnet"}]
    # Gemessen und ohne Fehler, aber fast voll: der nächste lange Chat oder ein Bild kann llama abstürzen lassen
    knapp = {b: p[ctx] for b, p in vram.items() if ctx in p and p[ctx] > grenze}
    if knapp:
        was = ", ".join(f"{b} {_gb(v)} GB" for b, v in sorted(knapp.items()))
        kleiner = sorted({c for p in vram.values() for c in p if c < ctx}, reverse=True)
        passt = next((c for c in kleiner if all(p.get(c, _hochrechnen(p, c) or 0) <= grenze for p in vram.values())), None)
        if ubatch and ubatch > 1024:
            rat, zeilen = ("Eine kleinere Batch-Größe spart Speicher, oft ohne Tempo zu kosten.",
                           ["ubatch-size = 1024", "batch-size = 1024"])
        else:
            rat = f"Mit {passt} Tokens war genug frei." if passt else "Weniger Kontext schafft Luft."
            zeilen = [f"ctx-size = {passt or ctx // 2}"]
        return [{"art": "kontext", "titel": "VRAM fast voll",
                 "text": f"Der Parcours lief durch, belegte aber {was} von {_gb(gesamt)} GB. Weniger als {_gb(RESERVE_GB)} GB "
                         f"Reserve sind riskant. {rat} Danach neu messen.",
                 "zeilen": zeilen, "quelle": "Parcours"}]
    # 2. Fehlt eine Messung mit der jetzigen Einstellung?
    fehlt = sorted(set(vram) - gemessen)
    if fehlt:
        return [{"art": "messen", "titel": "Nach der Änderung erst messen",
                 "text": f"Mit {ctx} Tokens Kontext gibt es noch keinen Parcours auf {' und '.join(fehlt)}. Erst messen, "
                         "dann schlägt BearMetal wieder Werte vor.",
                 "zeilen": [], "quelle": "Parcours"}]
    # 3. Mehr Kontext möglich? Auf jedem Backend hochrechnen; mit nur einer Messung 4 GB Reserve verlangen.
    if not train or ctx >= train:
        return []
    neu = min(train, ctx * 2)
    teile = []
    for b, p in sorted(vram.items()):
        v = _hochrechnen(p, neu)
        if v is None:
            if gesamt - p[ctx] <= 4:
                return []
            teile.append(f"{b} jetzt {_gb(p[ctx])} GB, Zuwachs noch unbekannt")
        elif v > grenze:
            return []
        else:
            teile.append(f"{b} etwa {_gb(v)} GB")
    return [{"art": "kontext", "titel": "Mehr Kontext wäre möglich",
             "text": f"Eingestellt {ctx}, trainiert {train}. Bei {neu} Tokens hochgerechnet: {'; '.join(teile)} "
                     f"(von {gesamt:.0f} GB). Danach einen Parcours auf allen Backends laufen lassen.",
             "zeilen": [f"ctx-size = {neu}"], "quelle": "GGUF-Kopf, Parcours"}]


def vorschlaege(model, info, container="llamav2") -> list:
    """Liste von {"art", "titel", "text", "zeilen", "quelle"}; zeilen sind zum Kopieren in die models.ini."""
    out = []
    try:
        preset, eigen = preset_von(model, container)
    except Exception:  # noqa: BLE001
        return out
    if preset is None:
        return out
    hf = (info or {}).get("hf") or {}
    gguf = (info or {}).get("gguf") or {}

    # Sampling: generation_config.json des Basismodells vor der Modellkarte. Nennt die Karte mehrere Werte (z. B.
    # mit und ohne Thinking), gilt jeder davon als passend: ein Fast-Preset mit den Werten ohne Thinking ist richtig.
    empf, quelle, erlaubt = {}, {}, {}
    for k, v in (hf.get("karte_sampling") or {}).items():
        if k in SAMPLING:
            empf[SAMPLING[k]] = v["erste"]
            erlaubt[SAMPLING[k]] = set(v["alle"])
            quelle[SAMPLING[k]] = ("Modellkarte " + (hf.get("karte_quelle") or hf.get("repo") or "")
                                   + (f" (dort auch {', '.join(f'{x:g}' for x in v['alle'] if x != v['erste'])})"
                                      if len(v["alle"]) > 1 else ""))
    for k, v in (hf.get("doku_sampling") or {}).items():
        if k in SAMPLING:
            if SAMPLING[k] not in empf:
                empf[SAMPLING[k]] = v["erste"]
                quelle[SAMPLING[k]] = f"Unsloth-Anleitung {hf.get('doku_quelle')}"
            erlaubt.setdefault(SAMPLING[k], set()).update(v["alle"])
    for k, v in (hf.get("generation_config") or {}).items():
        if k in SAMPLING and _zahl(v) is not None:
            empf[SAMPLING[k]] = float(v)
            erlaubt.setdefault(SAMPLING[k], set()).add(float(v))
            quelle[SAMPLING[k]] = f"generation_config.json von {hf.get('basis')}"
    abw = []
    for k, soll in empf.items():
        ist = _zahl(preset.get(k, LLAMA_STANDARD.get(k)))
        if ist is None or all(abs(ist - x) > (0.5 if k == "top-k" else 0.011) for x in erlaubt[k] | {soll}):
            abw.append((k, ist, soll))
    if abw:
        out.append({"art": "sampling", "titel": "Sampling weicht von der Empfehlung ab",
                    "text": "; ".join(f"{k}: eingestellt {('–' if i is None else f'{i:g}')}, empfohlen {s:g}" for k, i, s in abw)
                    + ". Werte, die die Modellkarte für einen anderen Modus nennt (z. B. ohne Thinking), gelten als passend.",
                    "zeilen": [f"{k} = {s:g}" for k, _, s in abw],
                    "quelle": "; ".join(sorted({quelle[k] for k, _, _ in abw}))})

    # Kontextlänge
    ctx, train = _zahl(preset.get("ctx-size")), _zahl(gguf.get("kontext_trainiert"))
    npred = _zahl(preset.get("n-predict", preset.get("n_predict")))
    npred = npred if npred and npred > 0 else None  # -1: unbegrenzt, die Tests nehmen dann ihren Standard
    mess = _messungen(model, int(npred or STANDARD_GRENZE), int(ctx) if ctx else None)
    if ctx and train and ctx > train:
        out.append({"art": "kontext", "titel": "Kontext größer als trainiert",
                    "text": f"ctx-size {ctx:.0f} liegt über der trainierten Länge {train:.0f}. Ohne RoPE-Skalierung "
                            "wird das Modell jenseits davon unzuverlässig.",
                    "zeilen": [f"ctx-size = {train:.0f}"], "quelle": "GGUF-Kopf"})
    if not mess["vram"] and mess["vram_veraltet"]:
        out.append({"art": "messen", "titel": "Nach der Änderung erst messen",
                    "text": "Die Einstellungen wurden seit dem letzten Parcours geändert (etwa KV-Cache oder Batch), die "
                            "alte VRAM-Spitze gilt nicht mehr. Erst einen Parcours laufen lassen.",
                    "zeilen": [], "quelle": "Warteschlange, Parcours"})
    out += _kontext_regel(int(ctx) if ctx else None, int(train) if train else None, mess.get("vram") or {},
                          _vram_gesamt(), mess.get("abbruch"), int(_zahl(preset.get("ubatch-size")) or 0))

    # KV-Cache laut Korrektheit
    for b, kv in mess["kv"].items():
        if ("kld" in kv and kv["kld"] > K.kld_grenze(kv.get("rauschen"))) or kv.get("delta", 0) > 1.0:
            neu = "q8_0" if kv["typ"] == "q4_0" else "f16"
            rausch = (f" (Grundrauschen des Modells {kv['rauschen']:.4f})" if kv.get("rauschen") is not None else "")
            wert = (f"weichen die Token-Wahrscheinlichkeiten um KLD {kv['kld']:.4f} von f16 ab{rausch}. Ab etwa "
                    f"{K.kld_grenze(kv.get('rauschen')):.2f} gilt das als deutlich, mehr als eine Quantisierungsstufe" if "kld" in kv else
                    f"liegt die Perplexity {kv['delta']:+.2f} % über f16. Ab etwa 1 % ist der Verlust spürbar")
            out.append({"art": "kv", "titel": f"KV-Cache kostet Genauigkeit ({b})",
                        "text": f"Mit {kv['typ']} {wert}; mehr Genauigkeit kostet VRAM.",
                        "zeilen": [f"cache-type-k = {neu}", f"cache-type-v = {neu}"], "quelle": "Korrektheitstest"})

    # Token-Grenze
    if mess["abbrueche"] and mess["laeufe"] and mess["abbrueche"] / mess["laeufe"] >= 0.1:
        out.append({"art": "tokens", "titel": "Oft an der Token-Grenze abgebrochen",
                    "text": f"{mess['abbrueche']} von {mess['laeufe']} Aufgaben und Szenen endeten an der Token-Grenze "
                            + (f"(n-predict {npred:.0f})" if npred else f"({STANDARD_GRENZE}, Standard der Tests)")
                            + ". Entweder die Grenze erhöhen oder, bei Reasoning-Schleifen, weniger Reasoning einstellen.",
                    "zeilen": [f"n-predict = {int((npred or STANDARD_GRENZE) * 2)}"], "quelle": "eigene Läufe mit dieser Grenze"})

    # MTP und Bildeingabe
    dateien = [d.lower() for d in hf.get("dateien") or []]
    dr = drafter(hf.get("dateien"), hf.get("doku_optionen"))
    if dr and "spec-type" not in preset:
        name = {"draft-mtp": "MTP", "draft-dspark": "DSpark", "draft-dflash2": "DFlash"}.get(dr["spec-type"], dr["spec-type"])
        text = ("Speculative Decoding kann die Generierung deutlich beschleunigen, braucht aber zusätzlich VRAM. ")
        if preset.get("hf"):
            text += "Mit „Einstellungen vergleichen“ → „Speculative Decoding“ misst BearMetal beides gegeneinander."
        else:  # feste Datei: llama.cpp findet den Drafter nicht von selbst
            text += (f"Dein Eintrag nutzt eine feste Datei. Dafür die Drafter-Datei aus dem Repo laden und von Hand eintragen: "
                     f"model-draft = <Pfad>, {', '.join(f'{k} = {v}' for k, v in dr.items())}.")
        out.append({"art": "mtp", "titel": f"{name}-Drafter vorhanden, wird nicht genutzt", "text": text,
                    "zeilen": [f"{k} = {v}" for k, v in dr.items()] if preset.get("hf") else [],
                    "quelle": f"{'Unsloth-Anleitung' if (hf.get('doku_optionen') or {}).get('spec-type') else 'Dateien'} "
                              f"zu {hf.get('repo')}"})
    # Optionen aus der Unsloth-Anleitung: nur was fehlt; Drafter-Zeilen nicht doppelt vorschlagen
    fehlt = {k: v for k, v in (hf.get("doku_optionen") or {}).items()
             if k not in preset and not (dr and k.startswith("spec-"))}
    if fehlt:
        out.append({"art": "doku", "titel": "Unsloth nennt weitere Optionen",
                    "text": "Die Befehle in der Unsloth-Anleitung setzen Optionen, die in deinem Eintrag fehlen. Sie sind "
                            "oft für NVIDIA oder wenig Speicher gedacht; nach dem Übernehmen einen Parcours laufen lassen.",
                    "zeilen": [f"{k} = {fehlt[k]}" for k in sorted(fehlt, key=lambda k: (k == "spec-draft-n-max", k))],
                    "quelle": f"Unsloth-Anleitung {hf.get('doku_quelle')}"})
    if any("mmproj" in d for d in dateien) and "mmproj" not in preset and not preset.get("hf"):
        out.append({"art": "vision", "titel": "Bildeingabe möglich",
                    "text": "Das Repo enthält eine mmproj-Datei; mit ihr versteht das Modell Bilder.",
                    "zeilen": ["mmproj = <Pfad zur mmproj-Datei>"], "quelle": f"Dateien von {hf.get('repo')}"})

    # eigener Eintrag
    if not eigen:
        zeilen = [f"[{model.split('/')[-1].split(':')[0].replace('-GGUF', '')}]", f"hf = {preset.get('hf', model)}"]
        zeilen += [f"{k} = {s:g}" for k, s in empf.items()]
        repo = (preset.get("hf") or model).split(":")[0]
        try:
            gleich = [n for n, p in presets(container)[0].items() if (p.get("hf") or "").split(":")[0] == repo]
        except Exception:  # noqa: BLE001
            gleich = []
        out.append({"art": "eintrag", "titel": "Kein eigener Eintrag in der models.ini",
                    "text": "Das Modell kommt aus dem HF-Cache und läuft mit den globalen Einstellungen. Ein eigener "
                            "Eintrag erlaubt passende Einstellungen. Achtung: unter neuem Namen zählen Ergebnisse als "
                            "eigenes Modell."
                            + (f" Auf dasselbe Repo zeigt schon: {', '.join(gleich)}. Am einfachsten künftig unter "
                               "diesem Namen testen." if gleich else ""),
                    "zeilen": zeilen, "quelle": "models.ini"})

    # Schon übernommen: alle Zeilen stehen mit diesem Wert im Eintrag
    def _gesetzt(z):
        k, _, v = z.partition("=")
        ist, soll = str(preset.get(k.strip(), "")).strip().lower(), v.strip().lower()
        if _zahl(ist) is not None and _zahl(soll) is not None:
            return "=" in z and _zahl(ist) == _zahl(soll)
        return "=" in z and ist == soll
    out = [v for v in out if not (v["zeilen"] and all(_gesetzt(z) for z in v["zeilen"]))]
    return out
