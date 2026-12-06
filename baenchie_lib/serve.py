"""baenchie serve: Ergebnisse im Browser ansehen und Giraffen direkt mit Sternen bewerten.

Startet einen kleinen Webserver auf dem Ergebnisordner:
  /             Übersicht aller Läufe
  /giraffe/<lauf>/  Giraffen eines Laufs mit klickbaren Sternen (0–5), wird sofort gespeichert
  /stats        Statistik (wie baenchie.py stats)
  /rangliste    Bestenlisten mit Filtern und Empfehlungen je Einsatzgebiet
  /lauf         Läufe in eine Warteschlange stellen (Aufgaben, Giraffe, Parcours, Korrektheit, Selbsttest),
                Serverstatus, Live-Log. Es arbeitet immer nur ein Job; Jobs laufen ohne Browser weiter.

Ohne Anmeldung, daher nur im Heimnetz betreiben. Zum Ansehen und Bewerten reicht ein normaler Benutzer.
Zum Starten von Läufen braucht serve Docker-Rechte: mit sudo starten (Dateien bekommen trotzdem deinen
Benutzer) oder den Benutzer in die Gruppe docker aufnehmen.

Beispiel:
  python3 baenchie.py serve            # http://<server>:8090
  sudo python3 baenchie.py serve       # mit Lauf-Start über /lauf
  python3 baenchie.py serve --port 8091 --bind 127.0.0.1
"""
import argparse
import contextlib
import html
import io
import http.server
import json
import re
import urllib.parse
from urllib.parse import quote

from . import jobs, rangliste
from . import ratings as rt
from . import stats
from .common import slug
from .lauf_page import PAGE as LAUF_PAGE

RESULTS = stats.RESULTS
RUN_RE = re.compile(r"^[0-9]{8}-[0-9]{4}$")

STYLE = ("<style>body{font-family:sans-serif;margin:1rem}table{border-collapse:collapse}"
         "td,th{border:1px solid #ccc;padding:.3rem .5rem;text-align:right}"
         "td:nth-child(-n+2){text-align:left}tr:nth-child(even){background:#f4f4f4}"
         ".st button{border:0;background:none;font-size:1.3rem;cursor:pointer;color:#ccc;padding:0 .05rem}"
         ".st button.on{color:#e8a200}.st button.zero{font-size:.9rem;color:#888}.st button.zero.on{color:#b00;font-weight:bold}"
         ".st .src{font-size:.75rem;color:#888;margin-left:.3rem}</style>")

SCRIPT = """<script>
async function rate(el, stars){
  const td = el.closest('td'); const d = td.dataset;
  const r = await fetch('/api/rate', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({run:d.run, model:d.model, backend:d.backend, stars})});
  const j = await r.json(); if(!r.ok){alert(j.error); return;}
  paint(td, j.stars, j.source);
}
function paint(td, stars, source){
  td.querySelectorAll('button[data-v]').forEach(b=>{
    const v = +b.dataset.v;
    b.classList.toggle('on', stars!==null && (v===0 ? stars===0 : v<=stars));
  });
  td.querySelector('.src').textContent = source==='auto' ? 'auto' : (stars===null ? 'unbewertet' : '');
}
document.querySelectorAll('td.st').forEach(td=>paint(td, td.dataset.stars==='' ? null : +td.dataset.stars, td.dataset.source));
</script>"""


def stars_widget(run, row, stars, source):
    btns = '<button class="zero" data-v="0" title="0 – Abbruch/Token-Limit" onclick="rate(this,0)">0</button>'
    btns += "".join(f'<button data-v="{i}" title="{i} – {html.escape(rt.SCALE[i])}" onclick="rate(this,{i})">★</button>'
                    for i in range(1, 6))
    btns += '<button title="Bewertung löschen" onclick="rate(this,null)" style="color:#888;font-size:.8rem">×</button>'
    return (f'<td class="st" data-run="{html.escape(run)}" data-model="{html.escape(row["model"])}" '
            f'data-backend="{html.escape(row["backend"])}" data-stars="{"" if stars is None else stars}" '
            f'data-source="{source or ""}">{btns}<span class="src"></span></td>')


def giraffe_page(run: str) -> str:
    d = RESULTS / "giraffe" / run
    rows, rat = rt.load_rows(d), rt.load(d)
    order = list(dict.fromkeys(r["model"] for r in rows))
    body = ""
    for r in sorted(rows, key=lambda r: (order.index(r["model"]), r["backend"] != "vulkan")):
        stars, src = rt.effective(r, rat)
        gen = (r["wall_s"] - r["load_s"]) / 60 if r.get("load_s") is not None else None
        link = (f'<a href="{quote(r["html"])}" target="_blank">öffnen</a> · '
                f'<a href="vs_{quote(slug(r["model"]))}.html" target="_blank">vs</a>') if r.get("html") else "–"
        cells = [r["model"], r["backend"], r.get("tg_tok_s", ""), r.get("gen_tok", ""),
                 stats.f(gen), r.get("energy_wh", ""), r.get("finish", "")]
        body += ("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in cells)
                 + f"<td>{link}</td>" + stars_widget(run, r, stars, src) + "</tr>")
    legend = " · ".join(f"{k} = {v}" for k, v in rt.SCALE.items())
    return (f"<!doctype html><meta charset=utf-8><title>Giraffen {run}</title>{STYLE}"
            f"<p><a href='/'>← Übersicht</a> · <a href='/rangliste'>Rangliste</a> · <a href='/stats'>Statistik</a></p><h1>Giraffen {run}</h1>"
            f"<p style='color:#666;font-size:.9rem'>Sterne: {html.escape(legend)}. "
            "Klick speichert sofort. Ohne Ergebnis gilt automatisch 0.</p>"
            "<table><tr><th>Modell</th><th>Backend</th><th>tok/s</th><th>Tokens</th><th>Dauer min</th>"
            f"<th>Wh</th><th>Ende</th><th>Giraffe</th><th>Sterne</th></tr>{body}</table>{SCRIPT}")


def overview() -> str:
    parts = [f"<!doctype html><meta charset=utf-8><title>baenchie</title>{STYLE}<h1>baenchie</h1>"
             "<p><a href='/lauf'><b>Lauf starten</b></a> · <a href='/rangliste'><b>Rangliste</b></a> · "
             "<a href='/stats'><b>Statistik</b></a></p>"]
    for kind, title in (("giraffe", "Giraffen"), ("aufgaben", "Aufgaben"), ("parcours", "Parcours"),
                        ("korrektheit", "Korrektheit")):
        runs = sorted((p for p in (RESULTS / kind).glob("*") if p.is_dir()), reverse=True)
        if not runs:
            continue
        items = []
        for p in runs:
            if kind == "giraffe":
                rows, rat = rt.load_rows(p), rt.load(p)
                open_ = sum(rt.effective(r, rat)[0] is None for r in rows)
                models = ", ".join(dict.fromkeys(r["model"] for r in rows))
                note = f" – {html.escape(models)}" + (f" <b>({open_} unbewertet)</b>" if open_ else "")
                items.append(f"<li><a href='/giraffe/{p.name}/'>{p.name}</a>{note}</li>")
            else:
                items.append(f"<li><a href='/{kind}/{p.name}/index.html'>{p.name}</a></li>")
        parts.append(f"<h2>{title}</h2><ul>{''.join(items)}</ul>")
    return "".join(parts)


def ranking_page(query: str) -> str:
    q = urllib.parse.parse_qs(query)
    argv = []
    for k in ("nach", "backend", "max_vram", "min_sterne"):
        v = (q.get(k) or [""])[0].strip()
        if v:
            argv += [f"--{k.replace('_', '-')}", v]
    for k in ("modell", "gewichte"):
        v = (q.get(k) or [""])[0].split()
        if v:
            argv += [f"--{k}", *v]
    if q.get("pro_modell"):
        argv.append("--pro-modell")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            args = rangliste.parser().parse_args(argv)
    except SystemExit:
        args = rangliste.parser().parse_args([])
    return rangliste.render_html(args, rangliste.build(args))


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".md": "text/plain; charset=utf-8"}

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(RESULTS), **kw)

    def log_message(self, fmt, *args):
        pass

    def send_text(self, code, text, ctype="text/html; charset=utf-8"):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, code, obj):
        return self.send_text(code, json.dumps(obj, ensure_ascii=False, default=str), "application/json; charset=utf-8")

    def read_json(self):
        n = int(self.headers.get("Content-Length", 0))
        if n > 100_000:
            raise ValueError("Anfrage zu groß")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path in ("/", "/index.html"):
            return self.send_text(200, overview())
        if path.rstrip("/") == "/stats":
            return self.send_text(200, stats.render_html(stats.compute()))
        if path.rstrip("/") == "/lauf":
            return self.send_text(200, LAUF_PAGE)
        if path == "/api/status":
            return self.send_json(200, jobs.status())
        if path == "/api/jobs":
            return self.send_json(200, jobs.queue_view())
        if path == "/api/job":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return self.send_json(200, jobs.job_view((q.get("id") or [None])[0]))
        if path.rstrip("/") == "/rangliste":
            return self.send_text(200, ranking_page(urllib.parse.urlparse(self.path).query))
        m = re.fullmatch(r"/giraffe/([^/]+)/(index\.html)?", path)
        if m and RUN_RE.match(m.group(1)) and (RESULTS / "giraffe" / m.group(1) / "results.json").exists():
            return self.send_text(200, giraffe_page(m.group(1)))
        return super().do_GET()

    def do_POST(self):
        if self.path in ("/api/job", "/api/job/stop", "/api/job/move", "/api/queue/pause"):
            try:
                p = self.read_json()
                if self.path == "/api/job":
                    return self.send_json(200, jobs.enqueue(p))
                if self.path == "/api/job/stop":
                    return self.send_json(200, jobs.stop(str(p.get("id", "")), bool(p.get("force"))))
                if self.path == "/api/job/move":
                    jobs.move(str(p.get("id", "")), -1 if p.get("richtung") == "hoch" else 1)
                else:
                    jobs.pause(bool(p.get("an")))
                return self.send_json(200, jobs.queue_view())
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path != "/api/rate":
            return self.send_text(404, "{}", "application/json")
        try:
            p = self.read_json()
            run, model, backend, stars = p["run"], p["model"], p["backend"], p.get("stars")
            d = RESULTS / "giraffe" / run
            if not RUN_RE.match(run) or not (d / "results.json").exists():
                raise ValueError("Unbekannter Lauf")
            row = next((r for r in rt.load_rows(d) if r["model"] == model and r["backend"] == backend), None)
            if row is None:
                raise ValueError("Unbekannte Kombination")
            if stars is not None and (not isinstance(stars, int) or not 0 <= stars <= 5):
                raise ValueError("Sterne müssen 0–5 sein")
            rt.save(d, model, backend, stars)
            jobs._owner_fix(d / "ratings.json")
            eff, src = rt.effective(row, rt.load(d))
            return self.send_text(200, json.dumps({"stars": eff, "source": src}), "application/json")
        except Exception as e:
            return self.send_text(400, json.dumps({"error": str(e)}), "application/json")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="baenchie serve", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--llama-port", type=int, default=8080, help="Port des llama-servers (Status und Läufe)")
    ap.add_argument("--container", default="llamav2", help="Name des llama-Containers")
    args = ap.parse_args(argv)
    jobs.CONFIG.update(container=args.container, llama_port=args.llama_port)
    RESULTS.mkdir(parents=True, exist_ok=True)
    jobs.start_worker()
    srv = http.server.ThreadingHTTPServer((args.bind, args.port), Handler)
    print(f"baenchie läuft auf http://{args.bind}:{args.port}  (Strg+C beendet)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
