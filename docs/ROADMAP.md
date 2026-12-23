# Roadmap

Geplante Erweiterungen, noch nicht begonnen. Erledigtes steht im [CHANGELOG](../CHANGELOG.md).

## 0.8.0: Probelauf der neuen Aufgaben

Die Aufgaben sind gebaut. Als Nächstes laufen Muse-Glimmer, Qwen4 und Qwen3.6 mit `voll` auf Vulkan:

- Lösen alle drei eine Aufgabe in beiden Durchgängen, wird sie schwerer. Löst sie keines, werden die Antworten gelesen.
- Prüfen, ob llama eine abgebrochene Antwort wirklich beendet (Zeitgrenze).
- Fertig, wenn das stärkste Modell zwischen 3 und 4,3 Sternen liegt und der Abstand zum schwächsten mindestens 0,7 beträgt.
- Dauert ein Lauf zu lange, wird zuerst bei `code` gekürzt (sechs auf vier Aufgaben).

## Danach: Einstellungen vergleichen, Version 2: Quantisierung

Stufe 3 („Einstellungen vergleichen…“ auf der Modellseite) gibt es seit 0.5.0 für Batch-Größe, Kontext,
Speculative Decoding, KV-Cache, Sampling und Denkaufwand. Noch nicht: Quantisierungen vergleichen (Q4 gegen Q5/Q6).

**Offen:**

- Dafür braucht es weitere Modelldateien. Vorschlag: vorher laden wie beim Import; nach dem Vergleich bleibt die
  Datei der Sieger-Quantisierung, die anderen werden gelöscht, vorher eine Rückfrage mit der Größe.
