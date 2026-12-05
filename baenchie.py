#!/usr/bin/env python3
"""baenchie: Benchmarks für llama.cpp (Router-Modus) auf AMD-GPUs, Vulkan gegen ROCm.

Befehle:
  giraffe    Giraffen-Test: ein Three.js-Prompt, Ergebnis als HTML-Galerie
  parcours   Performance-Parcours: Chat, Prompt-Tempo, Agenten-Schleife, Generierung, Vision

Beispiele (Docker braucht sudo):
  sudo python3 baenchie.py giraffe --models "Qwen4" --backends vulkan rocm
  sudo python3 baenchie.py parcours --models "Qwen4" "Inkling-2-Mini"
  python3 baenchie.py parcours --help
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from baenchie_lib import __version__, giraffe, parcours  # noqa: E402

COMMANDS = {"giraffe": giraffe.main, "parcours": parcours.main}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V"):
            print(f"baenchie {__version__}")
            return
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help") else 1)
    COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
