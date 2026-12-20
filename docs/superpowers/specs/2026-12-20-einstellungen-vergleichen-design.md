# Einstellungen vergleichen (Stufe 3) – Entwurf

Stand 20.12.2026. Entscheidungen aus einer Fragerunde mit dem Nutzer (Q1–Q15); Punkte, die ich selbst
entschieden habe, sind mit **(meine Wahl)** markiert.

## Wozu

Bisher heißt eine Einstellung ausprobieren: Vorschlag übernehmen, Parcours und Aufgaben einreihen, Ergebnis
lesen, gegebenenfalls zurückstellen, alles von Hand. Stufe 3 misst mehrere Werte **einer** Einstellung in einem
Durchgang unter gleichen Bedingungen und zeigt das Ergebnis als Tabelle mit klarer Empfehlung. Ein Zufallssieger
darf dabei nicht übernommen werden.

**Ziele:** Tempo- und Speicher-Einstellungen sowie Qualitäts-Einstellungen vergleichen; die Referenz (jetzige
Einstellung) läuft immer mit; Ergebnisse stören Rangliste und Modellseiten nie; die models.ini bleibt am Ende so,
wie sie vorher war.

**Nicht-Ziele:** Quantisierung (Version 2), Kombinationen mehrerer Einstellungen, reine HF-Cache-Modelle,
handbewertete Aufgaben (Lachsfang, Schreiben).

**Darf nicht passieren:** liegengebliebene Testeinträge in der models.ini; ein „Sieger“ aus Messrauschen; ein
Vergleich, der die Warteschlange stundenlang blockiert, ohne dass man es vorher weiß.

## Ablauf für den Nutzer

1. Modellseite, nur bei eigenem Eintrag in der models.ini (Q13): Knopf **„Einstellungen vergleichen…“**. Bei
   reinen HF-Cache-Modellen ausgegraut mit „erst über Import anlegen“.
2. Dialog: Einstellung aus einer festen Liste (Q12), BearMetal schlägt 2–4 Werte vor, änderbar (Q11); Backends
   wählbar, beide vorausgewählt (Q4); bei Qualitäts-Einstellungen Häkchen „Code mitmessen“ (Q10, aus).
3. Vor dem Start: geschätzte Gesamtdauer (Q8).
4. Ein Job in der Warteschlange (Q9). Danach Bericht in **Berichte → Vergleiche** und **„Letzte Vergleiche“** auf
   der Modellseite (Q14), mit „Übernehmen“ beim Sieger.

## Einstellungen (Q12)

| Einstellung | Schlüssel in der models.ini | Art | Vorgeschlagene Werte | Hauptmaß |
|---|---|---|---|---|
| Batch-Größe | `ubatch-size` und `batch-size` gemeinsam | Tempo | 512, 1024, 2048, 4096 | Einlesen tok/s (16k) |
| Kontext | `ctx-size` | Tempo | halb, doppelt (nur, was laut Hochrechnung passt) | größter Kontext ohne Abbruch **(meine Wahl)** |
| MTP | `spec-type` (an = Wert des Eintrags, aus = Zeile weg) | Tempo | an, aus | Generieren tok/s |
| Entwurfslänge | `spec-draft-n-max` | Tempo | 1, 2, 3, 4 | Generieren tok/s |
| KV-Cache | `cache-type-k` und `cache-type-v` gleich | Qualität | f16, q8_0 | Sterne |
| Temperatur | `temp` | Qualität | Wert ±0,3 und Modellkarte | Sterne |
| top-p | `top-p` | Qualität | 0.8, 0.95, 1.0 | Sterne |
| top-k | `top-k` | Qualität | 20, 40, 64 | Sterne |
| Denkaufwand | `reasoning-effort` | Qualität | low, medium, high | Sterne |
| Denken | `reasoning` | Qualität | on, off | Sterne |

MTP und Entwurfslänge nur, wenn der Eintrag `spec-type` hat. Ein Wert gleich dem jetzigen fällt weg (er ist die
Referenz). Höchstens 4 Werte plus Referenz.

## Messung (Q1, Q10)

- **Tempo-Einstellungen:** kurzer Parcours je Variante und Backend: `--pp 4096 16384`, sonst Standard
  (3 Durchgänge, Median).
- **Qualitäts-Einstellungen:** derselbe Parcours plus Aufgaben `--profil schnell` mit den Bereichen agent,
  anweisungen, extraktion, kontext, werkstatt; code nur mit Häkchen.
- Variante 0 = jetziger Eintrag, läuft immer zuerst mit (Q6).

## Testeinträge (Q3)

- Je Variante ein Abschnitt `[<Modell> · Test <N>]`: Kopie des Modell-Abschnitts mit geänderten Werten, angehängt
  wie beim Import (Sicherung vorher, atomar schreiben, llama-Neustart, warten bis in `/v1/models`).
- Nach der Messung der Variante wird der Abschnitt wieder entfernt, bevor die nächste angehängt wird. Es steht also
  höchstens ein Testeintrag in der Datei.
- Abbruch (Stopp, Fehler): im `finally` Testeintrag entfernen, llama neu starten, Bericht mit den fertigen Varianten.
- Harter Abbruch (Stromausfall): beim Start von serve wird ein liegengebliebener `· Test <N>`-Abschnitt erkannt und
  ein Aufräum-Job eingereiht.

## Ergebnisse (Q5) – Abweichung von der Roadmap **(meine Wahl)**

Die Teilläufe schreiben **direkt in den Vergleichsordner** `results/vergleich/<Zeit>-<Modell>/` (über `--out`),
nicht nach `results/parcours` oder `results/aufgaben`. Rangliste, Statistik, Startseite und Modellseiten sehen sie
dadurch nie, ohne Umweg über den Papierkorb. `vergleich` kommt in die Liste der Ordner, die das Löschen nicht
durchsucht. Das erfüllt Q5 („nur der Bericht bleibt sichtbar“) einfacher und ohne Zeitfenster, in dem die
Testvarianten kurz in der Rangliste stünden.

## Auswertung (Q7)

- Tabelle je Backend: Generieren tok/s, Einlesen tok/s (16k), Antwortzeit Agent (s), VRAM-Spitze (GB), Energie (Wh),
  bei Qualität Sterne ± (gewichtet wie in der Rangliste, ± = Mittel der ci95 der Bereiche).
- **Gleichauf:** Tempo und Energie unter 5 % Abstand; Sterne, wenn der Abstand ≤ dem größeren ± beider Varianten.
  VRAM ist immer ein echter Unterschied.
- **Sieger:** die Variante mit dem besten Hauptmaß, wenn sie die Referenz auf **allen** gewählten Backends klar
  schlägt (nicht gleichauf), keinen Abbruch hat und bei Qualitäts-Einstellungen keine klar schlechteren Sterne.
  Sonst: „Kein klarer Sieger, jetzige Einstellung behalten.“
- Kontext: Sieger ist der größte Kontext ohne Abbruch und mit VRAM-Spitze ≤ Karte − 1,5 GB auf allen Backends.
- Abgebrochene Varianten (Fehler, VRAM voll, „Zeit überschritten“) stehen markiert in der Tabelle.

## Dauer (Q8)

- Schätzung vor dem Start aus den letzten Parcours- und Aufgaben-Läufen des Modells (`wall_s`) mal Zahl der
  Varianten (einschließlich Referenz) mal Backends; ohne Vorlauf „unbekannt“.
- Zeitgrenze je Variante: doppelte Dauer der Referenz auf demselben Backend, mindestens 15 Minuten. Die Referenz
  selbst hat als Grenze die doppelte Schätzung (mindestens 15 Minuten), ohne Schätzung keine.

## Übernehmen

„Übernehmen“ beim Sieger reiht einen `anpassen`-Job ein. Die Werte liest der Server aus dem gespeicherten Bericht,
nicht aus der Anfrage. Danach gilt wie gewohnt „Nach der Änderung erst messen“.

## Offen für Version 2 (Q15)

Quantisierung: zusätzliche Dateien laden; nach dem Vergleich behält die Gewinner-Datei, die übrigen werden nach
Rückfrage mit Größe gelöscht. Steht weiter in der Roadmap.

## Bewusst dem Umsetzenden überlassen

Aussehen von Dialog und Tabelle im Stil der bestehenden Seiten, Reihenfolge der Spalten, Texte der Hinweise.
