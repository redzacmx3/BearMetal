"""Reiter „Modelle“: jedes gefundene Modell als Karte mit Teststand und Schalter für die Testauswahl."""
import html

from . import assistent, fassungen, modell_page, modelle, ui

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
       "#korb td,#korb th{padding:.25rem .5rem;text-align:left}"
       ".mk .neuefassung{border:1px solid var(--cyan);border-radius:8px;padding:.35rem .6rem;margin:.4rem 0;font-size:.82rem}"
       ".mk .neuefassung button{font-size:.78rem;padding:.1rem .6rem;margin-left:.3rem}"
       "#fassungdialog{max-width:34rem;border:1px solid var(--line,#444);border-radius:10px;background:var(--card,#1b1b1f);color:inherit}"
       "#fassungdialog dt{color:var(--muted);font-size:.8rem;margin-top:.5rem}#fassungdialog dd{margin:0;overflow-wrap:anywhere}"
       "#fassungdialog .reihe{display:flex;gap:.5rem;justify-content:flex-end;margin-top:.8rem}"
       "#fassungdialog .fehler{color:var(--bad)}")

FASSUNG = """<dialog id=fassungdialog><h3>Neue Fassung laden: <span id=f-name></span></h3>
<dl id=f-daten></dl>
<p><small>Läuft als Job in der Warteschlange. Die Datei kommt in einen neuen Ordner und wird geprüft. Danach stellt BearMetal die
models.ini mit Sicherung um, startet llama neu und lädt das Modell zur Probe; klappt das nicht, geht alles zurück. Die alte Datei bleibt,
bis du sie löschst. Bisherige Messwerte zählen weiter, bis du neu gemessen hast.</small></p>
<div class=meldung id=f-meldung></div>
<div class=reihe><button onclick="$n('#fassungdialog').close()">Schließen</button>
<button class=primary id=f-los onclick="fassungLaden()">Laden</button></div></dialog>"""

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
let F_PLAN = null;
function fMeldung(t, f) { const m = $n('#f-meldung'); m.textContent = t || ''; m.className = 'meldung' + (f ? ' fehler' : ''); }
const gb = b => (b / 1e9).toLocaleString('de', {maximumFractionDigits: 1}) + ' GB';
document.addEventListener('click', async e => {
  const b = e.target.closest('button.fassung'); if (!b) return;
  const model = b.closest('[data-model]').dataset.model;
  F_PLAN = null; $n('#f-name').textContent = model; $n('#f-daten').innerHTML = ''; $n('#f-los').disabled = true;
  fMeldung('Lade …'); $n('#fassungdialog').showModal();
  try {
    const p = await holen('/api/fassung/plan?model=' + encodeURIComponent(model));
    const zeilen = [['Quelle', p.repo], ['Download', gb(p.bytes)], ['Frei auf der Platte', gb(p.frei)],
      ['Wird umgestellt', p.eintraege.join(', ')], ['Neuer Ordner', p.ordner], ['Alte Datei bleibt in', p.alt]];
    $n('#f-daten').innerHTML = zeilen.map(z => `<dt>${escN(z[0])}</dt><dd>${escN(z[1])}</dd>`).join('');
    const s = await holen('/api/import/schreibbar');
    F_PLAN = p; $n('#f-los').disabled = !(p.platz_ok && s.ok);
    fMeldung(!p.platz_ok ? 'Zu wenig freier Platz (10 GB sollen übrig bleiben).' : s.ok ? '' : s.grund, true);
  } catch (err) { fMeldung(err.message, true); }
});
async function fassungLaden() {
  $n('#f-los').disabled = true;
  const r = await fetch('/api/fassung/laden', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({model: F_PLAN.model, revision: F_PLAN.revision})});
  const j = await r.json();
  if (!r.ok) return fMeldung(j.error || 'Fehler', true);
  fMeldung(`Eingereiht: ${j.name}. Fortschritt auf der Lauf-Seite.`);
}
async function fassungPruefen(knopf) {
  knopf.disabled = true; knopf.textContent = 'Prüfe …';
  try {
    const vorher = (await holen('/api/fassung/stand')).versucht;
    await fetch('/api/fassung/pruefen', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
    for (;;) {
      await new Promise(f => setTimeout(f, 1500));
      const s = await holen('/api/fassung/stand');
      if (s.versucht !== vorher) return location.reload();
      if (!s.laeuft) throw new Error('Prüfung fehlgeschlagen, siehe Log von BearMetal');
    }
  } catch (err) { knopf.textContent = err.message; }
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


def _gb(b) -> str:
    return f"{b / 1e9:.1f}".replace(".", ",")


def fassung_html(h) -> str:
    """Hinweis auf eine neue Datei oder einen ungenutzten Drafter (fassungen.hinweis)."""
    if not h:
        return ""
    out = []
    if h["neu"]:
        tag = ".".join(reversed(h["datum"].split("-")))
        text = f"<b>Neue Fassung{f' vom {html.escape(tag)}' if tag else ''}</b> ({_gb(h['bytes'])} GB)"
        text += (f" · <a href='https://huggingface.co/{html.escape(h['repo'], quote=True)}/commits/main' target=_blank rel=noopener>"
                 "Was ist neu?</a>")
        out.append(text + (" · llama lädt sie beim nächsten Start des Modells selbst" if h["selbst"] else
                           "<button class=fassung>Laden…</button>"))
    if h.get("mehrdeutig"):
        out.append("Mehrere Repos haben eine Datei dieses Namens: " + html.escape(", ".join(h["mehrdeutig"]))
                   + ". Das richtige in <code>modellinfo/zuordnung.json</code> eintragen, dann prüft BearMetal auf neue Fassungen.")
    if h["drafter"]:
        out.append(f"Im Repo gibt es einen Drafter ({html.escape(h['drafter'])}), der Eintrag nutzt keinen. Ob er schneller macht, zeigt "
                   "nur eine Messung.")
    return f"<div class=neuefassung>{'<br>'.join(out)}</div>" if out else ""


def _geprueft(stand) -> str:
    import datetime
    zeit, offen = stand["geprueft"], stand["offen"]
    rest = (f" <span class=warn>{len(offen)} Modell{'e' if len(offen) != 1 else ''} zuletzt nicht geprüft "
            f"({html.escape(', '.join(sorted(set(offen.values()))))}); nächster Versuch in etwa einer halben Stunde.</span>") if offen else ""
    wann = f"{datetime.datetime.fromtimestamp(zeit):%d.%m. %H:%M}" if zeit else "noch nie"
    return (f"<p class=legende>Neue Fassungen auf Hugging Face gesucht: {wann} (täglich, übertragen wird nur der Repo-Name){rest} "
            "<button onclick='fassungPruefen(this)'>Jetzt prüfen</button></p>")


def _karte(k: dict, e: dict, h=None) -> str:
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
            f"<div class=kopfzeile><h3><a href='{modell_page.link(m)}'>{html.escape(m)}</a></h3>{schalter}</div>{quelle}{fassung_html(h)}"
            f"<div class=fort>{k['fertig']} von {k['gesamt']} Pflichttests</div>"
            f"<table><tr><th></th>{kopf}</tr>{zeilen}</table><div class=fuss>{fuss}</div></div>")


def page(live: list) -> str:
    from .serve import SERVE_CSS
    eintraege = modelle.alle(modelle.ini_namen(), live)
    karten = {k["model"]: k for k in assistent.karten([e["model"] for e in eintraege])}
    stand = fassungen.laden()
    ini = [_karte(karten[e["model"]], e, fassungen.hinweis(e["model"], stand)) for e in eintraege if e["quelle"] == "ini"]
    cache = [_karte(karten[e["model"]], e, fassungen.hinweis(e["model"], stand)) for e in eintraege if e["quelle"] == "cache"]
    teile = ["<h1>Modelle</h1>", NEU,
             "<p class=legende>✓ gemessen · ◐ teilweise · ○ fehlt · ⏳ eingereiht · ★ Sterne fehlen · blass: gilt von Vulkan. "
             "Der Schalter „in Testauswahl“ blendet ein Modell auf der Lauf-Seite und im Assistenten ein oder aus; "
             "Rangliste und Empfehlungen zeigen weiter alles, was gemessen ist.</p>", _geprueft(stand)]
    teile.append(f"<h2>models.ini <small>({len(ini)})</small></h2><div class=mk>{''.join(ini)}</div>" if ini else
                 "<div class=card>Die models.ini ist nicht lesbar. Im Docker-Betrieb fehlt meist MODELS_DIR.</div>")
    if cache:
        teile.append(f"<details class=gruppe><summary><h2>Nur im HF-Cache <small>({len(cache)})</small></h2></summary>"
                     f"<div class=mk>{''.join(cache)}</div></details>")
    teile.append(_papierkorb())
    return ui.page("BearMetal · Modelle", "".join(teile) + LOESCHEN + FASSUNG + JS, "modelle", SERVE_CSS + CSS)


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
