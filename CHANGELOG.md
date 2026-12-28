# Änderungen

## 0.9.0 · 28.12.2026

**Neu: Hinweis auf neue Fassungen.** Anbieter tauschen Modelldateien auf Hugging Face unter gleichem Namen aus.

- BearMetal vergleicht einmal täglich die Prüfsummen, auf Wunsch auch sofort (Reiter Modelle, „Jetzt prüfen“).
- „Laden…“ zeigt Größe, freien Platz und betroffene Einträge. Danach lädt ein Job die Datei in einen neuen Ordner, prüft sie und
  stellt die models.ini mit Sicherung um. Startet das Modell nicht, geht alles zurück. Die alte Datei bleibt liegen.
- Bei `hf = …` lädt llama neue Fassungen selbst; dort gibt es nur den Hinweis.
- Hat das Repo einen Drafter, den der Eintrag nicht nutzt, steht das auf der Karte.

**Messwerte je Fassung:** Ergebnisse einer früheren Modelldatei zählen, bis neue da sind, und werden nie mit ihnen gemittelt. Die
Rangliste nennt sie, der Assistent bietet neue Läufe an.

**Behoben:** Die Modell-Info suchte Qwen4 und Inkling im falschen Repo (ggml-org statt Unsloth).

## 0.8.2 · 24.12.2026

**Behoben:** Die Werkstatt-Aufgabe `zwischenspeicher` wertete manche richtige Lösung als falsch. Im Probelauf traf es Muse-Glimmer im
ersten Durchgang. Die Aufgaben selbst bleiben gleich, die anderen Ergebnisse gelten weiter.

## 0.8.1 · 24.12.2026

**Aufgaben nachgeschärft:** Im Probelauf mit drei Modellen löste Muse-Glimmer fast alles, und vier Aufgaben lösten alle drei.

- Extraktion und Anweisungen: alle acht Aufgaben sind schwerer.
- Agent: Storno mit einer Vollmacht, die abläuft; „nur nachsehen“ mit sechs Bestellungen. Alle Szenarien haben 40 statt 20 Schritte.
- Werkstatt: Die irreführende Meldung hat drei Ursachen, der Zwischenspeicher eine Höchstgröße.
- Code: vier statt sechs Aufgaben. Insgesamt sind es 26.

**Neu messen:** alle Bereiche außer Kontext.

**Behoben:**

- Werkstatt: Das Werkzeug `shell` sagt jetzt, dass `/tmp` nach jedem Aufruf leer ist.
- Agent, Kulanz: Die Meldung zum Regelverstoß nennt die Grenze des Kunden.

## 0.8.0 · 24.12.2026

**Schwerere Aufgaben:** Viele Modelle lösten fast alles, die Sterne unterschieden sie kaum noch. Alle sechs Bereiche haben
neue Aufgaben: 28 Stück, je zwei Durchgänge. Jede prüft im Selbsttest auch typische falsche Lösungen.

**Neu messen:** Die Rangliste fängt leer an, die alten Ergebnisse passen nicht zu den neuen Aufgaben. Der Assistent auf `/lauf`
reiht die Läufe ein. Den bisherigen Stand zeigt die Rangliste unter „Aufgabensatz: v3 (bis 0.7.0)“. Deine Sterne für Lachsfang
und Schreiben gelten weiter.

**Weniger messen:**

- Aufgaben, Lachsfang und Schreiben laufen nur noch auf Vulkan und gelten für beide Backends. ROCm braucht nur den Parcours.
- Strom und Dauer der Aufgaben auf ROCm werden aus dem Parcours geschätzt und mit `≈` markiert.
- In der Rangliste zählt nur noch das Profil `voll`. `schnell` bleibt für Probeläufe, Vergleiche und Auto-Tuning.

**Zeitgrenzen:** 15 Minuten je Antwort, 30 Minuten je Werkzeug-Aufgabe. Danach zählt der Versuch als falsch („Zeitlimit“). Zeit und
Werkzeug-Aufrufe bis dahin bleiben im Bericht. Der Satz v2 behält seine alten Grenzen.

**Vergleiche und Auto-Tuning:**

- „Qualität klar schlechter“ rechnet über alle Aufgaben zusammen statt je Bereich.
- Die Dauer wird je Versuch aus früheren Läufen geschätzt, auch aus `voll`. Ohne Vorlauf gelten höchstens 60 Minuten je Backend.

**Prüffehler behoben:**

- Schreiben: Eine Überschrift darf mit `?` oder `!` enden, wörtliche Rede ein Satzzeichen nach dem Schlusszeichen haben.
  Gespeicherte Texte werden neu geprüft, zu Unrecht gedeckelte Sterne kommen zurück.
- Eigene Fälle: „1.234“ gilt als 1234 und als 1,234. Alte Ergebnisse eigener Fälle zählen deshalb nicht mehr.
- Werkstatt: `/w/…` ist der Projektordner, andere absolute Pfade geben eine klare Fehlermeldung.
- Code: Verändert eine Funktion ihre Eingaben, fällt das auf, wo es verboten ist.

## 0.7.0 · 23.12.2026

**Feste Ordner im Container:** Daten liegen im Container immer unter `/data`, Modelle unter `/models`. Wo sie auf dem Server
liegen, steht frei wählbar in der `.env`. BearMetal liest seine eigenen Einbindungen und übersetzt die Pfade, wo Docker den
Pfad auf dem Server braucht. Nur der Compose-Ordner von llama heißt weiter innen und außen gleich.

- **Bestehende Installationen** laufen unverändert weiter. Zum Umstellen genügt die neue `deploy/compose.yml`, die `.env`
  bleibt. Ein älteres Image kommt mit der neuen Datei nicht zurecht.
- Ohne `BEARMETAL_DATA` legt das Image Daten jetzt unter `/data` ab statt unter `/srv/bearmetal`.
- Ist der Datenordner nicht eingebunden, sagt BearMetal das, statt dass Docker einen leeren Ordner anlegt.

## 0.6.1 · 23.12.2026

Durchsicht des ganzen Programms: Fehler behoben, auch in der Wertung, und große Funktionen zerlegt. Neu messen muss niemand.

**Auto-Tuning schneller:** Scheidet eine Variante schon auf dem ersten Backend aus (Abbruch, zu wenig VRAM, langsamer,
mehr Strom), wird sie auf dem zweiten nicht mehr gemessen. Im Bericht steht dort „nicht gemessen“.

**Wertung:**

- Ein fehlgeschlagener Modellstart oder ein Ausfall von llama zählt nicht mehr als 0 Sterne, auch in alten Ergebnissen
  nicht (alte Ausfälle mitten im Lauf ausgenommen). Der Bereich gilt als nicht gemessen, der Assistent bietet ihn an.
- Reicht der Kontext für eine Aufgabe nicht, zählt sie als falsch, statt aus dem Schnitt zu fallen. Nur in der
  Kontext-Leiter bleiben zu lange Stufen außen vor.
- Ein abgebrochener oder unvollständiger Parcours verdeckt keinen älteren vollständigen mehr.
- „agent“ sortiert nach den Sternen der Agenten-Aufgaben. Die Zeit aus dem Parcours heißt jetzt „agent-zeit“.
- Das Profil „auto“ heißt nur noch „voll“, wenn es volle Läufe gibt.
- Die Rangliste zum Satz v2 enthält keine Werkstatt-Ergebnisse mehr.
- Ø Wh und Ø min lassen Schreiben weg, das nur auf einem Backend läuft.

**Messen:**

- Eine Antwort in unerwarteter Form (etwa eine Zahl, wo eine Liste verlangt war) bricht den Lauf nicht mehr ab. Sie zählt
  als falsch; bisher gingen alle Ergebnisse des Modells verloren.
- Das Zeitlimit der Code-Sandbox beendet auch Endlosschleifen; hängende Container werden entfernt.
- „Speculative Decoding aus“ wird abgelehnt, wenn `spec-type` in `[*]` steht: Es wäre dann gar nicht aus gewesen.
- Die geschätzte Dauer eines Vergleichs, und damit sein Zeitlimit, beruht nur noch auf vollständigen Läufen.
- Die Korrektheit misst bei `hf` ohne Quantisierung nicht mehr versehentlich die Drafter-Datei.

**Jobs und Dateien:**

- Import, Löschen, Übernehmen und Aufräumen halten jetzt die Benchmark-Sperre und kommen Messungen von der Konsole nicht
  mehr in die Quere. Ein zweites „Stoppen“ unterbricht das Zurückspielen der models.ini nicht mehr.
- Ein anderer Containername oder Port gilt für alle Jobs, nicht nur für Benchmarks.
- Nach einem Neustart des Rechners hält BearMetal kein fremdes Programm mehr für einen laufenden Job.
- Eine Sperrdatei, die root gehört, blockiert die Warteschlange nicht mehr.
- Gleichzeitig vergebene Sterne gehen nicht verloren. Eine beschädigte Ergebnisdatei kostet nur ihren Lauf, nicht alle
  Seiten.
- Veraltete VRAM-Werte zählen nicht wieder mit, wenn Ergebnisse gelöscht wurden oder viele Jobs gelaufen sind.
- Aktionen nehmen nur noch Anfragen mit `Content-Type: application/json` an. Fremde Webseiten können so keine Jobs starten;
  eigene Skripte mit `curl` brauchen diese Kopfzeile.

**Seiten:**

- Rangliste: Filter und Sieger-Links behalten das gewählte Profil; gleichzeitige Aufrufe mischen sich nicht mehr.
- Lauf-Seite: aktualisiert sich nach einem Neustart von BearMetal von selbst weiter.
- Assistent: bietet die Aufgaben auch Modellen an, die bisher nur Lachsfang, Schreiben oder Parcours haben, und zählt
  offene Bewertungen richtig.
- Modellseite: öffnet auch, wenn llama gestoppt ist.
- Modell-Info und Import: verstehen „TopP“ und „TopK“ in Modellkarten (führte zum Absturz), runden kleine Werte wie
  min-p 0.001 nicht mehr auf 0, zählen Drafter nicht als Quantisierung und lehnen Namen ab, die sich nicht testen lassen.

## 0.6.0 · 23.12.2026

**Auto-Tuning:** Auf jeder Modellseite sucht ein neuer Knopf gute Kombinationen von Einstellungen und misst sie in einem
einzigen Job, Schritt für Schritt:

- **Vorschläge** kommen aus Modellkarte, Unsloth-Anleitung, Dateiliste und eigenen Messungen. Auf Wunsch liest zusätzlich
  ein Modell auf deinem Server Anleitungen, Diskussionen auf Hugging Face und Issues von llama.cpp. Es darf nur Werte aus
  einer festen Liste nennen, braucht für jeden ein wörtliches Zitat, und jeder Vorschlag wird gemessen.
- **Schritte:** Startpaket mit allen Empfehlungen, KI-Vorschläge, Entwurfsmodus, Entwurfslänge, KV-Cache, Kontext. Jeder
  baut auf dem bisher besten Stand auf und lässt sich abwählen.
- **Sieger:** mindestens 5 % schneller oder 1 GB weniger VRAM, auf keinem Backend klar langsamer, höchstens 10 % mehr
  Strom, 1,5 GB VRAM frei. Zum Schluss wird er zusammen mit der jetzigen Einstellung ein zweites Mal gemessen und muss
  bei den Aufgaben „schnell“ die Sterne halten. Übernommen wird er erst auf Knopfdruck.

**Entwurfs-Optionen vergleichen:** „Einstellungen vergleichen“ kennt jetzt auch den Entwurfsmodus
(`spec-draft-sampling`: greedy oder probabilistic) und die Mindestwahrscheinlichkeit des Entwurfs (`spec-draft-p-min`),
für jeden Eintrag mit `spec-type`. Alle Vergleiche zu Speculative Decoding messen fünfmal statt dreimal, weil das Tempo
dort stärker schwankt.

## 0.5.1 · 23.12.2026

**Empfehlungen ehrlicher:**

- **Gleichstand:** Die Startseite sagt, wie viele Modelle gleichauf liegen (auch bei lauter 5,0 ★), dass dann das
  schnellste vorn steht, und wenn nur wenige Aufgaben dahinterstehen. Unterschiede zwischen Vulkan und ROCm, die auf
  wenigen Aufgaben beruhen, heißen „vermutlich Zufall“.
- **Schneller Chat** misst die Zeit bis zur fertigen Antwort auf kurze Anfragen, Nachdenken eingerechnet. Bisher zählte
  das Nachdenken nicht mit.
- **Sparsam** behauptet nicht mehr, am wenigsten Strom zu brauchen: Es wertet Energie und Qualität zusammen und nennt
  das Modell mit dem kleinsten Verbrauch dazu.

**VRAM:**

- **Vergleich:** Ist keine Variante schneller, gewinnt bei Tempo-Einstellungen die gleich schnelle mit mindestens 1 GB
  weniger VRAM.
- **Warnung „VRAM fast voll“**, wenn ein Parcours fehlerfrei lief, aber weniger als 1,5 GB frei ließ.

**Speculative Decoding und Unsloth-Anleitung:**

- **Drafter erkennen:** DFlash- und DSpark-Dateien im Repo werden gemeldet, nicht nur MTP. „MTP“ im Vergleich heißt jetzt
  „Speculative Decoding“ und geht auch bei Einträgen ohne `spec-type`, wenn es einen Drafter gibt und der Eintrag `hf`
  nutzt.
- **Unsloth-Anleitung lesen:** Bei Unsloth-Repos liest „Aktualisieren“ (Modell-Info) die in der Modellkarte verlinkte Anleitung
  (Sampling und ausgewählte llama.cpp-Optionen). Es sind Vorschläge mit Quelle, übernommen wird nichts von selbst.
- Sampling-Tabellen mit einer Zeile je Wert werden gelesen; Prozentwerte aus Genauigkeitstabellen nicht mehr.

**Behoben:** Vergleiche von Qualitäts-Einstellungen (KV-Cache, Temperatur …) wären bei der Auswertung der Aufgaben
abgestürzt.

## 0.5.0 · 20.12.2026

**Einstellungen vergleichen (Stufe 3):** Auf der Modellseite „Einstellungen vergleichen…“ misst mehrere Werte einer
Einstellung gegen die jetzige, in einem einzigen Job.

- **Einstellungen:** Batch-Größe (`ubatch-size` und `batch-size` gemeinsam), Kontext, MTP an/aus und Entwurfslänge
  (nur mit `spec-type`) messen nur Tempo und Speicher (kurzer Parcours); KV-Cache, temp, top-p, top-k, Denkaufwand und
  Thinking an/aus zusätzlich Aufgaben „schnell“ (Code auf Wunsch). 1–4 Werte, BearMetal schlägt passende vor; beim
  Kontext nur Größen, die laut VRAM-Hochrechnung passen.
- **Ablauf:** Die jetzige Einstellung läuft als Referenz mit. Jede Variante bekommt vorübergehend einen Eintrag
  `<Modell> · Test N` in der models.ini (mit Sicherung und llama-Neustart), danach ist die Datei wieder wie vorher.
  Varianten, die doppelt so lange brauchen wie die Referenz (mindestens 15 Minuten), werden abgebrochen; Stopp räumt
  auf und schreibt den Bericht mit den fertigen Varianten. Liegengebliebene Testeinträge (etwa nach Stromausfall)
  entfernt ein Aufräum-Job beim nächsten Start.
- **Auswertung:** Tabelle je Backend mit Tempo, Einlesen, Antwortzeit, VRAM, Energie und Sternen. Unter 5 % Abstand
  (bei Sternen innerhalb der Streuung) gilt als gleichauf; ein Sieger muss auf allen Backends klar besser sein, sonst
  rät BearMetal, die jetzige Einstellung zu behalten. Beim Kontext gewinnt der größte, der ohne Abbruch passt.
- **Bericht:** Liste „Vergleiche“ im Reiter Berichte, „Letzte Vergleiche“ auf der Modellseite mit „Übernehmen“ für
  den Sieger. Die Messungen der Testvarianten erscheinen nie in Rangliste oder Statistik.
- **Befehl:** `bearmetal.py vergleichen` (siehe README).

## 0.4.4 · 15.12.2026

Befunde aus einem Review der Module, die Dateien schreiben oder löschen und llama neu starten:

- **Warteschlange blockierte für immer:** Ein Lösch- oder Anpass-Job für ein HF-Cache-Modell (`org/repo:quant`)
  bekam einen Log-Namen mit „/“, ließ sich nie starten und hielt alle folgenden Jobs auf, auch nach einem Neustart.
  Log-Namen werden jetzt bereinigt; ein Job, der nicht startet, wird als Fehler markiert.
- **models.ini nie halb geschrieben:** Alle Schreibvorgänge gehen über eine temporäre Datei und `os.replace`, Rechte
  und Eigentümer bleiben. Beim Import entsteht die Sicherung vor dem Schreiben (bisher fehlte nach einem
  Schreibfehler die Rücksicherung). Zurückgespielt und neu gestartet wird nur, was sich wirklich geändert hat.
- **Modellnamen als Optionen:** Namen, die mit „-“ beginnen, lehnt `/api/job` ab; bisher ließen sich so Optionen
  von bearmetal.py (etwa `--out` oder `--compose-file`) einschleusen.
- **Löschen meldet Fehler beim letzten Neustart:** Scheitert der llama-Neustart nach dem Löschen der Datei, endet der
  Job mit Fehler statt „fertig“.
- **Kleineres:** Abschnittsnamen mit Leerzeichen am Rand werden abgelehnt; beim Aufräumen der Sicherungen bleiben
  eigene `models.ini.bak-…` ohne Zeitstempel liegen; nur Ergebnisse löschen lässt „in Testauswahl“ unverändert;
  ein Job, der mit 0 endet, gilt als fertig, auch wenn gleichzeitig Stopp gedrückt wurde; Cache-Ordner werden nur
  als `models--…` entfernt.
- **Tests vor jedem Image:** Ein GitHub-Workflow führt die Tests bei jedem Push aus; der Image-Bau startet nur, wenn
  sie bestehen.

## 0.4.3 · 14.12.2026

- **Warnung bei vollem VRAM:** Bricht ein Parcours mit Fehlern ab und lag die VRAM-Spitze dabei höchstens 1 GB unter
  dem Maximum, zeigt die Modellseite „VRAM voll, Parcours abgebrochen“ mit Backend, Spitze und abgebrochenen
  Disziplinen und schlägt den halben Kontext vor. Bisher wurden solche Läufe still übergangen und die Seite meldete
  „Keine Auffälligkeiten“ (gemma-chat mit KV f16 auf ROCm). Ein späterer sauberer Lauf mit denselben Einstellungen
  hebt die Warnung auf.

## 0.4.2 · 14.12.2026

- **Übernommene Vorschläge verschwinden:** Ein Vorschlag, dessen Werte schon im Eintrag stehen, wird nicht mehr
  angezeigt. Bisher blieb etwa der KV-Cache-Vorschlag stehen, weil er nur auf den alten Korrektheitslauf schaute.
  Zahlen werden als Zahlen verglichen (`temp = 1` gleich `1.0`).
- **Korrektheit ohne doppelte Läufe:** Steht der KV-Cache in der models.ini auf f16, misst „KV laut models.ini“
  dasselbe wie f16. Der Test übernimmt dann das f16-Ergebnis (im Bericht „übernommen“) und spart je Backend
  einen Lauf, etwa anderthalb Minuten.
- **Kontext je Backend hochrechnen:** Der Parcours speichert, mit welcher Kontextgröße llama-server geladen hat
  (ältere Läufe ordnet BearMetal über die übernommenen Änderungen und deren Sicherungen zu). Aus zwei Messungen je
  Backend rechnet „Mehr Kontext wäre möglich“ den VRAM-Bedarf hoch und schlägt nur vor, was auf allen Backends mit
  1,5 GB Reserve passt. Passt die eingestellte Größe laut Hochrechnung auf einem Backend nicht (Inkling bei 512k
  auf ROCm etwa 42 GB), kommt eine Warnung mit der zuletzt passend gemessenen Größe. Fehlt nach einer Änderung eine
  Messung, steht dort „Nach der Änderung erst messen“. Bisher nahm die Regel die höchste VRAM-Spitze aller Läufe,
  auch alter mit kleinerem Kontext, und schlug gleich die nächste Verdopplung vor.

## 0.4.1 · 14.12.2026

- **Seite Modelle reagierte nicht:** Ein Syntaxfehler im Skript (Zeilenumbruch in einem Text) legte die ganze Seite
  lahm: „Löschen…“ öffnete nichts, die Schalter „in Testauswahl“ und „+ Modell hinzufügen“ taten nichts. Ein neuer
  Test prüft die Skripte aller Seiten mit node auf Syntaxfehler.
- **„Löschen…“ als Knopf erkennbar:** umrandet und in eigener Zeile auf jeder Karte.

## 0.4.0 · 14.12.2026

- **Modelle löschen:** Im Reiter Modelle hat jede Karte „Löschen…“. Der Dialog bietet drei Häkchen: Eintrag aus der
  models.ini entfernen (Sicherung, llama-Neustart, bei Fehlstart Sicherung zurück und nichts weiter gelöscht),
  Benchmark-Ergebnisse löschen (mit Umfang; sie kommen in den Papierkorb) und die Modelldatei von der SSD löschen
  (mit Größe, roter Warnung, Namen der Einträge, die dieselbe Datei nutzen, und Bestätigung durch Eintippen des
  Modellnamens). Ausgeführt wird als Job in der Warteschlange (`bearmetal.py loeschen`).
- **Papierkorb:** unten im Reiter Modelle; „Wiederherstellen“ fügt Zeilen, Bewertungen und Dateien wieder ein,
  seither neue Ergebnisse bleiben. Einträge älter als 30 Tage leert `serve` beim Start und danach täglich.
  Gibt es eine Datei inzwischen wieder, bleibt die alte Fassung im Papierkorb. Modelle mit gleichem Dateinamen
  (etwa „Qwen4 Fast“ und „Qwen4:Fast“) behalten ihre Dateien; gelöscht werden dann nur Zeilen und Bewertungen.
  Die Modelldatei eines models.ini-Eintrags lässt sich nur zusammen mit dem Eintrag löschen; fehlen die
  Schreibrechte (Datei gehört root), bricht der Job ab, bevor er etwas ändert.
- **Vorschläge übernehmen:** Auf der Modellseite hat jeder Vorschlag mit festen Werten den Knopf „Übernehmen“. Er
  reiht einen Job ein (`bearmetal.py anpassen`): Sicherung, Werte im Abschnitt setzen, llama neu starten, bei
  Fehlstart Sicherung zurück. Die Werte holt der Server selbst aus dem Vorschlag.
- **Höchstens zehn Sicherungen:** Von `models.ini.bak-*` bleiben die zehn neuesten liegen.
- **Modellseite gehört zum Reiter Modelle:** Ein Klick auf ein Modell sprang bisher in den Reiter Berichte.
- **Richtige Sampling-Empfehlung:** Als Basismodell gilt jetzt das aus der Modellkarte des GGUF-Repos, nicht das
  vortrainierte „-Base“ aus dem GGUF-Kopf (bei Nanbeige kamen so temp 0.9 und top-p 0.6 statt 0.6 und 0.95).
  Sampling-Tabellen in Modellkarten werden erkannt.

## 0.3.9 · 14.12.2026

- **Neuer Reiter „Modelle“:** Die Modellkarten ziehen von „Berichte“ hierher. Gelistet ist jedes Modell aus der
  models.ini und aus `/v1/models` (HF-Cache, eigene Gruppe), auch ohne Tests; bisher fehlten ungetestete Modelle.
  Je Modell ein Schalter „in Testauswahl“ (Standard: models.ini an, HF-Cache aus) für Lauf-Seite und Assistent.
- **Modell hinzufügen:** Suche auf Hugging Face (nur GGUF), Quantisierungen mit Größe und „passt in 32 GB“,
  vorgeschlagener Eintrag zum Anpassen. „Übernehmen“ reiht einen Import-Job ein: Sicherung der models.ini, Abschnitt
  anhängen, llama neu starten, bei Fehlstart Sicherung zurück; optional vorladen. Braucht `MODELS_DIR` ohne `:ro`
  (deploy/compose.yml angepasst), sonst nur „Kopieren“.
- **Assistent:** schlägt Tests auch für Modelle der Testauswahl vor, die noch gar keine Ergebnisse haben.

- **Korrektheit liest „-0.000000“:** Bei identischen Läufen gibt llama-perplexity eine negative Null als KLD aus.
  BearMetal hielt die Wiederholung dann für gescheitert (Inkling, Gemma). Jetzt zählt sie als 0.
- **KLD in drei Stufen:** Die Wiederholung zeigte bei allen Modellen ein Grundrauschen von 0; die Abweichungen sind
  also echt. Statt einer harten Grenze gilt jetzt: unter 0,01 unauffällig, 0,01 bis 0,05 leicht (etwa wie eine
  Quantisierungsstufe, grau im Bericht), darüber deutlich (rot, auffällig). Qwen4 (um 0,02) ist damit „leicht“,
  Gemma (0,13 bis 0,32) „deutlich“. Der KV-Vorschlag erscheint nur bei „deutlich“.

## 0.3.8 · 14.12.2026

- **Korrektheit misst das Grundrauschen:** Die Referenz (Vulkan, f16) läuft gleich ein zweites Mal. Die KLD
  dieser Wiederholung zeigt, wie stark das Modell von Lauf zu Lauf schwankt; auffällig ist erst das Dreifache
  davon, mindestens 0,01. Qwen4 lag mit allen Kombinationen bei 0,02 und galt fälschlich als auffällig; Inkling
  bei 0,003. Der Bericht zeigt die Wiederholung als „f16, Wiederholung (Grundrauschen)“, auch der KV-Vorschlag
  nennt sie. Kostet je Modell einen Lauf mehr (etwa eine Minute).

## 0.3.7 · 14.12.2026

- **Korrektheit misst die KL-Divergenz:** Referenz ist Vulkan mit f16-KV-Cache. Er speichert die
  Token-Wahrscheinlichkeiten, jeder andere Lauf vergleicht seine damit (`--kl-divergence`). Auffällig ist eine
  mittlere KLD über 0,01. Der Bericht zeigt KLD, „Top gleich“ und weiterhin die Perplexity. Die Vergleichsdatei
  wird nach jedem Modell gelöscht; reicht der Platz nicht, misst BearMetal für dieses Modell nur die Perplexity.
  `--ohne-kld` schaltet die KLD ab.
- **Perplexity über 100 gilt als nicht aussagekräftig:** Instruct-Modelle wie Gemma 4 „it“ passen nicht zu
  Rohtext (Werte um 16.000). Ihre Perplexity-Abweichung wird nicht mehr als auffällig gewertet, auch nicht in
  Rangliste und Vorschlägen.
- **Rangliste und Vorschläge nutzen die KLD:** Spalte „KLD / PPL Δ%“, Wertung `korrektheit` nach KLD, sobald
  KLD-Läufe da sind. Der KV-Vorschlag beruht auf der KLD von Vulkan mit dem KV-Cache der models.ini.
- **Warteschlange nennt die Bereiche:** Aufgaben-Jobs zeigen jetzt ihre Bereiche, etwa „voll · code“ und
  „schnell · agent, anweisungen, …“. Vorher sahen zwei Jobs des Assistenten bis auf schnell/voll gleich aus, und
  ein nötiger Code-Lauf wurde für ein Duplikat gehalten. Die Rückfrage beim Entfernen nennt den Job.

## 0.3.6 · 14.12.2026

- **Korrektheit meldet fehlende Modelldateien als Fehler:** Fand der Test eine Modelldatei nicht, endete der Job
  trotzdem als „fertig“, ohne Messung. Jetzt prüft er vor Image-Download und Container-Stopp, ob alle Dateien
  da sind, bricht sonst mit „Fehler“ ab und lässt den llama-Container laufen. Auch Messungen ohne Ergebnis
  machen den Job zum Fehler.
- **Klarer Hinweis bei zu kleinem MODELS_DIR:** Ist nur ein Teil des Modellordners eingebunden (etwa nur der
  Ordner mit der models.ini, ohne `hf_cache`), nennen Korrektheit und Modell-Info den fehlenden Ordner und
  sagen, was in Dockhand zu ändern ist.

## 0.3.5 · 14.12.2026

- **Korrektheit für Modelle ohne Preset:** llama-server bietet auch Modelle aus dem HF-Cache an, die keinen
  Eintrag in der models.ini haben (Name „org/repo:tag“). Alle anderen Tests liefen damit, `korrektheit` brach
  mit „Unbekannte Presets“ ab. Jetzt gelten für solche Modelle die globalen Einstellungen und `hf=<Name>`.
- **Richtige Modelldatei bei mehreren Snapshots:** Liegen im HF-Cache mehrere Versionen, nimmt `korrektheit`
  die, auf die `refs/main` zeigt, also dieselbe wie llama-server. Bisher konnte es die ältere erwischen.
- **Berichte übersichtlicher:** Oben je Modell eine Karte, welche Tests je Backend gemessen, teilweise, offen,
  eingereiht oder noch ohne Sterne sind, mit Link zum Assistenten. Die Lauflisten sind zugeklappt, aufgeklappt
  zeigen sie die letzten fünf Läufe, ältere auf Knopfdruck. Parcours und Korrektheit zeigen ihre Modelle
  wieder (bisher „0 Modelle“).
- **Fehlende Bereiche mit dem anderen Profil:** Wertet die Rangliste einen Bereich für alle mit dem anderen Profil
  (z. B. Code in „Schnell“ nur als voll), braucht ihn jetzt auch jeder Eintrag. Bisher fiel er bei einem neuen
  Modell einfach heraus (Gemma hatte keinen Code-Lauf und wurde trotzdem gewertet); der Assistent schlägt ihn
  mit dem passenden Profil vor.
- **Modell-Info und Vorschläge:** Jede Modellkarte führt zu einer Seite `/modell?name=…` mit Teststand,
  Einstellungen aus der models.ini und, auf Knopfdruck, Infos zum Modell: aus dem Kopf der Modelldatei
  (Architektur, dicht oder MoE, trainierter Kontext, Quantisierung) und von huggingface.co (Repo, Basismodell,
  Lizenz, Zusatzdateien wie MTP oder mmproj, empfohlenes Sampling). Daraus leiten feste Regeln Vorschläge für die
  models.ini ab, mit Grund, Quelle und Zeilen zum Kopieren: abweichendes Sampling, Kontext über oder unter der
  trainierten Länge, KV-Cache laut Korrektheitstest, häufige Abbrüche an der Token-Grenze, ungenutzte MTP-Datei,
  fehlender eigener Eintrag. BearMetal ändert die models.ini nicht selbst. Zwischenspeicher: `modellinfo/` im
  Datenordner, falsche Repo-Zuordnungen lassen sich in `modellinfo/zuordnung.json` korrigieren.

## 0.3.4 · 13.12.2026: Profile getrennt, Assistent

- **Gleichstand:** Bei gleicher angezeigter Punktzahl entscheiden die Ø Sterne, nicht unsichtbare
  Nachkommastellen.
- **Rangliste getrennt nach Profil:** Ein Schalter wählt „Schnell“ (Standard, alle Modelle) oder „Voll · Deep
  Dive“ (schwerere Aufgaben, drei Durchgänge). Bisher wurden beide Profile gemischt; Einträge mit den leichteren
  Aufgaben wirkten dadurch besser, im Mittelfeld um bis zu fünf Plätze. In „Voll“ stehen nur Modelle mit
  vollständigem voll-Lauf, die übrigen werden darunter genannt. Die Startseite nimmt „Voll“, sobald alle Modelle
  ihn haben, sonst „Schnell“, und zeigt das Profil an. CLI: `rangliste --profil schnell|voll|auto`.
- **Assistent für Lücken:** Ersetzt den Kasten „Lücken im aktuellen Satz“. Er erscheint oben auf der Lauf-Seite
  nur, wenn den Ranglisten etwas fehlt, und führt in drei Schritten durch: was fehlt (Rangliste Schnell,
  Lachsfang, Schreiben, Parcours empfohlen, Deep Dive optional, offene Bewertungen mit Link), Plan prüfen,
  einreihen. Bereits wartende oder laufende Jobs werden abgezogen, der Rest wird zu wenigen Jobs
  zusammengefasst. Start- und Ranglistenseite verweisen darauf.

## 0.3.3 · 13.12.2026: faire Gesamtwertung

- **Gesamtwertung korrigiert:** Die Effizienz hatte eine harte Kante bei 3 Sternen und eine lineare Skala, die
  schnelles Scheitern belohnte. Jetzt steigt sie weich von 3,5 bis 4,5 Sternen und misst logarithmisch
  (zehnmal mehr Energie = halbe Punkte). Antwortzeiten unter 0,5 s gelten beim Tempo als gleich schnell.
  Qwen3.6 auf ROCm fällt dadurch von Platz 1 ins Mittelfeld.
- **Schreiben zählt für beide Backends:** Der Test läuft nur auf einem Backend; bisher fehlte er beim anderen,
  das dadurch die oft niedrigeren Schreib-Sterne nicht im Schnitt hatte (meist zugunsten von ROCm).

## 0.3.2 · 09.12.2026: Sterne, Warteschlange, Status

- **Neuer Tab Status** mit BearMetal-Version, llama-server, Docker, GPU und Code-Sandbox. Auf der Lauf-Seite steht
  nur noch ein Hinweis, wenn etwas nicht bereit ist.
- **Warteschlange kompakter:** eine Zeile je Job, laufende und wartende oben, die letzten vier beendeten darunter,
  ältere auf Knopfdruck. Der ganze Befehl steht im Tooltip und beim Log.
- **Berichte:** doppelte Knöpfe entfernt. Ältere Berichte zeigen jetzt immer die aktuelle Kopfzeile.
- **Falsche Sterne in Rangliste und Statistik behoben:** Bei Lachsfang und Schreiben zählt je Modell und Backend
  nur noch der neueste bewertete Lauf. Bisher wurden alle Läufe gemittelt, und frühere Abbrüche zogen als
  automatische 0 die vergebenen Sterne herunter. Auch Dauer und Energie beruhen jetzt nur auf diesem Lauf.

## 0.3.1 · 09.12.2026: Token-Grenze

- **Lachsfang und Schreiben** nutzen jetzt wie die Aufgaben `n-predict` aus der `models.ini` als Token-Grenze
  (ohne Eintrag 32768). Bisher galten fest 16384, Thinking-Modelle wurden dadurch mitten im Code abgeschnitten.
  Der Lachsfang-Bericht nennt die Grenze und sagt, wenn eine Szene daran gescheitert ist.

## 0.3.0 · 09.12.2026: Schreiben

- **Neuer Test `schreiben`:** kreatives Schreiben auf Deutsch mit vier Aufträgen (Kurzgeschichte, Akrostichon-
  Gedicht, Werbetext, persönlicher Brief). Formvorgaben prüft der Code; die Qualität wird **blind** von Hand
  bewertet (`/schreiben/<lauf>/`: ohne Modellnamen, zufällige Reihenfolge, Aufdecken per Knopf). Verfehlte
  Vorgaben deckeln die Sterne. Gewicht 0,5, Standard nur Vulkan, mit `--selbsttest` und `--zeige`.
- **Kreativ & Visuell** beruht jetzt auf Schreiben und Lachsfang; eine Empfehlung gibt es, sobald eins von beiden
  gemessen ist.
- `rate --test schreiben "Modell|backend|auftrag=4"` bewertet Texte auf der Kommandozeile.

## 0.2.0 · 08.12.2026: BearMetal

- **Neuer Name:** aus `baenchie` wird **BearMetal** (`bearmetal.py`, Paket `bearmetal_lib`). Maskottchen ist
  Bainchy, der Bär.
- **Neue Optik** „Mystic Dark-Tech“: dunkel als Standard (hell umschaltbar), Cyan für Messwerte, Bernstein für
  Empfehlungen, Zahlen in Monospace, Backends als Etikett, Lauf-Status in der Kopfzeile. Ältere Berichte
  bekommen die neue Optik beim Ansehen.
- **Neue Startseite:** Bainchy sagt, welches Modell er für fast alles empfiehlt und wo ein anderes vorne liegt;
  Auswahl nach Einsatzgebiet mit Empfehlungskarte und Messwert-Kacheln, Warnungen („lohnt sich nicht“, fehlende
  aktuelle Messungen), laufender Benchmark, Kurz-Bestenliste. Die bisherige Übersicht heißt jetzt **Berichte**.
- **Docker-Image** `ghcr.io/redzacmx3/bearmetal`, gebaut nur von Hand über GitHub Actions; Vorlage
  `deploy/compose.yml`. Daten liegen im Ordner aus `BEARMETAL_DATA` (Ergebnisse, eigene Fälle, Downloads);
  neue Dateien gehören `BEARMETAL_UID`/`BEARMETAL_GID` statt root.
- **Lachsfang statt Giraffe:** neuer Szenen-Test `lachsfang` (ein Bär fängt am Wasserfall springende Lachse,
  Three.js), eigene Sternskala, zählt wie bisher die Giraffe 0,5 und bestimmt „Kreativ & Visuell“. Die
  Giraffen-Läufe bleiben als Archiv unter `/giraffe/` ansehbar und bewertbar, zählen aber nicht mehr in
  Rangliste und Empfehlungen. `rate --test giraffe` bewertet das Archiv.

## 07.12.2026

- **Werkstatt v2:** Projekt mit elf Modulen, sechs Fälle (zwei leicht, vier schwer: Ursache in einem Helfer, Fehler
  an zwei Stellen, Falle bei der naheliegenden Korrektur, kleines Feature), bis 40 Schritte. Erwartete Werte rechnet
  der Generator mit dem richtigen Code aus. Der Selbsttest prüft zusätzlich, dass die sichtbaren Tests mit dem Fehler
  grün und die versteckten rot sind und dass bekannte Teil-Korrekturen 0 Punkte ergeben.
- Rangliste: Einträge mit wenig Abdeckung stehen auch bei Effizienz und in den Empfehlungen hinten; der Hinweis
  „nicht gewertet“ nennt das Backend.
- `abgleich.json` mit öffentlichen Werten (Artificial Analysis Intelligence Index v5, LiveBench 2.0).
- Projektdoku: Architektur, Methodik, Betrieb, bisherige Erkenntnisse, dieses Änderungsprotokoll.

## 06.12.2026: Aufgabensatz v3

- **Neue Bereiche:**
  - `anweisungen`: Texte mit prüfbaren Formvorgaben
  - `werkstatt`: Fehler in einem kleinen Projekt per Shell beheben, fail-to-pass und pass-to-pass
- **Agent v3:** Kundendienst nach Richtlinie (Kulanz, Storno); ein Regelverstoß gibt 0.
- **Extraktion v3:** unordentliche Dokumente; fehlende Felder sind `null`, Erfundenes ist falsch.
- **Kontext v3:** eine unbeantwortbare Frage, eine erfundene Zahl kostet einen Punkt.
- **Eigene Fälle:** als JSON im Ordner `eigene/`, optional.
- **Rangliste:** gewichteter Qualitäts-Index mit Abdeckung.
- **Neuer Befehl `abgleich`:** vergleicht mit öffentlichen Ranglisten.

## 06.12.2026: Grundlagen

- Neue Optik für alle Seiten (Hell/Dunkel, Handy-tauglich).
- Version je Bereich; Satz v2 eingefroren und mit `--satz v2` weiter messbar.
- Schwankung (±), Konstanz und gepaarter Vergleich Vulkan gegen ROCm.
- Token-Grenze je Modell aus `n-predict` der `models.ini`.
- Lücken-Anzeige auf `/lauf`.
- Job-Warteschlange auf `/lauf` und eine gemeinsame Benchmark-Sperre.
- Echte Docker-Fehlermeldungen im Status.

## 06.12.2026: Aufgabensatz v2

- Strengere Extraktion, schwere Code-Aufgaben, Kontext mit Korrekturketten.
- Neuer Bereich `agent` (Werkzeug-Aufrufe).
- Empfehlungen je Einsatzgebiet; Läufe aus dem Browser starten.

## 05.12.2026

- Erste Version mit den Befehlen `giraffe` und `parcours`.
- `korrektheit` (Perplexity), Sterne mit `rate`, `stats` und Weboberfläche `serve`.
- `rangliste` mit Filtern.
- `aufgaben`: automatisch geprüfte Qualitätsaufgaben (code, extraktion, kontext).
