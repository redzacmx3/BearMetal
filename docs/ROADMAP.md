# Roadmap

Geplante Erweiterungen, noch nicht begonnen. Erledigtes steht im [CHANGELOG](../CHANGELOG.md).

## Aufgabensatz v4: eingefroren (28.12.2026)

Die Aufgaben von v4 bleiben, wie sie sind, damit alle Messungen vergleichbar bleiben. Ausnahme: Eine Prüfung wertet nachweislich
richtige Lösungen als falsch. Neue Modelle zuerst mit `schnell` messen, nur die guten mit `voll`.

Verlauf:

Erster Lauf (23.12.2026): Muse-Glimmer 4,95 Sterne, Qwen4 4,01, Qwen3.6 ohne Denken 1,48. Danach einmal nachgeschärft. Die Probe der
zehn neuen Extraktions-, Anweisungs- und Agent-Aufgaben (je zwei Durchgänge): Glimmer 20 von 20, Qwen4 18,5, Qwen4 - Fast 5,2,
Qwen3.6 1,6. Noch schwerere Aufgaben dieser Art trennen die starken Modelle also kaum und lassen die ohne Denken bei null. Es bleibt bei
dieser einen Runde, auch wenn Glimmer über 4,3 Sternen liegt.

Zweiter Lauf (24.12.2026, 0.8.1): Glimmer in Code 4,4 und Werkstatt 4,5, sonst 5; Qwen4 Code 3,1, Agent 3,75, Werkstatt 3,0, sonst 5;
Qwen3.6 zwischen 0,3 und 2,0. Bei `werkstatt/zwischenspeicher` wertete der versteckte Test eine richtige Lösung von Glimmer als falsch, das ist
behoben. Die Wiederholung ergab 5,0.

Abgeschlossen am 28.12.2026: zehn Modelle gemessen, Abgleich wiederholt, siehe [Erkenntnisse](ERKENNTNISSE.md).

## Schwere Zusatzstufe für Spitzenmodelle

Muse-Glimmer erreicht in vier von sechs Bereichen 5,0. Ein besseres Modell wäre mit v4 kaum davon zu unterscheiden.

**Wann:** sobald ein zweites Modell etwa Glimmers Niveau erreicht (Qualität ab etwa 4,5). Vorher fehlt ein Vergleich, um die Schwierigkeit
einzustellen.

**Wie:** eigene Stufe mit eigener Wertung neben v4, nicht in die Qualität eingerechnet. Sie läuft nur für Modelle, die v4 fast vollständig lösen.

- Agent: zusammenhängende Abläufe mit 30 bis 50 nötigen Schritten.
- Kontext: Texte über 120k Tokens, soweit der Speicher reicht.
- Code und Werkstatt: größere Aufgaben über mehrere Dateien.

**Ziel:** Das beste Modell liegt beim Start zwischen 2 und 3,5 Sternen, damit nach oben Platz bleibt.

## Danach: Einstellungen vergleichen, Version 2: Quantisierung

Stufe 3 („Einstellungen vergleichen…“ auf der Modellseite) gibt es seit 0.5.0 für Batch-Größe, Kontext,
Speculative Decoding, KV-Cache, Sampling und Denkaufwand. Noch nicht: Quantisierungen vergleichen (Q4 gegen Q5/Q6).

**Offen:**

- Dafür braucht es weitere Modelldateien. Vorschlag: vorher laden wie beim Import; nach dem Vergleich bleibt die
  Datei der Sieger-Quantisierung, die anderen werden gelöscht, vorher eine Rückfrage mit der Größe.
