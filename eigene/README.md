# Eigene Fälle

Hier kommen Aufgaben aus deinem Alltag hinein, die BearMetal automatisch prüft. Der Bereich heißt `eigene`
und ist **optional**: Er läuft nur, wenn du ihn auswählst (`--bereiche ... eigene` oder Haken auf `/lauf`),
und ist unsichtbar, solange hier keine Fälle liegen.

Der Ordner liegt im Datenordner: im Docker-Betrieb unter `$BEARMETAL_DATA/eigene/` auf dem Host (z. B.
`~/bearmetal-data/eigene/`), ohne Docker im Projektordner.

- Je Fall eine Datei `name.json`.
- Dateien, die mit `_` beginnen, sind Beispiele und werden **ignoriert**. Zum Ausprobieren eine Kopie ohne `_`
  anlegen, z. B. `cp _beispiel_zahl.json lager.json`.
- Danach prüfen: `python3 bearmetal.py aufgaben --selbsttest`. Die Referenz muss volle Punkte bekommen,
  die Antwort „Ich weiß es nicht.“ muss 0 bekommen.
- Anzeigen: `python3 bearmetal.py aufgaben --zeige eigene/<id>`.
- Laufen lassen: `python3 bearmetal.py aufgaben --models ... --bereiche eigene`.

**Version:** Die Version des Bereichs ist eine Prüfsumme über alle Fälle und die Prüfer. Wer einen Fall ändert, hinzufügt oder
löscht, bekommt eine neue Version; ältere Ergebnisse bleiben gespeichert, zählen in der Rangliste aber nicht mehr.
`/lauf` zeigt dann unter „Lücken“, welche Modelle neu laufen müssen.

**Wertung:** wie die anderen Bereiche 0–5 Sterne (5 × Ø Punkte) und zählt zur Qualität in der Rangliste.

## Felder

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `id` | nein | Kurzname (Buchstaben, Ziffern, `-`, `_`); ohne: Dateiname |
| `frage` | ja | der Prompt, so wie das Modell ihn bekommt. Sag darin, in welcher Form die Antwort kommen soll. |
| `pruefung` | ja | wie geprüft wird, siehe unten |
| `referenz` | ja | eine richtige Antwort, für den Selbsttest |
| `max_tokens` | nein | eigene Token-Grenze für diesen Fall |

Keine Personendaten oder Geheimnisse hineinschreiben, die nicht ins Modell sollen. Die Antworten landen im
Ergebnisordner.

## Prüfarten (`pruefung.art`)

| art | weitere Felder | Punkte |
|---|---|---|
| `enthaelt` | `woerter`: Liste; optional `nicht`: Liste | Anteil der gefundenen Begriffe (Groß/klein egal); ein verbotener Begriff gibt 0 |
| `exakt` | `antwort`: Text oder Liste erlaubter Texte | 1, wenn die ganze Antwort einem davon entspricht (Groß/klein, Leerzeichen, Schlusspunkt egal) |
| `zahl` | `wert`; optional `toleranz` (Standard 0.011) | 1, wenn die **letzte Zahl** der Antwort passt; `1.234,56` wird erkannt, `1.234` gilt als 1234 und als 1,234 |
| `regex` | `muster` | 1, wenn das Muster irgendwo passt (Groß/klein egal) |
| `json` | `erwartet`: Objekt; optional `alles_oder_nichts`: true | Anteil richtiger Felder; Zahlen mit Toleranz, Texte ohne Groß/klein |
| `python` | `funktion`: Name, `tests`: Liste `[[argumente...], ergebnis]` | Anteil bestandener Tests; der Code läuft in der Sandbox ohne Netz |

Ein Denkprozess in `<think>…</think>` wird vor der Prüfung entfernt.
