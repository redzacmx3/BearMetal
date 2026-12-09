"""Seite /status: BearMetal-Version und Zustand von llama-server, Docker, GPU und Code-Sandbox."""

from . import __version__, ui

CSS = r"""
#status{width:100%}#status th{width:11rem}
#status td:first-child{font-weight:600;white-space:nowrap}
.kopf{display:flex;flex-wrap:wrap;align-items:center;gap:.8rem;margin-bottom:.9rem}.kopf h1{margin:0}
"""

BODY = r"""<div class=kopf><h1>Status</h1><button onclick="pruefen()">neu prüfen</button><small id=zeit></small></div>
<table id=status><tbody>
<tr><td>BearMetal</td><td class=mono id=version>Version """ + __version__ + r"""</td></tr>
</tbody><tbody id=zeilen><tr><td colspan=2 class=muted>prüfe …</td></tr></tbody></table>
<script>
const $ = s => document.querySelector(s);
function esc(s){ return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function zeile(ok, label, text){ const c = ok===true?'ok':ok===false?'bad':'warn';
  return `<tr><td>${label}</td><td class=${c}>${ok===true?'✔':ok===false?'✘':'?'} ${esc(text)}</td></tr>`; }
async function pruefen(){
  $('#zeit').textContent = 'prüfe …';
  try {
    const s = await (await fetch('/api/status')).json(), l = s.llama;
    $('#version').textContent = 'Version ' + s.version;
    $('#zeilen').innerHTML =
      zeile(l.ok, 'llama-server', `${l.url} ${l.text}` + (l.ok ? ` · ${s.models.length} Modelle` : '')
            + (l.geladen && l.geladen.length ? ` · geladen: ${l.geladen.join(', ')}` : ''))
      + zeile(s.docker.ok, 'Docker', s.docker.text + (s.docker.backend ? ` · Backend ${s.docker.backend} (${s.docker.image})` : ''))
      + zeile(s.gpu.ok, 'GPU', s.gpu.text)
      + zeile(s.sandbox.ok ? true : null, 'Code-Sandbox', s.sandbox.text);
    $('#zeit').textContent = 'geprüft um ' + new Date().toLocaleTimeString('de-DE');
  } catch (e) {
    $('#zeilen').innerHTML = zeile(false, 'BearMetal', 'antwortet nicht');
    $('#zeit').textContent = '';
  }
}
pruefen();
</script>"""

PAGE = ui.page("BearMetal · Status", BODY, "status", CSS)
