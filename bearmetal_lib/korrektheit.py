"""BearMetal korrektheit: Rechnen Vulkan und ROCm gleich genau? KL-Divergenz und Perplexity mit llama-perplexity.

Für jedes Modell, Backend und jeden KV-Cache-Typ wird derselbe Text (wikitext-2, Testteil) mit
llama-perplexity bewertet. Gleiche Modelldatei + gleiche Einstellungen müssen auf beiden Backends
(fast) dieselbe Perplexity (PPL) ergeben. Ein deutlich höherer Wert auf einem Backend ist ein
Rechenfehler dieses Backends, kein Zufall.

Maßstab ist die KL-Divergenz (KLD) zum Referenzlauf Vulkan mit f16-KV-Cache: Der Referenzlauf speichert die
Token-Wahrscheinlichkeiten, jeder andere Lauf vergleicht seine damit. Bewertet wird in drei Stufen, angelehnt an
die KLD von Quantisierungsstufen (Q4_K_M gegen unquantisiert liegt meist bei 0,02–0,03): unter 0,01 unauffällig,
0,01–0,05 leicht, darüber deutlich. Eine Wiederholung des Referenzlaufs prüft, dass die Messung selbst
reproduzierbar ist (Grundrauschen, normal 0); schwankt ein Modell doch, verschiebt das die Stufen nach oben.
Das funktioniert auch für Instruct-Modelle,
deren Perplexity auf Rohtext riesig und nicht aussagekräftig ist (z. B. Gemma 4 „it“). Die Vergleichsdatei
(Abschnitte × Kontext/2 × Vokabular × 2 Byte, bei großem Vokabular über 10 GB) wird nach dem Modell gelöscht.

Standardmäßig zwei KV-Varianten:
  preset  KV-Cache-Typ aus der models.ini (z. B. q8_0 oder q4_0), wie im Alltag
  f16     unquantisierter KV-Cache als Gegenprobe (zeigt, ob der KV-Cache die Ursache ist)

Ablauf: llama-Container stoppen (GPU frei), Images ghcr.io/ggml-org/llama.cpp:full-<backend> mit
denselben Volumes starten, danach den llama-Container wieder mit dem Standard-Backend starten.

Beispiele:
  sudo python3 bearmetal.py korrektheit --models "Qwen4" "Inkling-2-Mini"
  sudo python3 bearmetal.py korrektheit --models "Qwen3.6" --chunks 200 --kv preset f16 q8_0
"""
import argparse
import configparser
import datetime
import html
import io
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

from . import ui
from . import pfade
from .common import bench_lock, DATA, add_common_args, finish, json_schreiben, resolve_compose, compose

WIKITEXT_URL = "https://huggingface.co/datasets/ggml-org/ci/resolve/main/wikitext-2-raw-v1.zip"
DATA_DIR = DATA / "data"
# Preset-Schlüssel, die an llama-perplexity durchgereicht werden (beeinflussen Speicher/Platzierung)
PASSTHROUGH = ("override-tensor", "n-cpu-moe", "load-mode", "lazy-mode")


# ---------- Vorbereitung ----------

def ensure_wikitext() -> pathlib.Path:
    target = DATA_DIR / "wiki.test.raw"
    if target.exists():
        return target
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print("Lade wikitext-2 (4,7 MB) ...", flush=True)
    with urllib.request.urlopen(WIKITEXT_URL, timeout=300) as r:
        zf = zipfile.ZipFile(io.BytesIO(r.read()))
    name = next(n for n in zf.namelist() if n.endswith("wiki.test.raw"))
    target.write_bytes(zf.read(name))
    return target


def inspect(container: str, fmt: str):
    r = subprocess.run(["docker", "inspect", "--format", fmt, container], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


class ContainerInfo:
    """Liest Mounts, Gruppen, Umgebung und Startargumente des laufenden llama-Containers."""

    def __init__(self, container: str):
        self.mounts = [(m["Source"], m["Destination"]) for m in inspect(container, "{{json .Mounts}}")]
        self.groups = inspect(container, "{{json .HostConfig.GroupAdd}}") or []
        self.env = dict(e.split("=", 1) for e in inspect(container, "{{json .Config.Env}}") or [] if "=" in e)
        self.cmd = (inspect(container, "{{json .Config.Entrypoint}}") or []) + \
                   (inspect(container, "{{json .Config.Cmd}}") or [])

    def to_host(self, path: str) -> pathlib.Path:
        """Pfad im llama-Container → Pfad, unter dem BearMetal die Datei sieht."""
        for src, dst in sorted(self.mounts, key=lambda m: -len(m[1])):
            if path == dst or path.startswith(dst.rstrip("/") + "/"):
                return pathlib.Path(pfade.nach_innen(pathlib.PurePosixPath(src) / path[len(dst):].lstrip("/")))
        raise FileNotFoundError(f"{path} liegt in keinem Volume des Containers")

    def to_container(self, host_path: pathlib.Path) -> str:
        """Umkehrung von to_host."""
        host_path = pfade.nach_aussen(host_path.as_posix())
        for src, dst in sorted(self.mounts, key=lambda m: -len(m[0])):
            try:
                rel = pathlib.Path(host_path).relative_to(pathlib.Path(src))
            except ValueError:
                continue
            return dst if str(rel) == "." else dst.rstrip("/") + "/" + rel.as_posix()
        raise FileNotFoundError(f"{host_path} liegt in keinem Volume des Containers")

    def preset_file(self) -> pathlib.Path:
        joined = " ".join(self.cmd)
        m = re.search(r"--models-preset[ =](\S+)", joined)
        if not m:
            raise RuntimeError("Container läuft nicht mit --models-preset")
        return self.to_host(m.group(1))


def _ini_lesen(path: pathlib.Path) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(delimiters=("=",), comment_prefixes=("#", ";"), interpolation=None,
                                   strict=False, default_section="__none__")
    cp.optionxform = str
    cp.read(path, encoding="utf-8")
    return cp


def load_presets(path: pathlib.Path) -> dict:
    """Alle Abschnitte, jeweils mit den globalen Einstellungen [*] darunter."""
    cp = _ini_lesen(path)
    base = dict(cp["*"]) if cp.has_section("*") else {}
    return {s: {**base, **dict(cp[s])} for s in cp.sections() if s != "*"}


HF_NAME = re.compile(r"^[\w.-]+/[\w.-]+(:[\w.-]+)?$")


def load_presets_base(path: pathlib.Path) -> dict:
    """Nur die globalen Einstellungen [*]."""
    cp = _ini_lesen(path)
    return dict(cp["*"]) if cp.has_section("*") else {}


def preset_fuer(model: str, presets: dict, base: dict):
    """Preset eines Modells. llama-server bietet auch Modelle aus dem HF-Cache ohne Eintrag in der models.ini an,
    unter dem Namen „org/repo:tag“; für sie gelten die globalen Einstellungen [*] und hf=<Name>."""
    if model in presets:
        return presets[model]
    if HF_NAME.match(model):
        return {**base, "hf": model}
    return None


def nicht_sichtbar(ordner: pathlib.Path) -> FileNotFoundError:
    """Fehler für einen Ordner des llama-Containers, den BearMetal selbst nicht sieht (Docker-Betrieb)."""
    return FileNotFoundError(
        f"{ordner} ist im BearMetal-Container nicht sichtbar. In Dockhand MODELS_DIR auf den ganzen Modellordner "
        "setzen (mit models.ini und hf_cache) und den Container neu erstellen.")


def resolve_model(preset: dict, info: ContainerInfo) -> str:
    """Pfad der Modelldatei im Container, aus model= oder hf= (HF-Cache im LLAMA_CACHE)."""
    if "model" in preset:
        return preset["model"]
    if "hf" not in preset:
        raise RuntimeError("Preset hat weder model noch hf")
    repo, _, tag = preset["hf"].partition(":")
    org, name = repo.split("/", 1)
    cache = info.to_host(info.env.get("LLAMA_CACHE", "/root/.cache/llama.cpp"))
    if not cache.is_dir():
        raise nicht_sichtbar(cache)
    snaps = cache / f"models--{org}--{name}" / "snapshots"
    # mehrere Snapshots: den nehmen, auf den refs/main zeigt (den lädt auch llama-server)
    ref = snaps.parent / "refs" / "main"
    aktuell = snaps / ref.read_text().strip() if ref.is_file() else None
    files = [p for p in snaps.glob("*/**/*.gguf")
             if "mmproj" not in p.name.lower() and (not tag or tag.lower() in p.name.lower())
             and (aktuell is None or not aktuell.is_dir() or aktuell in p.parents)]
    # Drafter für Speculative Decoding liegen im selben Ordner; nur wenn sonst nichts da ist, sind sie gemeint
    files = [p for p in files if not p.name.lower().startswith(("mtp", "dflash", "dspark"))
             and p.parent.name.lower() != "mtp"] or files
    if not files:
        raise FileNotFoundError(f"Keine GGUF für {preset['hf']} in {snaps}")
    first = sorted(files, key=lambda p: ("-00001-of-" not in p.name, len(str(p))))[0]
    return info.to_container(first)


# ---------- Messung ----------

KLD_LEICHT = 0.01      # mittlere KLD ab hier „leicht“: etwa wie eine Quantisierungsstufe
KLD_DEUTLICH = 0.05    # ab hier „deutlich“ (und auffällig): mehr als der Schritt Q4_K_M -> unquantisiert
RAUSCH_FAKTOR = 3      # beide Grenzen mindestens das Vielfache des Grundrauschens (Wiederholung der Referenz)
WDH = "wiederholung"    # KV-Bezeichnung der wiederholten Referenz (Vulkan, f16)


def kld_grenze(rauschen, stufe="deutlich"):
    """Ab welcher KLD eine Zeile „leicht“ bzw. „deutlich“ abweicht, bei Grundrauschen mindestens dessen Vielfaches."""
    return max(KLD_DEUTLICH if stufe == "deutlich" else KLD_LEICHT, RAUSCH_FAKTOR * (rauschen or 0))


def kld_stufe(kld, rauschen=None) -> str:
    if kld > kld_grenze(rauschen, "deutlich"):
        return "deutlich"
    return "leicht" if kld > kld_grenze(rauschen, "leicht") else "unauffällig"
PPL_ROH_GRENZE = 100    # darüber passt das Modell nicht zu Rohtext (Instruct), PPL-Abweichungen sagen nichts


def _zahl(muster, text):
    m = re.search(muster, text)
    return (float(m.group(1)), float(m.group(2))) if m else None


def parse_ausgabe(out: str) -> dict:
    """PPL (normaler Lauf oder KLD-Lauf) und KLD-Kennzahlen aus der Ausgabe von llama-perplexity."""
    pm = r"\s*(?:±|\+/-)\s*([\d.]+)"
    row = {}
    m = _zahl(r"Final estimate:\s*PPL\s*=\s*([\d.]+)" + pm, out) or _zahl(r"Mean PPL\(Q\)\s*:\s*([\d.]+)" + pm, out)
    if m:
        row["ppl"], row["ppl_err"] = m
    # Rundung: bei identischen Läufen gibt llama-perplexity „-0.000000“ aus
    m = _zahl(r"Mean\s+KLD:\s*(-?[\d.]+)" + pm, out)
    if m:
        row["kld"], row["kld_err"] = max(0.0, m[0]), m[1]
        p99 = re.search(r"99\.0%\s+KLD:\s*(-?[\d.]+)", out)
        if p99:
            row["kld_p99"] = max(0.0, float(p99.group(1)))
        top = _zahl(r"Same top p:\s*([\d.]+)" + pm, out)
        if top:
            row["top_gleich"] = top[0]
    return row


def kld_bytes(info, model_path, args):
    """Größe der Vergleichsdatei, aus dem Vokabular im GGUF-Kopf; None, wenn die Datei nicht lesbar ist."""
    try:
        from .modellinfo import gguf_kopf
        vok = gguf_kopf(info.to_host(model_path)).get("tokenizer.ggml.tokens")
        n = vok.get("liste") if isinstance(vok, dict) else None
    except Exception:  # noqa: BLE001
        return None
    return None if not n else args.chunks * (args.ctx // 2) * (n + 4) * 2


def wie_f16(kv, preset, rows, model, backend):
    """Steht der KV-Cache in der models.ini auf f16, misst „preset“ dasselbe wie f16: dessen Zeile übernehmen."""
    if kv != "preset" or (preset.get("cache-type-k", "f16"), preset.get("cache-type-v", "f16")) != ("f16", "f16"):
        return None
    quelle = next((r for r in rows if r["model"] == model and r["backend"] == backend and r["kv"] == "f16"
                   and "ppl" in r), None)
    if quelle is None:
        return None
    neu = {**quelle, "kv": "preset", "seconds": 0.0, "wie_f16": True}
    if neu.pop("kld_ref", False):  # gegen sich selbst: keine Abweichung
        neu.update(kld=0.0, kld_err=0.0, kld_p99=0.0, top_gleich=100.0)
    for k in ("stufe", "auffaellig", "delta_pct"):
        neu.pop(k, None)
    return neu


def run_ppl(args, info, backend, model_path, preset, kv, text_path, log_path, kld=None) -> dict:
    """kld: (Host-Ordner, Dateiname, "schreiben"|"vergleichen") oder None für reine Perplexity."""
    ctk = ctv = "f16"
    if kv == "preset":
        ctk, ctv = preset.get("cache-type-k", "f16"), preset.get("cache-type-v", "f16")
    elif kv != "f16":
        ctk = ctv = kv
    cmd = ["docker", "run", "--rm", "--device", "/dev/kfd", "--device", "/dev/dri",
           "--security-opt", "seccomp=unconfined"]
    for g in info.groups:
        cmd += ["--group-add", str(g)]
    for src, dst in info.mounts:
        cmd += ["-v", f"{src}:{dst}:ro"]
    cmd += ["-v", f"{pfade.fuer_docker(text_path.parent)}:/bearmetal-data:ro"]
    if kld:
        cmd += ["-v", f"{pfade.fuer_docker(kld[0])}:/kld"]
    cmd += ["--entrypoint", "/app/llama-perplexity", f"ghcr.io/ggml-org/llama.cpp:full-{backend}",
            "-m", model_path, "-f", f"/bearmetal-data/{text_path.name}",
            "-c", str(args.ctx), "-b", "2048", "--chunks", str(args.chunks),
            "-ngl", "999", "-fa", "on", "-ctk", ctk, "-ctv", ctv]
    for key in PASSTHROUGH:
        if key in preset:
            val = preset[key]
            cmd += [f"--{key}"] if val.lower() in ("true", "") else [f"--{key}", val]
    if kld:
        cmd += ["--kl-divergence-base", f"/kld/{kld[1]}"] + (["--kl-divergence"] if kld[2] == "vergleichen" else [])
    t0 = time.monotonic()
    p = subprocess.run(cmd, capture_output=True, text=True)
    out = p.stdout + p.stderr
    log_path.write_text(" ".join(cmd) + "\n\n" + out, encoding="utf-8")
    row = {"kv": kv, "ctk": ctk, "ctv": ctv, "seconds": round(time.monotonic() - t0, 1), **parse_ausgabe(out)}
    if kld and kld[2] == "schreiben" and "ppl" in row:
        row["kld_ref"] = True
    if "ppl" not in row or (kld and kld[2] == "vergleichen" and "kld" not in row):
        tail = [l for l in out.strip().splitlines() if l.strip()][-3:]
        row["error"] = (f"Exit {p.returncode}: " + " | ".join(tail))[:300]
    return row


def compare(rows):
    """Abweichung jeder Zeile zur Vulkan-Zeile mit gleichem Modell und KV-Typ (PPL) und Bewertung.
    Mit KLD entscheidet die KLD zum Referenzlauf; die PPL-Abweichung bleibt zur Info. Ohne KLD (alte Läufe, kein
    Vulkan) entscheidet die PPL-Abweichung, aber nur, wenn die Perplexity überhaupt aussagekräftig ist."""
    ref = {(r["model"], r["kv"]): r for r in rows if r["backend"] == "vulkan" and "ppl" in r}
    for r in rows:
        if "ppl" not in r:
            continue
        r["ppl_roh_unbrauchbar"] = r["ppl"] > PPL_ROH_GRENZE
        b = ref.get((r["model"], r["kv"]))
        if b and r is not b:
            r["delta_pct"] = round((r["ppl"] / b["ppl"] - 1) * 100, 2)
        if r["kv"] == WDH:
            r.pop("auffaellig", None)  # das Grundrauschen selbst ist der Maßstab
            continue
        if "kld" in r:
            wdh = next((x for x in rows if x["model"] == r["model"] and x["kv"] == WDH and "kld" in x), None)
            if wdh:
                r["rauschen"] = wdh["kld"]
            r["stufe"] = kld_stufe(r["kld"], r.get("rauschen"))
            r["auffaellig"] = r["stufe"] == "deutlich"
        elif "delta_pct" in r:
            r["auffaellig"] = abs(r["delta_pct"]) > 1.0 and not r["ppl_roh_unbrauchbar"]


def write_report(rows, outdir):
    json_schreiben(outdir / "summary.json", rows)
    body = ""
    for r in rows:
        flag = ("⚠ deutlich" if r.get("auffaellig") and "kld" in r else "⚠ auffällig" if r.get("auffaellig") else
                "leicht" if r.get("stufe") == "leicht" else "")
        ppl = f"{r['ppl']:.4f} ± {r['ppl_err']:.4f}" if "ppl" in r else ""
        if r.get("ppl_roh_unbrauchbar"):
            ppl += " *"
        kld = ("Referenz" if r.get("kld_ref") else
               f"{r['kld']:.5f} ± {r['kld_err']:.5f}" if "kld" in r else "")
        if r["kv"] == WDH and "kld" in r:
            kld += " (Grundrauschen)"
        top = f"{r['top_gleich']:.2f} %" if "top_gleich" in r else ""
        delta = f"{r['delta_pct']:+.2f} %" if "delta_pct" in r else ""
        kvtext = ("f16, Wiederholung" if r["kv"] == WDH else f"{r['kv']} ({r['ctk']}, übernommen)" if r.get("wie_f16")
                  else f"{r['kv']} ({r['ctk']})")
        cells = [r["model"], r["backend"], kvtext, kld, top, flag, ppl, delta,
                 r.get("seconds", ""), r.get("error", "")]
        klasse = " class=leicht" if flag == "leicht" else ""
        body += "<tr>" + "".join(f"<td{klasse if i == 5 else ''}>{html.escape(str(c))}</td>"
                                 for i, c in enumerate(cells)) + "</tr>"
    roh = ("<p class=muted>* Perplexity über " f"{PPL_ROH_GRENZE}: Das Modell passt nicht zu Rohtext (meist ein "
           "Instruct-Modell). Der Wert und seine Abweichung sagen nichts über die Rechengenauigkeit, maßgeblich ist "
           "die KLD.</p>") if any(r.get("ppl_roh_unbrauchbar") for r in rows) else ""
    (outdir / "index.html").write_text(ui.page(
        "BearMetal · Korrektheit",
        f"<h1>Korrektheit (KL-Divergenz)</h1><p class=muted>{datetime.datetime.now():%Y-%m-%d %H:%M} · "
        "wikitext-2 test · gleiche Datei, gleiche Einstellungen. KLD: wie stark die Token-Wahrscheinlichkeiten vom "
        "Referenzlauf (Vulkan, KV f16) abweichen; 0 = identisch. Die Wiederholung der Referenz zeigt das "
        f"Grundrauschen des Modells (normal 0). Unter {KLD_LEICHT} unauffällig, bis {KLD_DEUTLICH} leicht (etwa wie "
        "eine Quantisierungsstufe), darüber deutlich. "
        "„Top gleich“: wie oft beide Läufe denselben wahrscheinlichsten Token haben.</p>"
        "<table><tr><th>Modell</th><th>Backend</th><th>KV-Cache</th><th>KLD</th><th>Top gleich</th><th></th>"
        "<th>PPL</th><th>PPL Δ zu Vulkan</th><th>Dauer s</th><th>Fehler</th></tr>"
        f"{body}</table>{roh}", "berichte",
        "td:nth-child(6){color:var(--bad);font-weight:bold}td.leicht{color:var(--muted);font-weight:normal}"
        "td:last-child{color:var(--bad)}"), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal korrektheit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, "korrektheit")
    ap.add_argument("--kv", nargs="+", default=["preset", "f16"],
                    help="KV-Cache-Varianten: preset, f16, q8_0, q4_0 ...")
    ap.add_argument("--chunks", type=int, default=100, help="Textabschnitte (mehr = genauer, langsamer)")
    ap.add_argument("--ctx", type=int, default=512, help="Kontext pro Abschnitt (Standard 512 wie üblich)")
    ap.add_argument("--ohne-kld", action="store_true",
                    help="nur Perplexity, ohne KL-Divergenz (spart die große Vergleichsdatei)")
    args = ap.parse_args(argv)
    bench_lock()
    resolve_compose(args)

    info = ContainerInfo(args.container)
    presets = load_presets(info.preset_file())
    base = load_presets_base(info.preset_file())
    missing = [m for m in args.models if preset_fuer(m, presets, base) is None]
    if missing:
        sys.exit(f"Unbekannte Modelle: {missing}. Vorhanden: {list(presets)} oder ein Name aus dem HF-Cache "
                 "(org/repo:tag)")
    presets = {m: preset_fuer(m, presets, base) for m in args.models}
    pfade, fehler = {}, []
    for m in args.models:
        try:
            pfade[m] = resolve_model(presets[m], info)
        except Exception as e:  # noqa: BLE001
            fehler.append(f"{m}: {e}")
    if fehler:  # vor Image-Download und Container-Stopp abbrechen
        sys.exit("Modelldatei nicht gefunden:\n  " + "\n  ".join(fehler))
    text = ensure_wikitext()

    outdir = pathlib.Path(args.out) / datetime.datetime.now().strftime("%Y%m%d-%H%M")
    (outdir / "logs").mkdir(parents=True, exist_ok=True)
    print(f"Ausgabe: {outdir}")
    for b in args.backends:
        print(f"Image full-{b} holen (beim ersten Mal einige GB) ...", flush=True)
        subprocess.run(["docker", "pull", "-q", f"ghcr.io/ggml-org/llama.cpp:full-{b}"], check=True)

    rows = []
    # Referenz zuerst: Vulkan mit f16-KV schreibt die Vergleichsdatei, alle anderen Läufe lesen sie
    backends = sorted(args.backends, key=lambda b: b != "vulkan")
    kvs = sorted(args.kv, key=lambda k: k != "f16")
    mit_kld = not args.ohne_kld and "vulkan" in backends and "f16" in kvs
    kld_dir = outdir / "kld"
    compose(args, None, "stop")  # GPU freigeben
    try:
        for model in args.models:
            path = pfade[model]
            kld_name = re.sub(r"[^A-Za-z0-9._-]+", "_", model) + ".kld"
            kld = None
            if mit_kld:
                noetig, frei = kld_bytes(info, path, args), None
                kld_dir.mkdir(exist_ok=True)
                frei = shutil.disk_usage(kld_dir).free
                if noetig and noetig * 1.2 > frei:
                    print(f"  {model}: Vergleichsdatei bräuchte {noetig / 1e9:.1f} GB, frei sind {frei / 1e9:.1f} GB. "
                          "Nur Perplexity.", flush=True)
                else:
                    kld = [str(kld_dir), kld_name, "schreiben"]
            try:
                schritte = [(b, kv) for b in backends for kv in kvs]
                if kld:  # Grundrauschen: Referenz gleich nach sich selbst noch einmal messen
                    schritte.insert(1, ("vulkan", WDH))
                for b, kv in schritte:
                    if kv == WDH and not kld:
                        continue  # Referenz gescheitert, nichts zu wiederholen
                    gleich = wie_f16(kv, presets[model], rows, model, b)
                    if gleich:
                        print(f"=== {model} | {b} | KV preset = f16 laut models.ini, Ergebnis von f16 übernommen",
                              flush=True)
                        rows.append(gleich)
                        compare(rows)
                        write_report(rows, outdir)
                        continue
                    log = outdir / "logs" / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', model)}_{b}_{kv}.log"
                    print(f"=== {model} | {b} | KV {'f16, Wiederholung' if kv == WDH else kv}", flush=True)
                    r = {"model": model, "backend": b,
                         **run_ppl(args, info, b, path, presets[model], "f16" if kv == WDH else kv, text, log, kld)}
                    r["kv"] = kv
                    rows.append(r)
                    if kld and kld[2] == "schreiben":
                        # ohne Referenz kein Vergleich; dann für dieses Modell nur Perplexity
                        kld = [kld[0], kld[1], "vergleichen"] if "ppl" in r else None
                    teile = [f"PPL {r['ppl']:.4f} ± {r['ppl_err']:.4f}"] if "ppl" in r else [r.get("error")]
                    if "kld" in r:
                        teile.append(f"KLD {r['kld']:.5f} ± {r['kld_err']:.5f}")
                    elif r.get("kld_ref"):
                        teile.append("KLD-Referenz")
                    print("   ", *teile, f"({r['seconds']} s)", flush=True)
                    compare(rows)
                    write_report(rows, outdir)
            finally:
                (kld_dir / kld_name).unlink(missing_ok=True)
    finally:
        finish(args)
        if kld_dir.is_dir() and not any(kld_dir.iterdir()):
            kld_dir.rmdir()
    for r in rows:
        if r.get("stufe") == "leicht":
            print(f"  {r['model']} {r['backend']} KV {r['kv']}: KLD {r['kld']:.5f} gegenüber Vulkan f16, leicht")
        if r.get("auffaellig"):
            wert = (f"KLD {r['kld']:.5f}" + (f" (Grundrauschen {r['rauschen']:.5f})" if r.get("rauschen") is not None
                                             else "")) if "kld" in r else f"{r['delta_pct']:+.2f} % Perplexity"
            print(f"⚠ {r['model']} {r['backend']} KV {r['kv']}: {wert} gegenüber Vulkan f16")
    print(f"\nFertig: {outdir / 'index.html'}")
    fehlgeschlagen = [r for r in rows if "ppl" not in r]
    if fehlgeschlagen:
        sys.exit(f"{len(fehlgeschlagen)} von {len(rows)} Messungen ohne Ergebnis, siehe Bericht.")
