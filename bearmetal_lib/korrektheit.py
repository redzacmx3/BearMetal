"""BearMetal korrektheit: Rechnen Vulkan und ROCm gleich genau? Perplexity-Vergleich mit llama-perplexity.

Für jedes Modell, Backend und jeden KV-Cache-Typ wird derselbe Text (wikitext-2, Testteil) mit
llama-perplexity bewertet. Gleiche Modelldatei + gleiche Einstellungen müssen auf beiden Backends
(fast) dieselbe Perplexity (PPL) ergeben. Ein deutlich höherer Wert auf einem Backend ist ein
Rechenfehler dieses Backends, kein Zufall.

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
import subprocess
import sys
import time
import urllib.request
import zipfile

from . import ui
from .common import bench_lock, DATA, add_common_args, finish, resolve_compose, compose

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
        for src, dst in sorted(self.mounts, key=lambda m: -len(m[1])):
            if path == dst or path.startswith(dst.rstrip("/") + "/"):
                return pathlib.Path(src) / path[len(dst):].lstrip("/")
        raise FileNotFoundError(f"{path} liegt in keinem Volume des Containers")

    def to_container(self, host_path: pathlib.Path) -> str:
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


def load_presets(path: pathlib.Path) -> dict:
    cp = configparser.ConfigParser(delimiters=("=",), comment_prefixes=("#", ";"), interpolation=None,
                                   strict=False, default_section="__none__")
    cp.optionxform = str
    cp.read(path, encoding="utf-8")
    base = dict(cp["*"]) if cp.has_section("*") else {}
    return {s: {**base, **dict(cp[s])} for s in cp.sections() if s != "*"}


HF_NAME = re.compile(r"^[\w.-]+/[\w.-]+(:[\w.-]+)?$")


def load_presets_base(path: pathlib.Path) -> dict:
    """Nur die globalen Einstellungen [*]."""
    cp = configparser.ConfigParser(delimiters=("=",), comment_prefixes=("#", ";"), interpolation=None,
                                   strict=False, default_section="__none__")
    cp.optionxform = str
    cp.read(path, encoding="utf-8")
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
    if not files:
        raise FileNotFoundError(f"Keine GGUF für {preset['hf']} in {snaps}")
    first = sorted(files, key=lambda p: ("-00001-of-" not in p.name, len(str(p))))[0]
    return info.to_container(first)


# ---------- Messung ----------

def run_ppl(args, info, backend, model_path, preset, kv, text_path, log_path) -> dict:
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
    cmd += ["-v", f"{text_path.parent}:/bearmetal-data:ro",
            "--entrypoint", "/app/llama-perplexity", f"ghcr.io/ggml-org/llama.cpp:full-{backend}",
            "-m", model_path, "-f", f"/bearmetal-data/{text_path.name}",
            "-c", str(args.ctx), "-b", "2048", "--chunks", str(args.chunks),
            "-ngl", "999", "-fa", "on", "-ctk", ctk, "-ctv", ctv]
    for key in PASSTHROUGH:
        if key in preset:
            val = preset[key]
            cmd += [f"--{key}"] if val.lower() in ("true", "") else [f"--{key}", val]
    t0 = time.monotonic()
    p = subprocess.run(cmd, capture_output=True, text=True)
    out = p.stdout + p.stderr
    log_path.write_text(" ".join(cmd) + "\n\n" + out, encoding="utf-8")
    m = re.search(r"Final estimate:\s*PPL\s*=\s*([\d.]+)\s*\+/-\s*([\d.]+)", out)
    row = {"kv": kv, "ctk": ctk, "ctv": ctv, "seconds": round(time.monotonic() - t0, 1)}
    if m:
        row.update(ppl=float(m.group(1)), ppl_err=float(m.group(2)))
    else:
        tail = [l for l in out.strip().splitlines() if l.strip()][-3:]
        row["error"] = (f"Exit {p.returncode}: " + " | ".join(tail))[:300]
    return row


def compare(rows):
    """Abweichung jeder Zeile zur Vulkan-Zeile mit gleichem Modell und KV-Typ."""
    ref = {(r["model"], r["kv"]): r for r in rows if r["backend"] == "vulkan" and "ppl" in r}
    for r in rows:
        b = ref.get((r["model"], r["kv"]))
        if b and "ppl" in r and r is not b:
            r["delta_pct"] = round((r["ppl"] / b["ppl"] - 1) * 100, 2)
            r["auffaellig"] = abs(r["delta_pct"]) > 1.0


def write_report(rows, outdir):
    (outdir / "summary.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    body = ""
    for r in rows:
        flag = "⚠ auffällig" if r.get("auffaellig") else ""
        ppl = f"{r['ppl']:.4f} ± {r['ppl_err']:.4f}" if "ppl" in r else ""
        delta = f"{r['delta_pct']:+.2f} %" if "delta_pct" in r else ("Referenz" if r["backend"] == "vulkan" and ppl else "")
        cells = [r["model"], r["backend"], f"{r['kv']} ({r['ctk']})", ppl, delta, flag,
                 r.get("seconds", ""), r.get("error", "")]
        body += "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in cells) + "</tr>"
    (outdir / "index.html").write_text(ui.page(
        "BearMetal · Korrektheit",
        f"<h1>Korrektheit (Perplexity)</h1><p class=muted>{datetime.datetime.now():%Y-%m-%d %H:%M} · "
        "wikitext-2 test · gleiche Datei, gleiche Einstellungen; Abweichung relativ zu Vulkan. "
        "Unter ±1 % ist normale Rechenungenauigkeit.</p><table><tr><th>Modell</th><th>Backend</th><th>KV-Cache</th>"
        "<th>PPL</th><th>Δ zu Vulkan</th><th></th><th>Dauer s</th><th>Fehler</th></tr>"
        f"{body}</table>", "berichte",
        "td:nth-child(6){color:var(--bad);font-weight:bold}td:last-child{color:var(--bad)}"), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal korrektheit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, "korrektheit")
    ap.add_argument("--kv", nargs="+", default=["preset", "f16"],
                    help="KV-Cache-Varianten: preset, f16, q8_0, q4_0 ...")
    ap.add_argument("--chunks", type=int, default=100, help="Textabschnitte (mehr = genauer, langsamer)")
    ap.add_argument("--ctx", type=int, default=512, help="Kontext pro Abschnitt (Standard 512 wie üblich)")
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
    compose(args, None, "stop")  # GPU freigeben
    try:
        for model in args.models:
            path = pfade[model]
            for b in args.backends:
                for kv in args.kv:
                    log = outdir / "logs" / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', model)}_{b}_{kv}.log"
                    print(f"=== {model} | {b} | KV {kv}", flush=True)
                    r = {"model": model, "backend": b, **run_ppl(args, info, b, path, presets[model], kv, text, log)}
                    rows.append(r)
                    print("   ", f"PPL {r['ppl']:.4f} ± {r['ppl_err']:.4f}" if "ppl" in r else r.get("error"),
                          f"({r['seconds']} s)", flush=True)
                    compare(rows)
                    write_report(rows, outdir)
    finally:
        finish(args)
    for r in rows:
        if r.get("auffaellig"):
            print(f"⚠ {r['model']} {r['backend']} KV {r['kv']}: {r['delta_pct']:+.2f} % gegenüber Vulkan")
    print(f"\nFertig: {outdir / 'index.html'}")
    fehlgeschlagen = [r for r in rows if "ppl" not in r]
    if fehlgeschlagen:
        sys.exit(f"{len(fehlgeschlagen)} von {len(rows)} Messungen ohne Ergebnis, siehe Bericht.")
