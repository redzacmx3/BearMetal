# Roadmap

Geplante Erweiterungen, noch nicht begonnen. Erledigtes steht im [CHANGELOG](../CHANGELOG.md).

## 0.7.0: feste Ordner im Container

Im BearMetal-Container heißen die Ordner immer `/data` und `/models`; wo sie auf dem Server liegen, steht frei wählbar in der
`.env`. BearMetal liest seine eigenen Einbindungen und übersetzt die Pfade, wo Docker den Pfad auf dem Server braucht
(Sandbox, Korrektheit). Der Compose-Ordner von llama behält innen und außen denselben Pfad, weil Docker und Dokploy ihn
darüber wiederfinden. Bestehende Installationen laufen unverändert weiter; zum Umstellen genügt die neue `compose.yml`.

## 0.8.0: schwerere Aufgaben

Mehrere Modelle erreichen fast überall 5 Sterne, die Qualität unterscheidet sie kaum noch. Umfang und Bereiche werden vorher
geklärt. Neue Aufgaben heißen: neu messen.

## Danach: Einstellungen vergleichen, Version 2: Quantisierung

Stufe 3 („Einstellungen vergleichen…“ auf der Modellseite) gibt es seit 0.5.0 für Batch-Größe, Kontext,
Speculative Decoding, KV-Cache, Sampling und Denkaufwand. Noch nicht: Quantisierungen vergleichen (Q4 gegen Q5/Q6).

**Offen:**

- Dafür braucht es weitere Modelldateien. Vorschlag: vorher laden wie beim Import; nach dem Vergleich bleibt die
  Datei der Sieger-Quantisierung, die anderen werden gelöscht, vorher eine Rückfrage mit der Größe.
