"""baenchie rangliste: Bestenlisten über alle Läufe, mit Filtern.

Ohne --nach zeigt der Befehl die Sieger jeder Wertung. Mit --nach kommt die vollständige Rangliste.

Wertungen (--nach):
  gesamt      Qualität, Tempo und Effizienz gewichtet (Standard 50/30/20, --gewichte)
  qualitaet   Ø Sterne über alle Qualitätsaufgaben (jede Aufgabe zählt gleich, egal wie oft gelaufen)
  tempo       Tempo-Index 0–100: Generierung, Prompt-Verarbeitung, Agenten-Schleife, Antwortzeit,
              jeweils relativ zum Besten der Auswahl (ohne Parcours: tok/s aus den Qualitätsaufgaben)
  effizienz   Energie je Aufgabe relativ zum Sparsamsten, nur Modelle ab --min-sterne (Standard 3):
              Wer liefert brauchbare Ergebnisse mit dem wenigsten Strom?
  vram        geringster VRAM-Bedarf (Spitze bei vollem Kontext)
  korrektheit kleinste Perplexity-Abweichung zu Vulkan (KV wie in der models.ini)
  <aufgabe>   eine Qualitätsaufgabe, z. B. giraffe (Sterne, dann Dauer)
  chat, pp, agent, gen, vision   eine Parcours-Disziplin

Einträge sind Kombinationen aus Modell und Backend; --pro-modell behält je Modell nur das bessere Backend.

Beispiele:
  python3 baenchie.py rangliste
  python3 baenchie.py rangliste --nach gesamt
  python3 baenchie.py rangliste --nach effizienz --min-sterne 4
  python3 baenchie.py rangliste --nach tempo --backend vulkan --max-vram 24
  python3 baenchie.py rangliste --nach gesamt --gewichte 70 20 10 --pro-modell
  python3 baenchie.py rangliste --nach giraffe --modell Qwen
"""
import argparse
import html
import json
import math
import statistics
from collections import defaultdict

from . import ratings as rt
from .common import ROOT

RESULTS = ROOT / "results"
PERF_KINDS = {"parcours", "korrektheit"}

# Parcours-Kennzahlen: (Schlüssel, Bezeichnung, Einheit, höher_ist_besser)
PERF = [("gen_tg", "Generierung", "tok/s", True), ("pp", "Prompt", "tok/s", True),
        ("agent_s", "Agent", "s", False), ("chat_ttft", "Antwortzeit", "s", False),
        ("vision_ttft", "Vision", "s", False)]
DISCIPLINES = {"chat": "chat_ttft", "pp": "pp", "agent": "agent_s", "gen": "gen_tg", "vision": "vision_ttft"}
TEMPO_KEYS = ["gen_tg", "pp", "agent_s", "chat_ttft"]
LOWER_BETTER = {k for k, _, _, hi in PERF if not hi}


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _geo(xs):
    xs = [x for x in xs if x]
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else None


# ---------- Daten sammeln ----------

def collect(results=None) -> list:
    results = results or RESULTS
    E = {}

    def entry(m, b):
        return E.setdefault((m, b), {"model": m, "backend": b, "stars": defaultdict(list),
                                     "wh": defaultdict(list), "dauer": defaultdict(list), "tg": [],
                                     "tok_wh": [], "vram": [], "perf": {}, "ppl_delta": None, "unrated": 0})

    # Qualitätsaufgaben: jeder Ergebnisordner außer parcours/korrektheit, in dem results.json liegt
    for kind in sorted(p for p in results.glob("*") if p.is_dir() and p.name not in PERF_KINDS):
        for run in rt.runs(kind):
            rat = rt.load(run)
            for r in rt.load_rows(run):
                x = entry(r["model"], r["backend"])
                task = r.get("aufgabe") or kind.name
                stars, _ = rt.effective(r, rat)
                if stars is None:
                    x["unrated"] += 1
                else:
                    x["stars"][task].append(stars)
                if r.get("energy_wh"):
                    x["wh"][task].append(r["energy_wh"])
                    if r.get("gen_tok"):
                        x["tok_wh"].append(r["gen_tok"] / r["energy_wh"])
                if r.get("wall_s") is not None and r.get("load_s") is not None:
                    x["dauer"][task].append((r["wall_s"] - r["load_s"]) / 60)
                if r.get("tg_tok_s"):
                    x["tg"].append(r["tg_tok_s"])
                if r.get("vram_peak_mib"):
                    x["vram"].append(r["vram_peak_mib"] / 1024)

    # Parcours: je Kombination der jüngste Lauf
    for f in sorted((results / "parcours").glob("*/summary.json"), reverse=True):
        for s in json.loads(f.read_text(encoding="utf-8")):
            x = entry(s["model"], s["backend"])
            if x["perf"]:
                continue
            pp = [k for k in s if k.startswith("pp") and k[2:].isdigit()]
            ppk = "pp16384" if "pp16384" in s else (max(pp, key=lambda k: int(k[2:])) if pp else None)
            x["perf"] = {k: v for k, v in {
                "gen_tg": s.get("gen", {}).get("tg_tok_s"),
                "pp": s.get(ppk, {}).get("pp_tok_s") if ppk else None,
                "agent_s": s.get("agent", {}).get("total_s"),
                "chat_ttft": s.get("chat", {}).get("ttft_s"),
                "vision_ttft": s.get("vision", {}).get("ttft_s"),
            }.items() if v}
            x["perf"]["_run"] = f.parent.name
            if s.get("vram_peak_mib"):
                x["vram"].append(s["vram_peak_mib"] / 1024)

    # Korrektheit: jüngster Wert mit KV wie in der models.ini
    for f in sorted((results / "korrektheit").glob("*/summary.json"), reverse=True):
        for r in json.loads(f.read_text(encoding="utf-8")):
            if r.get("kv") != "preset" or "ppl" not in r or r.get("backend") not in ("vulkan", "rocm"):
                continue
            x = entry(r["model"], r["backend"])
            if x["ppl_delta"] is None and not x.get("ppl_ref"):
                if "delta_pct" in r:
                    x["ppl_delta"] = r["delta_pct"]
                else:
                    x["ppl_ref"] = True  # Vulkan ist die Referenz, keine eigene Abweichung

    out = []
    for x in E.values():
        per_task = {t: statistics.mean(v) for t, v in x["stars"].items()}
        out.append({
            "model": x["model"], "backend": x["backend"],
            "aufgaben": per_task,
            "qualitaet": _mean(per_task.values()),
            "bewertet": sum(len(v) for v in x["stars"].values()),
            "unbewertet": x["unrated"],
            "wh": {t: statistics.mean(v) for t, v in x["wh"].items()},
            "dauer": {t: statistics.mean(v) for t, v in x["dauer"].items()},
            "tok_wh": _mean(x["tok_wh"]),
            "perf": {**x["perf"], **({} if x["perf"].get("gen_tg") or not x["tg"]
                                    else {"gen_tg": statistics.mean(x["tg"]), "_tg_aus_aufgaben": True})},
            "vram_gb": max(x["vram"]) if x["vram"] else None,
            "ppl_delta": x["ppl_delta"], "ppl_ref": x.get("ppl_ref", False),
        })
    return out


def tasks_of(entries) -> list:
    return sorted({t for e in entries for t in e["aufgaben"]} | {t for e in entries for t in e["wh"]})


# ---------- Indizes relativ zur Auswahl ----------

def add_indices(entries, weights=(50, 30, 20), min_stars=3.0):
    best = {}
    for k in TEMPO_KEYS:
        vals = [e["perf"][k] for e in entries if e["perf"].get(k)]
        if vals:
            best[k] = min(vals) if k in LOWER_BETTER else max(vals)
    qualified = [e for e in entries if e["qualitaet"] is not None and e["qualitaet"] >= min_stars]
    best_wh = {}
    for t in tasks_of(entries):
        vals = [e["wh"][t] for e in qualified if e["wh"].get(t)]
        if vals:
            best_wh[t] = min(vals)

    for e in entries:
        ratios = []
        for k, b in best.items():
            v = e["perf"].get(k)
            if v:
                ratios.append(b / v if k in LOWER_BETTER else v / b)
        e["tempo"] = 100 * _geo(ratios) if ratios else None
        e["tempo_basis"] = len(ratios)
        if e in qualified:
            r = [best_wh[t] / e["wh"][t] for t in best_wh if e["wh"].get(t)]
            e["effizienz"] = 100 * _geo(r) if r else None
        else:
            e["effizienz"] = None
        e["wh_avg"] = _mean(e["wh"].values())
        e["dauer_avg"] = _mean(e["dauer"].values())

        parts = [(weights[0], e["qualitaet"] * 20 if e["qualitaet"] is not None else None),
                 (weights[1], e["tempo"]), (weights[2], e["effizienz"])]
        # ohne Mindestqualität zählt Effizienz als 0 statt zu fehlen, sonst würde schlechte Qualität belohnt
        if e["qualitaet"] is not None and e["effizienz"] is None and e["wh"]:
            parts[2] = (weights[2], 0.0)
        have = [(w, v) for w, v in parts if v is not None and w]
        e["gesamt"] = sum(w * v for w, v in have) / sum(w for w, _ in have) if have else None
        e["gesamt_basis"] = "".join(c for (w, v), c in zip(parts, "QTE") if v is not None and w)


# ---------- Wertungen ----------

def criteria(entries) -> dict:
    """Name -> (Bezeichnung, Wertfunktion, höher_ist_besser, Format)."""
    c = {
        "gesamt": ("Gesamt", lambda e: e["gesamt"], True, "{:.0f}"),
        "qualitaet": ("Ø Sterne", lambda e: e["qualitaet"], True, "{:.2f}"),
        "tempo": ("Tempo-Index", lambda e: e["tempo"], True, "{:.0f}"),
        "effizienz": ("Effizienz", lambda e: e["effizienz"], True, "{:.0f}"),
        "vram": ("VRAM GB", lambda e: e["vram_gb"], False, "{:.1f}"),
        "korrektheit": ("|PPL Δ| %", lambda e: None if e["ppl_delta"] is None else abs(e["ppl_delta"]), False, "{:.2f}"),
    }
    for t in tasks_of(entries):
        c[t] = (f"Sterne {t}", (lambda t: lambda e: e["aufgaben"].get(t))(t), True, "{:.1f}")
    for name, k in DISCIPLINES.items():
        label, unit, hi = next((lbl, u, h) for kk, lbl, u, h in PERF if kk == k)
        c[name] = (f"{label} {unit}", (lambda k: lambda e: e["perf"].get(k))(k), hi, "{:.1f}" if hi else "{:.2f}")
    return c


def apply_filters(entries, backend=None, models=None, max_vram=None, min_stars=None):
    out = entries
    if backend:
        out = [e for e in out if e["backend"] == backend]
    if models:
        out = [e for e in out if any(m.lower() in e["model"].lower() for m in models)]
    if max_vram:
        out = [e for e in out if e["vram_gb"] is None or e["vram_gb"] <= max_vram]
    if min_stars is not None:
        out = [e for e in out if e["qualitaet"] is not None and e["qualitaet"] >= min_stars]
    return out


def rank(entries, crit, per_model=False):
    label, fn, higher, fmt = criteria(entries)[crit]
    have = [e for e in entries if fn(e) is not None]

    def key(e):
        v = fn(e)
        tie = e["dauer"].get(crit) if crit in e["aufgaben"] else None
        return (-v if higher else v, tie if tie is not None else 1e9, -(e["gesamt"] or 0))
    have.sort(key=key)
    if per_model:
        seen, keep = set(), []
        for e in have:
            if e["model"] not in seen:
                seen.add(e["model"])
                keep.append(e)
        have = keep
    missing = [e for e in entries if fn(e) is None and (not per_model or e["model"] not in {h["model"] for h in have})]
    return label, fmt, have, missing


def build(args_ns) -> tuple:
    entries = collect()
    entries = apply_filters(entries, args_ns.backend, args_ns.modell, args_ns.max_vram)
    add_indices(entries, tuple(args_ns.gewichte), args_ns.min_sterne)
    return entries


def winners(entries, per_model=False) -> list:
    out = []
    for name, (label, *_rest) in criteria(entries).items():
        _, fmt, have, _ = rank(entries, name, per_model)
        if have:
            e = have[0]
            v = criteria(entries)[name][1](e)
            out.append((name, label, e, fmt.format(v), have[1] if len(have) > 1 else None))
    return out


# ---------- Ausgabe ----------

def _f(v, fmt="{:.1f}"):
    return "–" if v is None else fmt.format(v)


def _tempo(e):
    if e["tempo"] is None:
        return "–"
    return f"{e['tempo']:.0f}" + ("*" if e["perf"].get("_tg_aus_aufgaben") and e["tempo_basis"] == 1 else "")


COLS = [("Ø Sterne", lambda e: _f(e["qualitaet"], "{:.2f}")), ("Tempo", _tempo),
        ("Effiz.", lambda e: _f(e["effizienz"], "{:.0f}")), ("Ø Wh", lambda e: _f(e["wh_avg"])),
        ("Ø min", lambda e: _f(e["dauer_avg"])), ("tok/s", lambda e: _f(e["perf"].get("gen_tg"))),
        ("VRAM GB", lambda e: _f(e["vram_gb"])),
        ("PPL Δ%", lambda e: "Ref" if e["ppl_ref"] else ("–" if e["ppl_delta"] is None else f"{e['ppl_delta']:+.2f}"))]


def render_ranking_text(entries, crit, per_model, top=None) -> str:
    label, fmt, have, missing = rank(entries, crit, per_model)
    fn = criteria(entries)[crit][1]
    have = have[:top] if top else have
    out = [f"Rangliste nach {label}", ""]
    out.append(f"{'#':>2s}  {'Modell':26s} {'Backend':7s} {label[:14]:>14s} " + " ".join(f"{c:>7s}" for c, _ in COLS))
    for i, e in enumerate(have, 1):
        out.append(f"{i:>2d}  {e['model'][:26]:26s} {e['backend']:7s} {fmt.format(fn(e)):>14s} "
                   + " ".join(f"{g(e):>7s}" for _, g in COLS)
                   + (f"  ({e['unbewertet']} unbewertet)" if e["unbewertet"] else ""))
    if missing:
        out += ["", "Ohne Wert: " + ", ".join(f"{e['model']}|{e['backend']}" for e in missing)]
    return "\n".join(out)


def render_winners_text(entries, per_model) -> str:
    out = ["Sieger je Wertung", ""]
    for name, label, e, val, second in winners(entries, per_model):
        sec = f"   vor {second['model']}|{second['backend']}" if second else ""
        out.append(f"  {name:12s} {e['model'] + ' | ' + e['backend']:36s} {label}: {val}{sec}")
    out += ["", "Details: baenchie.py rangliste --nach <wertung>"]
    return "\n".join(out)


def explain(args_ns) -> str:
    w = args_ns.gewichte
    return (f"Gesamt = Qualität {w[0]} %, Tempo {w[1]} %, Effizienz {w[2]} %. Effizienz zählt erst ab "
            f"Ø {args_ns.min_sterne:g} Sternen, darunter als 0. Tempo und Effizienz sind relativ zum "
            "Besten der aktuellen Auswahl (100 = Bester). Tempo mit * beruht nur auf tok/s aus den "
            "Qualitätsaufgaben, weil für diese Kombination noch kein Parcours-Lauf vorliegt.")


def render_html(args_ns, entries) -> str:
    crit = args_ns.nach or "gesamt"
    crits = criteria(entries)
    if crit not in crits:
        crit = "gesamt"
    label, fmt, have, missing = rank(entries, crit, args_ns.pro_modell)
    fn = crits[crit][1]

    def opt(name, lbl, cur):
        return f"<option value='{html.escape(name)}'{' selected' if name == cur else ''}>{html.escape(lbl)}</option>"
    form = ("<form method=get style='margin:.5rem 0 1rem'>Wertung <select name=nach onchange='this.form.submit()'>"
            + "".join(opt(n, f"{n} – {c[0]}", crit) for n, c in crits.items()) + "</select> "
            "Backend <select name=backend onchange='this.form.submit()'>"
            + opt("", "beide", args_ns.backend or "") + opt("vulkan", "vulkan", args_ns.backend)
            + opt("rocm", "rocm", args_ns.backend) + "</select> "
            f"Modell enthält <input name=modell size=10 value='{html.escape(' '.join(args_ns.modell or []))}'> "
            f"max. VRAM GB <input name=max_vram size=4 value='{args_ns.max_vram or ''}'> "
            f"Mindest-Sterne Effizienz <input name=min_sterne size=3 value='{args_ns.min_sterne:g}'> "
            f"Gewichte Q/T/E <input name=gewichte size=8 value='{' '.join(str(x) for x in args_ns.gewichte)}'> "
            f"<label><input type=checkbox name=pro_modell value=1{' checked' if args_ns.pro_modell else ''}> "
            "nur bestes Backend je Modell</label> <button>Anwenden</button></form>")
    win = "".join(
        f"<tr><td><a href='?nach={html.escape(n)}'>{html.escape(n)}</a></td><td>{html.escape(e['model'])}</td>"
        f"<td>{e['backend']}</td><td>{html.escape(lbl)}: <b>{html.escape(v)}</b></td></tr>"
        for n, lbl, e, v, _ in winners(entries, args_ns.pro_modell))
    rows = "".join(
        f"<tr><td>{i}</td><td>{html.escape(e['model'])}</td><td>{e['backend']}</td><td><b>{html.escape(fmt.format(fn(e)))}</b></td>"
        + "".join(f"<td>{html.escape(g(e))}</td>" for _, g in COLS)
        + f"<td>{e['unbewertet'] or ''}</td></tr>" for i, e in enumerate(have, 1))
    miss = ("<p style='color:#888'>Ohne Wert: " + html.escape(", ".join(f"{e['model']}|{e['backend']}" for e in missing))
            + "</p>") if missing else ""
    return (
        "<!doctype html><meta charset=utf-8><title>baenchie · Rangliste</title>"
        "<style>body{font-family:sans-serif;margin:1rem}table{border-collapse:collapse;margin-bottom:1.5rem}"
        "td,th{border:1px solid #ccc;padding:.3rem .5rem;text-align:right}td:nth-child(-n+3){text-align:left}"
        "tr:nth-child(even){background:#f4f4f4}input,select{font-size:.9rem}</style>"
        "<p><a href='/'>← Übersicht</a> · <a href='/stats'>Statistik</a></p><h1>baenchie · Rangliste</h1>"
        f"{form}<h2>Sieger je Wertung</h2><table><tr><th>Wertung</th><th>Modell</th><th>Backend</th><th>Wert</th></tr>{win}</table>"
        f"<h2>Rangliste nach {html.escape(label)}</h2><table><tr><th>#</th><th>Modell</th><th>Backend</th>"
        f"<th>{html.escape(label)}</th>" + "".join(f"<th>{c}</th>" for c, _ in COLS)
        + f"<th>unbewertet</th></tr>{rows}</table>{miss}"
        f"<p style='color:#666;font-size:.9rem'>{html.escape(explain(args_ns))}</p>")


def parser():
    ap = argparse.ArgumentParser(prog="baenchie rangliste", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nach", help="Wertung (siehe oben); ohne: Sieger je Wertung")
    ap.add_argument("--backend", choices=["vulkan", "rocm"], help="nur dieses Backend")
    ap.add_argument("--modell", nargs="+", help="nur Modelle, deren Name einen dieser Texte enthält")
    ap.add_argument("--max-vram", type=float, help="nur Modelle bis zu diesem VRAM-Bedarf in GB")
    ap.add_argument("--min-sterne", type=float, default=3.0, help="Mindestqualität für die Effizienz (Standard 3)")
    ap.add_argument("--gewichte", type=float, nargs=3, default=[50, 30, 20], metavar=("Q", "T", "E"),
                    help="Gewichte für Gesamt: Qualität Tempo Effizienz (Standard 50 30 20)")
    ap.add_argument("--pro-modell", action="store_true", help="je Modell nur das bessere Backend")
    ap.add_argument("--top", type=int, help="nur die ersten N")
    ap.add_argument("--json", action="store_true", help="Rohdaten als JSON ausgeben")
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    entries = build(args)
    if not entries:
        print("Keine Ergebnisse gefunden (results/ ist leer).")
        return
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False, default=dict))
        return
    crits = criteria(entries)
    if args.nach and args.nach not in crits:
        raise SystemExit(f"Unbekannte Wertung {args.nach!r}. Möglich: {', '.join(crits)}")
    print(render_ranking_text(entries, args.nach, args.pro_modell, args.top) if args.nach
          else render_winners_text(entries, args.pro_modell))
    print("\n" + explain(args))
