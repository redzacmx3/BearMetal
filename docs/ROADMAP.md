# Roadmap

Geplante Erweiterungen, noch nicht begonnen. Erledigtes steht im [CHANGELOG](../CHANGELOG.md).

## Aufgabensatz v4: Probelauf

Erster Lauf (23.12.2026): Muse-Glimmer 4,95 Sterne, Qwen4 4,01, Qwen3.6 ohne Denken 1,48. Danach einmal nachgeschärft. Die Probe der
zehn neuen Extraktions-, Anweisungs- und Agent-Aufgaben (je zwei Durchgänge): Glimmer 20 von 20, Qwen4 18,5, Qwen4 - Fast 5,2,
Qwen3.6 1,6. Noch schwerere Aufgaben dieser Art trennen die starken Modelle also kaum und lassen die ohne Denken bei null. Es bleibt bei
dieser einen Runde, auch wenn Glimmer über 4,3 Sternen liegt.

Als Nächstes laufen die drei Modelle noch einmal mit `voll` auf Vulkan (Kontext bleibt gültig):

- Löst keines der drei eine Aufgabe, werden die Antworten gelesen.
- Werkstatt ansehen: Die neuen Fassungen liefen noch nicht mit echten Modellen.
- Danach die stärksten Modelle messen und den Abgleich wiederholen.

## Danach: Einstellungen vergleichen, Version 2: Quantisierung

Stufe 3 („Einstellungen vergleichen…“ auf der Modellseite) gibt es seit 0.5.0 für Batch-Größe, Kontext,
Speculative Decoding, KV-Cache, Sampling und Denkaufwand. Noch nicht: Quantisierungen vergleichen (Q4 gegen Q5/Q6).

**Offen:**

- Dafür braucht es weitere Modelldateien. Vorschlag: vorher laden wie beim Import; nach dem Vergleich bleibt die
  Datei der Sieger-Quantisierung, die anderen werden gelöscht, vorher eine Rückfrage mit der Größe.
