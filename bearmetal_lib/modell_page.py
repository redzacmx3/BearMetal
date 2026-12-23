"""Seite /modell?name=…: Teststand, Modell-Info (GGUF-Kopf, Hugging Face) und Vorschläge für die models.ini."""
import html
import urllib.parse

from . import assistent, jobs, modellinfo, ui

CSS = (".mi-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(13rem,1fr));gap:.4rem 1.2rem;margin:.4rem 0}"
       ".mi-grid div{border-top:1px solid var(--border);padding:.3rem 0}.mi-grid small{display:block;color:var(--muted);font-size:.75rem}"
       ".vs{border-left:3px solid var(--warn);padding:.5rem .8rem;margin:.6rem 0;background:var(--card2);border-radius:6px}"
       ".vs h3{margin:0 0 .2rem;font-size:.98rem}.vs p{margin:.2rem 0}.vs .q{font-size:.78rem;color:var(--muted)}"
       ".vs pre{margin:.4rem 0 .2rem;padding:.45rem .6rem;background:var(--bg);border:1px solid var(--border);border-radius:6px;"
       "white-space:pre-wrap;font-size:.84rem}.vs .kopie{font-size:.78rem;padding:.15rem .55rem}"
       ".preset{font-size:.84rem;columns:2 16rem;margin:.3rem 0}.preset div{break-inside:avoid}.preset .g{color:var(--muted)}"
       ".mi-kopf{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;justify-content:space-between}"
       ".mi-fehler{font-size:.8rem;color:var(--warn)}")

SCRIPT = """<script>
async function holen(btn){
  btn.disabled=true; btn.textContent='hole Infos …';
  const r=await fetch('/api/modellinfo',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({model:btn.dataset.model})});
  if(r.ok){location.reload();return}
  const e=await r.json().catch(()=>({error:r.statusText}));
  btn.disabled=false; btn.textContent='Erneut versuchen'; alert('Fehler: '+e.error);
}
async function uebernehmen(btn){
  btn.disabled=true;
  const r=await fetch('/api/anpassen',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({model:btn.dataset.model,art:btn.dataset.art,titel:btn.dataset.titel})});
  const j=await r.json().catch(()=>({error:r.statusText}));
  if(!r.ok){btn.disabled=false;alert(j.error||'Fehler');return}
  btn.textContent='eingereiht';
  btn.insertAdjacentHTML('afterend',' <a href="/lauf">Fortschritt auf der Lauf-Seite →</a>');
}
function kopieren(btn){
  const t=btn.previousElementSibling.textContent;
  (navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(
    ()=>{btn.textContent='kopiert';setTimeout(()=>btn.textContent='Kopieren',1500)},
    ()=>{const r=document.createRange();r.selectNodeContents(btn.previousElementSibling);
         const s=getSelection();s.removeAllRanges();s.addRange(r);btn.textContent='markiert, Strg+C'});
}
let vgModel='';
async function vgLaden(einstellung){
  const q=new URLSearchParams({model:vgModel}); if(einstellung) q.set('einstellung',einstellung);
  const r=await fetch('/api/vergleich/plan?'+q); const p=await r.json().catch(()=>({error:r.statusText}));
  if(!r.ok){alert(p.error||'Fehler');return}
  const sel=document.getElementById('vg-einst');
  sel.innerHTML=p.verfuegbar.map(v=>`<option value="${v.key}"${v.key===p.einstellung?' selected':''}>${v.titel}${v.art==='qualitaet'?' (Qualität)':''}</option>`).join('');
  document.getElementById('vg-werte').value=p.werte.join(', ');
  document.getElementById('vg-jetzt').textContent=p.jetzt==null?'nicht gesetzt':p.jetzt;
  document.getElementById('vg-code-zeile').hidden=p.art!=='qualitaet';
  document.getElementById('vg-messung').textContent=p.art==='qualitaet'
    ?'Je Variante kurzer Parcours und Aufgaben „schnell“ (Agent, Anweisungen, Extraktion, Kontext, Werkstatt).'
    :'Je Variante ein kurzer Parcours.';
  document.getElementById('vg-dauer').textContent=p.dauer_s?('etwa '+Math.round(p.dauer_s/60)+' Minuten auf beiden Backends')
    :'unbekannt (noch kein Parcours bzw. keine Aufgaben für dieses Modell)';
}
async function vgOeffnen(btn){vgModel=btn.dataset.model;await vgLaden(null);document.getElementById('vergleich-dialog').showModal()}
async function vgEinreihen(btn){
  const werte=document.getElementById('vg-werte').value.split(',').map(s=>s.trim()).filter(Boolean);
  const backends=[...document.querySelectorAll('.vg-be:checked')].map(c=>c.value);
  btn.disabled=true;
  const r=await fetch('/api/vergleich',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({model:vgModel,einstellung:document.getElementById('vg-einst').value,werte,backends,
      code:document.getElementById('vg-code').checked})});
  const j=await r.json().catch(()=>({error:r.statusText})); btn.disabled=false;
  if(!r.ok){alert(j.error||'Fehler');return}
  document.getElementById('vergleich-dialog').close(); location.href='/lauf';
}
let atModel='';
async function atOeffnen(btn){
  atModel=btn.dataset.model;
  const r=await fetch('/api/autotuning/plan?'+new URLSearchParams({model:atModel}));
  const p=await r.json().catch(()=>({error:r.statusText}));
  if(!r.ok){alert(p.error||'Fehler');return}
  const box=document.getElementById('at-schritte'); box.textContent='';
  for(const s of p.schritte){
    const l=document.createElement('label'), c=document.createElement('input');
    c.type='checkbox'; c.className='at-s'; c.value=s.key; c.checked=s.key!=='ki'||p.ki_modelle.length>0;
    c.disabled=s.key==='ki'&&!p.ki_modelle.length;
    const t=document.createElement('small'); t.textContent=' '+s.text;
    l.append(c,' '+s.titel,t);
    const z=document.createElement('p'); z.append(l);
    if(s.teile){const u=document.createElement('ul');
      for(const x of s.teile){const li=document.createElement('li'), q=document.createElement('small');
        li.textContent=x.name+': '+Object.entries(x.werte).map(([k,w])=>k+' = '+w).join(', '); q.textContent=' ('+x.quelle+')';
        li.append(q); u.append(li)}
      box.append(z,u)} else box.append(z);
  }
  const sel=document.getElementById('at-ki'); sel.textContent='';
  for(const m of p.ki_modelle){const o=document.createElement('option'); o.value=o.textContent=m; o.selected=m===p.ki; sel.append(o)}
  document.getElementById('at-info').textContent=p.info_fehlt
    ?'Die Modell-Infos fehlen oder sind veraltet. Der Job lädt sie nach und misst dann eventuell mehr Empfehlungen, als hier stehen. Für die volle Vorschau erst oben „Aktualisieren“ drücken.':'';
  document.getElementById('at-dauer').textContent=p.dauer_s
    ?('grob bis zu '+(p.dauer_s/3600).toFixed(1).replace('.',',')+' Stunden auf beiden Backends')
    :'unbekannt (noch kein Parcours bzw. keine Aufgaben für dieses Modell)';
  document.getElementById('autotuning-dialog').showModal();
}
async function atEinreihen(btn){
  const an=k=>[...document.querySelectorAll(k+':checked')].map(c=>c.value);
  const schritte=an('.at-s'); btn.disabled=true;
  const r=await fetch('/api/autotuning',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({model:atModel,schritte,backends:an('.at-be'),
      ki:schritte.includes('ki')?document.getElementById('at-ki').value:''})});
  const j=await r.json().catch(()=>({error:r.statusText})); btn.disabled=false;
  if(!r.ok){alert(j.error||'Fehler');return}
  document.getElementById('autotuning-dialog').close(); location.href='/lauf';
}
async function vgUebernehmen(btn){
  btn.disabled=true;
  const r=await fetch('/api/vergleich/uebernehmen',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({ordner:btn.dataset.ordner})});
  const j=await r.json().catch(()=>({error:r.statusText}));
  if(!r.ok){btn.disabled=false;alert(j.error||'Fehler');return}
  btn.textContent='eingereiht';
  btn.insertAdjacentHTML('afterend',' <a href="/lauf">Fortschritt auf der Lauf-Seite →</a>');
}
</script>"""


def _angebotene() -> list:
    """Modelle aus models.ini und llama, auch ohne Ergebnisse."""
    from . import modelle
    return [e["model"] for e in modelle.alle(modelle.ini_namen(), jobs.live_models())]


def bekannte_modelle() -> list:
    return [k["model"] for k in assistent.karten(_angebotene())]


def _e(x):
    return html.escape(str(x))


def link(model):
    return "/modell?name=" + urllib.parse.quote(model, safe="")


def anzahl_vorschlaege(model):
    """Zahl der Vorschläge, nur wenn die Info schon geholt wurde (sonst None); ohne Netz."""
    info = modellinfo.gespeichert(model)
    if info is None:
        return None
    try:
        return len(modellinfo.vorschlaege(model, info, jobs.CONFIG["container"]))
    except Exception:  # noqa: BLE001
        return None


def _info_html(model, info):
    knopf = (f"<button data-model='{_e(model)}' onclick='holen(this)'>"
             f"{'Aktualisieren' if info else 'Infos holen'}</button>")
    if not info:
        return (f"<div class=card><div class=mi-kopf><h2>Modell-Info</h2>{knopf}</div>"
                "<p>Noch keine Infos geholt. BearMetal liest dann den Kopf der Modelldatei und fragt bei "
                "huggingface.co die Modellkarte, die Dateien des Repos und die empfohlenen Sampling-Werte ab. "
                "Dabei wird nur der Repo-Name übertragen.</p></div>")
    g, hf = info.get("gguf") or {}, info.get("hf") or {}
    felder = []

    def feld(titel, wert, html_wert=None):
        if wert not in (None, "", [], {}):
            felder.append(f"<div><small>{_e(titel)}</small>{html_wert or _e(wert)}</div>")

    if g.get("experten"):
        typ = f"MoE, {g['experten']} Experten, {g.get('experten_aktiv') or '?'} aktiv"
    elif g:
        typ = "dicht (alle Parameter rechnen bei jedem Token)"
    else:
        typ = None
    feld("Name im Modell", g.get("name"))
    feld("Architektur", g.get("architektur"))
    feld("Bauart", typ)
    feld("Größe", g.get("groesse"))
    feld("Quantisierung", g.get("quant"))
    feld("Datei", f"{g.get('groesse_gb')} GB" if g.get("groesse_gb") else None)
    kt = g.get("kontext_trainiert")
    feld("Trainierter Kontext", f"{kt:,}".replace(",", ".") + " Tokens" if isinstance(kt, int) else None)
    feld("Schichten", g.get("schichten"))
    if g:
        feld("Reasoning im Chat-Template", "ja" if g.get("reasoning") else "nein")
    feld("Lizenz", hf.get("lizenz") or g.get("lizenz"))
    if hf.get("repo"):
        feld("GGUF-Repo", hf["repo"], f"<a href='https://huggingface.co/{_e(hf['repo'])}' target=_blank rel=noopener>"
             f"{_e(hf['repo'])}</a> <small>{_e(info.get('zuordnung', ''))}</small>")
    else:
        feld("GGUF-Repo", info.get("zuordnung"))
    if hf.get("basis"):
        feld("Basismodell", hf["basis"], f"<a href='https://huggingface.co/{_e(hf['basis'])}' target=_blank "
             f"rel=noopener>{_e(hf['basis'])}</a>")
    gc = hf.get("generation_config") or {}
    if gc:
        feld("Sampling laut Basismodell", ", ".join(f"{k} {v}" for k, v in gc.items()))
    extras = [d.rsplit("/", 1)[-1] for d in hf.get("dateien") or []
              if d.lower().rsplit("/", 1)[-1].startswith(("mtp", "mmproj")) and d.endswith(".gguf")]
    feld("Zusatzdateien im Repo", ", ".join(extras[:6]))
    fehler = "".join(f"<div class=mi-fehler>{_e(f)}</div>" for f in info.get("fehler") or [])
    return (f"<div class=card><div class=mi-kopf><h2>Modell-Info</h2><span><small>Stand {_e(info.get('zeit', '?'))}"
            f"</small> {knopf}</span></div><div class=mi-grid>{''.join(felder)}</div>{fehler}"
            "<p><small>Eine falsche Repo-Zuordnung lässt sich in <code>modellinfo/zuordnung.json</code> im Datenordner "
            "korrigieren: <code>{\"Modellname\": \"org/repo\"}</code>.</small></p></div>")


def _preset_html(model):
    try:
        preset, eigen = modellinfo.preset_von(model, jobs.CONFIG["container"])
        _, base, _ = modellinfo.presets(jobs.CONFIG["container"])
    except Exception as e:  # noqa: BLE001
        return f"<div class=card><h2>Einstellungen</h2><p class=warn>models.ini nicht lesbar: {_e(e)}</p></div>"
    if preset is None:
        return "<div class=card><h2>Einstellungen</h2><p>Kein Eintrag in der models.ini gefunden.</p></div>"
    zeilen = "".join(f"<div{' class=g' if k in base and base[k] == v else ''}><code>{_e(k)} = {_e(v)}</code></div>"
                     for k, v in preset.items() if k not in ("host", "port"))
    kopf = f"[{model}]" if eigen else "kein eigener Eintrag, es gelten die globalen Einstellungen [*]"
    return (f"<div class=card><h2>Einstellungen in der models.ini</h2><p><small>{_e(kopf)}. "
            f"Grau: aus [*] übernommen.</small></p><div class=preset>{zeilen}</div></div>")


def _vorschlaege_html(model, info):
    if not info:
        return ""
    try:
        vs = modellinfo.vorschlaege(model, info, jobs.CONFIG["container"])
    except Exception as e:  # noqa: BLE001
        return f"<div class=card><h2>Vorschläge</h2><p class=warn>Konnte nicht prüfen: {_e(e)}</p></div>"
    if not vs:
        return ("<div class=card><h2>Vorschläge</h2><p class=ok>Keine Auffälligkeiten: Die Einstellungen passen zu "
                "Modellkarte, Modelldatei und deinen Messungen.</p></div>")
    _, eigen = modellinfo.preset_von(model, jobs.CONFIG["container"])
    schreibbar = jobs.import_schreibbar()

    def knopf(v):
        if not v["zeilen"]:
            return "<a href='/lauf'>Parcours einreihen →</a>"
        if not eigen or v["art"] == "eintrag" or any("<" in z or "=" not in z for z in v["zeilen"]):
            return ""
        if not schreibbar["ok"]:
            return f"<button disabled title='{_e(schreibbar['grund'])}'>Übernehmen</button>"
        return (f"<button class=primary data-art='{_e(v['art'])}' data-titel='{_e(v['titel'])}' "
                f"data-model='{_e(model)}' onclick='uebernehmen(this)'>Übernehmen</button>")
    teile = "".join(
        f"<div class=vs><h3>{_e(v['titel'])}</h3><p>{_e(v['text'])}</p>"
        + (f"<pre>{_e(chr(10).join(v['zeilen']))}</pre><button class=kopie onclick='kopieren(this)'>Kopieren</button> "
           if v["zeilen"] else "") +
        f"{knopf(v)}<div class=q>Quelle: {_e(v['quelle'])}</div></div>" for v in vs)
    return (f"<div class=card><h2>Vorschläge für die models.ini ({len(vs)})</h2>"
            "<p><small>„Übernehmen“ reiht eine Änderung in die Warteschlange ein: Sicherung der models.ini, Werte "
            "setzen, llama neu starten; erscheint das Modell danach nicht, wird die Sicherung zurückgespielt. Prüf "
            "die Änderung danach mit einem kurzen Lauf auf der Seite <a href='/lauf'>Lauf</a> (Parcours und "
            "Aufgaben „schnell“). Ein geänderter Eintrag behält seinen Namen, die alten Ergebnisse gelten dann für "
            "die alten Einstellungen.</small></p>"
            f"{teile}</div>")


def _dialog_knopf(model, text, js) -> tuple:
    """(Knopf, der einen Dialog öffnet, darf die models.ini für dieses Modell geändert werden?)"""
    try:
        _, eigen = modellinfo.preset_von(model, jobs.CONFIG["container"])
    except Exception as e:  # noqa: BLE001 – llama gestoppt, models.ini nicht lesbar: die Seite soll trotzdem kommen
        return f"<button disabled title='{_e(str(e)[:200])}'>{text}</button> <small>models.ini nicht lesbar.</small>", False
    schreibbar = jobs.import_schreibbar()
    if not eigen:
        return f"<button disabled>{text}</button> <small>Nur für eigene Einträge: erst über Import anlegen.</small>", False
    if not schreibbar["ok"]:
        return f"<button disabled title='{_e(schreibbar['grund'])}'>{text}</button>", False
    return f"<button class=primary data-model='{_e(model)}' onclick='{js}(this)'>{text}</button>", True


def _autotuning_html(model):
    """Knopf „Auto-Tuning…“ mit Plan-Dialog; die Ergebnisse stehen bei „Letzte Vergleiche“."""
    knopf, _ = _dialog_knopf(model, "Auto-Tuning…", "atOeffnen")
    dialog = ("<dialog id=autotuning-dialog><h2>Auto-Tuning</h2>"
              "<p><small id=at-info></small></p><div id=at-schritte></div>"
              "<p><label>KI, die Anleitungen und Erfahrungsberichte liest <select id=at-ki></select></label></p>"
              "<p>Backends <label><input type=checkbox class=at-be value=vulkan checked> Vulkan</label> "
              "<label><input type=checkbox class=at-be value=rocm checked> ROCm</label></p>"
              "<p><small>Zum Schluss wird der Sieger noch einmal gegen die jetzige Einstellung gemessen, mit den "
              "Aufgaben „schnell“. Übernommen wird nichts von selbst. Dauer: <span id=at-dauer></span>.</small></p>"
              "<p><button class=primary onclick='atEinreihen(this)'>Einreihen</button> "
              "<button onclick=\"this.closest('dialog').close()\">Abbrechen</button></p></dialog>")
    return ("<div class=card><h2>Auto-Tuning</h2><p><small>Sucht aus Modellkarte, Anleitungen, Erfahrungsberichten und "
            "eigenen Messungen gute Kombinationen und misst sie Schritt für Schritt. Heraus kommt ein geprüftes Paket "
            f"zum Übernehmen.</small></p>{knopf}{dialog}</div>")


def _vergleich_html(model):
    """Knopf „Einstellungen vergleichen…“, Dialog und die letzten Vergleiche dieses Modells."""
    from . import vergleich
    knopf, aenderbar = _dialog_knopf(model, "Einstellungen vergleichen…", "vgOeffnen")
    zeilen = []
    for b in vergleich.liste(model)[:5]:
        s = b.get("sieger") or {}
        v = next((x for x in b.get("varianten", []) if x.get("nr") == s.get("nr")), None) if s.get("nr") else None
        titel = vergleich.titel(b.get("einstellung"))
        ueb = ""
        if v and v.get("werte") and all(w is not None for w in v["werte"].values()) and aenderbar:
            ueb = (f" <button class=primary data-ordner='{_e(b['ordner'])}' onclick='vgUebernehmen(this)'>"
                   f"Übernehmen ({_e(vergleich._werte_text(v['werte']))})</button>")
        zeilen.append(f"<li><a href='/vergleich/{_e(b['ordner'])}/index.html'>{_e(b['ordner'][:13])} · {_e(titel)}</a>"
                      f"{' (gestoppt)' if b.get('gestoppt') else ''} <small>{_e(s.get('grund', ''))}</small>{ueb}</li>")
    liste = f"<h3>Letzte Vergleiche</h3><ul>{''.join(zeilen)}</ul>" if zeilen else ""
    dialog = ("<dialog id=vergleich-dialog><h2>Einstellungen vergleichen</h2>"
              "<p><label>Einstellung <select id=vg-einst onchange='vgLaden(this.value)'></select></label> "
              "<small>jetzt: <span id=vg-jetzt></span></small></p>"
              "<p><label>Werte (1–4, mit Komma) <input id=vg-werte size=30></label></p>"
              "<p>Backends <label><input type=checkbox class=vg-be value=vulkan checked> Vulkan</label> "
              "<label><input type=checkbox class=vg-be value=rocm checked> ROCm</label></p>"
              "<p id=vg-code-zeile hidden><label><input type=checkbox id=vg-code> Code mitmessen (dauert länger)</label></p>"
              "<p><small id=vg-messung></small><br><small>Die jetzige Einstellung läuft als Referenz mit. "
              "Dauer: <span id=vg-dauer></span>.</small></p>"
              "<p><button class=primary onclick='vgEinreihen(this)'>Einreihen</button> "
              "<button onclick=\"this.closest('dialog').close()\">Abbrechen</button></p></dialog>")
    return (f"<div class=card><h2>Einstellungen vergleichen</h2><p><small>Misst mehrere Werte einer Einstellung "
            f"gegen die jetzige, in einem Job; die models.ini ist danach wieder wie vorher.</small></p>"
            f"{knopf}{liste}{dialog}</div>")


def page(model):
    from .modelle_page import ZEICHEN  # Zeichen der Modellkarten
    karte = next((k for k in assistent.karten(_angebotene()) if k["model"] == model), None)
    if karte is None:
        return ui.page("Modell unbekannt", "<h1>Modell unbekannt</h1><p><a href='/modelle'>zurück zu den Modellen</a></p>",
                       "modelle")
    kopf = "".join(f"<th>{_e(b)}</th>" for b in karte["backends"])
    zeilen = "".join(
        f"<tr><td>{_e(r['titel'])}{'' if r['wichtig'] else ' <small>(optional)</small>'}</td>"
        + "".join(f"<td><span class='z {z['s']}'>{ZEICHEN[z['s']]}</span> <small>{_e(z['info'])}</small></td>"
                  for z in r["zellen"]) + "</tr>" for r in karte["zeilen"])
    stand = (f"<div class=card><h2>Teststand</h2><p><small>{karte['fertig']} von {karte['gesamt']} Pflichttests"
             + (" · <a href='/lauf#assistent'>Lücken füllen →</a>" if karte["luecken"] else "") + "</small></p>"
             f"<table class=tst><tr><th></th>{kopf}</tr>{zeilen}</table></div>")
    info = modellinfo.gespeichert(model)
    body = (f"<p><a href='/modelle'>← Modelle</a></p><h1>{_e(model)}</h1>"
            + stand + _info_html(model, info) + _vorschlaege_html(model, info) + _autotuning_html(model) + _vergleich_html(model)
            + _preset_html(model) + SCRIPT)
    from .serve import SERVE_CSS
    return ui.page(f"BearMetal · {model}", body, "modelle",
                   SERVE_CSS + CSS + ".tst{width:100%;font-size:.86rem}.tst td{text-align:left;padding:.2rem .4rem}")
