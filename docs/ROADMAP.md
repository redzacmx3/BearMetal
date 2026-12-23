# Roadmap

Geplante Erweiterungen, noch nicht begonnen. Erledigtes steht im [CHANGELOG](../CHANGELOG.md).

## 0.8.0: schwerere Aufgaben

Mehrere Modelle erreichen fast überall 5 Sterne, die Qualität unterscheidet sie kaum noch. Umfang und Bereiche werden vorher
geklärt. Neue Aufgaben heißen: neu messen.

## Danach: Einstellungen vergleichen, Version 2: Quantisierung

Stufe 3 („Einstellungen vergleichen…“ auf der Modellseite) gibt es seit 0.5.0 für Batch-Größe, Kontext,
Speculative Decoding, KV-Cache, Sampling und Denkaufwand. Noch nicht: Quantisierungen vergleichen (Q4 gegen Q5/Q6).

**Offen:**

- Dafür braucht es weitere Modelldateien. Vorschlag: vorher laden wie beim Import; nach dem Vergleich bleibt die
  Datei der Sieger-Quantisierung, die anderen werden gelöscht, vorher eine Rückfrage mit der Größe.
