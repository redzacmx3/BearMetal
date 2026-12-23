"""Startseite von serve: Bainchy sagt in Alltagssprache, welches Modell wofür passt (Ebene 1), darunter stehen die
Messwerte dazu (Ebene 2). Alles kommt aus derselben Auswertung wie die Rangliste (Standardfilter)."""
import contextlib
import html
import io
from collections import defaultdict

from . import rangliste as R
from . import ui
from .common import RESULTS

# Kurzer Satz je Einsatzgebiet, den Bainchy zur Empfehlung sagt
SAGT = {
    "allrounder": "Ein Modell für alles: gute Antworten, flott und sparsam. Damit machst du wenig falsch.",
    "programmieren": "Schreibt Code, der versteckte Tests besteht, und repariert Fehler in einem echten kleinen Projekt.",
    "agenten": "Plant mehrere Schritte, ruft Werkzeuge in der richtigen Reihenfolge auf und hält sich an Regeln.",
    "buero": "Liest Rechnungen und E-Mails fehlerfrei aus und hält Formvorgaben ein.",
    "lange_texte": "Findet und verknüpft Fakten auch in sehr langen Dokumenten.",
    "kreativ": "Schreibt die Texte, die ich am liebsten lese, und baut den besten Lachsfang am Wasserfall.",
    "chat": "Ist mit der ganzen Antwort schnell fertig, Nachdenken eingerechnet, und bleibt dabei ordentlich.",
    "sparsam": "Gute Antworten für wenig Strom: Energie und Qualität zählen zusammen.",
}
REIHENFOLGE = ["allrounder", "programmieren", "agenten", "buero", "lange_texte", "chat", "sparsam", "kreativ"]
KURZ = {"allrounder": "Allrounder", "programmieren": "Programmieren", "agenten": "Agenten", "buero": "Büro & Dokumente",
        "lange_texte": "Lange Texte", "chat": "Schneller Chat", "sparsam": "Sparsam", "kreativ": "Kreativ"}


def _stars(v):
    n = max(0, min(5, round(v or 0)))
    return "★" * n + "☆" * (5 - n)


_be = ui.be


def _daten():
    with contextlib.redirect_stderr(io.StringIO()):
        args = R.parser().parse_args(["--profil", "auto"])
    entries = R.build(args)
    return args, entries, R.empfehlungen(entries)


def _held(emp):
    """Bainchys Hauptsatz aus dem Allrounder und den Gebieten, in denen ein anderes Modell vorne liegt."""
    by = {r["key"]: r for r in emp}
    a = by.get("allrounder", {}).get("best")
    if not a:
        return None, None
    andere = defaultdict(list)
    for key in ("agenten", "programmieren", "buero", "lange_texte"):
        b = by.get(key, {}).get("best")
        if b and b["model"] != a["model"]:
            andere[b["model"]].append(KURZ[key])
    titel = (f"Für fast alles empfehle ich dir <em>{html.escape(a['model'])}</em>"
             + ("." if by["allrounder"].get("backend_egal") else f" auf {html.escape(a['backend'].capitalize())}."))
    saetze = []
    for m, gebiete in andere.items():
        liste = " und ".join([", ".join(gebiete[:-1]), gebiete[-1]] if len(gebiete) > 1 else gebiete)
        saetze.append(f"Für {html.escape(liste)} liegt <b>{html.escape(m)}</b> noch eine Spur vorne.")
    if not saetze:
        saetze.append("Es liegt auch in den einzelnen Einsatzgebieten vorne.")
    return titel, " ".join(saetze)


def _warnungen(entries, emp):
    """Modelle, die sich nicht lohnen: ein anderes ist mindestens so gut, braucht aber viel weniger Strom.
    Was irgendwo empfohlen wird, bekommt keine Warnung."""
    empfohlen = {r["best"]["model"] for r in emp if r["best"]}
    gut = [e for e in entries if e["qualitaet"] is not None and e["wh_avg"] and not R.wenig_daten(e)]
    out = []
    for e in sorted(gut, key=lambda e: -e["wh_avg"]):
        if e["model"] in empfohlen:
            continue
        besser = [f for f in gut if f["model"] != e["model"] and f["qualitaet"] >= e["qualitaet"] - 0.02
                  and f["wh_avg"] * 2.5 <= e["wh_avg"]]
        if besser:
            f = min(besser, key=lambda f: f["wh_avg"])
            out.append(f"<b>{html.escape(e['model'])}</b> {_be(e['backend'])} lohnt sich nicht: "
                       f"{html.escape(f['model'])} {_be(f['backend'])} ist mindestens so gut ({f['qualitaet']:.2f} gegen "
                       f"{e['qualitaet']:.2f} ★), {html.escape(e['model'])} braucht aber "
                       f"{e['wh_avg'] / f['wh_avg']:.0f}-mal so viel Strom je Aufgabe.")
        if len(out) == 2:
            break
    return out


def _kacheln(e, entries):
    def mx(key):
        vals = [x for x in (key(x) for x in entries) if x]
        return max(vals) if vals else None
    tok, wh, vram = e["perf"].get("gen_tg"), e["wh_avg"], e["vram_gb"]
    t_max, wh_max = mx(lambda x: x["perf"].get("gen_tg")), mx(lambda x: x["wh_avg"])
    ko = None if e.get("konstant_avg") is None else 100 * e["konstant_avg"]

    def k(name, wert, einheit, anteil):
        bar = f"<div class=bar><i style='width:{max(2, min(100, anteil)):.0f}%'></i></div>" if anteil is not None else ""
        return (f"<div class=m><div class=k>{name}</div><div class=v>{wert}<small> {einheit}</small></div>{bar}</div>")
    return "".join([
        k("Ø Sterne", R._f(e["qualitaet"], "{:.2f}"), "± " + R._f(e.get("qualitaet_ci"), "{:.2f}"),
          None if e["qualitaet"] is None else e["qualitaet"] / 5 * 100),
        k("Generierung", R._f(tok, "{:.0f}"), "tok/s", tok / t_max * 100 if tok and t_max else None),
        k("Energie", R.geschaetzt(e, R._f(wh)), "Wh/Aufgabe", 100 - wh / wh_max * 100 if wh and wh_max else None),
        k("VRAM", R._f(vram), "GB", vram / 32 * 100 if vram else None),
        k("Konstanz", R._f(ko, "{:.0f}"), "%", ko),
    ])


def _karte(r, entries):
    b = r["best"]
    if not b:
        return (f"<article class=pick data-k='{r['key']}'><div><div class=lbl>{html.escape(r['titel'])}</div>"
                f"<p class=say>{html.escape(r['hinweis'] or 'Noch keine Daten.')}</p></div>"
                "<img src='/assets/bainchy-stopp.webp' alt=''></article>")
    wert = r["wert"]
    # Gebiete: Sterne stehen vorne im Wert („4.8 ★“); Allrounder, Chat, Sparsam: Ø Sterne des Modells
    stern = b["qualitaet"] if r["key"] in ("allrounder", "sparsam", "chat") else float(wert.split()[0])
    alt = (f"<div class=alt>{html.escape(r['alt_label'].capitalize())}: <b>{html.escape(r['alt']['model'])}</b> "
           f"{_be(r['alt']['backend'])} <span class=mono>({html.escape(r['alt_grund'])})</span></div>") if r["alt"] else ""
    note = f"<div class=note>{html.escape(r['hinweis'])}</div>" if r["hinweis"] else ""
    sterne = f"<span class=stars>{_stars(stern)}</span> " if stern is not None else ""
    return (f"<article class=pick data-k='{r['key']}'><div>"
            f"<div class=lbl>Bainchys Wahl · {html.escape(r['titel'])}</div>"
            f"<h3>{html.escape(b['model'])} {_be(b['backend'])}</h3>"
            f"<div>{sterne}<span class=mono>{html.escape(wert)}</span></div>"
            f"<p class=say>{html.escape(SAGT.get(r['key'], r['frage']))}</p>{alt}{note}"
            f"<div class=basis>Grundlage: {html.escape(r['basis'])}</div></div>"
            "<img src='/assets/bainchy-top.webp' alt=''></article>"
            f"<div class=metrics data-k='{r['key']}'>{_kacheln(b, entries)}</div>")


def _stand():
    laeufe = sorted(p.name for p in (RESULTS / "aufgaben").glob("*") if p.is_dir()) if (RESULTS / "aufgaben").is_dir() else []
    return f"{laeufe[-1][6:8]}.{laeufe[-1][4:6]}.{laeufe[-1][:4]}" if laeufe else None


@R.exklusiv
def page() -> str:
    args, entries, emp = _daten()
    profil = R.PROFIL_AKTIV[0]  # assistent.kurz() sammelt unten noch einmal, mit anderem Profil
    titel, satz = _held(emp)
    modelle = {e["model"] for e in entries}
    backends = sorted({e["backend"] for e in entries})
    chips = [f"{len(modelle)} Modelle", " und ".join(backends) or "kein Backend"]
    chips.append(f"Profil {profil}")
    if _stand():
        chips.append(f"Stand {_stand()}")
    if titel is None:
        neu = R.leer_html()
        hero = ("<section class=hero><img class=mascot src='/assets/bainchy-stopp.webp' alt='Bainchy'><div class=bubble>"
                + (f"<h1>Ich fange mit schwereren Aufgaben neu an.</h1><p>{neu}</p>" if neu else
                   "<h1>Ich habe noch nichts gemessen.</h1><p>Reihe auf <a href='/lauf'>Lauf</a> den ersten Benchmark ein, "
                   "dann sage ich dir hier, welches Modell wofür passt.</p>") + "</div></section>")
        return ui.page("BearMetal", hero, "empfehlung", CSS)

    hero = (f"<section class=hero><img class=mascot src='/assets/bainchy.webp' alt='Bainchy, der Bär'><div class=bubble>"
            f"<h1>{titel}</h1><p>{satz}</p>"
            f"<div class=hw>{''.join(f'<span>{html.escape(c)}</span>' for c in chips)}</div></div></section>")
    by = {r["key"]: r for r in emp}
    keys = [k for k in REIHENFOLGE if k in by]
    chips_html = "".join(f"<button class=chip data-k='{k}' onclick=\"zeig('{k}')\">{html.escape(KURZ[k])}</button>"
                         for k in keys)
    karten = "".join(_karte(by[k], entries) for k in keys)

    warn = "".join(f"<div class=warnung><img src='/assets/bainchy-stopp.webp' alt=''><p>{w}</p></div>"
                   for w in _warnungen(entries, emp))
    from . import assistent
    fehlt = assistent.kurz()
    if fehlt:
        warn += (f"<div class=warnung><img src='/assets/bainchy-stopp.webp' alt=''><p>Meinen Ranglisten fehlt noch etwas: "
                 f"{html.escape(fehlt)}. Der <a href='/lauf#assistent'>Assistent</a> zeigt, was genau, und reiht es "
                 "mit einem Klick ein.</p></div>")

    label, fmt, have, _ = R.rank(entries, "gesamt")
    fn = R.criteria(entries)["gesamt"][1]
    zeilen = "".join(
        f"<tr class='{'thin' if R.wenig_daten(e) else ''}'><td>{i}</td><td>{html.escape(e['model'])}</td>"
        f"<td>{_be(e['backend'])}</td><td>{html.escape(fmt.format(fn(e)))}</td>"
        f"<td>{R._f(e['qualitaet'], '{:.2f}')}<span class=sbar><i style='width:{(e['qualitaet'] or 0) / 5 * 100:.0f}%'></i></span></td>"
        f"<td>{R._f(e.get('qualitaet_ci'), '{:.2f}')}</td><td>{R._f(e['perf'].get('gen_tg'))}</td><td>{R.geschaetzt(e, R._f(e['wh_avg']))}</td>"
        f"<td>{R._f(e['vram_gb'])}</td></tr>" for i, e in enumerate(have[:6], 1))
    tabelle = (f"<div class=layer><h2>Bestenliste</h2><span class=tag>BearMetal · Messwerte</span>"
               f"<a href='/rangliste?profil={profil}' class=more>ganze Rangliste →</a></div>"
               "<table class=top><tr><th>#</th><th>Modell</th><th>Backend</th><th>Gesamt</th><th>Ø Sterne</th><th>±</th>"
               f"<th>tok/s</th><th>Ø Wh</th><th>VRAM GB</th></tr>{zeilen}</table>"
               f"<p class=legend>{html.escape(R.explain(args).split(' Tempo und Effizienz')[0])} Graue Zeilen beruhen "
               "auf weniger als der Hälfte der Bereiche.</p>")
    lauf = ("<section id=lauf class=run hidden><img src='/assets/bainchy-lauf.webp' alt=''><div>"
            "<div class=lbl>Bainchy stemmt gerade</div><h3 id=lauf-name></h3><div id=lauf-zeile class=mono></div>"
            "<a href='/lauf'>Zum Lauf →</a></div></section>")
    body = (hero + "<div class=ask>Wofür brauchst du die KI?</div>" + f"<div class=chips>{chips_html}</div>"
            + karten + warn + lauf + tabelle + JS)
    return ui.page("BearMetal", body, "empfehlung", CSS)


JS = """<script>
function zeig(k){document.querySelectorAll('[data-k]').forEach(function(el){
  if(el.classList.contains('chip'))el.classList.toggle('on',el.dataset.k===k);else el.hidden=el.dataset.k!==k;});}
zeig('allrounder');
function lauf(){fetch('/api/job').then(function(r){return r.json()}).then(function(j){var s=document.getElementById('lauf');
  if(j.status!=='läuft'){s.hidden=true;return;}s.hidden=false;
  document.getElementById('lauf-name').textContent=j.befehl.split(' --container')[0];
  var z=(j.zeilen||[]).filter(function(x){return x.trim()});document.getElementById('lauf-zeile').textContent=z.length?z[z.length-1]:'';
}).catch(function(){});}
lauf();setInterval(lauf,10000);
</script>"""

CSS = """
.hero{display:grid;grid-template-columns:210px 1fr;gap:1.5rem;align-items:center;margin-top:.4rem}
.mascot{width:100%;aspect-ratio:1;object-fit:cover;-webkit-mask-image:radial-gradient(circle,#000 58%,transparent 71%);
mask-image:radial-gradient(circle,#000 58%,transparent 71%)}
.bubble{position:relative;background:var(--card);border:1px solid var(--border);border-radius:18px;padding:1.15rem 1.4rem;box-shadow:var(--shadow)}
.bubble:before{content:"";position:absolute;left:-9px;top:44%;width:16px;height:16px;background:var(--card);
border-left:1px solid var(--border);border-bottom:1px solid var(--border);transform:rotate(45deg)}
.bubble h1{font-size:1.65rem;line-height:1.25;margin:0 0 .5rem}.bubble h1 em{font-style:normal;color:var(--amber)}
.bubble p{margin:.2rem 0;color:var(--muted)}.bubble p b{color:var(--fg)}
.hw{display:flex;flex-wrap:wrap;gap:.4rem;margin-top:.8rem}
.hw span{font:.76rem var(--f-mono);color:var(--muted);border:1px solid var(--border);border-radius:6px;padding:.12rem .5rem}
.ask{margin:1.9rem 0 .75rem;font:600 1.05rem var(--f-tech)}
.chips{display:flex;flex-wrap:wrap;gap:.5rem}
.chip{color:var(--muted);border-radius:10px;padding:.5rem .85rem}
.chip:hover{color:var(--fg)}
.chip.on{color:var(--cyan);border-color:color-mix(in srgb,var(--cyan) 50%,transparent);background:var(--cyan-g)}
.pick{display:grid;grid-template-columns:1fr 180px;gap:1rem;margin-top:1rem;position:relative;overflow:hidden;
background:linear-gradient(135deg,var(--amber-g),var(--card) 45%);border:1px solid color-mix(in srgb,var(--amber) 45%,transparent);
border-radius:18px;padding:1.3rem 1.5rem;box-shadow:0 0 30px rgba(245,158,11,.07)}
.pick[hidden],.metrics[hidden]{display:none}
.lbl{font:600 .7rem var(--f-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--amber)}
.pick h3{font-size:1.9rem;line-height:1.15;margin:.35rem 0 .15rem}.pick h3 .be{font-size:.8rem;vertical-align:middle}
.pick .say{margin:.7rem 0 .2rem;max-width:46rem}
.pick .alt{color:var(--muted);font-size:.9rem;margin-top:.5rem}.pick .alt b{color:var(--cyan-l)}
.pick .note{font-size:.82rem;color:var(--amber);margin-top:.45rem}
.pick img{width:180px;align-self:end;margin:-1rem -1rem -1.3rem 0;-webkit-mask-image:radial-gradient(circle,#000 55%,transparent 70%);
mask-image:radial-gradient(circle,#000 55%,transparent 70%)}
.stars{color:var(--amber);letter-spacing:.1em}
.basis{font-size:.78rem;color:var(--dim);margin-top:.8rem}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.7rem;margin-top:.9rem}
.m{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:.7rem .9rem}
.m .k{font:.7rem var(--f-mono);text-transform:uppercase;letter-spacing:.06em;color:var(--dim)}
.m .v{font:600 1.4rem var(--f-mono);margin-top:.1rem}.m .v small{font-size:.78rem;color:var(--muted);font-weight:400}
.bar{height:4px;background:var(--border);border-radius:2px;margin-top:.5rem;overflow:hidden}
.bar i{display:block;height:100%;background:var(--cyan);box-shadow:0 0 8px var(--cyan)}
.warnung{display:flex;gap:1rem;align-items:center;margin-top:.9rem;border:1px solid var(--border);border-left:3px solid var(--amber);
background:var(--card);border-radius:12px;padding:.55rem 1rem}
.warnung img{width:60px;height:60px;border-radius:50%;object-fit:cover;flex:none}
.warnung p{margin:0;color:var(--muted);font-size:.92rem}.warnung b{color:var(--fg)}
.run{display:grid;grid-template-columns:130px 1fr;gap:1.2rem;align-items:center;margin-top:1.4rem;background:var(--card);
border:1px solid color-mix(in srgb,var(--cyan) 35%,transparent);border-radius:16px;padding:.9rem 1.3rem;box-shadow:0 0 24px rgba(56,189,248,.07)}
.run[hidden]{display:none}.run .lbl{color:var(--cyan)}.run h3{margin:.25rem 0}
.run img{width:130px;-webkit-mask-image:radial-gradient(circle,#000 55%,transparent 70%);mask-image:radial-gradient(circle,#000 55%,transparent 70%)}
#lauf-zeile{font-size:.8rem;color:var(--muted);margin:.2rem 0 .5rem;white-space:pre-wrap;word-break:break-word}
.layer{display:flex;align-items:baseline;gap:.7rem;margin:2.4rem 0 .9rem;flex-wrap:wrap}.layer h2{margin:0}
.layer .more{margin-left:auto;font-size:.9rem}
table.top{width:100%}table.top td{text-align:right;font-family:var(--f-mono);white-space:nowrap}
table.top th{text-align:right}table.top td:nth-child(-n+3),table.top th:nth-child(-n+3){text-align:left}
table.top td:nth-child(2){font-family:var(--f-body);font-weight:600}
table.top tr.thin td{color:var(--dim)}table.top tr.thin td:nth-child(2){font-weight:400}
.sbar{display:inline-block;width:64px;height:6px;background:var(--border);border-radius:3px;vertical-align:middle;margin-left:.45rem;overflow:hidden}
.sbar i{display:block;height:100%;background:linear-gradient(90deg,var(--cyan),var(--cyan-l))}
.legend{font-size:.8rem;color:var(--dim);margin:-.6rem .2rem 0}
@media (max-width:760px){
.hero{grid-template-columns:1fr;text-align:center}.hero .mascot{width:160px;margin:0 auto}
.bubble:before{display:none}.hw{justify-content:center}.bubble h1{font-size:1.3rem}
.pick{grid-template-columns:1fr}.pick img{display:none}.pick h3{font-size:1.5rem}
.run{grid-template-columns:1fr}.run img{width:110px;margin:0 auto}
}
"""
