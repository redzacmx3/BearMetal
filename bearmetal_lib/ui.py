"""Gemeinsame Optik für alle Seiten und Berichte: BearMetal-Stil „Mystic Dark-Tech“ (dunkel als Standard, hell
umschaltbar), Kopfzeile mit Logo, Tabs und Lauf-Status, handy-tauglich.

CSS, Skript und Logo sind inline (Logo als data-URI), damit Berichte auch als Datei ohne Server gut aussehen und
nichts aus dem Internet geladen wird. Die Bilder von Bainchy liefert serve unter /assets/ aus; Berichte brauchen sie
nicht.
"""
import base64
import html
import pathlib
import re

ASSETS = pathlib.Path(__file__).resolve().parent / "assets"
ICON_URI = "data:image/png;base64," + base64.b64encode((ASSETS / "logo-64.png").read_bytes()).decode()

TABS = [("empfehlung", "Empfehlung", "/"), ("rangliste", "Rangliste", "/rangliste"),
        ("modelle", "Modelle", "/modelle"), ("lauf", "Lauf", "/lauf"),
        ("berichte", "Berichte", "/berichte"), ("stats", "Statistik", "/stats"), ("status", "Status", "/status")]

# Farben: dunkel (Standard) und hell. Die alten Namen (--accent, --row, --head, --star …) bleiben, damit das
# Seiten-CSS und ältere Berichte weiter passen.
_DARK = ("--bg:#0D1117;--card:#161B22;--card2:#1F2631;--border:#212B36;--line:#2B3644;--fg:#F1F5F9;--muted:#94A3B8;"
         "--dim:#64748B;--cyan:#38BDF8;--cyan-l:#7DD3FC;--cyan-g:rgba(56,189,248,.14);--amber:#F59E0B;"
         "--amber-g:rgba(245,158,11,.14);--ok:#10B981;--bad:#EF4444;--warn:#F59E0B;--star:#F59E0B;"
         "--code:#0A0D12;--codefg:#D1D5DB;--shadow:none;--grid:rgba(56,189,248,.06);color-scheme:dark")
_LIGHT = ("--bg:#F4F6F9;--card:#FFFFFF;--card2:#EEF2F6;--border:#DDE3EA;--line:#CBD5E1;--fg:#0F172A;--muted:#475569;"
          "--dim:#64748B;--cyan:#0284C7;--cyan-l:#0369A1;--cyan-g:rgba(2,132,199,.10);--amber:#B45309;"
          "--amber-g:rgba(217,119,6,.12);--ok:#047857;--bad:#B91C1C;--warn:#B45309;--star:#D97706;"
          "--code:#0F172A;--codefg:#E2E8F0;--shadow:0 1px 2px rgba(15,23,42,.06);--grid:rgba(2,132,199,.07);"
          "color-scheme:light")

CSS = (":root{" + _DARK + ";--accent:var(--cyan);--accent2:var(--cyan);--row:var(--card2);--head:var(--card);"
       "--f-tech:'Space Grotesk','Segoe UI Variable Display','Segoe UI',system-ui,sans-serif;"
       "--f-body:Inter,'Segoe UI Variable Text','Segoe UI',system-ui,-apple-system,Roboto,sans-serif;"
       "--f-mono:'JetBrains Mono','Cascadia Mono',ui-monospace,SFMono-Regular,Consolas,monospace}"
       ":root[data-theme=light]{" + _LIGHT + "}" + """
*{box-sizing:border-box}
html body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 var(--f-body);
background-image:radial-gradient(var(--grid) 1px,transparent 1px);background-size:28px 28px}
html body main{max-width:80rem;margin:0 auto;padding:1.1rem 1.2rem 3.5rem}
html body a{color:var(--cyan)}
h1,h2,h3{font-family:var(--f-tech);font-weight:600;letter-spacing:.005em}
h1{font-size:1.6rem;margin:.4rem 0 .9rem}h2{font-size:1.2rem;margin:1.8rem 0 .7rem}
small,.muted{color:var(--muted)}
.mono{font-family:var(--f-mono);font-variant-numeric:tabular-nums}
.bx-head{position:sticky;top:0;z-index:10;background:color-mix(in srgb,var(--bg) 86%,transparent);
backdrop-filter:blur(10px);border-bottom:1px solid var(--border)}
.bx-head .in{max-width:80rem;margin:0 auto;display:flex;align-items:center;gap:1rem;padding:.5rem 1.2rem}
.bx-logo{display:flex;align-items:center;gap:.5rem;font:1.2rem var(--f-tech);color:var(--fg);text-decoration:none;white-space:nowrap}
.bx-logo img{width:32px;height:32px;border-radius:8px}
.bx-logo b{font-weight:700}.bx-logo i{font-style:normal;font-weight:300;color:var(--muted)}
.bx-tabs{display:flex;gap:.15rem;overflow-x:auto;flex:1;scrollbar-width:none}
.bx-tabs::-webkit-scrollbar{display:none}
.bx-tabs a{padding:.42rem .8rem;border-radius:8px;text-decoration:none;color:var(--muted);white-space:nowrap;font-weight:500}
.bx-tabs a:hover{background:var(--card);color:var(--fg)}
.bx-tabs a.on{background:var(--card);color:var(--fg);box-shadow:inset 0 -2px 0 var(--cyan)}
.bx-run{display:none;align-items:center;gap:.45rem;font-size:.82rem;color:var(--muted);white-space:nowrap;text-decoration:none;
border:1px solid var(--border);border-radius:99px;padding:.2rem .7rem .2rem .25rem;background:var(--card)}
.bx-run img{width:24px;height:24px;border-radius:50%}
.bx-run.on{display:flex}
.bx-dot{width:7px;height:7px;border-radius:50%;background:var(--cyan);box-shadow:0 0 8px var(--cyan);animation:bxp 1.6s infinite}
@keyframes bxp{50%{opacity:.3}}
.bx-theme{border:1px solid var(--border);background:var(--card);color:var(--fg);border-radius:8px;padding:.32rem .6rem;
cursor:pointer;font-size:.85rem;white-space:nowrap}
html body table{border-collapse:separate;border-spacing:0;background:var(--card);margin:0 0 1.4rem;
font-variant-numeric:tabular-nums;border:1px solid var(--border);border-radius:12px;overflow:hidden;box-shadow:var(--shadow)}
html body td,html body th{border:0;border-bottom:1px solid var(--border);padding:.45rem .65rem;vertical-align:top}
html body tr:last-child td{border-bottom:0}
html body th{background:var(--card);font:600 .72rem var(--f-mono);text-transform:uppercase;letter-spacing:.05em;
color:var(--dim);text-align:left;border-bottom-color:var(--line);white-space:nowrap}
html body tr:nth-child(even) td{background:transparent}
html body tr:hover td{background:var(--card2)}
.card,.box{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:.9rem 1.1rem;margin-bottom:1rem;
box-shadow:var(--shadow)}
details.card>summary{cursor:pointer}
button,.btn{font:inherit;border:1px solid var(--border);background:var(--card);color:var(--fg);border-radius:9px;
padding:.42rem .85rem;cursor:pointer;text-decoration:none;display:inline-block}
button:hover,.btn:hover{border-color:var(--cyan)}
button.primary,.btn.primary{background:var(--cyan);border-color:var(--cyan);color:#06121c;font-weight:600}
input,select,textarea{font:inherit;background:var(--card2);color:var(--fg);border:1px solid var(--border);border-radius:7px;padding:.28rem .45rem}
input[type=checkbox],input[type=radio]{accent-color:var(--cyan)}
pre{background:var(--code);color:var(--codefg);border:1px solid var(--border);border-radius:10px;padding:.75rem;overflow:auto;
font-family:var(--f-mono);font-size:.85rem}
code{font-family:var(--f-mono);font-size:.9em}
.ok{color:var(--ok)}.bad,.warn-strong{color:var(--bad)}.warn{color:var(--warn)}
.pill{display:inline-block;padding:.05rem .5rem;border-radius:99px;font-size:.78rem;font-weight:600;border:1px solid currentColor}
.tag{font:600 .68rem var(--f-mono);letter-spacing:.08em;text-transform:uppercase;padding:.12rem .5rem;border-radius:99px;
vertical-align:middle;color:var(--cyan);background:var(--cyan-g)}
.tag.a{color:var(--amber);background:var(--amber-g)}
.be{font:.75rem var(--f-mono);padding:.08rem .42rem;border-radius:5px;border:1px solid var(--line);color:var(--muted)}
.be.vulkan{color:var(--cyan-l);border-color:color-mix(in srgb,var(--cyan) 40%,transparent)}
@media (max-width:820px){
html body main{padding:.7rem .7rem 3rem}
html body table{display:block;overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}
.bx-head .in{padding:.4rem .6rem;gap:.45rem}.bx-logo i,.bx-logo b,.bx-run span{display:none}
.bx-tabs a{padding:.5rem .6rem}
button{padding:.55rem .9rem}
h1{font-size:1.3rem}
}
""")

# Standard ist dunkel; hell nur, wenn gewählt. Der Lauf-Status in der Kopfzeile fragt /api/jobs ab, aber nur, wenn
# die Seite von serve kommt (bei Berichten als Datei gibt es keine API).
THEME_JS = """<script>(function(){if(localStorage.getItem('bx-theme')==='light')document.documentElement.dataset.theme='light';})();
function bxTheme(){var t=document.documentElement.dataset.theme==='light'?'dark':'light';localStorage.setItem('bx-theme',t);
if(t==='light')document.documentElement.dataset.theme='light';else delete document.documentElement.dataset.theme;bxLabel();}
function bxLabel(){var b=document.getElementById('bx-theme');if(b)b.textContent=document.documentElement.dataset.theme==='light'?'☀ Hell':'☾ Dunkel';}
function bxRun(){var a=document.getElementById('bx-run');if(!a||!/^https?:/.test(location.protocol))return;
fetch('/api/jobs').then(function(r){return r.json()}).then(function(d){var j=(d.jobs||[]).filter(function(x){return x.status==='läuft'})[0],
w=(d.jobs||[]).filter(function(x){return x.status==='wartet'}).length;a.classList.toggle('on',!!j);
if(j)a.querySelector('span').textContent='Lauf: '+j.name+(w?' · +'+w+' wartend':'');}).catch(function(){});}
document.addEventListener('DOMContentLoaded',function(){var t=document.querySelector('.bx-tabs a.on');
if(t)t.parentNode.scrollLeft=t.offsetLeft-t.parentNode.offsetLeft-20;bxLabel();bxRun();setInterval(bxRun,15000);});</script>"""

MARKER = "<!--bearmetal-ui-->"
OLD_MARKER = "<!--baenchie-ui-->"


def be(backend: str) -> str:
    """Backend als kleines Etikett (Vulkan cyan)."""
    return f"<span class='be {html.escape(backend)}'>{html.escape(backend)}</span>"


def head(title: str, extra_css: str = "") -> str:
    return (f"<!doctype html><html lang=de><head><meta charset=utf-8>{MARKER}"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)}</title><link rel=icon href=\"{ICON_URI}\">"
            f"<link rel=apple-touch-icon href='/assets/logo-180.png'>"
            f"<meta name=theme-color content='#0D1117'>{THEME_JS}<style>{CSS}{extra_css}</style></head>")


def header(active: str = None) -> str:
    tabs = "".join(f"<a href='{href}'{' class=on' if key == active else ''}>{label}</a>" for key, label, href in TABS)
    return (f"<header class=bx-head><div class=in><a class=bx-logo href='/'><img src=\"{ICON_URI}\" alt=''>"
            f"<span><b>Bear</b><i>Metal</i></span></a><nav class=bx-tabs>{tabs}</nav>"
            "<a id=bx-run class=bx-run href='/lauf' title='Laufender Benchmark'><img src='/assets/bainchy-lauf.webp' alt=''>"
            "<i class=bx-dot></i><span>Lauf</span></a>"
            "<button id=bx-theme class=bx-theme onclick='bxTheme()' title='Dunkel oder hell'>☾ Dunkel</button>"
            "</div></header>")


def page(title: str, body: str, active: str = None, extra_css: str = "") -> str:
    """Vollständige Seite mit Kopfzeile. body ist der Inhalt (ohne <body>)."""
    return f"{head(title, extra_css)}<body>{header(active)}<main>{body}</main></body></html>"


def inject(doc: str, active: str = None) -> str:
    """Ältere Berichte beim Ausliefern einkleiden: neue Kopfzeile und Farben. Deren eigenes CSS bleibt, wird aber
    durch das danach eingefügte (oder spezifischere) CSS übersteuert."""
    if MARKER in doc:  # aktueller Stil: nur die Kopfzeile erneuern, damit neue Tabs auch in alten Berichten stehen
        return re.sub(r"<header class=bx-head>.*?</header>", lambda _: header(active), doc, count=1, flags=re.S)
    if OLD_MARKER in doc:  # Bericht im Stil vor BearMetal: alte Kopfzeile tauschen, neues CSS hinten anhängen
        doc = re.sub(r"<header class=bx-head>.*?</header>", header(active), doc, count=1, flags=re.S)
        doc = re.sub(r"<script>\(function\(\)\{var t=localStorage.*?</script>", THEME_JS, doc, count=1, flags=re.S)
        doc = doc.replace("<title>baenchie", "<title>BearMetal")
        doc = re.sub(r"<link rel=icon href=\"[^\"]*\">", f"<link rel=icon href=\"{ICON_URI}\">", doc, count=1)
        # alte Farbvariablen entfernen (die Regel im @media wäre spezifischer als die neue)
        doc = re.sub(r"@media \(prefers-color-scheme:dark\)\{:root:not\(\[data-theme=light\]\)\{[^}]*\}\}", "", doc, count=1)
        doc = re.sub(r":root(\[data-theme=dark\])?\{[^}]*\}", "", doc, count=2)
        i = doc.find("</style>")
        return doc[:i] + CSS + doc[i:] if i >= 0 else doc
    css = (f"<meta name=viewport content='width=device-width,initial-scale=1'><link rel=icon href=\"{ICON_URI}\">"
           f"{THEME_JS}<style>{CSS}html body{{margin:0;padding:0}}</style>")
    doc = re.sub(r"<p><a href='/'>← Übersicht</a>.*?</p>", "", doc, count=1)
    i = doc.find("</style>")
    i = i + 8 if i >= 0 else 0
    return doc[:i] + css + header(active) + "<main>" + doc[i:] + "</main>"
