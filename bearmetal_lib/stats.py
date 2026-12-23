"""BearMetal stats: Statistik über alle bisherigen Läufe.

  * Szenen (Lachsfang, im Archiv die Giraffen): Ø Sterne je Modell über beide Backends (je Backend zählt der
    neueste bewertete Lauf), Ø Dauer, Ø Energie, Tempo
  * Backend-Vergleich: Ø Sterne und Tempo je Backend, Paarvergleich Vulkan gegen ROCm mit Vorzeichentest
  * Aufgaben Vulkan gegen ROCm: gepaarte Differenz je Modell mit 95-%-Bereich (gleicher Lauf, gleiche Aufgabe)
  * Korrektheit: jüngster Perplexity-Vergleich, auffällige Abweichungen
  * Parcours: Punktwerte aus dem jüngsten Lauf

Ausgabe im Terminal; --html schreibt zusätzlich results/stats.html (auch unter /stats in bearmetal.py serve).

Beispiele:
  python3 bearmetal.py stats
  python3 bearmetal.py stats --html
"""
import argparse
import html
import json
import math
import statistics
from collections import defaultdict

from . import ratings as rt
from . import streuung, szene, ui
from .common import RESULTS, json_lesen



def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def sign_test(wins: int, losses: int) -> float:
    """Einseitiger Vorzeichentest: Wahrscheinlichkeit für mindestens so viele Siege durch Zufall."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = max(wins, losses)
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n


def collect_szene(kind: str):
    recs, zeilen = [], []
    for run in rt.runs(RESULTS / kind):
        rat = rt.load(run)
        zeilen += [(rat, {**r, "_lauf": run.name}) for r in rt.load_rows(run)]
    for rat, r in rt.nur_neueste(zeilen):
        stars, src = rt.effective(r, rat)
        gen_s = r["wall_s"] - r["load_s"] if r.get("wall_s") is not None and r.get("load_s") is not None else None
        recs.append({"run": r["_lauf"], "model": r["model"], "backend": r["backend"], "stars": stars,
                     "source": src, "gen_min": gen_s / 60 if gen_s else None,
                     "energy_wh": r.get("energy_wh"), "tg_tok_s": r.get("tg_tok_s"),
                     "gen_tok": r.get("gen_tok"), "finish": r.get("finish")})
    return recs


def _modelle(recs) -> list:
    by_model = defaultdict(list)
    for r in recs:
        by_model[r["model"]].append(r)
    models = []
    for m, rs in by_model.items():
        per_b = {b: [x for x in rs if x["backend"] == b] for b in ("vulkan", "rocm")}
        models.append({
            "model": m, "runs": len(rs),
            "stars": _mean(x["stars"] for x in rs),
            "stars_vulkan": _mean(x["stars"] for x in per_b["vulkan"]),
            "stars_rocm": _mean(x["stars"] for x in per_b["rocm"]),
            "unrated": sum(x["stars"] is None for x in rs),
            "gen_min": _mean(x["gen_min"] for x in rs),
            "energy_wh": _mean(x["energy_wh"] for x in rs),
            "tg_vulkan": _mean(x["tg_tok_s"] for x in per_b["vulkan"]),
            "tg_rocm": _mean(x["tg_tok_s"] for x in per_b["rocm"]),
        })
    models.sort(key=lambda d: (d["stars"] is None, -(d["stars"] or 0), d["gen_min"] or 1e9))
    return models


def compute() -> dict:
    # Szenen: der aktuelle Test zuerst, Archiv danach; der Backend-Vergleich nimmt beide (Paare je Lauf sind fair)
    szenen, recs = [], []
    for kind in sorted(szene.SZENEN, key=lambda k: szene.SZENEN[k]["archiv"]):
        rs = collect_szene(kind)
        recs += rs
        if rs:
            s = szene.SZENEN[kind]
            szenen.append({"kind": kind, "titel": s["titel"] + (" (Archiv, zählt nicht mehr)" if s["archiv"] else ""),
                           "models": _modelle(rs), "n_records": len(rs)})

    # Paarvergleich: gleicher Lauf, gleiches Modell, beide Backends bewertet
    pairs = defaultdict(dict)
    for r in recs:
        if r["stars"] is not None:
            pairs[(r["run"], r["model"])][r["backend"]] = r
    wins = losses = ties = 0
    tg_ratio = []
    for p in pairs.values():
        if "vulkan" in p and "rocm" in p:
            a, b = p["vulkan"]["stars"], p["rocm"]["stars"]
            wins, losses, ties = wins + (a > b), losses + (a < b), ties + (a == b)
            if p["vulkan"]["tg_tok_s"] and p["rocm"]["tg_tok_s"]:
                tg_ratio.append(p["vulkan"]["tg_tok_s"] / p["rocm"]["tg_tok_s"])
    backend = {
        "stars_vulkan": _mean(r["stars"] for r in recs if r["backend"] == "vulkan"),
        "stars_rocm": _mean(r["stars"] for r in recs if r["backend"] == "rocm"),
        "vulkan_better": wins, "rocm_better": losses, "ties": ties,
        "p_value": sign_test(wins, losses),
        "tg_vulkan_vs_rocm": _mean(tg_ratio),
    }

    def latest(kind):
        for f in sorted((RESULTS / kind).glob("*/summary.json"), reverse=True):
            rows = json_lesen(f, [])
            if rows:
                return f.parent.name, rows
        return None, []

    attempts = []
    for f_ in sorted((RESULTS / "aufgaben").glob("*/attempts.json")):
        try:
            attempts += [{**a, "_lauf": f_.parent.name} for a in json.loads(f_.read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            pass
    return {"szenen": szenen, "backend": backend, "aufgaben_backend": streuung.backend_vergleich(attempts),
            "korrektheit": latest("korrektheit"),
            "parcours": latest("parcours"), "n_records": len(recs)}


def stars_str(v):
    if v is None:
        return "–"
    full = int(round(v))
    return f"{'★' * full}{'☆' * (5 - full)} {v:.1f}"


def f(v, nd=1, suffix=""):
    return "–" if v is None else f"{v:.{nd}f}{suffix}"


def tempo(b) -> str:
    r = b.get("tg_vulkan_vs_rocm")
    return "–" if r is None else f"{(r - 1) * 100:+.0f} %"


def render_text(d) -> str:
    out = []
    for sz in d["szenen"]:
        out += [f"{sz['titel']} ({sz['n_records']} gewertete Ergebnisse)", ""]
        out.append(f"{'Modell':24s} {'Ø Sterne':12s} {'Vulkan':>6s} {'ROCm':>6s} {'Ø min':>6s} {'Ø Wh':>6s} "
                   f"{'tok/s V':>8s} {'tok/s R':>8s}")
        for m in sz["models"]:
            out.append(f"{m['model'][:24]:24s} {stars_str(m['stars']):12s} {f(m['stars_vulkan']):>6s} "
                       f"{f(m['stars_rocm']):>6s} {f(m['gen_min']):>6s} {f(m['energy_wh']):>6s} "
                       f"{f(m['tg_vulkan']):>8s} {f(m['tg_rocm']):>8s}"
                       + (f"   ({m['unrated']} unbewertet)" if m["unrated"] else ""))
        out.append("")
    b = d["backend"]
    out += ["Backend-Vergleich (Szenen)",
            f"  Ø Sterne: Vulkan {f(b['stars_vulkan'], 2)} · ROCm {f(b['stars_rocm'], 2)}",
            f"  Paarvergleich: Vulkan besser {b['vulkan_better']}× · ROCm besser {b['rocm_better']}× · "
            f"gleich {b['ties']}× · Zufallswahrscheinlichkeit {b['p_value'] * 100:.0f} %",
            f"  Tempo: Vulkan im Schnitt {tempo(b)} gegenüber ROCm (gleiche Modelle)"]
    if d["aufgaben_backend"]:
        out += ["", "Aufgaben: Vulkan gegen ROCm (Sterne, positiv = Vulkan besser)"]
        for r in d["aufgaben_backend"]:
            ci = "" if r["ci95"] is None else f" ± {r['ci95']:.2f}"
            out.append(f"  {r['model'][:28]:28s} {r['delta']:+.2f}{ci:8s} ({r['aufgaben']} Aufgaben)  {r['urteil']}")
    run, rows = d["korrektheit"]
    if rows:
        out += ["", f"Korrektheit (Lauf {run})"]
        for r in rows:
            if "ppl" in r:
                delta = (f"KLD {r['kld']:.5f}" if "kld" in r else "KLD-Referenz" if r.get("kld_ref") else
                         f"{r['delta_pct']:+.2f} %" if "delta_pct" in r else "Referenz")
                out.append(f"  {r['model'][:22]:22s} {r['backend']:7s} KV {r['kv']:7s} PPL {r['ppl']:.4f}  {delta}"
                           + ("  ⚠ auffällig" if r.get("auffaellig") else "  leicht" if r.get("stufe") == "leicht" else ""))
    run, rows = d["parcours"]
    if rows:
        out += ["", f"Parcours (Lauf {run}, Referenz {rows[0].get('reference', '')} = 1000)"]
        for r in sorted(rows, key=lambda r: -(r.get("score") or 0)):
            out.append(f"  {r['model'][:24]:24s} {r['backend']:7s} {r.get('score', '–')} Punkte")
    return "\n".join(out)


def render_html(d) -> str:
    def row(cells):
        return "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in cells) + "</tr>"

    b = d["backend"]
    parts = ["<h1>Statistik</h1>"]
    for sz in d["szenen"]:
        body = "".join(row([m["model"], stars_str(m["stars"]), f(m["stars_vulkan"]), f(m["stars_rocm"]),
                            f(m["gen_min"]), f(m["energy_wh"]), f(m["tg_vulkan"]), f(m["tg_rocm"]),
                            m["unrated"] or ""]) for m in sz["models"])
        parts.append(
            f"<h2>{html.escape(sz['titel'])} ({sz['n_records']} gewertete Ergebnisse)</h2><table><tr><th>Modell</th><th>Ø Sterne</th>"
            "<th>Vulkan</th><th>ROCm</th><th>Ø Dauer min</th><th>Ø Energie Wh</th><th>tok/s Vulkan</th>"
            f"<th>tok/s ROCm</th><th>unbewertet</th></tr>{body}</table>")
    parts += [
        "<h2>Backend-Vergleich (Szenen)</h2><ul>"
        f"<li>Ø Sterne: Vulkan <b>{f(b['stars_vulkan'], 2)}</b> · ROCm <b>{f(b['stars_rocm'], 2)}</b></li>"
        f"<li>Paarvergleich (gleiches Modell, gleicher Lauf): Vulkan besser {b['vulkan_better']}×, "
        f"ROCm besser {b['rocm_better']}×, gleich {b['ties']}× · Wahrscheinlichkeit für Zufall "
        f"<b>{b['p_value'] * 100:.0f} %</b> (unter 5 % gilt als belastbar)</li>"
        f"<li>Tempo: Vulkan im Schnitt <b>{tempo(b)}</b> gegenüber ROCm (gleiche Modelle)</li></ul>",
    ]
    if d["aufgaben_backend"]:
        body = "".join(row([r["model"], f"{r['delta']:+.2f}", "–" if r["ci95"] is None else f"± {r['ci95']:.2f}",
                            r["aufgaben"], r["urteil"]]) for r in d["aufgaben_backend"])
        parts.append("<h2>Aufgaben: Vulkan gegen ROCm</h2><p class=muted>Gleiches Modell, gleicher Lauf, gleiche Aufgabe "
                     "und gleicher Durchgang. Δ in Sternen, positiv heißt Vulkan besser. Belastbar ist ein Unterschied "
                     "erst, wenn er größer ist als der 95-%-Bereich.</p><table class=ab><tr><th>Modell</th><th>Δ Sterne</th>"
                     f"<th>95 %</th><th>Aufgaben</th><th>Urteil</th></tr>{body}</table>")
    run, rows = d["korrektheit"]
    if rows:
        body = "".join(
            row([r["model"], r["backend"], r["kv"], f"{r['ppl']:.4f}" + (f" ± {r['ppl_err']:.4f}" if r.get("ppl_err") is not None else ""),
                 f"{r['kld']:.5f}" if "kld" in r else "Referenz" if r.get("kld_ref") else "–",
                 f"{r['delta_pct']:+.2f} %" if "delta_pct" in r else "Referenz",
                 "⚠ auffällig" if r.get("auffaellig") else "leicht" if r.get("stufe") == "leicht" else ""])
            for r in rows if "ppl" in r)
        parts.append(f"<h2>Korrektheit (Lauf {run})</h2><table><tr><th>Modell</th><th>Backend</th><th>KV</th>"
                     f"<th>PPL</th><th>KLD zu Vulkan f16</th><th>PPL Δ zu Vulkan</th><th></th></tr>{body}</table>")
    run, rows = d["parcours"]
    if rows:
        body = "".join(row([r["model"], r["backend"], r.get("score", "–")])
                       for r in sorted(rows, key=lambda r: -(r.get("score") or 0)))
        parts.append(f"<h2>Parcours (Lauf {run}, Referenz {html.escape(rows[0].get('reference', ''))} = 1000)</h2>"
                     f"<table><tr><th>Modell</th><th>Backend</th><th>Punkte</th></tr>{body}</table>")
    try:
        from . import abgleich
        daten = abgleich.lade()
        if daten:
            parts.append(abgleich.render_html(abgleich.vergleiche(daten, abgleich.eigene_werte()), daten.get("quellen")))
    except (OSError, ValueError) as e:
        parts.append(f"<p class=bad>abgleich.json nicht lesbar: {html.escape(str(e))}</p>")
    return ui.page("BearMetal · Statistik", "".join(parts), "stats",
                   "td{text-align:right}td:first-child{text-align:left}td:nth-child(2){color:var(--star);text-align:left}"
                   ".ab td:nth-child(2){color:inherit;text-align:right}.ab td:last-child{text-align:left}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal stats", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--html", action="store_true", help="zusätzlich results/stats.html schreiben")
    args = ap.parse_args(argv)
    d = compute()
    print(render_text(d))
    if args.html:
        RESULTS.mkdir(parents=True, exist_ok=True)
        (RESULTS / "stats.html").write_text(render_html(d), encoding="utf-8")
        print(f"\n{RESULTS / 'stats.html'}")
