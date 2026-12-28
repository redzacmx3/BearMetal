"""BearMetal parcours: Performance-Parcours für llama.cpp auf AMD-GPUs, im Stil von 3DMark.

Pro Modell und Backend (vulkan/rocm) wird der Container frisch gestartet, das Modell einmal
geladen (Ladezeit) und dann folgende Disziplinen je --runs mal gefahren (Median zählt):

  chat     kurzer Prompt, 256 Tokens Ausgabe        -> Zeit bis zum ersten Token, Generierungstempo
  pp<N>    langer Prompt mit N Tokens, kein Cache   -> Prompt-Tempo (entscheidend für Agenten)
  agent    10 Runden mit wachsendem Verlauf, Cache  -> Gesamtzeit, Cache-Trefferquote
  gen      lange Ausgabe (2048 Tokens)              -> Generierungstempo, MTP-Trefferquote
  vision   ein Bild (1024x768) beschreiben          -> Zeit bis zum ersten Token mit Bild

Gemessen werden außerdem VRAM-/GTT-Spitze und Energie (GPU) pro Disziplin.
Der Punktwert ist das geometrische Mittel der Kennzahlen relativ zu einer Referenz (= 1000).

Beispiele:
  sudo python3 bearmetal.py parcours --models "Qwen4" "Inkling-2-Mini"
  sudo python3 bearmetal.py parcours --models "Qwen4" --pp 4096 16384 65536 --only pp16384 agent
  sudo python3 bearmetal.py parcours ... --reference results/parcours/<lauf>/summary.json --reference-row "Qwen3.6|vulkan"
"""
import argparse
import base64
import csv
import datetime
import html
import json
import math
import pathlib
import random
import statistics
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib

from . import fassungen, ui
from .common import (bench_lock, Sampler, add_common_args, find_amd_device, find_power_file, finish,
                     json_schreiben, resolve_compose, restart_backend)

# ---------- Testdaten ----------

WORDS = ("the system model data user request server memory token value context agent tool result "
         "function design build test layer object point file stream query output input process "
         "der die das und mit für eine einem nicht auch werden kann wird sind beim über nach "
         "Gemeinde Glaube Schrift Text Kapitel Vers Druck Bauteil Wand Höhe Breite Radius Modell "
         "quickly carefully always never often between within against during before after under "
         "compute render parse load store send receive update check validate merge split sort").split()


def filler_text(n_tokens: int, seed: int) -> str:
    """Abwechslungsreicher Fülltext, grob n_tokens lang (ca. 1,4 Tokens pro Wort)."""
    rng = random.Random(seed)
    words, sentences = int(n_tokens / 1.4), []
    while words > 0:
        k = min(words, rng.randint(8, 20))
        s = " ".join(rng.choice(WORDS) for _ in range(k))
        sentences.append(s[0].upper() + s[1:] + rng.choice([".", ".", ".", "?", "!"]))
        words -= k
    return " ".join(sentences)


def make_png(w: int = 1024, h: int = 768) -> bytes:
    """Testbild ohne externe Bibliotheken: Farbverlauf mit Kreisen und Balken."""
    rows = []
    for y in range(h):
        row = bytearray([0])  # Filter "None"
        for x in range(w):
            r, g, b = x * 255 // w, y * 255 // h, 128
            if (x - 300) ** 2 + (y - 300) ** 2 < 120 ** 2:
                r, g, b = 230, 40, 40
            elif (x - 700) ** 2 + (y - 450) ** 2 < 90 ** 2:
                r, g, b = 40, 200, 60
            elif 100 < x < 900 and 620 < y < 680:
                r, g, b = 20, 20, 20
            row += bytes((r, g, b))
        rows.append(bytes(row))

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b""))


# ---------- HTTP ----------

def post(base: str, payload: dict, timeout: int) -> tuple:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(f"{base}/v1/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from None
    return data, time.monotonic() - t0


def request(base, model, messages, max_tokens, timeout, *, cache=False, ignore_eos=True) -> dict:
    data, wall = post(base, {
        "model": model, "messages": messages, "max_tokens": max_tokens, "stream": False,
        "seed": 42, "cache_prompt": cache, "ignore_eos": ignore_eos,
    }, timeout)
    t = data.get("timings", {})
    pred_s = t.get("predicted_ms", 0) / 1000
    return {
        "wall_s": wall,
        "ttft_s": wall - pred_s,  # Prompt-Verarbeitung inkl. Overhead
        "prompt_tok": t.get("prompt_n", 0),
        "cache_tok": t.get("cache_n"),
        "pp_tok_s": t.get("prompt_per_second", 0),
        "gen_tok": t.get("predicted_n", 0),
        "tg_tok_s": t.get("predicted_per_second", 0),
        "draft_n": t.get("draft_n", 0),
        "draft_acc": t.get("draft_n_accepted", 0),
    }


# ---------- Disziplinen ----------

def d_chat(ctx, run):
    msgs = [{"role": "user", "content": f"[{uuid.uuid4().hex[:8]}] Erkläre in einem Absatz, wie ein Kühlschrank funktioniert."}]
    r = request(ctx.base, ctx.model, msgs, 256, ctx.timeout)
    return {"ttft_s": r["ttft_s"], "tg_tok_s": r["tg_tok_s"]}


def d_pp(n):
    def run_pp(ctx, run):
        text = filler_text(n, seed=run * 7919 + n)
        msgs = [{"role": "user", "content": f"[{uuid.uuid4().hex}] Fasse kurz zusammen:\n\n{text}"}]
        r = request(ctx.base, ctx.model, msgs, 32, ctx.timeout)
        return {"pp_tok_s": r["pp_tok_s"], "prompt_tok": r["prompt_tok"], "ttft_s": r["ttft_s"]}
    return run_pp


def d_agent(ctx, run, rounds: int = 10):
    """Agenten-Schleife: großer System-Prompt, jede Runde Tool-Ergebnis + feste Assistenten-Antwort."""
    system = f"[{uuid.uuid4().hex}] Du bist ein Agent mit Werkzeugen.\n" + filler_text(8000, seed=run)
    msgs = [{"role": "system", "content": system}]
    total, ttfts, new_tok, cached = 0.0, [], 0, 0
    for i in range(rounds):
        msgs.append({"role": "user", "content": f"Tool-Ergebnis {i}:\n" + filler_text(1000, seed=run * 100 + i)})
        r = request(ctx.base, ctx.model, msgs, 128, ctx.timeout, cache=True)
        total += r["wall_s"]
        ttfts.append(r["ttft_s"])
        new_tok += r["prompt_tok"]
        cached += r["cache_tok"] or 0
        msgs.append({"role": "assistant", "content": f"Schritt {i} erledigt, ich rufe das nächste Werkzeug auf."})
    out = {"total_s": total, "ttft_avg_s": statistics.mean(ttfts), "ttft_last_s": ttfts[-1],
           "new_tok": new_tok}
    if cached:
        out["cache_hit"] = cached / (cached + new_tok)
    return out


def d_gen(ctx, run):
    msgs = [{"role": "user", "content": f"[{uuid.uuid4().hex[:8]}] Schreibe einen ausführlichen, "
             "langen Aufsatz über die Geschichte der Eisenbahn in Deutschland."}]
    r = request(ctx.base, ctx.model, msgs, 2048, ctx.timeout, ignore_eos=False)
    out = {"tg_tok_s": r["tg_tok_s"], "gen_tok": r["gen_tok"]}
    if r["draft_n"]:
        out["draft_rate"] = r["draft_acc"] / r["draft_n"]
    return out


def d_vision(ctx, run):
    url = "data:image/png;base64," + base64.b64encode(ctx.png).decode()
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": f"[{uuid.uuid4().hex[:8]}] Beschreibe dieses Bild."},
        {"type": "image_url", "image_url": {"url": url}}]}]
    r = request(ctx.base, ctx.model, msgs, 64, ctx.timeout)
    return {"ttft_s": r["ttft_s"]}


# Kennzahlen für den Punktwert: (Disziplin, Feld, höher_ist_besser)
SCORE_KEYS = [("chat", "tg_tok_s", True), ("pp16384", "pp_tok_s", True), ("agent", "total_s", False),
              ("gen", "tg_tok_s", True), ("vision", "ttft_s", False)]


# ---------- Ablauf ----------

class Ctx:
    pass


def _n_ctx(base, model):
    """Kontextgröße, mit der llama-server das Modell geladen hat (für die VRAM-Hochrechnung)."""
    import urllib.parse
    import urllib.request
    try:
        with urllib.request.urlopen(f"{base}/props?model={urllib.parse.quote(model)}", timeout=10) as r:
            return json.loads(r.read()).get("default_generation_settings", {}).get("n_ctx")
    except Exception:  # noqa: BLE001
        return None


def run_model(args, dev, backend, model, png):
    ctx = Ctx()
    ctx.base, ctx.model, ctx.timeout, ctx.png = f"http://127.0.0.1:{args.port}", model, args.timeout, png
    print(f"\n=== {backend} | {model} ===", flush=True)
    restart_backend(args, backend)
    summary = {"model": model, "backend": backend, "errors": []}
    raw = []

    # Laden (erste Anfrage lädt das Modell)
    s = Sampler(dev); s.start()
    t0 = time.monotonic()
    try:
        request(ctx.base, model, [{"role": "user", "content": "Hallo"}], 8, args.timeout)
        summary["load_s"] = round(time.monotonic() - t0, 1)
    except Exception as e:
        s.stop()
        summary["errors"].append(f"load: {e}")
        print("  Laden fehlgeschlagen:", e)
        return summary, raw
    s.stop()
    vram_peak, gtt_peak, energy = s.peak_vram, s.peak_gtt, s.energy_j
    summary["ctx"] = _n_ctx(ctx.base, model)
    if fassung := fassungen.sha_im_lauf(model, getattr(args, "container", "llamav2")):
        summary["fassung"] = fassung

    disciplines = [("chat", d_chat)] + [(f"pp{n}", d_pp(n)) for n in args.pp] + \
                  [("agent", d_agent), ("gen", d_gen), ("vision", d_vision)]
    for name, fn in disciplines:
        if name not in args.only and args.only:
            continue
        results = []
        s = Sampler(dev); s.start()
        for run in range(args.runs):
            try:
                res = fn(ctx, run)
                results.append(res)
                raw.append({"model": model, "backend": backend, "discipline": name, "run": run, **res})
            except Exception as e:
                summary["errors"].append(f"{name}: {str(e)[:200]}")
                print(f"  {name}: Fehler {str(e)[:160]}")
                break
        s.stop()
        vram_peak, gtt_peak, energy = max(vram_peak, s.peak_vram), max(gtt_peak, s.peak_gtt), energy + s.energy_j
        if results:
            med = {k: statistics.median(r[k] for r in results if k in r)
                   for k in results[0] if all(k in r for r in results)}
            med["energy_wh"] = s.energy_j / 3600
            summary[name] = {k: round(v, 3) for k, v in med.items()}
            print(f"  {name:8s} " + "  ".join(f"{k}={v:.4g}" for k, v in summary[name].items()), flush=True)

    summary["vram_peak_mib"] = round(vram_peak)
    summary["gtt_peak_mib"] = round(gtt_peak)
    summary["energy_wh"] = round(energy / 3600, 2)
    return summary, raw


def add_scores(summaries, reference):
    ref = reference or (summaries[0] if summaries else None)
    if not ref:
        return
    for s in summaries:
        ratios = []
        for disc, key, higher in SCORE_KEYS:
            a, b = s.get(disc, {}).get(key), ref.get(disc, {}).get(key)
            if a and b:
                ratios.append(a / b if higher else b / a)
        if ratios:
            s["score"] = round(1000 * math.exp(sum(map(math.log, ratios)) / len(ratios)))
            s["score_basis"] = len(ratios)
    for s in summaries:
        s["reference"] = f"{ref['model']}|{ref['backend']}"


def fmt(v, nd=1):
    return "" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def write_report(summaries, raw, outdir, pp_lengths):
    json_schreiben(outdir / "summary.json", summaries)
    if raw:
        keys = sorted({k for r in raw for k in r}, key=lambda k: (k not in ("model", "backend", "discipline", "run"), k))
        with open(outdir / "runs.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(raw)

    cols = [("Modell", lambda s: s["model"]), ("Backend", lambda s: s["backend"]),
            ("Punkte", lambda s: s.get("score")),
            ("Laden s", lambda s: s.get("load_s")),
            ("Chat TTFT s", lambda s: s.get("chat", {}).get("ttft_s")),
            ("Chat tok/s", lambda s: s.get("chat", {}).get("tg_tok_s"))]
    for n in pp_lengths:
        cols.append((f"PP {n // 1024}k tok/s", lambda s, n=n: s.get(f"pp{n}", {}).get("pp_tok_s")))
    cols += [("Agent gesamt s", lambda s: s.get("agent", {}).get("total_s")),
             ("Agent TTFT Ø s", lambda s: s.get("agent", {}).get("ttft_avg_s")),
             ("Cache-Treffer", lambda s: s.get("agent", {}).get("cache_hit")),
             ("Gen tok/s", lambda s: s.get("gen", {}).get("tg_tok_s")),
             ("MTP-Quote", lambda s: s.get("gen", {}).get("draft_rate")),
             ("Vision TTFT s", lambda s: s.get("vision", {}).get("ttft_s")),
             ("VRAM GB", lambda s: s.get("vram_peak_mib") and s["vram_peak_mib"] / 1024),
             ("Energie Wh", lambda s: s.get("energy_wh")),
             ("Fehler", lambda s: "; ".join(s.get("errors", [])))]
    head = "".join(f"<th>{html.escape(c)}</th>" for c, _ in cols)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(fmt(f(s), 2))}</td>" for _, f in cols) + "</tr>"
                   for s in summaries)
    ref = summaries[0].get("reference", "") if summaries else ""
    (outdir / "index.html").write_text(ui.page(
        "BearMetal · Parcours",
        f"<h1>Performance-Parcours</h1><p class=muted>{datetime.datetime.now():%Y-%m-%d %H:%M} · "
        f"Referenz (= 1000 Punkte): {html.escape(ref)} · Median aus mehreren Läufen</p>"
        f"<table><tr>{head}</tr>{body}</table>", "berichte",
        "td{text-align:right}td:nth-child(-n+2){text-align:left}td:last-child{text-align:left;color:var(--bad)}"),
        encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal parcours", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, "parcours")
    ap.add_argument("--runs", type=int, default=3, help="Wiederholungen pro Disziplin (Median zählt)")
    ap.add_argument("--pp", type=int, nargs="+", default=[4096, 16384, 65536],
                    help="Prompt-Längen in Tokens für den Prompt-Tempo-Test")
    ap.add_argument("--only", nargs="*", default=[],
                    help="nur diese Disziplinen, z. B. --only chat pp16384 agent")
    ap.add_argument("--reference", help="summary.json eines früheren Laufs als Punkte-Referenz")
    ap.add_argument("--reference-row", help='Referenzzeile darin, z. B. "Qwen3.6|vulkan"')
    args = ap.parse_args(argv)
    bench_lock()
    resolve_compose(args)

    reference = None
    if args.reference:
        rows = json.loads(pathlib.Path(args.reference).read_text(encoding="utf-8"))
        key = args.reference_row or f"{rows[0]['model']}|{rows[0]['backend']}"
        reference = next((r for r in rows if f"{r['model']}|{r['backend']}" == key), None)
        if not reference:
            sys.exit(f"Referenz {key} nicht in {args.reference}")

    dev = find_amd_device()
    outdir = pathlib.Path(args.out) / datetime.datetime.now().strftime("%Y%m%d-%H%M")
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"GPU: {dev.resolve()}  Leistungssensor: {find_power_file(dev)}  Ausgabe: {outdir}")
    png = make_png()

    summaries, raw = [], []
    try:
        for backend in args.backends:
            for model in args.models:
                s, r = run_model(args, dev, backend, model, png)
                summaries.append(s)
                raw += r
                add_scores(summaries, reference)
                write_report(summaries, raw, outdir, args.pp)
    finally:
        finish(args)
    print(f"\nFertig: {outdir / 'index.html'}")
