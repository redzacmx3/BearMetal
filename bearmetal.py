#!/usr/bin/env python3
"""BearMetal: Benchmarks für llama.cpp (Router-Modus) auf AMD-GPUs, Vulkan gegen ROCm.

Befehle:
  lachsfang    Szene als Code: Bär fängt Lachse (Three.js), Ergebnis als HTML-Galerie
  schreiben    Kreatives Schreiben: vier Texte, Vorgaben automatisch geprüft, Qualität blind von Hand
  parcours     Performance-Parcours: Chat, Prompt-Tempo, Agenten-Schleife, Generierung, Vision
  aufgaben     Automatisch geprüfte Aufgaben: Code, Werkstatt, Extraktion, Kontext, Agent, Anweisungen (0–5 Sterne)
  korrektheit  Perplexity-Vergleich: rechnen Vulkan und ROCm gleich genau?
  rate         Szenen und Texte mit Sternen (0–5) bewerten
  rangliste    Bestenlisten und Empfehlungen je Einsatzgebiet, mit Filtern
  stats        Statistik: Ø Sterne, Dauer, Energie, Backend-Vergleich, Korrektheit, Parcours
  abgleich     eigene Rangliste gegen öffentliche Ranglisten (abgleich.json)
  serve        Ergebnisse im Browser, Sterne per Klick, Läufe starten unter /lauf

Beispiele (Benchmarks brauchen sudo wegen Docker, rate/rangliste/stats/serve nicht):
  sudo python3 bearmetal.py lachsfang --models "Qwen4" --backends vulkan rocm
  sudo python3 bearmetal.py schreiben --models "Qwen4" "Inkling-2-Mini"
  sudo python3 bearmetal.py parcours --models "Qwen4" "Inkling-2-Mini"
  sudo python3 bearmetal.py aufgaben --models "Qwen4" --profil schnell
  sudo python3 bearmetal.py korrektheit --models "Qwen4" "Inkling-2-Mini"
  python3 bearmetal.py rate "Qwen4|vulkan=5" "Qwen4|rocm=1"
  python3 bearmetal.py rangliste --nach gesamt
  python3 bearmetal.py stats
  python3 bearmetal.py serve
  python3 bearmetal.py <befehl> --help
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from bearmetal_lib import __version__, abgleich, aktualisieren, aufgabenlauf, autotuning, hf_import, korrektheit, loeschen, parcours, rangliste, ratings, schreiben, serve, stats, szene, vergleich  # noqa: E402

COMMANDS = {"lachsfang": szene.main, "schreiben": schreiben.main, "parcours": parcours.main, "aufgaben": aufgabenlauf.main, "korrektheit": korrektheit.main,
            "rate": ratings.main, "rangliste": rangliste.main, "stats": stats.main, "serve": serve.main,
            "abgleich": abgleich.main, "import": hf_import.main, "loeschen": loeschen.main, "anpassen": hf_import.anpassen_main,
            "aktualisieren": aktualisieren.main,
            "vergleichen": vergleich.main, "autotuning": autotuning.main}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
            print(f"BearMetal {__version__}")
            return
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help") else 1)
    COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
