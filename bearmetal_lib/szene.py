"""BearMetal lachsfang: Szene als Code (ein Prompt, Three.js), Sterne von Hand.

Der Lachsfang ersetzt seit 0.2.0 den Giraffen-Test (angelehnt an giraffebench.net). Die Giraffen-Läufe bleiben als
Archiv unter results/giraffe/ ansehbar, zählen aber nicht mehr in Rangliste und Empfehlungen. Beide nutzen diesen
Code; neu gemessen wird nur noch der Lachsfang.

Für jedes Modell und Backend:
  * startet den Container mit LLAMA_BACKEND=server-<backend> frisch,
  * schickt den Prompt der Szene an den Router (das Modell lädt mit seiner vollen ctx-size
    aus der models.ini, der KV-Cache wird also für den maximalen Kontext reserviert),
  * misst VRAM/GTT-Spitze, GPU-Leistung/Energie, Ladezeit, Prompt- und Generierungs-Tempo,
  * speichert die erzeugte index.html und eine Übersichtsseite.

Beispiele:
  sudo python3 bearmetal.py lachsfang --models "Qwen4" "Inkling-2-Mini" --backends vulkan rocm
"""
import argparse
import csv
import datetime
import html
import json
import pathlib
import re
import time
import urllib.request

from . import ui
from .common import (bench_lock, Sampler, add_common_args, find_amd_device, find_power_file, finish, limit,
                     read_mib, resolve_compose, restart_backend, slug, token_limits)

_LAUFEN = ("It must run by opening index.html directly, with no server or build step (load Three.js from a CDN via "
           "an import map). Reply with the complete, self-contained index.html in a single ```html code block.")

# Name -> Titel, Prompt, Spaltenname, archiviert (nur noch ansehen, nicht mehr messen und nicht werten)
SZENEN = {
    "lachsfang": {
        "titel": "Lachsfang",
        "prompt": ("Build a 3D scene in Three.js: a bear stands in a river below a small waterfall and catches "
                   "leaping salmon with its paw. Animate the bear, the jumping fish and the flowing water. " + _LAUFEN),
        "spalte": "Szene", "archiv": False,
    },
    "giraffe": {
        "titel": "Giraffen-Test",
        "prompt": "Build a realistic, walking giraffe in Three.js. " + _LAUFEN,
        "spalte": "Giraffe", "archiv": True,
    },
}
AKTUELL = "lachsfang"
ARCHIV = {k for k, s in SZENEN.items() if s["archiv"]}


def chat(base: str, model: str, prompt: str, max_tokens: int, timeout: int) -> dict:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "seed": 42,
        "stream": False,
    }).encode()
    req = urllib.request.Request(f"{base}/v1/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def extract_html(text: str):
    m = re.search(r"```html\s*(.*?)```", text, re.S | re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"(<!DOCTYPE html.*?</html>)", text, re.S | re.I)
    return m.group(1).strip() if m else None


# ---------- Ein Lauf ----------

def run_one(args, dev, backend: str, model: str, outdir: pathlib.Path) -> dict:
    base = f"http://127.0.0.1:{args.port}"
    row = {"backend": backend, "model": model, "max_tokens": limit(args, model)}
    print(f"\n=== {backend} | {model} · Token-Grenze {limit(args, model)} ===", flush=True)

    restart_backend(args, backend)
    row["vram_idle_mib"] = round(read_mib(dev / "mem_info_vram_used"))

    sampler = Sampler(dev)
    sampler.start()
    t0 = time.monotonic()
    try:
        resp = chat(base, model, SZENEN[args.szene]["prompt"], limit(args, model), args.timeout)
        row["error"] = ""
    except Exception as e:  # weiterlaufen, Fehler protokollieren
        resp = None
        row["error"] = str(e)[:200]
    wall = time.monotonic() - t0
    sampler.stop()

    row.update({
        "vram_peak_mib": round(sampler.peak_vram),
        "gtt_peak_mib": round(sampler.peak_gtt),
        "power_peak_w": round(sampler.peak_power),
        "energy_wh": round(sampler.energy_j / 3600, 2),
        "wall_s": round(wall, 1),
    })

    if resp:
        t = resp.get("timings", {})
        prompt_ms, pred_ms = t.get("prompt_ms", 0), t.get("predicted_ms", 0)
        row.update({
            "load_s": round(wall - (prompt_ms + pred_ms) / 1000, 1),
            "prompt_tok": t.get("prompt_n"),
            "pp_tok_s": round(t.get("prompt_per_second", 0), 1),
            "gen_tok": t.get("predicted_n"),
            "tg_tok_s": round(t.get("predicted_per_second", 0), 1),
            "draft_accept": (f"{t['draft_n_accepted']}/{t['draft_n']}"
                             if t.get("draft_n") else ""),
            "finish": resp["choices"][0].get("finish_reason", ""),
        })
        msg = resp["choices"][0]["message"]
        content = msg.get("content") or ""
        d = outdir / backend
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{slug(model)}.md").write_text(
            (f"<!-- reasoning -->\n{msg['reasoning_content']}\n\n" if msg.get("reasoning_content") else "")
            + content, encoding="utf-8")
        code = extract_html(content)
        if code:
            (d / f"{slug(model)}.html").write_text(code, encoding="utf-8")
        row["html"] = f"{backend}/{slug(model)}.html" if code else ""

    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row


# ---------- Bericht ----------

COLS = ["model", "backend", "vram_idle_mib", "vram_peak_mib", "gtt_peak_mib", "load_s",
        "prompt_tok", "pp_tok_s", "gen_tok", "max_tokens", "tg_tok_s", "draft_accept", "finish",
        "power_peak_w", "energy_wh", "wall_s", "html", "error"]


def write_report(rows, outdir: pathlib.Path, name: str = AKTUELL):
    s = SZENEN[name]
    with open(outdir / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    (outdir / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    # Vergleichsseite je Modell: ROCm und Vulkan nebeneinander
    models = sorted({r["model"] for r in rows}, key=[r["model"] for r in rows].index)
    for m in models:
        frames = "".join(
            f'<div><h3>{b}</h3><iframe src="{b}/{slug(m)}.html"></iframe></div>'
            for b in ("rocm", "vulkan")
            if any(r["model"] == m and r["backend"] == b and r.get("html") for r in rows))
        (outdir / f"vs_{slug(m)}.html").write_text(ui.page(
            f"{m} · ROCm gegen Vulkan", f"<h1>{html.escape(m)}</h1><div class=g>{frames}</div>", "berichte",
            ".g{display:grid;grid-template-columns:1fr 1fr;gap:1rem}h3{margin:.2rem 0}"
            "iframe{width:100%;height:80vh;border:1px solid var(--border);border-radius:10px;background:#fff}"
            "@media (max-width:820px){.g{grid-template-columns:1fr}iframe{height:65vh}}"), encoding="utf-8")

    head = "".join(f"<th>{c}</th>" for c in COLS[:-2]) + f"<th>{s['spalte']}</th><th>Fehler</th>"
    body = ""
    for r in sorted(rows, key=lambda r: (models.index(r["model"]), r["backend"])):
        cells = "".join(f"<td>{html.escape(str(r.get(c, '')))}</td>" for c in COLS[:-2])
        link = (f'<a href="{r["html"]}">öffnen</a> · <a href="vs_{slug(r["model"])}.html">vs</a>'
                if r.get("html") else "abgebrochen: Token-Grenze" if r.get("finish") == "length" else "–")
        body += f"<tr>{cells}<td>{link}</td><td>{html.escape(r.get('error', ''))}</td></tr>"
    (outdir / "index.html").write_text(ui.page(
        f"BearMetal · {s['titel']}",
        f"<h1>{s['titel']}</h1><p class=muted>{datetime.datetime.now():%Y-%m-%d %H:%M} · Prompt: "
        f"{html.escape(s['prompt'])}</p><table><tr>{head}</tr>{body}</table>", "berichte",
        "td{text-align:right}td:first-child,td:nth-child(2),td:last-child{text-align:left}"
        "td:last-child{color:var(--bad)}"), encoding="utf-8")


def main(argv=None, name: str = AKTUELL):
    ap = argparse.ArgumentParser(prog=f"bearmetal {name}", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, name)
    ap.add_argument("--max-tokens", type=int,
                    help="Grenze je Antwort für alle Modelle. Ohne: n-predict des Presets aus der "
                         "models.ini, sonst 32768")
    args = ap.parse_args(argv)
    args.szene = name
    bench_lock()
    resolve_compose(args)
    fest = args.max_tokens is not None
    args.max_tokens = args.max_tokens or 32768
    args.limits = {} if fest else token_limits(args)

    dev = find_amd_device()
    outdir = pathlib.Path(args.out) / datetime.datetime.now().strftime("%Y%m%d-%H%M")
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"GPU: {dev.resolve()}  Leistungssensor: {find_power_file(dev)}  Ausgabe: {outdir}")

    rows = []
    try:
        for backend in args.backends:
            for model in args.models:
                rows.append(run_one(args, dev, backend, model, outdir))
                write_report(rows, outdir, name)  # Zwischenstand sichern
    finally:
        finish(args)
    print(f"\nFertig: {outdir / 'index.html'}")
