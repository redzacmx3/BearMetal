"""BearMetal rate: Sterne (0–5) von Hand vergeben: Szenen (Lachsfang, im Archiv Giraffen) und Texte (schreiben).

Skala Lachsfang:
  0  Abbruch oder Token-Limit ohne Ergebnis (wird automatisch vergeben, wenn keine Seite entstand)
  1  läuft nicht oder zeigt nichts
  2  etwas erkennbar, aber kein Bär oder nichts bewegt sich
  3  erkennbarer Bär und Fische, die Szene bewegt sich
  4  Sprung und Fang sind zu sehen, das Wasser fließt
  5  überzeugend: Bär, Lachssprung, Fang und Wasserfall wirken stimmig

Die Bewertung landet als ratings.json im jeweiligen Ergebnisordner. Ohne --run wird der jüngste Lauf des Tests
(--test, Standard lachsfang) genommen, der die Kombination aus Modell und Backend enthält.
Bequemer geht es im Browser: bearmetal.py serve

Beispiele:
  python3 bearmetal.py rate "Qwen4|vulkan=5" "Qwen4|rocm=1"
  python3 bearmetal.py rate --run results/lachsfang/20261209-2000 "Qwen4 - Fast|vulkan=3"
  python3 bearmetal.py rate --test giraffe "Qwen4|vulkan=4"
  python3 bearmetal.py rate --test schreiben "Qwen4|vulkan|gedicht=4"

Texte (schreiben) bewertet man besser blind im Browser unter /schreiben/<lauf>/. Ihre Sterne werden durch die
Formvorgaben gedeckelt: eine verfehlt höchstens 3, mehrere höchstens 1.
"""
import argparse
import json
import pathlib
import sys
import threading

from .common import RESULTS, json_lesen, json_schreiben

SKALEN = {
    "lachsfang": {0: "Abbruch/Token-Limit", 1: "läuft nicht", 2: "kein Bär / nichts bewegt sich",
                  3: "Bär und Fische, bewegt sich", 4: "Sprung und Fang zu sehen", 5: "überzeugend"},
    "giraffe": {0: "Abbruch/Token-Limit", 1: "läuft nicht", 2: "keine Giraffe / läuft nicht",
                3: "erkennbar, bewegt sich", 4: "gute Proportionen, flüssig", 5: "überzeugend"},
    "schreiben": {0: "Abbruch/kein Text", 1: "unbrauchbar", 2: "schwach, holprig oder Klischees", 3: "ordentlich",
                  4: "gut, lebendig, eigener Ton", 5: "hervorragend, würde ich so verwenden"},
}
_lock = threading.Lock()  # der Server nimmt Bewertungen gleichzeitig an


def key(model: str, backend: str, fall: str = None) -> str:
    return f"{model}|{backend}" + (f"|{fall}" if fall else "")


def load(run_dir: pathlib.Path) -> dict:
    return json_lesen(run_dir / "ratings.json", {})


def save(run_dir: pathlib.Path, model: str, backend: str, stars, fall: str = None):
    f = run_dir / "ratings.json"
    with _lock:
        try:  # hier nicht nachsichtig lesen: sonst ersetzt eine neue Bewertung alle alten
            data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except ValueError as e:
            raise ValueError(f"{f} ist beschädigt, Bewertung nicht gespeichert ({e})")
        if stars is None:
            data.pop(key(model, backend, fall), None)
        else:
            data[key(model, backend, fall)] = int(stars)
        json_schreiben(f, data)


def load_rows(run_dir: pathlib.Path) -> list:
    rows = json_lesen(run_dir / "results.json", [])
    if any("fall" in r for r in rows):
        from .schreiben import neu_pruefen
        rows = neu_pruefen(run_dir, rows)
    return rows


def ungemessen(row: dict) -> bool:
    """Aufgaben-Zeile ohne Aussage über das Modell: nicht geladen, oder llama ist unterwegs ausgefallen. Zählt nicht als
    0 Sterne, sondern als noch nicht gelaufen. War nur jeder Text zu lang für den Kontext, bleibt es bei 0."""
    return bool("aufgabe" in row and row.get("error")
                and (row.get("ausfall") or not (row.get("n") or row.get("zu_lang"))))


def effective(row: dict, ratings: dict):
    """(Sterne, Quelle): manuell vergeben (bei Texten durch die Vorgaben gedeckelt), automatisch 0 ohne Ergebnis,
    sonst (None, None)."""
    k = key(row["model"], row["backend"], row.get("fall"))
    if k in ratings:
        deckel = row.get("deckel")
        if deckel is not None and ratings[k] > deckel:
            return deckel, "gedeckelt"
        return ratings[k], "manuell"
    # html nur prüfen, wo die Aufgabe eine Datei erzeugt (Szenen); andere Aufgaben haben das Feld nicht
    if row.get("error") or row.get("finish") == "length":
        return 0, "auto"
    if "stars_auto" in row:  # automatisch geprüfte Aufgaben (bearmetal.py aufgaben)
        return row["stars_auto"], "auto"
    if ("html" in row and not row["html"]) or ("datei" in row and not row["datei"]):
        return 0, "auto"
    return None, None


def nur_neueste(items: list) -> list:
    """Von Hand bewertete Tests: Ein neuer Lauf ersetzt den alten, statt mit ihm gemittelt zu werden (sonst ziehen
    abgebrochene Läufe mit automatisch 0 Sternen die Bewertung herunter).

    items: (bewertungen, zeile), neuester Lauf zuerst. Je Modell, Backend und Auftrag bleibt die neueste Zeile mit
    Sternen. Ist ein neuerer Lauf noch unbewertet, bleibt er zusätzlich drin, damit er als offen gezählt wird."""
    out, fertig, offen = [], set(), set()
    for rat, row in items:
        k = (row["model"], row["backend"], row.get("fall"))
        if k in fertig:
            continue
        if effective(row, rat)[0] is not None:
            fertig.add(k)
        elif k in offen:
            continue
        else:
            offen.add(k)
        out.append((rat, row))
    return out


def runs(base: pathlib.Path = None) -> list:
    base = base or RESULTS / "lachsfang"
    return sorted((d for d in base.glob("*") if (d / "results.json").exists()), reverse=True)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bearmetal rate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ratings", nargs="+", help='"Modell|backend=Sterne", z. B. "Qwen4|vulkan=5"; Sterne "-" löscht')
    ap.add_argument("--test", choices=list(SKALEN), default="lachsfang", help="welcher Test (Standard lachsfang)")
    ap.add_argument("--run", help="Ergebnisordner eines Laufs (Standard: jüngster passender des Tests)")
    args = ap.parse_args(argv)

    for item in args.ratings:
        try:
            combo, stars = item.rsplit("=", 1)
            fall = None
            if args.test == "schreiben":
                model, backend, fall = combo.rsplit("|", 2)
            else:
                model, backend = combo.rsplit("|", 1)
            stars = None if stars.strip() == "-" else int(stars)
            if stars is not None and not 0 <= stars <= 5:
                raise ValueError
        except ValueError:
            sys.exit(f"Ungültig: {item!r} (Format: \"Modell|backend=0..5\", bei schreiben \"Modell|backend|fall=0..5\")")
        candidates = [pathlib.Path(args.run)] if args.run else runs(RESULTS / args.test)
        target = next((d for d in candidates
                       if any(r["model"] == model and r["backend"] == backend and r.get("fall") == fall
                              for r in load_rows(d))), None)
        if not target:
            print(f"  {combo}: kein Lauf ({args.test}) gefunden")
            continue
        save(target, model, backend, stars, fall)
        label = "gelöscht" if stars is None else f"{'★' * stars}{'☆' * (5 - stars)} {stars} – {SKALEN[args.test][stars]}"
        print(f"  {combo}: {label}  ({target.name})")
