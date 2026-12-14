"""Reiter „Modelle“: jedes gefundene Modell als Karte mit Teststand und Schalter für die Testauswahl."""
import html

from . import assistent, modell_page, modelle, ui

ZEICHEN = {"ok": "✓", "geteilt": "✓", "teil": "◐", "offen": "○", "wartet": "⏳", "bewerten": "★"}

CSS = (".mk .kopfzeile{display:flex;justify-content:space-between;align-items:flex-start;gap:.5rem}"
       ".mk label.schalter{font-size:.75rem;color:var(--muted);white-space:nowrap;margin:0}"
       ".mk .card.aus{opacity:.6}.mk .quelle{font-size:.72rem;color:var(--muted)}"
       "details.gruppe>summary{cursor:pointer;margin:.6rem 0}details.gruppe>summary h2{display:inline}"
       "#neu summary{cursor:pointer;font-weight:600}#neu .reihe{display:flex;gap:.5rem;flex-wrap:wrap;margin:.6rem 0}"
       "#neu input[type=search]{flex:1;min-width:12rem}#neu ul{list-style:none;padding:0;margin:.4rem 0;max-height:18rem;overflow:auto}"
       "#neu li{padding:.25rem .3rem;border-radius:6px}#neu li button{all:unset;cursor:pointer;color:var(--cyan)}"
       "#neu li small,#neu .hinweis{color:var(--muted);font-size:.8rem}#neu label.q{display:block;margin:.1rem 0}"
       "#neu label.q.zu{color:var(--muted)}#neu textarea{width:100%;min-height:9rem;font-family:monospace;font-size:.85rem}"
       "#neu .meldung{margin:.4rem 0;font-size:.9rem}#neu .meldung.fehler{color:var(--bad)}")

NEU = """<details class=card id=neu><summary>+ Modell hinzufügen</summary>
<p class=hinweis>Sucht GGUF-Modelle auf Hugging Face. Der Eintrag wird als Job in die Warteschlange gestellt: Er wartet,
bis kein Test läuft, sichert die models.ini, hängt den Abschnitt an und startet llama neu.</p>
<form class=reihe onsubmit="suche();return false"><input type=search id=q placeholder="z. B. Nanbeige oder gemma-4"><button class=primary>Suchen</button></form>
<div class=meldung id=neu-meldung></div>
<ul id=treffer></ul>
<div id=quants hidden><b id=repo></b><div id=qliste></div><button onclick="vorschlag()">Eintrag vorschlagen</button></div>
<div id=entwurf hidden><p class=hinweis>Eintrag für die models.ini, bei Bedarf anpassen:</p><textarea id=text spellcheck=false></textarea>
<label><input type=checkbox id=vorladen checked> danach vorladen (lädt die Datei herunter)</label>
<div class=reihe><button class=primary id=uebernehmen onclick="uebernehmen()">Übernehmen</button><button onclick="kopieren()">Kopieren</button></div>
<div class=hinweis id=schreibrecht></div></div></details>"""

JS = """<script>
const $n = s => document.querySelector(s);
const escN = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let REPO = '';
function meldung(t, fehler) { const m = $n('#neu-meldung'); m.textContent = t || ''; m.className = 'meldung' + (fehler ? ' fehler' : ''); }
async function holen(url) { const r = await fetch(url); const j = await r.json(); if (!r.ok) throw new Error(j.error || r.status); return j; }
async function suche() {
  meldung('Suche …'); $n('#quants').hidden = $n('#entwurf').hidden = true;
  try {
    const t = await holen('/api/hf/suche?q=' + encodeURIComponent($n('#q').value));
    $n('#treffer').innerHTML = t.map(x => `<li><button data-repo="${escN(x.repo)}">${escN(x.repo)}</button> <small>${x.downloads.toLocaleString('de')} Downloads</small></li>`).join('');
    meldung(t.length ? '' : 'Keine GGUF-Repos gefunden.');
  } catch (e) { meldung(e.message, true); }
}
document.addEventListener('click', e => { const b = e.target.closest('#treffer button'); if (b) quants(b.dataset.repo); });
async function quants(repo) {
  meldung('Lade Quantisierungen …'); REPO = repo; $n('#entwurf').hidden = true;
  try {
    const q = await holen('/api/hf/quants?repo=' + encodeURIComponent(repo));
    $n('#repo').textContent = repo + (q.mtp ? ' · MTP vorhanden' : '') + (q.mmproj ? ' · Bildeingabe (mmproj)' : '');
    $n('#qliste').innerHTML = q.quants.map(x => `<label class="q${x.passt ? '' : ' zu'}"><input type=radio name=quant value="${escN(x.quant)}"${x.standard ? ' checked' : ''}> ${escN(x.quant)} · ${x.gb} GB${x.passt ? '' : ' · zu groß für 32 GB mit Kontext'}</label>`).join('');
    if (!document.querySelector('input[name=quant]:checked')) document.querySelector('input[name=quant]').checked = true;
    $n('#quants').hidden = false; meldung('');
  } catch (e) { meldung(e.message, true); }
}
async function vorschlag() {
  const quant = document.querySelector('input[name=quant]:checked').value;
  meldung('Erstelle Vorschlag …');
  try {
    const v = await holen(`/api/hf/vorschlag?repo=${encodeURIComponent(REPO)}&quant=${encodeURIComponent(quant)}`);
    $n('#text').value = v.text; $n('#entwurf').hidden = false; meldung('');
    const s = await holen('/api/import/schreibbar');
    $n('#uebernehmen').disabled = !s.ok; $n('#schreibrecht').textContent = s.ok ? 'Schreibt in ' + s.datei : s.grund;
  } catch (e) { meldung(e.message, true); }
}
async function uebernehmen() {
  const r = await fetch('/api/import', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text: $n('#text').value, vorladen: $n('#vorladen').checked})});
  const j = await r.json();
  if (!r.ok) return meldung(j.error || 'Fehler', true);
  meldung(`Eingereiht: ${j.name}. Fortschritt auf der Lauf-Seite; danach füllt der Assistent die Tests.`);
}
function kopieren() { navigator.clipboard.writeText($n('#text').value).then(() => meldung('In die Zwischenablage kopiert.')); }
document.addEventListener('change', async e => {
  const c = e.target.closest('input.auswahl'); if (!c) return;
  const karte = c.closest('[data-model]');
  const r = await fetch('/api/modelle/auswahl', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({model: karte.dataset.model, an: c.checked})});
  if (!r.ok) { c.checked = !c.checked; alert((await r.json()).error || 'Speichern fehlgeschlagen'); return; }
  karte.classList.toggle('aus', !c.checked);
});
</script>"""


def _karte(k: dict, e: dict) -> str:
    m = k["model"]
    kopf = "".join(f"<th>{html.escape(b)}</th>" for b in k["backends"])
    zeilen = "".join(
        f"<tr{'' if r['wichtig'] else ' class=neben'}><td>{html.escape(r['titel'])}"
        f"{'' if r['wichtig'] else ' <small>(optional)</small>'}</td>"
        + "".join(f"<td><span class='z {z['s']}' title='{html.escape(z['info'], quote=True)}'>{ZEICHEN[z['s']]}</span></td>"
                  for z in r["zellen"]) + "</tr>" for r in k["zeilen"])
    if k["fertig"] == 0 and k["luecken"]:
        fuss = "<a href='/lauf#assistent'>Tests einreihen →</a>"
    elif k["luecken"]:
        fuss = "<a href='/lauf#assistent'>Lücken füllen →</a>"
    elif k["bewerten"]:
        fuss = "<span class=warn>Sterne fehlen noch</span>"
    else:
        fuss = "<span class=ok>alles für die Rangliste gemessen</span>"
    n = modell_page.anzahl_vorschlaege(m)
    fuss += (f"<br><a href='{modell_page.link(m)}'>Info und Einstellungen"
             + ("" if n is None else f" · <b class={'warn' if n else 'ok'}>{n} Vorschl{'äge' if n != 1 else 'ag'}</b>")
             + " →</a>")
    an = e["in_auswahl"]
    schalter = (f"<label class=schalter title='In der Modellauswahl der Lauf-Seite und im Assistenten zeigen'>"
                f"<input type=checkbox class=auswahl{' checked' if an else ''}> in Testauswahl</label>")
    quelle = "" if e["quelle"] == "ini" else "<div class=quelle>nur im HF-Cache, nicht in der models.ini</div>"
    return (f"<div class='card{'' if an else ' aus'}' data-model=\"{html.escape(m, quote=True)}\">"
            f"<div class=kopfzeile><h3><a href='{modell_page.link(m)}'>{html.escape(m)}</a></h3>{schalter}</div>{quelle}"
            f"<div class=fort>{k['fertig']} von {k['gesamt']} Pflichttests</div>"
            f"<table><tr><th></th>{kopf}</tr>{zeilen}</table><div class=fuss>{fuss}</div></div>")


def page(live: list) -> str:
    from .serve import SERVE_CSS
    eintraege = modelle.alle(modelle.ini_namen(), live)
    karten = {k["model"]: k for k in assistent.karten([e["model"] for e in eintraege])}
    ini = [_karte(karten[e["model"]], e) for e in eintraege if e["quelle"] == "ini"]
    cache = [_karte(karten[e["model"]], e) for e in eintraege if e["quelle"] == "cache"]
    teile = ["<h1>Modelle</h1>", NEU,
             "<p class=legende>✓ gemessen · ◐ teilweise · ○ fehlt · ⏳ eingereiht · ★ Sterne fehlen. "
             "Der Schalter „in Testauswahl“ blendet ein Modell auf der Lauf-Seite und im Assistenten ein oder aus; "
             "Rangliste und Empfehlungen zeigen weiter alles, was gemessen ist.</p>"]
    teile.append(f"<h2>models.ini <small>({len(ini)})</small></h2><div class=mk>{''.join(ini)}</div>" if ini else
                 "<div class=card>Die models.ini ist nicht lesbar. Im Docker-Betrieb fehlt meist MODELS_DIR.</div>")
    if cache:
        teile.append(f"<details class=gruppe><summary><h2>Nur im HF-Cache <small>({len(cache)})</small></h2></summary>"
                     f"<div class=mk>{''.join(cache)}</div></details>")
    return ui.page("BearMetal · Modelle", "".join(teile) + JS, "modelle", SERVE_CSS + CSS)
