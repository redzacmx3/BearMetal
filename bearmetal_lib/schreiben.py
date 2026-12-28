"""BearMetal schreiben: kreatives Schreiben auf Deutsch, blind von Hand bewertet, Formvorgaben automatisch geprüft.

Vier Aufträge (Kurzgeschichte, Akrostichon-Gedicht, Werbetext, persönlicher Brief). Jeder hat prüfbare Vorgaben
(Länge, Pflicht- und Verbotswörter, Anfang und Schluss …), die der Code prüft. Wie gut ein Text ist, entscheidest
du: Auf /schreiben/<lauf>/ stehen die Texte ohne Modellnamen in zufälliger Reihenfolge, aufgedeckt wird erst auf
Knopfdruck. Die Sterne (1–5) werden durch die Vorgaben gedeckelt:
  alle Vorgaben erfüllt   bis 5 Sterne
  eine Vorgabe verfehlt   höchstens 3
  mehrere verfehlt        höchstens 1
Ohne Text (Abbruch, Token-Limit) gibt es automatisch 0. Bei Wortzahlen werden 5 % Abweichung toleriert.

Die Backends unterscheiden sich in der Qualität nicht messbar, daher läuft standardmäßig nur Vulkan.

Beispiele:
  sudo python3 bearmetal.py schreiben --models "Qwen4" "Inkling-2-Mini"
  python3 bearmetal.py schreiben --zeige gedicht
  python3 bearmetal.py schreiben --selbsttest
"""
import argparse
import datetime
import functools
import json
import pathlib
import re
import sys
import time

from . import fassungen, szene
from .common import (bench_lock, Sampler, add_common_args, find_amd_device, find_power_file, finish,
                     json_schreiben, limit, read_mib, resolve_compose, restart_backend, slug, token_limits)

NAME = "schreiben"
TOLERANZ = 0.05
_WORT = re.compile(r"[0-9A-Za-zÄÖÜäöüß]+(?:[-'’][0-9A-Za-zÄÖÜäöüß]+)*")
_QUOTE_END = ("“", "”", '"', "«", "»", "‘", "’")


# ---------- Text aufbereiten und zählen ----------

def bereinigen(text: str) -> str:
    """Denkprozess, Code-Zäune und Markdown-Hervorhebungen entfernen, Zeilen trimmen."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    t = re.sub(r"^```\w*\s*$", "", t, flags=re.M)
    t = re.sub(r"\*\*|__", "", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    return "\n".join(z.strip() for z in t.strip().splitlines())


def zeilen(t: str) -> list:
    return [z for z in t.splitlines() if z.strip()]


def woerter(t: str) -> int:
    return len(_WORT.findall(t))


def _spanne(n, lo, hi):
    return lo * (1 - TOLERANZ) <= n <= hi * (1 + TOLERANZ)


def _saetze(t):
    return [s for s in re.split(r"(?<=[.!?…])\s+|\n+", t) if _WORT.search(s)]


# ---------- Aufträge ----------
# Jede Vorgabe: (Beschreibung, Prüffunktion text -> bool). Der Text ist schon bereinigt.

def _ueberschrift_kurz(t):
    z = zeilen(t)
    return bool(z) and woerter(z[0]) <= 6 and not z[0].rstrip().endswith((".", ":"))


def _rumpf(t):
    return "\n".join(zeilen(t)[1:])


def _endet_mit_rede(t):
    z = zeilen(t)
    return bool(z) and z[-1].rstrip(" .!?…").endswith(_QUOTE_END)  # auch „…“! mit Satzzeichen dahinter


def _akrostichon(wort):
    def pruef(t):
        anf = []
        for z in zeilen(t):
            m = re.search(r"[A-Za-zÄÖÜäöüß]", z)
            anf.append(m.group(0).upper() if m else "")
        return "".join(anf) == wort
    return pruef


def _oeffnungszeit(t):
    return bool(re.search(r"\bSa\.?\s*9(?:[.:]00)?\s*(?:[-–—]|bis)\s*13(?:[.:]00)?\s*Uhr", t))


FAELLE = [
    {
        "id": "geschichte", "titel": "Kurzgeschichte",
        "prompt": ("Schreib eine Kurzgeschichte auf Deutsch: Ein Bär schleicht sich nachts in eine Dorfbäckerei, "
                   "und die Bäckerin erwischt ihn.\n\nVorgaben:\n"
                   "- In der ersten Zeile steht nur die Überschrift (höchstens sechs Wörter).\n"
                   "- Danach folgen 250 bis 400 Wörter Geschichte.\n"
                   "- Die Wörter „Laterne“ und „Zimt“ kommen vor.\n"
                   "- Die Geschichte endet mit wörtlicher Rede.\n\n"
                   "Antworte nur mit der Geschichte, ohne Vorbemerkung."),
        "vorgaben": [
            ("Überschrift in der ersten Zeile, höchstens sechs Wörter", _ueberschrift_kurz),
            ("250–400 Wörter Geschichte", lambda t: _spanne(woerter(_rumpf(t)), 250, 400)),
            ("„Laterne“ und „Zimt“ kommen vor", lambda t: "laterne" in t.lower() and "zimt" in t.lower()),
            ("endet mit wörtlicher Rede", _endet_mit_rede),
        ],
    },
    {
        "id": "gedicht", "titel": "Gedicht (Akrostichon)",
        "prompt": ("Schreib ein Gedicht auf Deutsch über einen Bären, der im Herbst Vorräte für den Winter sucht.\n\n"
                   "Vorgaben:\n"
                   "- Genau neun Zeilen, ohne Überschrift.\n"
                   "- Die Anfangsbuchstaben der Zeilen ergeben von oben nach unten das Wort WALDHONIG.\n"
                   "- Das Wort „Honig“ selbst kommt im Gedicht nicht vor.\n"
                   "- Keine Zeile hat mehr als zehn Wörter.\n\n"
                   "Antworte nur mit dem Gedicht."),
        "vorgaben": [
            ("genau neun Zeilen", lambda t: len(zeilen(t)) == 9),
            ("Anfangsbuchstaben ergeben WALDHONIG", _akrostichon("WALDHONIG")),
            ("„Honig“ kommt nicht vor", lambda t: "honig" not in t.lower()),
            ("keine Zeile über zehn Wörter", lambda t: all(woerter(z) <= 10 for z in zeilen(t))),
        ],
    },
    {
        "id": "werbung", "titel": "Werbetext",
        "prompt": ("Schreib einen Werbetext auf Deutsch für den Hofladen der Imkerei Brummbär in Plön. Dort gibt es "
                   "Honig, Bienenwachskerzen und Met aus eigener Herstellung.\n\nVorgaben:\n"
                   "- Erste Zeile: ein Slogan mit höchstens sechs Wörtern.\n"
                   "- Insgesamt 80 bis 130 Wörter.\n"
                   "- Nenne die Öffnungszeit genau so: Sa 9–13 Uhr\n"
                   "- Keine Ausrufezeichen.\n"
                   "- Die Wörter „einzigartig“ und „lecker“ kommen nicht vor.\n\n"
                   "Antworte nur mit dem Werbetext."),
        "vorgaben": [
            ("Slogan in der ersten Zeile, höchstens sechs Wörter",
             lambda t: bool(zeilen(t)) and woerter(zeilen(t)[0]) <= 6),
            ("80–130 Wörter", lambda t: _spanne(woerter(t), 80, 130)),
            ("Öffnungszeit Sa 9–13 Uhr", _oeffnungszeit),
            ("keine Ausrufezeichen", lambda t: "!" not in t),
            ("ohne „einzigartig“ und „lecker“",
             lambda t: not re.search(r"einzigartig|lecker", t, re.I)),
        ],
    },
    {
        "id": "brief", "titel": "Persönlicher Brief",
        "prompt": ("Schreib einen persönlichen Brief auf Deutsch an deinen Opa Heinz zu seinem 80. Geburtstag. Du "
                   "bist sein Enkel Jonas. Erinnere an die gemeinsame Angeltour am See, als ihr am anderen Ufer einen "
                   "Bären gesehen habt.\n\nVorgaben:\n"
                   "- Erste Zeile: Lieber Opa,\n"
                   "- 150 bis 250 Wörter.\n"
                   "- In der letzten Zeile steht nur der Name Jonas.\n"
                   "- Kein Satz hat mehr als 25 Wörter.\n\n"
                   "Antworte nur mit dem Brief."),
        "vorgaben": [
            ("erste Zeile „Lieber Opa,“",
             lambda t: bool(zeilen(t)) and re.fullmatch(r"lieber opa( heinz)?\s*,", zeilen(t)[0].strip().lower()) is not None),
            ("150–250 Wörter", lambda t: _spanne(woerter(t), 150, 250)),
            ("letzte Zeile nur „Jonas“",
             lambda t: bool(zeilen(t)) and zeilen(t)[-1].strip(" .,!-–") == "Jonas"),
            ("kein Satz über 25 Wörter", lambda t: all(woerter(s) <= 25 for s in _saetze(t))),
        ],
    },
]
FALL = {f["id"]: f for f in FAELLE}


def pruefen(fall: dict, text: str) -> dict:
    """Vorgaben prüfen: Liste mit Ergebnis je Vorgabe und Sterne-Deckel."""
    t = bereinigen(text)
    ergebnis = [{"text": name, "ok": bool(fn(t))} for name, fn in fall["vorgaben"]]
    falsch = sum(not v["ok"] for v in ergebnis)
    return {"vorgaben": ergebnis, "deckel": 5 if falsch == 0 else 3 if falsch == 1 else 1, "woerter": woerter(t)}


@functools.lru_cache(maxsize=2000)
def _geprueft(datei: str, stand: int, fall: str) -> dict:
    return pruefen(FALL[fall], pathlib.Path(datei).read_text(encoding="utf-8"))


def neu_pruefen(run_dir: pathlib.Path, rows: list) -> list:
    """Vorgaben gespeicherter Texte mit den heutigen Prüfern bewerten, damit ein früherer Prüffehler keine Sterne mehr
    deckelt. Die Ergebnisdatei bleibt unverändert; fehlt der Text, gilt die alte Prüfung."""
    out = []
    for r in rows:
        if r.get("fall") in FALL and r.get("datei"):
            f = run_dir / r["datei"]
            try:
                r = {**r, **_geprueft(str(f), f.stat().st_mtime_ns, r["fall"])}
            except (OSError, ValueError):
                pass
        out.append(r)
    return out


# ---------- Selbsttest ----------

def _referenzen() -> dict:
    """Synthetische Texte, die alle Vorgaben erfüllen (nur für den Selbsttest der Prüfer)."""
    satz = "Die Bäckerin hob die Laterne und roch den warmen Zimt in der stillen Backstube."
    geschichte = "Der Bär in der Backstube\n\n" + " ".join([satz] * 22) + "\n„Komm morgen wieder, aber durch die Tür.“"
    gedicht = "\n".join(["Wo der Wind die Blätter treibt,", "Atmet still der große Bär,",
                         "Läuft durch Moos und sammelt Beeren,", "Der Winter kommt, die Höhle wartet,",
                         "Hinter Eichen liegt sein Schatz,", "Obst und Nüsse, Wurzeln, Pilze,",
                         "Nachts im Mondlicht frisst er satt,", "Im Schnee wird er dann ruhig schlafen,",
                         "Gähnend bis zum Frühlingslicht."])
    werbung = ("Süßes aus Plön, ehrlich gemacht\n\n" + " ".join(
        ["Im Hofladen der Imkerei Brummbär finden Sie Honig, Kerzen aus Bienenwachs und Met aus eigener Herstellung."] * 6)
        + " Wir haben für Sie geöffnet: Sa 9–13 Uhr.")
    brief = ("Lieber Opa,\n\n" + " ".join(
        ["Zu deinem 80. Geburtstag denke ich an unsere Angeltour am See und an den Bären am anderen Ufer."] * 10)
        + "\n\nAlles Liebe und bis bald\nJonas")
    return {"geschichte": geschichte, "gedicht": gedicht, "werbung": werbung, "brief": brief}


def selbsttest() -> bool:
    ok = True
    for fall in FAELLE:
        ref = pruefen(fall, _referenzen()[fall["id"]])
        leer = pruefen(fall, "Ich weiß es nicht.")
        gut = ref["deckel"] == 5 and leer["deckel"] < 5
        ok &= gut
        falsch = [v["text"] for v in ref["vorgaben"] if not v["ok"]]
        print(f"  {'ok ' if gut else 'FEHLER'} {fall['id']:<11} Referenz {ref['deckel']} ★"
              f"{' (verfehlt: ' + ', '.join(falsch) + ')' if falsch else ''} · Ausweichantwort {leer['deckel']} ★")
    print("Selbsttest bestanden." if ok else "Selbsttest fehlgeschlagen.")
    return ok


# ---------- Lauf ----------

def run_one(args, dev, backend: str, model: str, outdir: pathlib.Path) -> list:
    base = f"http://127.0.0.1:{args.port}"
    print(f"\n=== {backend} | {model} · Token-Grenze {limit(args, model)} ===", flush=True)
    restart_backend(args, backend)
    vram_idle = round(read_mib(dev / "mem_info_vram_used"))
    d = outdir / "texte" / backend / slug(model)
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for fall in FAELLE:
        row = {"model": model, "backend": backend, "aufgabe": NAME, "fall": fall["id"], "vram_idle_mib": vram_idle,
               "max_tokens": limit(args, model)}
        sampler = Sampler(dev)
        sampler.start()
        t0 = time.monotonic()
        try:
            resp = szene.chat(base, model, fall["prompt"], limit(args, model), args.timeout)
            row["error"] = ""
        except Exception as e:  # weiterlaufen, Fehler protokollieren
            resp = None
            row["error"] = str(e)[:200]
        wall = time.monotonic() - t0
        sampler.stop()
        row.update({"vram_peak_mib": round(sampler.peak_vram), "power_peak_w": round(sampler.peak_power),
                    "energy_wh": round(sampler.energy_j / 3600, 2), "wall_s": round(wall, 1), "datei": ""})
        if resp:
            t = resp.get("timings", {})
            row.update({
                "fassung": fassungen.sha_im_lauf(model, getattr(args, "container", "llamav2")),
                "load_s": round(wall - (t.get("prompt_ms", 0) + t.get("predicted_ms", 0)) / 1000, 1),
                "gen_tok": t.get("predicted_n"), "tg_tok_s": round(t.get("predicted_per_second", 0), 1),
                "finish": resp["choices"][0].get("finish_reason", ""),
            })
            msg = resp["choices"][0]["message"]
            text = bereinigen(msg.get("content") or "")
            if msg.get("reasoning_content"):
                (d / f"{fall['id']}.denken.md").write_text(msg["reasoning_content"], encoding="utf-8")
            if text and row["finish"] != "length":
                (d / f"{fall['id']}.md").write_text(text, encoding="utf-8")
                row["datei"] = f"texte/{backend}/{slug(model)}/{fall['id']}.md"
                row.update(pruefen(fall, text))
        print(json.dumps({k: row.get(k) for k in ("fall", "woerter", "deckel", "tg_tok_s", "finish", "error")},
                         ensure_ascii=False), flush=True)
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal schreiben", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(ap, NAME)
    ap.set_defaults(backends=["vulkan"])
    ap.add_argument("--max-tokens", type=int,
                    help="Grenze je Antwort für alle Modelle. Ohne: n-predict des Presets aus der "
                         "models.ini, sonst 32768")
    ap.add_argument("--zeige", choices=list(FALL), help="Prompt und Vorgaben eines Auftrags zeigen, ohne Modell")
    ap.add_argument("--selbsttest", action="store_true", help="Prüfer mit Referenztexten testen, ohne Modell")
    args = ap.parse_args(argv)
    if args.zeige:
        f = FALL[args.zeige]
        print(f"{f['titel']}\n\n{f['prompt']}\n\nGeprüft:\n" + "\n".join(f"  - {n}" for n, _ in f["vorgaben"]))
        return
    if args.selbsttest:
        sys.exit(0 if selbsttest() else 1)
    bench_lock()
    resolve_compose(args)
    fest = args.max_tokens is not None
    args.max_tokens = args.max_tokens or 32768
    args.limits = {} if fest else token_limits(args)
    dev = find_amd_device()
    outdir = pathlib.Path(args.out) / datetime.datetime.now().strftime("%Y%m%d-%H%M")
    outdir.mkdir(parents=True, exist_ok=True)
    print(f"GPU: {dev.resolve()}  Leistungssensor: {find_power_file(dev)}  Ausgabe: {outdir}")
    rows = []
    try:
        for backend in args.backends:
            for model in args.models:
                rows += run_one(args, dev, backend, model, outdir)
                json_schreiben(outdir / "results.json", rows)
    finally:
        finish(args)
    print(f"\nFertig: {outdir}  – bewerten unter /schreiben/{outdir.name}/")
