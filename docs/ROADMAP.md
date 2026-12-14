# Roadmap

Geplante Erweiterungen, noch nicht begonnen. Erledigtes steht im [CHANGELOG](../CHANGELOG.md).

## Einstellungen automatisch vergleichen (Modell-Info, Stufe 3)

**Ziel:** Für ein Modell mehrere Werte einer Einstellung durchmessen und das Ergebnis als Tabelle sehen, statt
jede Variante von Hand zu übernehmen, zu messen und zurückzusetzen. Stufe 1 (Modell-Info) und Stufe 2
(Vorschläge mit „Übernehmen“) gibt es seit 0.3.5 bzw. 0.4.0.

**Ablauf, wie geplant:**

- Auf der Modellseite „Einstellungen vergleichen…“: eine Einstellung und ihre Werte wählen, zum Beispiel
  `ubatch-size` 512, 1024, 2048, 4096 oder `cache-type-k/v` f16, q8_0. Optional mehrere Einstellungen zusammen.
- Ein Job legt je Variante vorübergehend einen Testeintrag an (`<Modell> · Test 1` …), mit Sicherung der models.ini
  und llama-Neustart wie bei „Übernehmen“.
- Je Variante ein kurzer Parcours (ohne lange Prompts) und auf Wunsch Aufgaben „schnell“ auf den gewählten Backends.
- Danach werden die Testeinträge und ihre Ergebnisse wieder entfernt (Ergebnisse in den Papierkorb), der
  Vergleich bleibt als Bericht.
- Tabelle: Tempo (Generierung, Einlesen), Antwortzeit, VRAM-Spitze, Energie, bei Aufgaben Sterne. Abgebrochene
  Varianten (etwa VRAM voll) sind markiert. Die beste Variante lässt sich mit einem Klick übernehmen.

**Sinnvolle Vergleiche:** Quantisierung (Q4 gegen Q5/Q6), KV-Cache, Kontextgröße, `batch-size`/`ubatch-size`,
Speculative Decoding (MTP an/aus, `spec-draft-n-max`), Sampling und Thinking-Budget.

**Offen:**

- Quantisierung vergleichen braucht weitere Modelldateien: vorher laden (wie beim Import) und danach wieder löschen?
- Wie lang darf ein Vergleich dauern? Vorschlag: Obergrenze je Variante, Hinweis auf die Gesamtdauer vor dem Start.
- Unterschiede innerhalb der Messschwankung kennzeichnen, damit keine Zufallssieger übernommen werden.
