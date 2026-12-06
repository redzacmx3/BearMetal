"""Gemeinsame Optik für alle Seiten und Berichte: Bärchen-Icon, Tabs, Hell/Dunkel/Automatisch, Handy-tauglich.

Alles inline (CSS, Skript, Icon als data-URI), damit auch Berichte als Datei ohne Server gut aussehen und nichts
aus dem Internet geladen wird.
"""
import html
import re
from urllib.parse import quote

# Bärchen: Kraft (breiter Kopf, kräftige Farben), süß (runde Ohren, große Augen, kleines Lächeln),
# mystisch (Violett-Blau-Verlauf, leuchtender Funke auf der Stirn)
ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs>
<linearGradient id="bf" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8b5cf6"/><stop offset="1" stop-color="#2563eb"/></linearGradient>
<radialGradient id="bg" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#fffbeb"/><stop offset=".45" stop-color="#fcd34d"/><stop offset="1" stop-color="#f59e0b" stop-opacity="0"/></radialGradient>
</defs>
<circle cx="14.5" cy="17" r="10" fill="url(#bf)"/><circle cx="49.5" cy="17" r="10" fill="url(#bf)"/>
<circle cx="14.5" cy="17" r="5" fill="#ddd6fe"/><circle cx="49.5" cy="17" r="5" fill="#ddd6fe"/>
<ellipse cx="32" cy="36" rx="25" ry="23" fill="url(#bf)"/>
<ellipse cx="32" cy="46" rx="11.5" ry="9" fill="#ede9fe"/>
<ellipse cx="32" cy="42" rx="4.2" ry="3" fill="#1e1b4b"/>
<path d="M32 45v2.6M28 48.6q4 2.8 8 0" stroke="#1e1b4b" stroke-width="1.7" fill="none" stroke-linecap="round"/>
<circle cx="22.5" cy="33" r="3.4" fill="#1e1b4b"/><circle cx="41.5" cy="33" r="3.4" fill="#1e1b4b"/>
<circle cx="23.7" cy="31.8" r="1.1" fill="#fff"/><circle cx="42.7" cy="31.8" r="1.1" fill="#fff"/>
<circle cx="32" cy="22" r="7" fill="url(#bg)"/>
<path d="M32 16.5q.9 4.6 5.5 5.5q-4.6.9-5.5 5.5q-.9-4.6-5.5-5.5q4.6-.9 5.5-5.5z" fill="#fef3c7"/>
</svg>"""
ICON_URI = "data:image/svg+xml," + quote(ICON_SVG.replace("\n", ""))

TABS = [("uebersicht", "Übersicht", "/"), ("rangliste", "Rangliste", "/rangliste"), ("lauf", "Lauf", "/lauf"),
        ("stats", "Statistik", "/stats")]

CSS = """
:root{--bg:#f6f7fb;--card:#fff;--fg:#1a1d29;--muted:#667085;--border:#e2e5ee;--row:#f3f4f9;--head:#eef0f7;
--accent:#6d28d9;--accent2:#2563eb;--ok:#15803d;--bad:#c62828;--warn:#b45309;--star:#e8a200;--code:#111827;--codefg:#e5e7eb;
--shadow:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.08);color-scheme:light}
:root[data-theme=dark]{--bg:#0e1016;--card:#171a23;--fg:#e7e9f0;--muted:#9aa2b4;--border:#2a2f3d;--row:#1b1f2b;--head:#202535;
--accent:#a78bfa;--accent2:#60a5fa;--ok:#4ade80;--bad:#f87171;--warn:#fbbf24;--star:#fbbf24;--code:#0a0c11;--codefg:#d1d5db;
--shadow:none;color-scheme:dark}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0e1016;--card:#171a23;--fg:#e7e9f0;--muted:#9aa2b4;
--border:#2a2f3d;--row:#1b1f2b;--head:#202535;--accent:#a78bfa;--accent2:#60a5fa;--ok:#4ade80;--bad:#f87171;--warn:#fbbf24;
--star:#fbbf24;--code:#0a0c11;--codefg:#d1d5db;--shadow:none;color-scheme:dark}}
*{box-sizing:border-box}
html body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
html body main{max-width:84rem;margin:0 auto;padding:1rem 1.2rem 3rem}
html body a{color:var(--accent2)}
h1{font-size:1.5rem;margin:.4rem 0 .8rem}h2{font-size:1.15rem;margin:1.4rem 0 .6rem}
small,.muted{color:var(--muted)}
.bx-head{position:sticky;top:0;z-index:10;background:var(--card);border-bottom:1px solid var(--border);box-shadow:var(--shadow)}
.bx-head .in{max-width:84rem;margin:0 auto;display:flex;align-items:center;gap:.8rem;padding:.45rem 1.2rem}
.bx-logo{display:flex;align-items:center;gap:.45rem;font-weight:700;font-size:1.1rem;color:var(--fg);text-decoration:none}
.bx-logo img{width:30px;height:30px}
.bx-tabs{display:flex;gap:.2rem;overflow-x:auto;flex:1;scrollbar-width:none}
.bx-tabs::-webkit-scrollbar{display:none}
.bx-tabs a{padding:.45rem .8rem;border-radius:8px;text-decoration:none;color:var(--muted);white-space:nowrap;font-weight:500}
.bx-tabs a:hover{background:var(--row);color:var(--fg)}
.bx-tabs a.on{background:var(--accent);color:#fff}
.bx-theme{border:1px solid var(--border);background:var(--card);color:var(--fg);border-radius:8px;padding:.35rem .6rem;
cursor:pointer;font-size:.85rem;white-space:nowrap}
html body table{border-collapse:collapse;background:var(--card);margin:0 0 1.4rem;font-variant-numeric:tabular-nums;
box-shadow:var(--shadow);border-radius:8px}
html body td,html body th{border:1px solid var(--border);padding:.35rem .55rem;vertical-align:top}
html body th{background:var(--head);font-weight:600;text-align:left}
html body tr:nth-child(even) td{background:var(--row)}
.card,.box{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:.8rem 1rem;margin-bottom:1rem;
box-shadow:var(--shadow)}
button,.btn{font:inherit;border:1px solid var(--border);background:var(--card);color:var(--fg);border-radius:8px;
padding:.4rem .8rem;cursor:pointer}
button:hover{border-color:var(--accent)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
input,select{font:inherit;background:var(--card);color:var(--fg);border:1px solid var(--border);border-radius:6px;padding:.25rem .4rem}
input[type=checkbox],input[type=radio]{accent-color:var(--accent)}
pre{background:var(--code);color:var(--codefg);border-radius:8px;padding:.7rem;overflow:auto}
.ok{color:var(--ok)}.bad,.warn-strong{color:var(--bad)}.warn{color:var(--warn)}
.pill{display:inline-block;padding:.05rem .5rem;border-radius:99px;font-size:.8rem;font-weight:600;border:1px solid currentColor}
@media (max-width:820px){
html body main{padding:.7rem .7rem 3rem}
html body table{display:block;overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}
.bx-head .in{padding:.4rem .6rem;gap:.4rem}.bx-logo span{display:none}
.bx-tabs a{padding:.5rem .65rem}
button{padding:.55rem .9rem}
h1{font-size:1.3rem}
}
"""

THEME_JS = """<script>(function(){var t=localStorage.getItem('bx-theme');if(t&&t!=='auto')document.documentElement.dataset.theme=t;})();
function bxTheme(b){var o=['auto','light','dark'],t=localStorage.getItem('bx-theme')||'auto';t=o[(o.indexOf(t)+1)%3];
localStorage.setItem('bx-theme',t);if(t==='auto')delete document.documentElement.dataset.theme;else document.documentElement.dataset.theme=t;bxLabel();}
function bxLabel(){var t=localStorage.getItem('bx-theme')||'auto',b=document.getElementById('bx-theme');
if(b)b.textContent={auto:'◐ Auto',light:'☀ Hell',dark:'☾ Dunkel'}[t];}
document.addEventListener('DOMContentLoaded',bxLabel);</script>"""

MARKER = "<!--baenchie-ui-->"


def head(title: str, extra_css: str = "") -> str:
    return (f"<!doctype html><html lang=de><head><meta charset=utf-8>{MARKER}"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)}</title><link rel=icon href=\"{ICON_URI}\">"
            f"<meta name=theme-color content='#6d28d9'>{THEME_JS}<style>{CSS}{extra_css}</style></head>")


def header(active: str = None) -> str:
    tabs = "".join(f"<a href='{href}'{' class=on' if key == active else ''}>{label}</a>" for key, label, href in TABS)
    return (f"<header class=bx-head><div class=in><a class=bx-logo href='/'><img src=\"{ICON_URI}\" alt=''>"
            f"<span>baenchie</span></a><nav class=bx-tabs>{tabs}</nav>"
            "<button id=bx-theme class=bx-theme onclick='bxTheme()' title='Hell, Dunkel oder wie das Gerät'>◐ Auto</button>"
            "</div></header>")


def page(title: str, body: str, active: str = None, extra_css: str = "") -> str:
    """Vollständige Seite mit Kopfzeile. body ist der Inhalt (ohne <body>)."""
    return f"{head(title, extra_css)}<body>{header(active)}<main>{body}</main></body></html>"


def inject(doc: str, active: str = None) -> str:
    """Ältere Berichte (vor der neuen Optik) beim Ausliefern einkleiden: neue Kopfzeile und Farben, deren eigenes
    CSS bleibt, wird aber durch spezifischere Regeln übersteuert."""
    if MARKER in doc:
        return doc
    css = (f"<meta name=viewport content='width=device-width,initial-scale=1'><link rel=icon href=\"{ICON_URI}\">"
           f"{THEME_JS}<style>{CSS}html body{{margin:0;padding:0}}</style>")
    doc = re.sub(r"<p><a href='/'>← Übersicht</a>.*?</p>", "", doc, count=1)
    i = doc.find("</style>")
    i = i + 8 if i >= 0 else 0
    return doc[:i] + css + header(active) + "<main>" + doc[i:] + "</main>"
