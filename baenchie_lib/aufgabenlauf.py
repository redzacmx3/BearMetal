"""baenchie aufgaben: automatisch geprüfte Qualitätsaufgaben (Alltag und Grenzen).

Bereiche:
  code        Funktionen schreiben und Fehler beheben, geprüft mit versteckten Unit-Tests (in einer Sandbox)
  extraktion  Rechnung, Terminmail, Lieferavis, Adressänderung -> JSON, Feld für Feld geprüft
  kontext     Kontext-Leiter 8k–120k: neuesten Stand finden, Fakten verknüpfen, zusammenrechnen

Profile:
  schnell  4 Code-, 4 Extraktionsaufgaben, Kontext 8k/32k, je 1 Durchgang (etwa 5–15 min je Kombination)
  voll     10 Code-, 8 Extraktionsaufgaben, Kontext 8k–120k, je 3 Durchgänge mit verschiedenen Seeds

Alle Aufgaben entstehen aus einem Seed (Standard 1): gleiche Aufgaben für alle Modelle, wiederholbar,
mit --seed neue Zahlen und Namen. Jeder Bereich ergibt 0–5 Sterne (5 × Anteil gelöst) und fließt so
automatisch in die Qualität der Rangliste ein. Gemessen werden außerdem Dauer, Energie und VRAM.

Code des Modells läuft standardmäßig in einem Wegwerf-Container (python:3.12-alpine, ohne Netz,
schreibgeschützt, mit Limits).

Beispiele:
  sudo python3 baenchie.py aufgaben --models "Qwen4" "Inkling-2-Mini"
  sudo python3 baenchie.py aufgaben --models "Qwen4" --profil voll --backends vulkan
  sudo python3 baenchie.py aufgaben --selbsttest          # Prüfer und Sandbox ohne GPU testen
  python3 baenchie.py aufgaben --zeige extraktion/rechnung-1
"""
import argparse
import datetime
import html
import json
import pathlib
import statistics
import time
from urllib.parse import quote

from . import aufgaben as A
from .aufgaben.sandbox import Sandbox
from .common import (Sampler, add_common_args, find_amd_device, find_power_file, finish, resolve_compose,
                     restart_backend, slug)
from .parcours import post


class Env:
    def __init__(self, sandbox):
        self.sandbox = sandbox


def ask(args, model, prompt, max_tokens, seed) -> dict:
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
               "seed": seed, "stream": False}
    if args.greedy:
        payload["temperature"] = 0
    data, wall = post(f"http://127.0.0.1:{args.port}", payload, args.timeout)
    t = data.get("timings", {})
    ch = data["choices"][0]
    return {"content": ch["message"].get("content") or "", "reasoning": ch["message"].get("reasoning_content") or "",
            "finish": ch.get("finish_reason", ""), "wall_s": wall, "prompt_tok": t.get("prompt_n", 0),
            "gen_tok": t.get("predicted_n", 0), "tg_tok_s": t.get("predicted_per_second", 0),
            "pp_tok_s": t.get("prompt_per_second", 0)}


def all_tasks(args, bereich):
    reps = A.PROFILES[args.profil]["wiederholungen"]
    return [(r, t) for r in range(reps) for t in A.generate(bereich, args.profil, args.seed + r)]


# ---------- Ein Modell auf einem Backend ----------

def run_combo(args, dev, backend, model, outdir, env):
    print(f"\n=== {backend} | {model} ===", flush=True)
    rows, attempts = [], []
    if not args.ohne_neustart:
        restart_backend(args, backend)
    t0 = time.monotonic()
    try:
        ask(args, model, "Hallo", 8, 1)
        load_s = round(time.monotonic() - t0, 1)
    except Exception as e:
        print("  Laden fehlgeschlagen:", e)
        return [{"model": model, "backend": backend, "aufgabe": b, "error": f"load: {str(e)[:200]}"}
                for b in args.bereiche], attempts
    print(f"  geladen in {load_s} s", flush=True)

    adir = outdir / "antworten" / backend / slug(model)
    adir.mkdir(parents=True, exist_ok=True)
    for bereich in args.bereiche:
        todo = all_tasks(args, bereich)
        answers = []
        sampler = Sampler(dev) if dev else None
        if sampler:
            sampler.start()
        for rep, task in todo:
            try:
                r = ask(args, model, task.prompt, task.max_tokens or args.max_tokens, task.seed)
            except Exception as e:
                msg = str(e)
                r = {"error": msg[:300], "zu_lang": "exceed" in msg.lower() or "context" in msg.lower()}
            answers.append((rep, task, r))
            state = "zu lang" if r.get("zu_lang") else (r.get("error", "")[:60] or
                                                        f"{r['gen_tok']} Tokens, {r['wall_s']:.0f} s, {r['finish']}")
            print(f"  {task.id} #{rep + 1}: {state}", flush=True)
        if sampler:
            sampler.stop()

        scores, kurve = [], {}
        for rep, task, r in answers:
            fname = f"{task.id.replace('/', '_')}-{rep + 1}.md"
            a = {"model": model, "backend": backend, "bereich": bereich, "aufgabe": task.id, "durchgang": rep + 1,
                 "seed": task.seed, "datei": f"antworten/{backend}/{slug(model)}/{fname}", **task.meta}
            if r.get("zu_lang"):
                a.update(status="zu lang", detail=r["error"])
            elif r.get("error"):
                a.update(status="Fehler", score=0.0, detail=r["error"])
            elif r["finish"] == "length":
                a.update(status="Token-Limit", score=0.0, detail="Antwort am Token-Limit abgeschnitten")
            else:
                score, detail = task.check(r["content"], env)
                a.update(status="ok" if score == 1 else "teilweise" if score > 0 else "falsch",
                         score=round(score, 3), detail=detail)
            for k in ("wall_s", "prompt_tok", "gen_tok", "tg_tok_s", "pp_tok_s", "finish"):
                if k in r:
                    a[k] = round(r[k], 2) if isinstance(r[k], float) else r[k]
            (adir / fname).write_text(
                f"# {task.id} · Durchgang {rep + 1} · Seed {task.seed}\n\n## Aufgabe\n\n{task.prompt[:4000]}"
                f"{' […]' if len(task.prompt) > 4000 else ''}\n\n## Bewertung\n\n{a.get('status')}: {a.get('detail', '')}\n\n"
                + (f"## Denkprozess\n\n{r['reasoning']}\n\n" if r.get("reasoning") else "")
                + f"## Antwort\n\n{r.get('content', r.get('error', ''))}\n", encoding="utf-8")
            attempts.append(a)
            if "score" in a:
                scores.append(a["score"])
                if "laenge_k" in a:
                    kurve.setdefault(str(a["laenge_k"]), []).append(a["score"])
            elif "laenge_k" in a:
                kurve.setdefault(str(a["laenge_k"]), [])

        done = [a for a in attempts if a["bereich"] == bereich and a["model"] == model and a["backend"] == backend]
        gen = [a for a in done if a.get("gen_tok")]
        mean = statistics.mean(scores) if scores else 0.0
        row = {"model": model, "backend": backend, "aufgabe": bereich, "profil": args.profil,
               "suite": A.SUITE_VERSION, "seed": args.seed, "stars_auto": round(5 * mean, 2),
               "score": round(mean, 3), "n": len(scores), "geloest": sum(s == 1 for s in scores),
               "zu_lang": sum(a.get("status") == "zu lang" for a in done),
               "token_limit": sum(a.get("status") == "Token-Limit" for a in done),
               "load_s": 0, "wall_s": round(sum(a.get("wall_s", 0) for a in done), 1), "modell_load_s": load_s,
               "gen_tok": sum(a.get("gen_tok", 0) for a in gen),
               "tg_tok_s": round(statistics.mean(a["tg_tok_s"] for a in gen), 1) if gen else None}
        if sampler:
            row.update(energy_wh=round(sampler.energy_j / 3600, 2), vram_peak_mib=round(sampler.peak_vram),
                       power_peak_w=round(sampler.peak_power))
        if kurve:
            row["kurve"] = {k: (round(statistics.mean(v), 3) if v else None) for k, v in kurve.items()}
        if not scores:
            row["error"] = "keine auswertbare Antwort"
        rows.append(row)
        print(f"  → {bereich}: {row['stars_auto']:.1f} Sterne ({row['geloest']}/{row['n']} gelöst)"
              + (f", Kurve {row['kurve']}" if kurve else ""), flush=True)
    return rows, attempts


# ---------- Bericht ----------

def write_report(rows, attempts, outdir, args):
    (outdir / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    (outdir / "attempts.json").write_text(json.dumps(attempts, indent=2, ensure_ascii=False), encoding="utf-8")
    combos = list(dict.fromkeys((r["model"], r["backend"]) for r in rows))
    bereiche = list(dict.fromkeys(r["aufgabe"] for r in rows))
    get = {(r["model"], r["backend"], r["aufgabe"]): r for r in rows}

    def cell(r):
        if not r:
            return "<td></td>"
        if r.get("error") and not r.get("n"):
            return f"<td class=bad title='{html.escape(r['error'])}'>Fehler</td>"
        extra = []
        if r.get("token_limit"):
            extra.append(f"{r['token_limit']}× Token-Limit")
        if r.get("zu_lang"):
            extra.append(f"{r['zu_lang']}× zu lang")
        if r.get("energy_wh") is not None:
            extra_e = f" · {r['energy_wh']} Wh"
        else:
            extra_e = ""
        hint = ", " + ", ".join(extra) if extra else ""
        return (f"<td><b>{r['stars_auto']:.1f}</b> ★ <small>{r['geloest']}/{r['n']} gelöst{hint}"
                f"<br>{r['wall_s'] / 60:.1f} min{extra_e}</small></td>")

    head = "".join(f"<th>{html.escape(b)}</th>" for b in bereiche)
    body = "".join(f"<tr><td>{html.escape(m)}</td><td>{b}</td>" + "".join(cell(get.get((m, b, x))) for x in bereiche)
                   + "</tr>" for m, b in combos)
    lengths = sorted({k for r in rows for k in r.get("kurve", {})}, key=int)
    kurve = ""
    if lengths:
        def kcell(v):
            if v is None:
                return "zu lang"
            return f"{v * 100:.0f} %" if isinstance(v, (int, float)) else "–"
        kb = ""
        for m, b in combos:
            k_row = get.get((m, b, "kontext"), {}).get("kurve")
            if k_row:
                kb += (f"<tr><td>{html.escape(m)}</td><td>{b}</td>"
                       + "".join(f"<td>{kcell(k_row.get(k, '–'))}</td>" for k in lengths) + "</tr>")
        kurve = ("<h2>Kontext-Leiter</h2><table><tr><th>Modell</th><th>Backend</th>"
                 + "".join(f"<th>{k}k</th>" for k in lengths) + f"</tr>{kb}</table>")
    det = ""
    for a in attempts:
        pct = f"{a['score'] * 100:.0f} %" if "score" in a else ""
        cls = a.get("status", "").replace(" ", "-")
        det += (f"<tr class='{cls}'><td>{html.escape(a['model'])}</td><td>{a['backend']}</td>"
                f"<td><a href='{quote(a['datei'])}'>{html.escape(a['aufgabe'])} #{a['durchgang']}</a></td>"
                f"<td>{html.escape(a.get('status', ''))}</td><td>{pct}</td><td>{a.get('gen_tok', '')}</td>"
                f"<td>{a.get('wall_s', '')}</td><td class=l>{html.escape(a.get('detail', ''))}</td></tr>")
    (outdir / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>baenchie · Aufgaben</title>"
        "<style>body{font-family:sans-serif;margin:1rem}table{border-collapse:collapse;margin-bottom:1.5rem}"
        "td,th{border:1px solid #ccc;padding:.3rem .5rem;text-align:right;vertical-align:top}"
        "td:nth-child(-n+2),td.l{text-align:left}td.l{font-size:.8rem;max-width:40rem}.bad,.falsch td:nth-child(4),"
        ".Fehler td:nth-child(4),.Token-Limit td:nth-child(4){color:#b00}.ok td:nth-child(4){color:#080}"
        "small{color:#666}</style>"
        f"<p><a href='/'>← Übersicht</a> · <a href='/rangliste'>Rangliste</a></p>"
        f"<h1>baenchie · Aufgaben</h1><p>{datetime.datetime.now():%Y-%m-%d %H:%M} · Profil {args.profil} · "
        f"Seed {args.seed} · Aufgabensatz v{A.SUITE_VERSION}</p>"
        f"<table><tr><th>Modell</th><th>Backend</th>{head}</tr>{body}</table>{kurve}"
        "<h2>Einzelne Aufgaben</h2><table><tr><th>Modell</th><th>Backend</th><th>Aufgabe</th><th>Status</th>"
        f"<th>Punkte</th><th>Tokens</th><th>s</th><th>Detail</th></tr>{det}</table>", encoding="utf-8")


# ---------- Selbsttest und Anzeige ----------

def selbsttest(args):
    env = Env(Sandbox(args.sandbox))
    env.sandbox.prepare()
    bad = 0
    for bereich in A.BEREICHE:
        for seed in (args.seed, args.seed + 1):
            for t in A.generate(bereich, "voll", seed):
                good, gd = t.check(t.reference, env)
                wrong, _ = t.check("Ich weiß es nicht.", env)
                ok = good == 1 and wrong == 0
                bad += not ok
                print(f"  {'ok ' if ok else 'FEHLER'} {t.id:28s} Seed {seed}  Referenz {good:.2f}  leer {wrong:.2f}"
                      + ("" if good == 1 else f"  {gd}"), flush=True)
    print("\nSelbsttest bestanden." if not bad else f"\n{bad} Prüfer fehlerhaft.")
    return bad == 0


def zeige(args):
    for bereich in A.BEREICHE:
        for t in A.generate(bereich, "voll", args.seed):
            if t.id == args.zeige or t.id.startswith(args.zeige + "-"):
                print(f"=== {t.id} (Seed {args.seed}) ===\n\n{t.prompt}\n\n--- Referenz ---\n{t.reference}")
                return
    ids = [t.id for b in A.BEREICHE for t in A.generate(b, "voll", args.seed)]
    raise SystemExit(f"Unbekannte Aufgabe. Vorhanden: {', '.join(ids)}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="baenchie aufgaben", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, "aufgaben")
    ap.add_argument("--profil", choices=list(A.PROFILES), default="schnell")
    ap.add_argument("--bereiche", nargs="+", choices=A.BEREICHE, default=A.BEREICHE)
    ap.add_argument("--seed", type=int, default=1, help="Startwert für die Aufgaben (Standard 1, gleich für alle Modelle)")
    ap.add_argument("--max-tokens", type=int, default=16384, help="Grenze je Antwort (Thinking braucht viel)")
    ap.add_argument("--greedy", action="store_true", help="temperature 0 statt der Sampling-Werte aus der models.ini")
    ap.add_argument("--sandbox", choices=["docker", "lokal"], default="docker",
                    help="wo Modell-Code läuft (lokal nur zum Testen auf dem eigenen Rechner)")
    ap.add_argument("--selbsttest", action="store_true", help="Prüfer mit Referenzlösungen testen, ohne Modell")
    ap.add_argument("--zeige", metavar="AUFGABE", help="Prompt und Referenz einer Aufgabe zeigen, z. B. code/rle")
    ap.add_argument("--ohne-neustart", action="store_true",
                    help="laufenden Server nutzen, Backend nicht wechseln (nur das erste aus --backends)")
    args = ap.parse_args(argv)

    if args.zeige:
        return zeige(args)
    if args.selbsttest:
        raise SystemExit(0 if selbsttest(args) else 1)

    if args.ohne_neustart:
        args.backends = args.backends[:1]
    else:
        resolve_compose(args)
    try:
        dev = find_amd_device()
        print(f"GPU: {dev.resolve()}  Leistungssensor: {find_power_file(dev)}")
    except SystemExit:
        if not args.ohne_neustart:
            raise
        dev = None
    env = Env(Sandbox(args.sandbox))
    env.sandbox.prepare()
    now = datetime.datetime.now()
    outdir = pathlib.Path(args.out) / now.strftime("%Y%m%d-%H%M")
    if outdir.exists():
        outdir = pathlib.Path(args.out) / now.strftime("%Y%m%d-%H%M%S")
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"Profil {args.profil}, Seed {args.seed}, Bereiche {', '.join(args.bereiche)}. Ausgabe: {outdir}")

    rows, attempts = [], []
    try:
        for backend in args.backends:
            for model in args.models:
                r, a = run_combo(args, dev, backend, model, outdir, env)
                rows += r
                attempts += a
                write_report(rows, attempts, outdir, args)
    finally:
        if not args.ohne_neustart:
            finish(args)
    print(f"\nFertig: {outdir / 'index.html'}")
