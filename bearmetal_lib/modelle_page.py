"""Reiter „Modelle“: jedes gefundene Modell als Karte mit Teststand und Schalter für die Testauswahl."""
import html

from . import assistent, modell_page, modelle, ui

ZEICHEN = {"ok": "✓", "teil": "◐", "offen": "○", "wartet": "⏳", "bewerten": "★"}


def zelle(z):
    """Zeichen einer Zelle; „geteilt“ zeigt blass den Stand des Backends, von dem das Ergebnis kommt."""
    return (f"<span class='z {z['s']}' title='{html.escape(z['info'], quote=True)}'>"
            f"{ZEICHEN[z.get('von') or z['s']]}</span>")


CSS = (".mk .kopfzeile{display:flex;justify-content:space-between;align-items:flex-start;gap:.5rem}"
       ".mk label.schalter{font-size:.75rem;color:var(--muted);white-space:nowrap;margin:0}"
       ".mk .card.aus{opacity:.6}.mk .quelle{font-size:.72rem;color:var(--muted)}"
       "details.gruppe>summary{cursor:pointer;margin:.6rem 0}details.gruppe>summary h2{display:inline}"
       "#neu summary{cursor:pointer;font-weight:600}#neu .reihe{display:flex;gap:.5rem;flex-wrap:wrap;margin:.6rem 0}"
       "#neu input[type=search]{flex:1;min-width:12rem}#neu ul{list-style:none;padding:0;margin:.4rem 0;max-height:18rem;overflow:auto}"
       "#neu li{padding:.25rem .3rem;border-radius:6px}#neu li button{all:unset;cursor:pointer;color:var(--cyan)}"
       "#neu li small,#neu .hinweis{color:var(--muted);font-size:.8rem}#neu label.q{display:block;margin:.1rem 0}"
       "#neu label.q.zu{color:var(--muted)}#neu textarea{width:100%;min-height:9rem;font-family:monospace;font-size:.85rem}"
       "#neu .meldung{margin:.4rem 0;font-size:.9rem}#neu .meldung.fehler{color:var(--bad)}"
       ".mk button.loeschen{all:unset;cursor:pointer;color:var(--muted);font-size:.75rem;padding:.05rem .5rem;"
       "border:1px solid currentColor;border-radius:6px;margin-top:.3rem}.mk button.loeschen:hover{color:var(--bad)}"
       "#loeschdialog{max-width:34rem;border:1px solid var(--line,#444);border-radius:10px;background:var(--card,#1b1b1f);color:inherit}"
       "#loeschdialog label{display:block;margin:.5rem 0}#loeschdialog label[hidden]{display:none}#loeschdialog small{color:var(--muted)}"
       "#loeschdialog .gefahr{border:1px solid var(--bad);border-radius:8px;padding:.5rem .7rem;margin:.4rem 0 .4rem 1.6rem;color:var(--bad)}"
       "#loeschdialog .reihe{display:flex;gap:.5rem;justify-content:flex-end;margin-top:.8rem}"
       "#loeschdialog .meldung{font-size:.9rem;margin-top:.5rem}#loeschdialog .meldung.fehler{color:var(--bad)}"
       "#korb td,#korb th{padding:.25rem .5rem;text-align:left}")

LOESCHEN = """<dialog id=loeschdialog><h3>Löschen: <span id=l-name-anzeige></span></h3>
<label id=l-ini-zeile><input type=checkbox id=l-ini checked> Eintrag aus der models.ini entfernen
<br><small>Sicherung der models.ini, danach startet llama neu.</small></label>
<label><input type=checkbox id=l-erg> Benchmark-Ergebnisse löschen<br><small id=l-erg-text></small></label>
<label><input type=checkbox id=l-datei> Modelldatei von der SSD löschen <span id=l-datei-gb></span>
<br><small id=l-datei-text></small></label>
<div class=gefahr id=l-warnung hidden><b>Endgültig:</b> Die Datei kommt nicht in den Papierkorb.
<span id=l-mit></span><span id=l-nicht-cache></span>
<br>Zum Bestätigen den Modellnamen eintippen:<br><input id=l-name autocomplete=off style="width:100%"></div>
<div class=meldung id=l-meldung></div>
<div class=reihe><button onclick="$n('#loeschdialog').close()">Schließen</button>
<button class=primary id=l-los onclick="loeschen()">Löschen</button></div></dialog>"""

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
let L_MODEL = '';
function lMeldung(t, f) { const m = $n('#l-meldung'); m.textContent = t || ''; m.className = 'meldung' + (f ? ' fehler' : ''); }
document.addEventListener('click', async e => {
  const b = e.target.closest('button.loeschen'); if (!b) return;
  L_MODEL = b.closest('[data-model]').dataset.model; lMeldung('Lade …');
  $n('#l-name-anzeige').textContent = L_MODEL; $n('#l-name').value = ''; $n('#l-los').disabled = false;
  $n('#loeschdialog').showModal();
  try {
    const p = await holen('/api/loeschen/plan?model=' + encodeURIComponent(L_MODEL));
    $n('#l-ini-zeile').hidden = !p.ini; $n('#l-ini').checked = p.ini && p.schreibbar.ok; $n('#l-ini').disabled = !p.schreibbar.ok;
    const u = p.umfang, leer = !(u.zeilen || u.bewertungen || u.dateien);
    $n('#l-erg').checked = false; $n('#l-erg').disabled = leer;
    $n('#l-erg-text').textContent = leer ? 'Keine Ergebnisse vorhanden.' :
      `${u.zeilen} Zeilen und ${u.bewertungen} Bewertungen in ${u.laeufe} Läufen, ${u.dateien} Dateien. Kommen in den Papierkorb (30 Tage).`
      + (p.kollisionen.length ? ` Gleicher Dateiname wie ${p.kollisionen.join(', ')}: Dateien bleiben, nur Zeilen und Bewertungen.` : '');
    const d = p.datei; $n('#l-datei').checked = false; $n('#l-datei').disabled = !d.vorhanden || !p.schreibbar.ok;
    $n('#l-datei-gb').textContent = d.vorhanden ? `(${d.gb.toLocaleString('de')} GB)` : '';
    $n('#l-datei-text').textContent = d.vorhanden ? (d.hf_cache ? 'Aus dem HF-Cache, lässt sich neu herunterladen.' : '') : (d.fehler || 'Keine Datei gefunden.');
    $n('#l-mit').textContent = d.mitbenutzer && d.mitbenutzer.length ? ` Diese Datei nutzen auch: ${d.mitbenutzer.join(', ')}. Diese Einträge funktionieren danach nicht mehr.` : '';
    $n('#l-nicht-cache').textContent = d.vorhanden && !d.hf_cache ? ' Nicht aus dem HF-Cache: lässt sich nicht automatisch neu laden.' : '';
    $n('#l-warnung').hidden = true;
    lMeldung(p.schreibbar.ok ? '' : p.schreibbar.grund, !p.schreibbar.ok);
  } catch (err) { lMeldung(err.message, true); }
});
document.addEventListener('change', e => {
  if (e.target.id === 'l-datei') {
    $n('#l-warnung').hidden = !e.target.checked;
    if (e.target.checked && !$n('#l-ini-zeile').hidden) $n('#l-ini').checked = true;  // Datei nur mit Eintrag
  }
  if (e.target.id === 'l-ini' && !e.target.checked && !$n('#l-ini-zeile').hidden) { $n('#l-datei').checked = false; $n('#l-warnung').hidden = true; }
});
async function loeschen() {
  const r = await fetch('/api/loeschen', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({model: L_MODEL, ini: $n('#l-ini').checked && !$n('#l-ini-zeile').hidden,
      ergebnisse: $n('#l-erg').checked, datei: $n('#l-datei').checked, bestaetigung: $n('#l-name').value})});
  const j = await r.json();
  if (!r.ok) return lMeldung(j.error || 'Fehler', true);
  $n('#l-los').disabled = true;
  lMeldung(`Eingereiht: ${j.name}. Fortschritt auf der Lauf-Seite.`);
}
document.addEventListener('click', async e => {
  const b = e.target.closest('button[data-ordner]'); if (!b) return;
  const r = await fetch('/api/papierkorb/wiederherstellen', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ordner: b.dataset.ordner})});
  const j = await r.json();
  if (!r.ok) return alert(j.error || 'Fehler');
  if (j.uebersprungen.length) alert('Diese Dateien gibt es inzwischen wieder; die alte Fassung bleibt im Papierkorb:\\n' + j.uebersprungen.join('\\n'));
  location.reload();
});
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
        + "".join(f"<td>{zelle(z)}</td>" for z in r["zellen"]) + "</tr>" for r in k["zeilen"])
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
    fuss += "<br><button class=loeschen>Löschen…</button>"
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
             "<p class=legende>✓ gemessen · ◐ teilweise · ○ fehlt · ⏳ eingereiht · ★ Sterne fehlen · blass: gilt von Vulkan. "
             "Der Schalter „in Testauswahl“ blendet ein Modell auf der Lauf-Seite und im Assistenten ein oder aus; "
             "Rangliste und Empfehlungen zeigen weiter alles, was gemessen ist.</p>"]
    teile.append(f"<h2>models.ini <small>({len(ini)})</small></h2><div class=mk>{''.join(ini)}</div>" if ini else
                 "<div class=card>Die models.ini ist nicht lesbar. Im Docker-Betrieb fehlt meist MODELS_DIR.</div>")
    if cache:
        teile.append(f"<details class=gruppe><summary><h2>Nur im HF-Cache <small>({len(cache)})</small></h2></summary>"
                     f"<div class=mk>{''.join(cache)}</div></details>")
    teile.append(_papierkorb())
    return ui.page("BearMetal · Modelle", "".join(teile) + LOESCHEN + JS, "modelle", SERVE_CSS + CSS)


def _papierkorb() -> str:
    import datetime
    from . import loeschen
    liste = loeschen.papierkorb_liste()
    if not liste:
        return ""
    zeilen = "".join(
        f"<tr><td>{datetime.datetime.fromtimestamp(e['zeit']):%d.%m. %H:%M}</td><td>{html.escape(e['model'])}</td>"
        f"<td>{e['umfang']['zeilen']} Zeilen, {e['umfang']['bewertungen']} Bewertungen, {e['umfang']['dateien']} Dateien"
        f"</td><td><button data-ordner=\"{html.escape(e['ordner'], quote=True)}\">Wiederherstellen</button></td></tr>"
        for e in liste)
    return (f"<details class=gruppe id=korb><summary><h2>Papierkorb <small>({len(liste)})</small></h2></summary>"
            f"<p class=legende>Gelöschte Ergebnisse. Einträge werden nach {loeschen.AUFBEWAHREN_TAGE} Tagen "
            f"endgültig geleert.</p><div class=card><table>{zeilen}</table></div></details>")
