# Neue Fassungen: Umsetzungsplan

**Spec:** docs/superpowers/specs/2026-12-28-neue-fassungen-design.md · Umsetzung direkt in dieser Sitzung auf main, nur Standardbibliothek.

1. `fassungen.py` + `tests/test_fassungen.py`: `kennung(shas)`, `lokal_pruefen(container, darf)`, `vermerken(modelle, sha, ab)`,
   `pruefer() -> f(model, lauf, sha=None) -> bool`, `hf_pruefen(container, darf)`, `hinweis(model)`. `repo_fuer` überspringt `<Quant>-JJJJMMTT`.
2. `aktualisieren.py` + `tests/test_aktualisieren.py`: `zielordner(datei, tag)`, `laden(url, ziel, groesse, sha)` mit Fortsetzen, `main`.
   `hf_import.umstellen(...)` ist der gemeinsame Teil mit `anpassen_main`.
3. `rangliste.py`, `assistent.py`: frühere Fassung wählen, markieren, als Lücke zählen. `aufgabenlauf`/`parcours` schreiben `fassung`.
4. `serve.py`, `jobs.py`, `modelle_page.py`: täglicher Lauf, API, Hinweis und Rückfrage.
5. Alle Tests, Browser, Prüfung gegen Kopie der Serverdaten, unabhängiges Review, README/CHANGELOG.

**Review-Schwerpunkte:** abgebrochener Download, falsche Prüfsumme, Modell startet nicht, volle Platte, mehrere Einträge mit einer Datei.
