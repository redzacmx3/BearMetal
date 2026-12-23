"""BearMetal serve: Ergebnisse im Browser ansehen und Szenen (Lachsfang) direkt mit Sternen bewerten.

Startet einen kleinen Webserver auf dem Ergebnisordner:
  /             Empfehlung: Bainchy sagt, welches Modell wofür passt, darunter die Messwerte
  /berichte     alle Läufe und ihre Berichte
  /lachsfang/<lauf>/  Szenen eines Laufs mit klickbaren Sternen (0–5), wird sofort gespeichert
  /giraffe/<lauf>/    archivierte Giraffen-Läufe (ansehen und bewerten, zählen nicht mehr)
  /schreiben/<lauf>/  Texte blind bewerten: ohne Modellnamen, zufällige Reihenfolge, Aufdecken per Knopf
  /stats        Statistik (wie bearmetal.py stats)
  /rangliste    Bestenlisten mit Filtern und Empfehlungen je Einsatzgebiet
  /lauf         Läufe in eine Warteschlange stellen (Aufgaben, Lachsfang, Parcours, Korrektheit, Selbsttest),
                Live-Log. Es arbeitet immer nur ein Job; Jobs laufen ohne Browser weiter.
  /status       BearMetal-Version, llama-server, Docker, GPU und Code-Sandbox prüfen

Ohne Anmeldung, daher nur im Heimnetz betreiben. Zum Ansehen und Bewerten reicht ein normaler Benutzer.
Zum Starten von Läufen braucht serve Docker-Rechte: mit sudo starten (Dateien bekommen trotzdem deinen
Benutzer) oder den Benutzer in die Gruppe docker aufnehmen.

Beispiel:
  python3 bearmetal.py serve            # http://<server>:8090
  sudo python3 bearmetal.py serve       # mit Lauf-Start über /lauf
  python3 bearmetal.py serve --port 8091 --bind 127.0.0.1
"""
import argparse
import contextlib
import html
import io
import http.server
import json
import pathlib
import re
import threading
import urllib.parse
from urllib.parse import quote

from . import assistent, jobs, rangliste, start, ui
from . import ratings as rt
from . import schreiben, stats, szene
from .common import slug
from .lauf_page import PAGE as LAUF_PAGE
from .status_page import PAGE as STATUS_PAGE

RESULTS = stats.RESULTS
RUN_RE = re.compile(r"^[0-9]{8}-[0-9]{4}$")

SERVE_CSS = (".st{white-space:nowrap}.st button{border:0;background:none;font-size:1.45rem;cursor:pointer;color:var(--border);"
             "padding:0 .08rem;line-height:1}.st button.on{color:var(--star)}.st button.zero{font-size:.95rem;color:var(--muted)}"
             ".st button.zero.on{color:var(--bad);font-weight:bold}.st .src{font-size:.75rem;color:var(--muted);margin-left:.3rem}"
             "td{text-align:right}td:nth-child(-n+2){text-align:left}"
             ".runs{display:grid;grid-template-columns:repeat(auto-fill,minmax(19rem,1fr));gap:.8rem}"
             ".runs .card{margin:0}.runs h2{margin:.1rem 0 .5rem;font-size:1.05rem}.runs ul{list-style:none;margin:0;padding:0}"
             ".runs li{padding:.35rem 0;border-top:1px solid var(--border)}.runs li:first-child{border-top:0}"
             ".runs li a{font-weight:600}.runs li small{display:block}.runs li.alt{display:none}.runs .zeige-alle li.alt{display:block}"
             ".runs details>summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;align-items:baseline;gap:.5rem}"
             ".runs details>summary::-webkit-details-marker{display:none}.runs details>summary h2{margin:0}"
             ".runs details>summary::after{content:'▸';color:var(--muted)}.runs details[open]>summary::after{content:'▾'}"
             ".runs details[open]>summary{margin-bottom:.5rem}.runs summary small{color:var(--muted);margin-left:auto}"
             ".mehr{font-size:.8rem;padding:.2rem .6rem;margin-top:.4rem}"
             ".mk{display:grid;grid-template-columns:repeat(auto-fill,minmax(17rem,1fr));gap:.8rem;margin-bottom:1.2rem}"
             ".mk .card{margin:0;padding:.7rem .9rem}.mk h3{margin:0 0 .1rem;font-size:.98rem;overflow-wrap:anywhere}"
             ".mk .fort{font-size:.78rem;color:var(--muted)}.mk table{width:100%;margin:.4rem 0 .2rem;font-size:.84rem;border-collapse:collapse}"
             ".mk td,.mk th{padding:.12rem .2rem;text-align:center}.mk td:first-child,.mk th:first-child{text-align:left}"
             ".mk th{font-weight:400;color:var(--muted);font-size:.75rem}.mk tr.neben td:first-child{color:var(--muted)}"
             ".z{display:inline-block;min-width:1.3rem;font-weight:700;cursor:help}.z.ok,.z.geteilt{color:var(--ok)}.z.geteilt{opacity:.55}"
             ".z.teil,.z.bewerten{color:var(--warn)}.z.offen{color:var(--bad)}.z.wartet{color:var(--cyan)}tr.neben .z.offen{color:var(--muted)}"
             ".mk .fuss{font-size:.8rem;margin-top:.2rem}.legende{font-size:.78rem;color:var(--muted);margin:-.6rem 0 .8rem}"
             "")


def _run_label(name):
    """20261206-0122 -> 06.12.2026 01:22"""
    try:
        return f"{name[6:8]}.{name[4:6]}.{name[:4]} {name[9:11]}:{name[11:13]}"
    except IndexError:
        return name


SCRIPT = """<script>
async function rate(el, stars){
  const td = el.closest('.st'); const d = td.dataset;
  const r = await fetch('/api/rate', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({test:d.test, run:d.run, model:d.model, backend:d.backend, fall:d.fall||null, stars})});
  const j = await r.json(); if(!r.ok){alert(j.error); return;}
  paint(td, j.stars, j.source);
}
function paint(td, stars, source){
  td.querySelectorAll('button[data-v]').forEach(b=>{
    const v = +b.dataset.v;
    b.classList.toggle('on', stars!==null && (v===0 ? stars===0 : v<=stars));
  });
  td.querySelector('.src').textContent = source==='auto' ? 'auto' : source==='gedeckelt' ? 'gedeckelt (Vorgabe verfehlt)'
    : (stars===null ? 'unbewertet' : '');
}
document.querySelectorAll('.st').forEach(td=>paint(td, td.dataset.stars==='' ? null : +td.dataset.stars, td.dataset.source));
</script>"""


def stars_widget(kind, run, row, stars, source, tag="td"):
    skala = rt.SKALEN[kind]
    btns = '<button class="zero" data-v="0" title="0 – Abbruch/Token-Limit" onclick="rate(this,0)">0</button>'
    btns += "".join(f'<button data-v="{i}" title="{i} – {html.escape(skala[i])}" onclick="rate(this,{i})">★</button>'
                    for i in range(1, 6))
    btns += '<button title="Bewertung löschen" onclick="rate(this,null)" style="font-size:.85rem;color:var(--muted)">×</button>'
    fall = f' data-fall="{html.escape(row["fall"])}"' if row.get("fall") else ""
    return (f'<{tag} class="st" data-test="{kind}" data-run="{html.escape(run)}" data-model="{html.escape(row["model"])}" '
            f'data-backend="{html.escape(row["backend"])}"{fall} data-stars="{"" if stars is None else stars}" '
            f'data-source="{source or ""}">{btns}<span class="src"></span></{tag}>')


def szene_page(kind: str, run: str) -> str:
    s = szene.SZENEN[kind]
    d = RESULTS / kind / run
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
                 + f"<td>{link}</td>" + stars_widget(kind, run, r, stars, src) + "</tr>")
    legend = " · ".join(f"{k} = {v}" for k, v in rt.SKALEN[kind].items())
    archiv = ("<p class=card><span class='tag a'>Archiv</span> Der Giraffen-Test ist durch den Lachsfang ersetzt. "
              "Diese Ergebnisse bleiben ansehbar, zählen aber nicht mehr in Rangliste und Empfehlungen.</p>"
              if s["archiv"] else "")
    return ui.page(f"{s['titel']} {run}",
                   f"<h1>{s['titel']} {_run_label(run)}</h1>{archiv}"
                   f"<p class=muted style='font-size:.9rem'>Sterne: {html.escape(legend)}. "
                   "Antippen speichert sofort. Ohne Ergebnis gilt automatisch 0.</p>"
                   "<table><tr><th>Modell</th><th>Backend</th><th>tok/s</th><th>Tokens</th><th>Dauer min</th>"
                   f"<th>Wh</th><th>Ende</th><th>{s['spalte']}</th><th>Sterne</th></tr>{body}</table>{SCRIPT}",
                   "berichte", SERVE_CSS)


SCHREIBEN_CSS = (".txt{white-space:pre-wrap;font-family:Georgia,'Times New Roman',serif;font-size:1.02rem;line-height:1.55;"
                 "background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:.9rem 1rem;"
                 "max-height:32rem;overflow:auto}.texte{display:grid;grid-template-columns:repeat(auto-fill,minmax(24rem,1fr));gap:1rem}"
                 ".texte .card{margin:0;display:flex;flex-direction:column;gap:.5rem}.vg{font-size:.85rem;margin:0;padding-left:1.1rem}"
                 ".vg li.no{color:var(--bad)}.vg li.ja{color:var(--muted)}.wer{font-size:.85rem}"
                 "body:not(.auf) .wer{display:none}.fallkopf{display:flex;gap:1rem;align-items:baseline;flex-wrap:wrap}"
                 "@media (max-width:820px){.texte{grid-template-columns:1fr}}")


def schreiben_page(run: str) -> str:
    """Blind bewerten: je Auftrag alle Texte ohne Namen, Reihenfolge je Lauf und Auftrag fest gemischt."""
    import random
    d = RESULTS / "schreiben" / run
    rows, rat = rt.load_rows(d), rt.load(d)
    offen = 0
    teile = []
    for fall in schreiben.FAELLE:
        fr = [r for r in rows if r.get("fall") == fall["id"]]
        if not fr:
            continue
        random.Random(f"{run}/{fall['id']}").shuffle(fr)
        karten = []
        for i, r in enumerate(fr):
            stars, src = rt.effective(r, rat)
            offen += stars is None
            try:
                text = (d / r["datei"]).read_text(encoding="utf-8") if r.get("datei") else ""
            except OSError:
                text = ""
            if not text:
                grund = r.get("error") or ("Token-Limit" if r.get("finish") == "length" else "keine Antwort")
                text_html = f"<p class=muted>Kein Text ({html.escape(grund)}).</p>"
            else:
                text_html = f"<div class=txt>{html.escape(text)}</div>"
            vg = "".join(f"<li class={'ja' if v['ok'] else 'no'}>{'✓' if v['ok'] else '✗'} {html.escape(v['text'])}</li>"
                         for v in r.get("vorgaben", []))
            dauer = (r["wall_s"] - r["load_s"]) / 60 if r.get("load_s") is not None else None
            wer = (f"<span class=wer>{html.escape(r['model'])} {ui.be(r['backend'])} · {r.get('woerter', '–')} Wörter"
                   f" · {stats.f(dauer)} min · {r.get('tg_tok_s', '–')} tok/s</span>")
            karten.append(f"<div class=card><div class=fallkopf><b>Text {chr(65 + i)}</b>{wer}</div>{text_html}"
                          + (f"<ul class=vg>{vg}</ul>" if vg else "")
                          + stars_widget("schreiben", run, r, stars, src, "div") + "</div>")
        teile.append(f"<h2>{html.escape(fall['titel'])}</h2><details><summary class=muted>Auftrag</summary>"
                     f"<div class=txt style='font-family:inherit'>{html.escape(fall['prompt'])}</div></details>"
                     f"<div class=texte>{''.join(karten)}</div>")
    legend = " · ".join(f"{k} = {v}" for k, v in rt.SKALEN["schreiben"].items())
    kopf = (f"<h1>Schreiben {_run_label(run)}</h1>"
            "<p class=card>Blind bewerten: Die Texte stehen ohne Modellnamen in zufälliger Reihenfolge. Erst lesen und "
            "Sterne vergeben, dann aufdecken. <button onclick=\"document.body.classList.toggle('auf')\">Aufdecken / verbergen</button>"
            + (f" · <b class=warn>{offen} unbewertet</b>" if offen else " · alles bewertet") + "</p>"
            f"<p class=muted style='font-size:.9rem'>Sterne: {html.escape(legend)}. Die Formvorgaben deckeln: eine "
            "verfehlt höchstens 3, mehrere höchstens 1. Antippen speichert sofort.</p>")
    return ui.page(f"Schreiben {run}", kopf + "".join(teile) + SCRIPT, "berichte", SERVE_CSS + SCHREIBEN_CSS)


def berichte() -> str:
    q = jobs.queue_view()
    run = next((j for j in q["jobs"] if j["status"] == "läuft"), None)
    wait = sum(j["status"] == "wartet" for j in q["jobs"])
    if run:
        job = (f"<span class='pill warn'>läuft</span> <b>{html.escape(run['name'])}</b> seit "
               f"{(run['dauer_s'] or 0) // 60} min" + (f" · {wait} wartend" if wait else ""))
    else:
        job = "Kein Job aktiv" + (f" · {wait} wartend" if wait else "") + (" · Warteschlange angehalten" if q["angehalten"] else "")
    parts = ["<h1>Berichte</h1>"
             f"<div class=card><a href='/lauf'><b>Lauf und Warteschlange</b></a> · {job}</div>",
             "<p class=legende>Teststand je Modell und Schalter für die Testauswahl: Reiter "
             "<a href='/modelle'>Modelle</a>.</p>",
             "<h2>Läufe</h2><div class=runs>"]
    for kind, title in (("aufgaben", "Aufgaben"), ("lachsfang", "Lachsfang"), ("schreiben", "Schreiben"),
                        ("parcours", "Parcours"),
                        ("korrektheit", "Korrektheit"), ("giraffe", "Giraffen (Archiv)")):
        runs = sorted((p for p in (RESULTS / kind).glob("*") if p.is_dir()), reverse=True)
        if not runs:
            continue
        items = []
        for i, p in enumerate(runs):
            rows = rt.load_rows(p)
            if not rows and (p / "summary.json").exists():  # Parcours und Korrektheit
                try:
                    rows = [r for r in json.loads((p / "summary.json").read_text(encoding="utf-8"))
                            if isinstance(r, dict) and "model" in r]
                except (OSError, ValueError):
                    rows = []
            models = list(dict.fromkeys(r["model"] for r in rows))
            info = f"{len(models)} Modell{'e' if len(models) != 1 else ''}"
            if kind in szene.SZENEN or kind == "schreiben":
                rat = rt.load(p)
                open_ = sum(rt.effective(r, rat)[0] is None for r in rows)
                href = f"/{kind}/{p.name}/"
                if open_:
                    info += f" · <b class=warn>{open_} unbewertet</b>"
            else:
                href = f"/{kind}/{p.name}/index.html"
                if rows and rows[0].get("profil"):
                    info += f" · Profil {html.escape(str(rows[0]['profil']))} · v{html.escape(str(rows[0].get('suite', '?')))}"
            items.append(f"<li{' class=alt' if i >= KURZ else ''}><a href='{href}'>{_run_label(p.name)}</a><small>{info} · "
                         f"{html.escape(', '.join(models[:6]))}{' …' if len(models) > 6 else ''}</small></li>")
        mehr = (f"<button class=mehr onclick=\"const u=this.previousElementSibling;u.classList.toggle('zeige-alle');"
                f"this.textContent=u.classList.contains('zeige-alle')?'weniger anzeigen':'{len(runs) - KURZ} ältere anzeigen'\">"
                f"{len(runs) - KURZ} ältere anzeigen</button>") if len(runs) > KURZ else ""
        parts.append(f"<details class=card><summary><h2>{title}</h2><small>{len(runs)} Läufe · zuletzt "
                     f"{_run_label(runs[0].name)}</small></summary><ul>{''.join(items)}</ul>{mehr}</details>")
    from . import vergleich
    vgl = vergleich.liste()
    if vgl:
        items = []
        for i, b in enumerate(vgl):
            titel = vergleich.titel(b.get("einstellung"))
            grund = (b.get("sieger") or {}).get("grund", "")
            items.append(f"<li{' class=alt' if i >= KURZ else ''}><a href='/vergleich/{html.escape(b['ordner'])}/index.html'>"
                         f"{_run_label(b['ordner'][:13])}</a><small>{html.escape(str(b.get('model')))} · "
                         f"{html.escape(str(titel))}{' · gestoppt' if b.get('gestoppt') else ''} · "
                         f"{html.escape(grund)}</small></li>")
        mehr = (f"<button class=mehr onclick=\"const u=this.previousElementSibling;u.classList.toggle('zeige-alle');"
                f"this.textContent=u.classList.contains('zeige-alle')?'weniger anzeigen':'{len(vgl) - KURZ} ältere anzeigen'\">"
                f"{len(vgl) - KURZ} ältere anzeigen</button>") if len(vgl) > KURZ else ""
        parts.append(f"<details class=card><summary><h2>Vergleiche</h2><small>{len(vgl)} Vergleiche · zuletzt "
                     f"{_run_label(vgl[0]['ordner'][:13])}</small></summary><ul>{''.join(items)}</ul>{mehr}</details>")
    parts.append("</div>")
    return ui.page("BearMetal · Berichte", "".join(parts), "berichte", SERVE_CSS)


REPO_RE = re.compile(r"[\w.-]{1,96}/[\w.-]{1,96}")
KURZ = 5  # Läufe je Liste, ältere auf Knopfdruck
def ranking_page(query: str) -> str:
    q = urllib.parse.parse_qs(query)
    argv = []
    for k in ("nach", "backend", "max_vram", "min_sterne", "satz", "profil"):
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
            return self.send_text(200, start.page())
        if path.rstrip("/") == "/berichte":
            return self.send_text(200, berichte())
        if path.rstrip("/") == "/modelle":
            from . import modelle_page
            return self.send_text(200, modelle_page.page(jobs.live_models()))
        m = re.fullmatch(r"/assets/([a-z0-9-]+\.(webp|png))", path)
        if m:
            f = ui.ASSETS / m.group(1)
            if not f.is_file():
                return self.send_text(404, "nicht gefunden", "text/plain; charset=utf-8")
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/webp" if m.group(2) == "webp" else "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return
        if path.rstrip("/") == "/modell":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            from . import modell_page
            return self.send_text(200, modell_page.page((q.get("name") or [""])[0]))
        if path.rstrip("/") == "/stats":
            return self.send_text(200, stats.render_html(stats.compute()))
        if path.rstrip("/") == "/lauf":
            return self.send_text(200, LAUF_PAGE)
        if path.rstrip("/") == "/status":
            return self.send_text(200, STATUS_PAGE)
        if path.startswith("/api/hf/"):
            return self.hf_api(path, urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query))
        if path == "/api/loeschen/plan":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                return self.send_json(200, jobs.loeschen_plan((q.get("model") or [""])[0]))
            except ValueError as e:
                return self.send_json(400, {"error": str(e)})
        if path == "/api/vergleich/plan":
            try:
                from . import vergleich
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                return self.send_json(200, vergleich.plan((q.get("model") or [""])[0],
                                                          (q.get("einstellung") or [None])[0]))
            except ValueError as e:
                return self.send_json(400, {"error": str(e)})
        if path == "/api/autotuning/plan":
            try:
                from . import autotuning
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                return self.send_json(200, autotuning.plan((q.get("model") or [""])[0]))
            except Exception as e:  # noqa: BLE001 – auch Docker oder models.ini nicht lesbar: im Dialog melden
                return self.send_json(400, {"error": str(e)})
        if path == "/api/import/schreibbar":
            return self.send_json(200, jobs.import_schreibbar())
        if path == "/api/status":
            return self.send_json(200, jobs.status())
        if path == "/api/assistent":
            return self.send_json(200, assistent.plan())
        if path == "/api/jobs":
            return self.send_json(200, jobs.queue_view())
        if path == "/api/job":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return self.send_json(200, jobs.job_view((q.get("id") or [None])[0]))
        if path.rstrip("/") == "/rangliste":
            return self.send_text(200, ranking_page(urllib.parse.urlparse(self.path).query))
        m = re.fullmatch(r"/schreiben/([^/]+)/(index\.html)?", path)
        if m and RUN_RE.match(m.group(1)) and (RESULTS / "schreiben" / m.group(1) / "results.json").exists():
            return self.send_text(200, schreiben_page(m.group(1)))
        m = re.fullmatch(r"/(lachsfang|giraffe)/([^/]+)/(index\.html)?", path)
        if m and RUN_RE.match(m.group(2)) and (RESULTS / m.group(1) / m.group(2) / "results.json").exists():
            return self.send_text(200, szene_page(m.group(1), m.group(2)))
        f = pathlib.Path(self.translate_path(path))
        if f.is_dir():
            f = f / "index.html"
        if f.suffix == ".html" and f.is_file() and (f.name == "index.html" or f.name.startswith("vs_")):
            return self.send_text(200, ui.inject(f.read_text(encoding="utf-8", errors="replace"), "berichte"))
        return super().do_GET()

    def hf_api(self, path, q):
        from . import hf_import, modelle
        arg = {k: (v or [""])[0] for k, v in q.items()}
        repo = arg.get("repo", "")
        try:
            if path != "/api/hf/suche" and not REPO_RE.fullmatch(repo):
                raise ValueError("Ungültiges Repo")
            if path == "/api/hf/suche":
                return self.send_json(200, hf_import.suche(arg.get("q", "")[:100]))
            if path == "/api/hf/quants":
                return self.send_json(200, hf_import.quantisierungen(repo))
            if path == "/api/hf/vorschlag":
                vorhanden = [e["model"] for e in modelle.alle(modelle.ini_namen(), jobs.live_models())]
                v = hf_import.vorschlag(repo, arg.get("quant", ""), vorhanden)
                return self.send_json(200, dict(v, text=hf_import.abschnitt(v["name"], v["zeilen"])))
            return self.send_json(404, {"error": "unbekannt"})
        except ValueError as e:
            return self.send_json(400, {"error": str(e)})
        except Exception as e:  # unerwartete Antwort von Hugging Face: lesbare Meldung statt leerer Antwort
            return self.send_json(502, {"error": f"Antwort von Hugging Face nicht verwertbar ({type(e).__name__})"})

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
        if self.path == "/api/import":
            try:
                p = self.read_json()
                return self.send_json(200, jobs.enqueue_import(str(p.get("text", "")), bool(p.get("vorladen"))))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/loeschen":
            try:
                p = self.read_json()
                return self.send_json(200, jobs.enqueue_loeschen(
                    str(p.get("model", "")), bool(p.get("ini")), bool(p.get("ergebnisse")), bool(p.get("datei")),
                    str(p.get("bestaetigung", ""))))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/anpassen":
            try:
                p = self.read_json()
                return self.send_json(200, jobs.enqueue_anpassen(str(p.get("model", "")), str(p.get("art", "")),
                                                                 str(p.get("titel", ""))))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/vergleich":
            try:
                p = self.read_json()
                werte, backends = p.get("werte"), p.get("backends")
                if not isinstance(werte, list) or not isinstance(backends, list):
                    raise ValueError("werte und backends als Listen angeben")
                return self.send_json(200, jobs.enqueue_vergleich(
                    str(p.get("model", "")), str(p.get("einstellung", "")), [str(w) for w in werte],
                    [str(b) for b in backends], bool(p.get("code"))))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/autotuning":
            try:
                p = self.read_json()
                if not isinstance(p.get("schritte"), list) or not isinstance(p.get("backends"), list):
                    raise ValueError("schritte und backends als Listen angeben")
                return self.send_json(200, jobs.enqueue_autotuning(
                    str(p.get("model", "")), [str(s) for s in p["schritte"]], [str(b) for b in p["backends"]],
                    str(p.get("ki") or "")))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/vergleich/uebernehmen":
            try:
                p = self.read_json()
                return self.send_json(200, jobs.enqueue_vergleich_uebernehmen(str(p.get("ordner", ""))))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/papierkorb/wiederherstellen":
            try:
                uebersprungen = jobs.papierkorb_wiederherstellen(str(self.read_json().get("ordner", "")))
                return self.send_json(200, {"ok": True, "uebersprungen": uebersprungen})
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
            except OSError as e:  # halb zurückgespielt: ein zweiter Versuch ist sicher
                return self.send_json(500, {"error": f"Wiederherstellen unvollständig ({e}). Bitte erneut versuchen."})
        if self.path == "/api/modelle/auswahl":
            try:
                from . import modelle
                p = self.read_json()
                model = str(p.get("model", ""))
                if model not in {e["model"] for e in modelle.alle(modelle.ini_namen(), jobs.live_models())}:
                    raise ValueError("Unbekanntes Modell")
                modelle.setzen(model, bool(p.get("an")))
                return self.send_json(200, {"ok": True})
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/modellinfo":
            try:
                from . import modell_page, modellinfo
                model = str(self.read_json().get("model", ""))
                if model not in modell_page.bekannte_modelle():
                    raise ValueError("Unbekanntes Modell")
                info = modellinfo.sammeln(model, jobs.CONFIG["container"])
                return self.send_json(200, {"ok": True, "fehler": info["fehler"]})
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path == "/api/assistent":
            try:
                p = self.read_json()
                auswahl = [k for k in p.get("kategorien") or [] if isinstance(k, str)]
                return self.send_json(200, assistent.einreihen(auswahl))
            except (ValueError, json.JSONDecodeError) as e:
                return self.send_json(400, {"error": str(e)})
        if self.path != "/api/rate":
            return self.send_text(404, "{}", "application/json")
        try:
            p = self.read_json()
            run, model, backend, stars = p["run"], p["model"], p["backend"], p.get("stars")
            kind = p.get("test") or "giraffe"  # ältere Seiten schicken keinen Test mit
            if kind not in szene.SZENEN and kind != "schreiben":
                raise ValueError("Unbekannter Test")
            d = RESULTS / kind / run
            if not RUN_RE.match(run) or not (d / "results.json").exists():
                raise ValueError("Unbekannter Lauf")
            fall = p.get("fall") or None
            row = next((r for r in rt.load_rows(d)
                        if r["model"] == model and r["backend"] == backend and r.get("fall") == fall), None)
            if row is None:
                raise ValueError("Unbekannte Kombination")
            if stars is not None and (not isinstance(stars, int) or not 0 <= stars <= 5):
                raise ValueError("Sterne müssen 0–5 sein")
            rt.save(d, model, backend, stars, fall)
            jobs._owner_fix(d / "ratings.json")
            eff, src = rt.effective(row, rt.load(d))
            return self.send_text(200, json.dumps({"stars": eff, "source": src}), "application/json")
        except Exception as e:
            return self.send_text(400, json.dumps({"error": str(e)}), "application/json")


def _papierkorb_leeren():
    """Papierkorb beim Start und danach täglich aufräumen (Einträge älter als 30 Tage)."""
    import time
    from . import loeschen
    while True:
        try:
            n = loeschen.aufraeumen()
            if n:
                print(f"Papierkorb: {n} alte Einträge endgültig gelöscht", flush=True)
        except Exception as e:
            print(f"Papierkorb aufräumen fehlgeschlagen: {e}", flush=True)
        time.sleep(86400)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal serve", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--llama-port", type=int, default=8080, help="Port des llama-servers (Status und Läufe)")
    ap.add_argument("--container", default="llamav2", help="Name des llama-Containers")
    args = ap.parse_args(argv)
    jobs.CONFIG.update(container=args.container, llama_port=args.llama_port)
    RESULTS.mkdir(parents=True, exist_ok=True)
    jobs.start_worker()
    threading.Thread(target=_papierkorb_leeren, daemon=True, name="papierkorb").start()
    srv = http.server.ThreadingHTTPServer((args.bind, args.port), Handler)
    print(f"BearMetal läuft auf http://{args.bind}:{args.port}  (Strg+C beendet)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
