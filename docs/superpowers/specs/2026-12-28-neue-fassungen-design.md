# Neue Fassungen von Modelldateien erkennen und laden

Freigegeben am 28.12.2026 („Ja, so bauen“).

## Warum

Anbieter tauschen GGUF-Dateien nach dem Erscheinen unter gleichem Namen aus. Qwen4 lief deshalb drei Wochen mit einem alten MTP-Kopf,
gefunden wurde das nur zufällig. Größe und Name waren gleich, nur der Inhalt nicht.

## Ziele

1. **Prüfen:** einmal täglich und per Knopf. Verglichen wird die SHA-256 der eigenen Datei mit der auf Hugging Face.
2. **Rückfrage** vor dem Laden: Größe, freier Platz, alle Einträge mit derselben Datei.
3. **Laden** als Job: neuer Ordner, Prüfsumme, Sicherung der models.ini, Pfad umstellen, Modell einmal laden; sonst zurück.
4. Die **alte Datei bleibt**, bis sie von Hand gelöscht wird.
5. **Alte Messwerte** heißen „frühere Fassung“, zählen bis neue da sind und werden nie mit neuen gemittelt.
6. **Drafter:** nur ein Hinweis, wenn das Repo einen hat und der Eintrag keinen nutzt.

Einträge mit `hf =` und reine Cache-Einträge lädt llama selbst neu; dort gibt es Hinweis und Punkt 5, keinen Knopf zum Laden.

## Nicht-Ziele

Kein Laden ohne Rückfrage. Keine Prüfung der mmproj-Datei. Keine neuen Quantisierungen oder Nachfolgemodelle vorschlagen.

## Wege

- **Prüfsumme (gewählt):** eindeutig; kostet einmal je Datei Lesezeit, deshalb gemerkt und nur ohne laufenden Job berechnet.
- Änderungsdatum des Repos: einfacher, meldet aber jede geänderte Anleitung.
- Ganz automatisch laden: entwertet Messungen unbemerkt.

## Regeln

- Stand in `results/modelle/fassungen.json`: Prüfsummen (Schlüssel Größe, Zeit, Inode) und je Modell die Folge „ab wann welche Datei“.
- Beim ersten Mal gilt „ab“ = Zeit der Datei: Ein Lauf, der älter ist als die Datei, kann nicht mit ihr gemessen sein.
- Ein Lauf gehört zur letzten Fassung mit „ab“ ≤ Startzeit. Wer zur alten Datei zurückkehrt, bekommt die alten Werte zurück.
- Bei `hf =` kann llama die Datei mitten im Lauf holen. Die Zeile merkt sich deshalb die Prüfsumme (`fassung`), und die geht vor.
- Neue Werte ersetzen alte je Test erst, wenn sie alles abdecken, was die alten abdeckten. Bis dahin zählen nur die alten.
- Der Assistent behandelt „nur frühere Fassung“ als Lücke.
- Zielordner: `<Quant>-JJJJMMTT` neben bzw. im Modellordner. Gleiche Teile werden verlinkt statt geladen. 10 GB bleiben frei.
- An Hugging Face geht nur der Repo- und Dateiname.
