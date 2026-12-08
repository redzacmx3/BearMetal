"""BearMetal abgleich: eigene Rangliste gegen öffentliche Ranglisten halten.

Liegen unsere Ergebnisse grob in derselben Reihenfolge wie öffentliche Benchmarks (z. B. LiveBench,
Artificial Analysis, BenchLM), messen wir offenbar etwas Ähnliches. Große Abweichungen bei einzelnen Modellen
sind die spannenden Stellen: Quantisierung, deutsche Texte, Backend, Token-Grenze oder ein Fehler bei uns.

Die öffentlichen Werte trägt man in abgleich.json im BearMetal-Ordner ein (Vorlage: abgleich.beispiel.json).
Je Quelle ein Gesamtwert oder Werte je Kategorie; „zuordnung“ sagt, welche unserer Bereiche zu einer Kategorie
passen. Verglichen wird je Modell das bessere Backend (oder --backend).

Ausgabe je Quelle und Kategorie: Spearman-Rangkorrelation (1 = gleiche Reihenfolge, 0 = kein Zusammenhang,
negativ = umgekehrt) über die Modelle, die beide Seiten haben, und die Modelle mit der größten Rangabweichung.
Mit weniger als 5 gemeinsamen Modellen ist die Korrelation nur ein grober Hinweis.

Beispiele:
  python3 bearmetal.py abgleich
  python3 bearmetal.py abgleich --backend vulkan
"""
import argparse
import html
import json

from . import rangliste
from .common import DATA, ROOT

# eigene Werte im Datenordner gehen vor, sonst die mitgelieferte Datei
DATEI = next((p for p in (DATA / "abgleich.json", ROOT / "abgleich.json") if p.exists()), DATA / "abgleich.json")
STANDARD_ZUORDNUNG = {"coding": ["code", "werkstatt"], "agentic": ["agent"], "instruction": ["anweisungen"],
                      "data": ["extraktion"], "long_context": ["kontext"]}


def _raenge(werte: dict) -> dict:
    """Ränge 1..n (1 = bester = höchster Wert), Gleichstände bekommen den mittleren Rang."""
    order = sorted(werte, key=lambda k: -werte[k])
    r, i = {}, 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and werte[order[j + 1]] == werte[order[i]]:
            j += 1
        for k in order[i:j + 1]:
            r[k] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a: dict, b: dict):
    keys = sorted(set(a) & set(b))
    if len(keys) < 3:
        return None, keys, {}, {}
    ra, rb = _raenge({k: a[k] for k in keys}), _raenge({k: b[k] for k in keys})
    ma, mb = sum(ra.values()) / len(keys), sum(rb.values()) / len(keys)
    cov = sum((ra[k] - ma) * (rb[k] - mb) for k in keys)
    va = sum((ra[k] - ma) ** 2 for k in keys) ** .5
    vb = sum((rb[k] - mb) ** 2 for k in keys) ** .5
    return (cov / (va * vb) if va and vb else None), keys, ra, rb


def eigene_werte(backend=None) -> dict:
    """Modell -> {"gesamt": Qualität, bereich: Sterne} aus der Rangliste, je Modell das bessere Backend."""
    entries = [e for e in rangliste.collect() if e["qualitaet"] is not None and (not backend or e["backend"] == backend)]
    best = {}
    for e in entries:
        if e["model"] not in best or e["qualitaet"] > best[e["model"]]["qualitaet"]:
            best[e["model"]] = e
    return {m: {"gesamt": e["qualitaet"], **e["aufgaben"], "_backend": e["backend"]} for m, e in best.items()}


def vergleiche(daten: dict, eigen: dict) -> list:
    zuordnung = {**STANDARD_ZUORDNUNG, **daten.get("zuordnung", {})}
    out = []
    quellen = sorted({q for werte in daten.get("modelle", {}).values() for q in werte})
    for q in quellen:
        kategorien = {"gesamt"}
        for werte in daten["modelle"].values():
            if isinstance(werte.get(q), dict):
                kategorien |= set(werte[q])
        for kat in sorted(kategorien, key=lambda k: (k != "gesamt", k)):
            pub = {}
            for m, werte in daten["modelle"].items():
                v = werte.get(q)
                v = v if not isinstance(v, dict) else v.get(kat)
                if isinstance(v, (int, float)) and (kat == "gesamt" or isinstance(werte.get(q), dict)):
                    pub[m] = float(v)
            if kat == "gesamt":
                uns = {m: w["gesamt"] for m, w in eigen.items()}
                bereiche = ["Ø Sterne"]
            else:
                bereiche = zuordnung.get(kat, [])
                uns = {}
                for m, w in eigen.items():
                    xs = [w[b] for b in bereiche if w.get(b) is not None]
                    if xs:
                        uns[m] = sum(xs) / len(xs)
            rho, keys, ru, rp = spearman(uns, pub)
            if not keys:
                continue
            abw = sorted(((ru[k] - rp[k], k) for k in keys), key=lambda x: -abs(x[0]))[:3] if rho is not None else []
            out.append({"quelle": q, "kategorie": kat, "bereiche": bereiche, "n": len(keys), "rho": rho,
                        "abweichungen": [{"model": k, "rang_uns": ru[k], "rang_oeffentlich": rp[k]} for d, k in abw
                                         if abs(d) >= 2]})
    return out


def _urteil(rho, n):
    if rho is None:
        return "zu wenig gemeinsame Modelle"
    s = "stark" if rho >= 0.7 else "mittel" if rho >= 0.4 else "schwach" if rho >= 0.1 else "kein" if rho > -0.1 else "gegenläufig"
    return f"{s}{' (wenige Modelle)' if n < 5 else ''}"


def lade():
    if not DATEI.exists():
        return None
    return json.loads(DATEI.read_text(encoding="utf-8"))


def render_text(res, quellen_info) -> str:
    out = ["Abgleich mit öffentlichen Ranglisten (Spearman, 1 = gleiche Reihenfolge)", ""]
    for r in res:
        rho = "–" if r["rho"] is None else f"{r['rho']:+.2f}"
        out.append(f"  {r['quelle']:20s} {r['kategorie']:14s} rho {rho:>6s}  n={r['n']:<2d} {_urteil(r['rho'], r['n']):22s}"
                   f" (unsere: {', '.join(r['bereiche'])})")
        for a in r["abweichungen"]:
            richtung = "bei uns besser" if a["rang_uns"] < a["rang_oeffentlich"] else "bei uns schlechter"
            out.append(f"  {'':36s} {a['model']}: Rang {a['rang_uns']:g} bei uns, {a['rang_oeffentlich']:g} öffentlich "
                       f"({richtung})")
    if quellen_info:
        out += ["", "Quellen: " + "; ".join(f"{k}: {v}" for k, v in quellen_info.items())]
    return "\n".join(out)


def render_html(res, quellen_info) -> str:
    if not res:
        return ""
    rows = ""
    for r in res:
        abw = "; ".join(f"{html.escape(a['model'])} {a['rang_uns']:g} ↔ {a['rang_oeffentlich']:g}" for a in r["abweichungen"])
        rho = "–" if r["rho"] is None else f"{r['rho']:+.2f}"
        rows += (f"<tr><td>{html.escape(r['quelle'])}</td><td>{html.escape(r['kategorie'])}</td>"
                 f"<td>{html.escape(', '.join(r['bereiche']))}</td><td>{rho}</td>"
                 f"<td>{r['n']}</td><td>{html.escape(_urteil(r['rho'], r['n']))}</td><td>{abw}</td></tr>")
    q = "; ".join(f"{html.escape(k)}: {html.escape(str(v))}" for k, v in (quellen_info or {}).items())
    return ("<h2>Abgleich mit öffentlichen Ranglisten</h2><p class=muted>Spearman-Rangkorrelation: 1 = gleiche "
            "Reihenfolge, 0 = kein Zusammenhang. Abweichungen: Rang bei uns ↔ öffentlich (je Modell das bessere Backend)."
            f"</p><table class=ab><tr><th>Quelle</th><th>Kategorie</th><th>unsere Bereiche</th><th>rho</th><th>n</th>"
            f"<th>Zusammenhang</th><th>größte Abweichungen</th></tr>{rows}</table>"
            + (f"<p class=muted style='font-size:.8rem'>{q}</p>" if q else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal abgleich", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", choices=["vulkan", "rocm"], help="nur dieses Backend statt des besseren je Modell")
    ap.add_argument("--json", action="store_true", help="Ergebnis als JSON")
    args = ap.parse_args(argv)
    daten = lade()
    if daten is None:
        raise SystemExit(f"{DATEI} fehlt. Vorlage: abgleich.beispiel.json kopieren und Werte eintragen.")
    res = vergleiche(daten, eigene_werte(args.backend))
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif not res:
        print("Keine gemeinsamen Modelle: Die Namen in abgleich.json müssen den Preset-Namen entsprechen.")
    else:
        print(render_text(res, daten.get("quellen")))
