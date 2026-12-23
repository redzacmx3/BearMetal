"""BearMetal aufgaben: automatisch geprüfte Qualitätsaufgaben (Alltag und Grenzen).

Bereiche:
  code        Funktionen schreiben und Fehler beheben, geprüft mit versteckten Unit-Tests (in einer Sandbox)
  extraktion  Rechnung, Terminmail, Lieferavis, Adressänderung -> JSON, Feld für Feld geprüft
  kontext     Kontext-Leiter 8k–120k: neuesten Stand finden, Fakten verknüpfen, zusammenrechnen
  agent       mehrstufige Aufgaben mit Werkzeug-Aufrufen (Lager, Kunden, Kalender); geprüft wird der Endzustand.
              Braucht einen llama-server mit Werkzeug-Unterstützung (--jinja).

Profile:
  schnell  4 Code- (2 schwer), 4 Extraktionsaufgaben, Kontext 8k/32k, 2 Agenten-Szenarien, je 1 Durchgang
  voll     14 Code-, 8 Extraktionsaufgaben, Kontext 8k–120k, 4 Agenten-Szenarien, je 3 Durchgänge

Alle Aufgaben entstehen aus einem Seed (Standard 1): gleiche Aufgaben für alle Modelle, wiederholbar,
mit --seed neue Zahlen und Namen. Jeder Bereich ergibt 0–5 Sterne (5 × Anteil gelöst) und fließt so
automatisch in die Qualität der Rangliste ein. Gemessen werden außerdem Dauer, Energie und VRAM.

Code des Modells läuft standardmäßig in einem Wegwerf-Container (python:3.12-alpine, ohne Netz,
schreibgeschützt, mit Limits).

Beispiele:
  sudo python3 bearmetal.py aufgaben --models "Qwen4" "Inkling-2-Mini"
  sudo python3 bearmetal.py aufgaben --models "Qwen4" --profil voll --backends vulkan
  sudo python3 bearmetal.py aufgaben --selbsttest          # Prüfer und Sandbox ohne GPU testen
  python3 bearmetal.py aufgaben --zeige extraktion/rechnung-1
"""
import argparse
import datetime
import html
import json
import pathlib
import statistics
import subprocess
import time
from urllib.parse import quote

from . import aufgaben as A
from . import streuung, ui
from .aufgaben.sandbox import Sandbox
from .common import (Sampler, bench_lock, add_common_args, find_amd_device, find_power_file, finish, give_back,
                     json_schreiben, limit, llama_ausfall, resolve_compose, restart_backend, slug, token_limits)
from .parcours import post


class Env:
    def __init__(self, sandbox, world=None):
        self.sandbox = sandbox
        self.world = world


MAX_SCHRITTE = 20


def ask_agent(args, model, task, max_tokens, sandbox=None) -> dict:
    """Werkzeug-Schleife: Modell ruft Werkzeuge, wir führen sie in einer frischen Testumgebung aus."""
    world = task.world_factory(sandbox=sandbox)
    msgs = [{"role": "user", "content": task.prompt}]
    log, tot = [], {"wall_s": 0.0, "prompt_tok": 0, "gen_tok": 0, "pred_ms": 0.0, "pp_ms": 0.0}
    content, reasoning, finish = "", "", ""
    for schritt in range(1, task.meta.get("max_schritte", MAX_SCHRITTE) + 1):
        payload = {"model": model, "messages": msgs, "tools": task.tools, "tool_choice": "auto",
                   "max_tokens": max_tokens, "seed": task.seed, "stream": False}
        if args.greedy:
            payload["temperature"] = 0
        try:
            data, wall = post(f"http://127.0.0.1:{args.port}", payload, args.timeout)
        except RuntimeError as e:
            if "jinja" in str(e).lower():
                raise RuntimeError(f"Server ohne Werkzeug-Unterstützung (llama-server mit --jinja starten): {e}")
            raise
        t = data.get("timings", {})
        tot["wall_s"] += wall
        tot["prompt_tok"] += t.get("prompt_n", 0)
        tot["gen_tok"] += t.get("predicted_n", 0)
        tot["pred_ms"] += t.get("predicted_ms", 0)
        tot["pp_ms"] += t.get("prompt_ms", 0)
        ch = data["choices"][0]
        m = ch["message"]
        finish = ch.get("finish_reason", "")
        if m.get("reasoning_content"):
            reasoning += f"[Schritt {schritt}] {m['reasoning_content']}\n\n"
        calls = m.get("tool_calls") or []
        if not calls or finish == "length":
            content = m.get("content") or ""
            break
        msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        for c in calls:
            name = c.get("function", {}).get("name", "")
            raw = c.get("function", {}).get("arguments") or "{}"
            try:
                a = json.loads(raw) if isinstance(raw, str) else raw
                res = world.call(name, a) if isinstance(a, dict) else {"fehler": "Argumente müssen ein Objekt sein"}
            except json.JSONDecodeError:
                a, res = raw, {"fehler": "Argumente sind kein gültiges JSON"}
            out = json.dumps(res, ensure_ascii=False, default=str)
            log.append(f"{schritt}. `{name}({json.dumps(a, ensure_ascii=False)})` → `{out[:400]}`")
            msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "name": name, "content": out})
    else:
        finish = "schritte"
    gen_s = tot["pred_ms"] / 1000
    return {"content": content, "reasoning": reasoning, "finish": finish, "wall_s": tot["wall_s"],
            "prompt_tok": tot["prompt_tok"], "gen_tok": tot["gen_tok"],
            "tg_tok_s": tot["gen_tok"] / gen_s if gen_s else 0,
            "pp_tok_s": tot["prompt_tok"] / (tot["pp_ms"] / 1000) if tot["pp_ms"] else 0,
            "world": world, "protokoll": log, "schritte": schritt}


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

def _grenzen(args) -> str:
    werte = {limit(args, m) for m in args.models}
    if len(werte) == 1:
        return str(werte.pop())
    return "je Modell (" + ", ".join(f"{m} {limit(args, m)}" for m in args.models) + ")"


def run_combo(args, dev, backend, model, outdir, env):
    print(f"\n=== {backend} | {model} · Token-Grenze {limit(args, model)} ===", flush=True)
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
                if task.tools:
                    r = ask_agent(args, model, task, task.max_tokens or limit(args, model), env.sandbox)
                else:
                    r = ask(args, model, task.prompt, task.max_tokens or limit(args, model), task.seed)
            except Exception as e:
                msg = str(e)
                ausfall = llama_ausfall(e)
                r = {"error": msg[:300], "ausfall": ausfall,
                     "zu_lang": not ausfall and ("exceed" in msg.lower() or "context" in msg.lower())}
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
            if r.get("ausfall"):
                a.update(status="llama ausgefallen", detail=r["error"])
            elif r.get("zu_lang"):
                a.update(status="zu lang", detail=r["error"])
                if "laenge_k" not in task.meta:  # nur die Kontext-Leiter prüft Längen, die nicht passen müssen
                    a["score"] = 0.0
            elif r.get("error"):
                a.update(status="Fehler", score=0.0, detail=r["error"])
            elif r["finish"] == "length":
                a.update(status="Token-Limit", score=0.0, detail="Antwort am Token-Limit abgeschnitten")
            elif r["finish"] == "schritte":
                a.update(status="falsch", score=0.0,
                         detail=f"nach {task.meta.get('max_schritte', MAX_SCHRITTE)} Schritten nicht fertig")
            else:
                try:
                    score, detail = task.check(r["content"], Env(env.sandbox, r.get("world")))
                except (OSError, subprocess.SubprocessError):  # Docker oder Platte, nicht die Antwort: Lauf abbrechen
                    raise
                except Exception as e:  # z. B. eine Zahl, wo eine Liste verlangt war: falsch, aber kein Grund aufzuhören
                    score, detail = 0.0, f"Antwort nicht auswertbar ({type(e).__name__}: {str(e)[:200]})"
                a.update(status="ok" if score == 1 else "teilweise" if score > 0 else "falsch",
                         score=round(score, 3), detail=detail)
            for k in ("wall_s", "prompt_tok", "gen_tok", "tg_tok_s", "pp_tok_s", "finish", "schritte"):
                if k in r:
                    a[k] = round(r[k], 2) if isinstance(r[k], float) else r[k]
            (adir / fname).write_text(
                f"# {task.id} · Durchgang {rep + 1} · Seed {task.seed}\n\n## Aufgabe\n\n{task.prompt[:4000]}"
                f"{' […]' if len(task.prompt) > 4000 else ''}\n\n## Bewertung\n\n{a.get('status')}: {a.get('detail', '')}\n\n"
                + ("## Werkzeug-Aufrufe\n\n" + "\n".join(f"- {x}" for x in r["protokoll"]) + "\n\n"
                   if r.get("protokoll") is not None else "")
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
               "suite": A.VERSIONEN[bereich], "satz": A.SATZ, "max_tokens": limit(args, model),
               "seed": args.seed, "stars_auto": round(5 * mean, 2),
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
        ausfall = sum(a["status"] == "llama ausgefallen" for a in done)
        if ausfall:  # der Rest allein wäre ein geschönter oder zufälliger Schnitt
            row.update(ausfall=ausfall, error=f"llama ausgefallen bei {ausfall} von {len(done)} Aufgaben, Bereich zählt nicht")
        elif not scores:
            row["error"] = "keine auswertbare Antwort"
        row.update(streuung.kennzahlen(done).get((model, backend, bereich), {}))
        rows.append(row)
        print(f"  → {bereich}: {row['stars_auto']:.1f} Sterne"
              + (f" ± {row['ci95']:.1f}" if row.get("ci95") is not None else "")
              + f" ({row['geloest']}/{row['n']} gelöst"
              + (f", {row['konstant'] * 100:.0f} % in allen Durchgängen" if row.get("konstant") is not None else "")
              + ")"
              + (f", Kurve {row['kurve']}" if kurve else ""), flush=True)
    return rows, attempts


# ---------- Bericht ----------

def write_report(rows, attempts, outdir, args):
    json_schreiben(outdir / "results.json", rows)
    json_schreiben(outdir / "attempts.json", attempts)
    combos = list(dict.fromkeys((r["model"], r["backend"]) for r in rows))
    bereiche = list(dict.fromkeys(r["aufgabe"] for r in rows))
    get = {(r["model"], r["backend"], r["aufgabe"]): r for r in rows}

    def cell(r):
        if not r:
            return "<td></td>"
        if r.get("error") and (r.get("ausfall") or not r.get("n")):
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
        if r.get("konstant") is not None:
            hint += f", {r['konstant'] * 100:.0f} % immer"
        ci = f" <small>± {r['ci95']:.1f}</small>" if r.get("ci95") is not None else ""
        return (f"<td><b>{r['stars_auto']:.1f}</b> ★{ci} <small>{r['geloest']}/{r['n']} gelöst{hint}"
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
    (outdir / "index.html").write_text(ui.page(
        "BearMetal · Aufgaben",
        f"<h1>Aufgaben</h1><p class=muted>{datetime.datetime.now():%Y-%m-%d %H:%M} · Profil {args.profil} · "
        f"Seed {args.seed} · Aufgabensatz {A.SATZ} (" + ", ".join(f"{b} v{v}" for b, v in A.VERSIONEN.items()
                                                       if b in bereiche) + f") · Token-Grenze {html.escape(_grenzen(args))}</p>"
        f"<table><tr><th>Modell</th><th>Backend</th>{head}</tr>{body}</table>{kurve}"
        "<h2>Einzelne Aufgaben</h2><table><tr><th>Modell</th><th>Backend</th><th>Aufgabe</th><th>Status</th>"
        f"<th>Punkte</th><th>Tokens</th><th>s</th><th>Detail</th></tr>{det}</table>", "berichte",
        "td{text-align:right}td:nth-child(-n+2),td.l{text-align:left}td.l{font-size:.8rem;max-width:40rem}"
        "td.bad,.falsch td:nth-child(4),.Fehler td:nth-child(4),.Token-Limit td:nth-child(4){color:var(--bad)}"
        ".ok td:nth-child(4){color:var(--ok)}"), encoding="utf-8")


# ---------- Selbsttest und Anzeige ----------

def selbsttest(args):
    env = Env(Sandbox(args.sandbox))
    env.sandbox.prepare()
    bad = 0
    for bereich in _alle():
        for seed in (args.seed, args.seed + 1):
            try:
                tasks = A.generate(bereich, "voll", seed)
            except ValueError as e:  # fehlerhafter eigener Fall
                print(f"  FEHLER {bereich}: {e}", flush=True)
                bad += 1
                break
            for t in tasks:
                if t.tools:  # Agent: Referenz-Aufrufe ausführen, dann prüfen; leere Umgebung muss 0 ergeben
                    w = t.world_factory(sandbox=env.sandbox)
                    for c, a in t.reference_calls:
                        w.call(c, a)
                    good, gd = t.check(t.reference, Env(env.sandbox, w))
                    wrong, _ = t.check("Ich weiß es nicht.", Env(env.sandbox, t.world_factory(sandbox=env.sandbox)))
                else:
                    good, gd = t.check(t.reference, env)
                    wrong, _ = t.check("Ich weiß es nicht.", env)
                ok = good == 1 and wrong == 0
                bad += not ok
                print(f"  {'ok ' if ok else 'FEHLER'} {t.id:28s} Seed {seed}  Referenz {good:.2f}  leer {wrong:.2f}"
                      + ("" if good == 1 else f"  {gd}"), flush=True)
                # zusätzliche Prüfungen einer Aufgabe (Werkstatt: Fall fair gebaut, Teil-Korrekturen ergeben 0)
                for name, ok2, d in (getattr(t, "pruefungen", None) or (lambda s: []))(env.sandbox):
                    bad += not ok2
                    print(f"  {'ok ' if ok2 else 'FEHLER'} {t.id:28s} Seed {seed}  {name}"
                          + ("" if ok2 else f"  {d}"), flush=True)
    print("\nSelbsttest bestanden." if not bad else f"\n{bad} Prüfer fehlerhaft.")
    return bad == 0


def _alle():
    return A.bereiche_alle() if hasattr(A, "bereiche_alle") else list(A.BEREICHE)


def zeige(args):
    for bereich in _alle():
        for t in A.generate(bereich, "voll", args.seed):
            if t.id == args.zeige or t.id.startswith(args.zeige + "-"):
                print(f"=== {t.id} (Seed {args.seed}) ===\n\n{t.prompt}\n\n--- Referenz ---\n{t.reference}")
                return
    ids = [t.id for b in _alle() for t in A.generate(b, "voll", args.seed)]
    raise SystemExit(f"Unbekannte Aufgabe. Vorhanden: {', '.join(ids)}")


def main(argv=None):
    global A
    ap = argparse.ArgumentParser(prog="bearmetal aufgaben", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, "aufgaben")
    ap.add_argument("--profil", choices=list(A.PROFILES), default="schnell")
    ap.add_argument("--satz", choices=["aktuell", "v2"], default="aktuell",
                    help="Aufgabensatz: aktuell (neueste Version je Bereich) oder der eingefrorene v2 vom 06.12.2026")
    ap.add_argument("--bereiche", nargs="+", choices=A.BEREICHE + A.OPTIONAL,
                    help="Standard: alle Bereiche des Satzes; eigene (Fälle aus eigene/) nur auf Wunsch")
    ap.add_argument("--seed", type=int, default=1, help="Startwert für die Aufgaben (Standard 1, gleich für alle Modelle)")
    ap.add_argument("--max-tokens", type=int,
                    help="Grenze je Antwort für alle Modelle. Ohne: n-predict des Presets aus der models.ini, sonst "
                         "32768 (aktuell, genug für Thinking) bzw. 16384 (v2, wie damals)")
    ap.add_argument("--greedy", action="store_true", help="temperature 0 statt der Sampling-Werte aus der models.ini")
    ap.add_argument("--sandbox", choices=["docker", "lokal"], default="docker",
                    help="wo Modell-Code läuft (lokal nur zum Testen auf dem eigenen Rechner)")
    ap.add_argument("--selbsttest", action="store_true", help="Prüfer mit Referenzlösungen testen, ohne Modell")
    ap.add_argument("--zeige", metavar="AUFGABE", help="Prompt und Referenz einer Aufgabe zeigen, z. B. code/rle")
    ap.add_argument("--ohne-neustart", action="store_true",
                    help="laufenden Server nutzen, Backend nicht wechseln (nur das erste aus --backends)")
    args = ap.parse_args(argv)
    if args.satz == "v2":
        from . import aufgaben_v2 as A
    args.bereiche = args.bereiche or list(A.BEREICHE)
    fremd = [b for b in args.bereiche if b not in _alle()]
    if fremd == ["eigene"] and args.satz != "v2":
        ap.error("Bereich eigene: keine Fälle in eigene/ (Dateien mit _ am Anfang sind nur Beispiele)")
    if fremd:
        ap.error(f"Bereich {', '.join(fremd)} gibt es im Satz {args.satz} nicht")
    if "eigene" in args.bereiche:
        try:
            A.generate("eigene", "voll", 0)
        except ValueError as e:
            ap.error(f"Bereich eigene: {e}")
    fest = args.max_tokens is not None
    args.max_tokens = args.max_tokens or (16384 if args.satz == "v2" else 32768)
    args.limits = {}

    if args.zeige:
        return zeige(args)
    if args.selbsttest:
        raise SystemExit(0 if selbsttest(args) else 1)

    bench_lock()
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
    if not fest and args.satz != "v2":
        args.limits = token_limits(args)
        if args.limits:
            print("Token-Grenze aus models.ini: " + ", ".join(f"{m} {limit(args, m)}" for m in args.models))
    env = Env(Sandbox(args.sandbox))
    env.sandbox.prepare()
    now = datetime.datetime.now()
    outdir = pathlib.Path(args.out) / now.strftime("%Y%m%d-%H%M")
    if outdir.exists():
        outdir = pathlib.Path(args.out) / now.strftime("%Y%m%d-%H%M%S")
    i, base = 2, outdir
    while outdir.exists():
        outdir = base.with_name(f"{base.name}-{i}")
        i += 1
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
        else:
            give_back(args.out)
    print(f"\nFertig: {outdir / 'index.html'}")
