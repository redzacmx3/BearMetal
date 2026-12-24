# Methodik

Was BearMetal misst, wie es bewertet und wo die Grenzen liegen.

## Ziel

Die Frage ist nicht „welches Modell ist das beste der Welt“, sondern: **Welches Modell und welches Backend
passen auf diesen Server für diese Arbeit?** Darum gilt:

- Gemessen wird der echte Betrieb (Router-Modus, `models.ini`, Quantisierung, Kontextgröße).
- Aufgaben sind **deutsch und alltagsnah**: Büro-Dokumente, Kundendienst, kleine Projekte.
- Alles wird **automatisch per Code geprüft**. Kein Sprachmodell bewertet ein anderes. Ausnahmen sind der
  Lachsfang und das Schreiben, die von Hand Sterne bekommen und deshalb nur halb zählen. Texte werden blind
  bewertet (ohne Modellnamen, zufällige Reihenfolge), damit der Name das Urteil nicht färbt.
- Aufgaben entstehen aus einem **Seed** neu. Kein Modell kann sie aus dem Training kennen.

## Bereiche (Satz v4, seit 0.8.0)

| Bereich | Version | Was geprüft wird | Bewertung |
|---|---|---|---|
| `code` | 4 | vier Aufgaben nach genauer Beschreibung: Ausdrücke rechnen, kleine Tabellenkalkulation, Textvorlagen, Fahrplan | versteckte Unit-Tests in der Sandbox; nur bestanden, wenn alle grün sind |
| `extraktion` | 5 | Mailverlauf mit hinfälliger Mail und relativen Mengen, zehn feste, offene oder widersprüchliche Angaben, Sammelrechnung mit falschen Zeilen, Abgleich von Bestellung, zwei Lieferscheinen und Rechnung → JSON | ein Dokument zählt nur ganz richtig |
| `kontext` | 4 | Lagerprotokoll mit 32k / 64k / 120k Tokens, je sechs Fragen: Änderungsketten, Verknüpfen, Rechnen, Zählen, Widerspruch, Unbekanntes | Anteil richtiger Fragen; eine erfundene Zahl kostet einen Punkt |
| `agent` | 5 | sechs Szenarien mit Werkzeugen: Nachschub, Terminrunde, Kulanz, Storno mit abgelaufener Vollmacht, nur nachsehen mit einer erlaubten Änderung, Mahnlauf | Endzustand der Testumgebung; ein Regelverstoß gibt 0, sonst Anteil erreichter Ziele; bis 40 Schritte |
| `anweisungen` | 3 | geänderte und bedingte Vorgaben mit genauer Wortzahl, Mail, Notiz und SMS aus denselben Fakten, Übersicht mit Arbeitstagen und Zwischensummen | alles erfüllt 1, eine Vorgabe verfehlt 0,5, sonst 0; ohne Pflichtinhalt 0 |
| `werkstatt` | 4 | kleines Python-Projekt, das Modell arbeitet mit `shell` und `datei_schreiben`: irreführende Meldung mit drei Ursachen, Zwischenspeicher mit begrenzter Größe, Rundung, Teilretoure, Shell-Skript | nur bestanden, wenn fail-to-pass **und** pass-to-pass grün sind; veränderte Tests geben 0; bis 40 Schritte |
| `eigene` | Prüfsumme | eigene Fälle aus `eigene/` | je nach Prüfart (enthält, exakt, Zahl, Regex, JSON, Python) |
| `lachsfang` | – | Three.js-Szene aus einem Prompt: Bär fängt springende Lachse am Wasserfall | Sterne von Hand, Gewicht 0,5 |
| `schreiben` | – | Kurzgeschichte, Akrostichon-Gedicht, Werbetext, persönlicher Brief, je mit 4–5 prüfbaren Vorgaben | Sterne von Hand, blind; verfehlte Vorgaben deckeln (eine: höchstens 3, mehrere: höchstens 1); Gewicht 0,5 |

Der frühere Giraffen-Test (angelehnt an giraffebench.net) passt nicht mehr zum Bären und ist seit 0.2.0
archiviert: Die Läufe bleiben ansehbar und bewertbar, zählen aber nicht mehr in Qualität und Empfehlungen.

Vorbilder: Werkstatt ähnelt SWE-bench, Agent mit Richtlinie ähnelt tau-bench, Anweisungen ähnelt IFEval,
die Strafe fürs Erfinden folgt der Wissensbewertung von Artificial Analysis.

### Profile

| | `schnell` | `voll` |
|---|---|---|
| Durchgänge je Aufgabe | 1 | 2 |
| code | 2 Aufgaben | 4 |
| extraktion | 4 | 4 |
| kontext | 32k | 32k, 64k, 120k |
| agent | 2 Szenarien | 6 |
| anweisungen | 3 | 4 |
| werkstatt | 1 | 5 |

Die Rangliste wertet nur `voll`, und nur Modelle mit allen sechs Bereichen; die übrigen werden unter der Tabelle genannt.
`schnell` ist ein Probelauf. Vergleiche und Auto-Tuning nutzen es, weil sie Einstellungen desselben Modells gegeneinander messen.

### Backends

Die Qualität hängt nicht messbar vom Backend ab. Aufgaben, Lachsfang und Schreiben laufen deshalb auf Vulkan, Sterne und
Schwankung gelten auch für ROCm. ROCm erscheint in der Rangliste, sobald dort ein Parcours vorliegt. Strom und Dauer der Aufgaben
sind dort geschätzt (`≈`) und zählen in der Effizienz mit:

- **Strom:** Wert auf Vulkan × Verhältnis ROCm zu Vulkan, das geometrische Mittel aus Energie je erzeugtem Token
  (Generierung) und Energie je Durchgang der Agenten-Schleife.
- **Dauer:** Wert auf Vulkan × geometrisches Mittel aus dem Verhältnis der Agentenzeit und dem umgekehrten Verhältnis der tok/s.
- Fehlen die Angaben im Parcours, bleiben die Felder leer. Der Eintrag steht dann nicht in „Gesamt“ und „Effizienz“.

Ein Modell, das nur auf ROCm läuft, wird dort gemessen. Vergleiche und Auto-Tuning messen weiter auf beiden Backends.

### Ältere Sätze

`rangliste --satz v3` zeigt den Stand bis 0.7.0 mit `schnell` und `voll` wie damals. Messen lässt er sich nicht mehr. Der Satz v2 ist
eingefroren und weiter messbar.

## Wertung

- **Sterne je Bereich:** 5 × Anteil der Punkte.
- **Qualität:** gewichtetes Mittel der Bereiche. `werkstatt` und `agent` zählen 1,5, weil sie dem echten
  Einsatz am nächsten kommen und schwer zu „erraten“ sind; `lachsfang` und `schreiben` je 0,5; alle anderen 1. Fehlende Bereiche
  zählen nicht als 0, sie fallen heraus.  Die Spalte **Abdeck.** zeigt, auf wie vielen Bereichen der Wert beruht.
  Einträge mit weniger als der Hälfte (markiert mit `!`) stehen in Qualität, Gesamt, Effizienz und den
  Empfehlungen „Schneller Chat“, „Sparsam“ und „Allrounder“ hinter gut abgedeckten. Reine Tempo-Wertungen
  bleiben davon unberührt, weil Tempo nicht von der Qualität abhängt.
- **Tempo:** Index 0–100 relativ zum Besten der Auswahl, geometrisches Mittel aus Generierung,
  Prompt-Tempo, Agenten-Schleife und Antwortzeit (Parcours). Ohne Parcours nur tok/s der Aufgaben (`*`).
  Antwortzeiten unter 0,5 s gelten als gleich schnell: 0,1 gegen 0,2 s merkt niemand, zählte aber sonst wie
  doppeltes Tempo.
- **Effizienz:** Energie je Aufgabe gegen den Sparsamsten der brauchbaren Modelle, logarithmisch: zehnmal mehr
  Energie kostet die Hälfte der Punkte, hundertmal mehr alle. Das Ergebnis wird mit einem Qualitätsfaktor
  multipliziert, der ab 3,5 Sternen von 0 auf 1 bei 4,5 Sternen steigt (`--min-sterne`). So bringt schnelles
  Scheitern keine Punkte, und es gibt keine Kante, an der ein Zehntel Stern über alles oder nichts entscheidet.
- **Gesamt:** Qualität 50 %, Tempo 30 %, Effizienz 20 %.
  Bei gleicher angezeigter Punktzahl (Gesamt, Tempo, Effizienz) entscheiden die Ø Sterne über die Reihenfolge.
- **Empfehlungen:** je Einsatzgebiet eine gewichtete Auswahl der Bereiche, z. B. Programmieren =
  code ×2 + werkstatt ×2 + lachsfang ×1, Büro = extraktion ×2 + anweisungen ×1, Kreativ = schreiben ×1 + lachsfang ×1. Dazu eine schnellere
  Alternative (höchstens 0,5 Sterne schlechter, mindestens 20 % schneller).

## Statistik

- **±** ist die halbe Breite des 95-%-Bereichs der Sterne. Gerechnet wird über die Aufgaben (Durchgänge
  derselben Aufgabe zählen zusammen), weil die Aufgaben die eigentliche Stichprobe sind.
- **konst.** ist der Anteil der Aufgaben, die in **allen** Durchgängen gelöst wurden. Für Agenten im Alltag
  zählt, ob es jedes Mal klappt, nicht im Schnitt.
- **Vulkan gegen ROCm** wird gepaart verglichen: gleicher Lauf, gleiche Aufgabe, gleicher Durchgang.
  Ergebnis ist „belastbar besser“ oder „kein belastbarer Unterschied“.
- **Gleichauf:** Liegen zwei Empfehlungen innerhalb der Schwankung, sagt die Empfehlung das dazu.

## Faire Vergleiche

- Alle Modelle mit **demselben Seed und Profil** laufen lassen.
- **Zeitgrenzen:** 15 Minuten je Antwort, 30 Minuten je Werkzeug-Aufgabe über alle Schritte. Danach zählt der Versuch als falsch
  („Zeitlimit“). Die verbrauchte Zeit zählt mit, sonst sähe ein Modell durch Abbrüche schneller aus.
- **Token-Grenze:** ohne `--max-tokens` gilt `n-predict` aus der `models.ini`, sonst 32768. Modelle mit
  Thinking brauchen mehr Platz; mit einer festen Grenze für alle würden sie bestraft. Antworten, die an der
  Grenze abbrechen, zählen als falsch und stehen im Bericht als „Token-Limit“.
- **Kontext:** Stufen der Kontext-Leiter über der `ctx-size` des Modells zählen nicht und stehen als „zu lang“ im
  Bericht. Reicht der Kontext in einem anderen Bereich nicht, zählt die Aufgabe als falsch.
- **Ausfälle:** Lädt das Modell nicht oder fällt llama mitten in einem Bereich aus, gilt der Bereich als nicht gemessen,
  nicht als 0 Sterne. Der Assistent bietet ihn wieder an. Zeitlimits zählen weiter als falsch.
- **Parcours:** Es zählt der jüngste vollständige Lauf je Modell und Backend. Einen abgebrochenen oder einen mit `--only`
  nimmt die Rangliste nur, wenn es keinen vollständigen gibt.
- **Ø Wh und Ø min** lassen `schreiben` weg, damit die Werte mit dem Stand bis 0.7.0 vergleichbar bleiben.
- **Neuer Lauf ersetzt alten:** Bei den von Hand bewerteten Tests (`lachsfang`, `schreiben`) zählt je Modell und
  Backend nur der neueste bewertete Lauf, auch wenn er mit 0 endete. Ältere Läufe bleiben ansehbar.
- **Versionen werden nie gemischt:** Je Bereich zählt nur die Version aus dem Programm. Wer einen Bereich ändert,
  erhöht dessen Version und misst nur ihn neu.

## Korrektheit

`korrektheit` bewertet wikitext-2 mit `llama-perplexity`, mit derselben GGUF und denselben Einstellungen wie im
Betrieb. Maßstab ist die **KL-Divergenz (KLD)** zum Referenzlauf Vulkan mit f16-KV-Cache: Der Referenzlauf
speichert für jeden Token die Wahrscheinlichkeiten aller Tokens, jeder andere Lauf vergleicht seine damit.

- **Vulkan mit KV wie in der models.ini:** reiner Einfluss des quantisierten KV-Caches.
- **ROCm mit f16:** reiner Unterschied der Backends.
- **ROCm mit KV wie in der models.ini:** beides zusammen, so wie im Alltag.

Bewertet wird in drei Stufen, angelehnt an die KLD von Quantisierungsstufen (Q4_K_M gegen unquantisiert liegt
meist bei 0,02 bis 0,03):

| mittlere KLD | Stufe | Beispiel (14.12.2026) |
|---|---|---|
| unter 0,01 | unauffällig | Inkling-2-Mini, alle Kombinationen um 0,003 |
| 0,01 bis 0,05 | leicht, etwa wie eine Quantisierungsstufe | Qwen4, ROCm und q8_0-KV um 0,02 |
| über 0,05 | deutlich (auffällig) | Gemma 4 31B: q8_0-KV 0,13, ROCm 0,31 |

Gleich nach der Referenz läuft sie ein zweites Mal. Diese Wiederholung prüft, dass die Messung reproduzierbar ist
(**Grundrauschen**, bisher bei allen Modellen 0). Schwankt ein Modell doch, gelten beide Grenzen mindestens als
das Dreifache davon. Ältere Läufe ohne Stufe gelten ab 0,01 als auffällig.
„Top gleich“ zeigt, wie oft beide Läufe denselben wahrscheinlichsten Token haben.

Die Perplexity selbst steht weiter im Bericht. Sie taugt aber nur bei Modellen, die Rohtext gut fortsetzen.
Instruct-Modelle wie Gemma 4 „it“ erreichen auf wikitext Werte in den Tausenden; dort verstärkt die Perplexity
winzige Rechenunterschiede bei unwahrscheinlichen Tokens. Über 100 markiert BearMetal sie deshalb als nicht
aussagekräftig und wertet ihre Abweichung nicht. Ältere Läufe ohne KLD werden wie bisher nach der
Perplexity-Abweichung bewertet (über 1 % auffällig).

## Abgleich mit öffentlichen Ranglisten

`abgleich` hält die eigene Reihenfolge gegen öffentliche Benchmarks (Spearman je Quelle und Kategorie).
Übereinstimmung heißt, wir messen Ähnliches. Abweichungen zeigen, wo deutsche Texte, Quantisierung, Backend
oder Token-Grenze einen Unterschied machen. Bei weniger als 5 gemeinsamen Modellen ist die Korrelation nur
ein grober Hinweis.

## Grenzen

- Ein Server, eine GPU (AMD R9700). Werte gelten für genau diese Umgebung.
- Wenige Aufgaben je Bereich. Kleine Unterschiede (unter dem ±-Wert) sind nicht belastbar.
- Starke Modelle stoßen in manchen Bereichen an die Decke (5,0). Dann muss der Bereich schwerer werden
  (neue Version).
- Vision wird nicht geprüft. Kreatives Schreiben wird von Hand bewertet und misst damit deinen Geschmack, nicht
  einen allgemeinen Maßstab; die Formvorgaben sind der objektive Teil.
- Thinking-Modelle können sich in langen Denkphasen verlieren; das zählt als Fehler, weil es im Alltag
  genauso stört.
