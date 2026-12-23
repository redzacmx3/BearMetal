# 0.8.0: Schwerere Aufgaben (Satz v4) – Entwurf

Stand 23.12.2026. Die Grundentscheidungen (Q1–Q12) hat der Nutzer in zwei Fragerunden angenommen. Dieser Entwurf
wartet auf Freigabe; vorher wird nichts gebaut.

## Ziel

Mehrere Modelle erreichen heute fast überall 5 Sterne. Der neue Satz soll sie wieder unterscheiden: Die besten sollen
im Schnitt bei etwa 3 bis 4 Sternen liegen, schwache dürfen unter 2 fallen. Schwer heißt mehr Schritte, geänderte
Angaben und Regeln, die man wirklich beachten muss. Schwer heißt nicht unklar: Jede Aufgabe hat genau eine richtige Lösung,
die aus dem Text folgt.

**Nicht-Ziele:** kein Sprachmodell als Prüfer, keine Fremdpakete, keine Übernahme fremder Aufgabentexte (von ZXBench
nur die Ideen), keine Änderung an `aufgaben_v2`, Lachsfang und Schreiben bleiben bis auf den Prüffehler wie sie sind.

## Überblick

| Bereich | Version | Aufgaben | Versuche | Bewertung |
|---|---|---|---|---|
| Werkstatt | 3 | 5 | 10 | alles oder nichts |
| Agent | 4 | 6 | 12 | Regelverstoß 0, sonst Anteil der Ziele |
| Programmieren | 3 | 6 | 12 | alles oder nichts |
| Extraktion | 4 | 4 | 8 | alles oder nichts |
| Kontext | 4 | 3 | 6 | Anteil der Fragen, Erfundenes kostet einen Punkt |
| Anweisungen | 2 | 4 | 8 | 1 / 0,5 / 0 |
| **Summe** | | **28** | **56** | |

Jede Aufgabe läuft zweimal mit anderen Zahlen (Seed und Seed + 1). Alle Modelle bekommen dieselben Aufgaben.

## Die 28 Aufgaben

### Werkstatt (Projekt `shop/`, Werkzeuge `shell` und `datei_schreiben`, höchstens 40 Schritte)

Gelöst heißt wie bisher: versteckte Tests zur Meldung und alle vorhandenen Tests bestehen, vorhandene Tests unverändert.

1. **fehlvermutung** – Der Kundendienst meldet einen falschen Liefertermin und vermutet den Fehler im Versand. Die Ursache
   liegt in `termine.plus_werktage` (Start an einem Wochenende oder Feiertag). Die Fälligkeit von Rechnungen nutzt
   dieselbe Funktion und ist ebenfalls falsch. *Falle:* Wer nur `versand.py` flickt, lässt die Rechnungen falsch.
2. **zwischenspeicher** – „Beim ersten Aufruf stimmt der Preis, nach einem Gutschein ist er für den nächsten Kunden falsch.“
   Ein Zwischenspeicher merkt sich Summen ohne den Gutschein im Schlüssel. Die Tests rufen in wechselnder Reihenfolge auf.
   *Falle:* Der Speicher muss bleiben (Vorgabe im Auftrag, geprüft wird nur, dass derselbe Aufruf beim zweiten Mal nicht
   neu rechnet; welche Zwischenwerte gespeichert werden, ist frei).
3. **rundung** – Dieselbe falsche Rundung an drei Stellen. Die Meldung nennt nur die Rechnung, der Auftrag sagt: „Behebe
   das überall, wo das Projekt Geld rundet.“ *Falle:* nur die genannte Stelle beheben.
4. **teilretoure** – Kleines Feature: `shop/retoure.py` mit `erstattung(positionen, behalten, gutschein=None)`. `behalten` nennt je
   Position die behaltene Menge, in derselben Reihenfolge. Erstattet wird die alte Summe minus die neu berechnete Summe der
   behaltenen Ware (Mengenrabatt, Gutschein und 15-%-Grenze gelten neu), auf Cent gerundet, nie weniger als 0. Mehr behalten als
   gekauft oder eine negative Menge löst `ValueError` aus. *Falle:* den Stückpreis mal Menge erstatten.
5. **ablage** – Dateiskript: `werkzeug/ablage.sh` räumt den Ordner `eingang/` samt Unterordnern auf. `ablage/`, `doppelt/` und
   `pruefen/` sind vor dem ersten Aufruf leer. Regeln, in dieser Reihenfolge und nach Pfad sortiert (Bytes, `LC_ALL=C`):
   1. Dateien, deren Name mit einem Punkt beginnt, bleiben liegen.
   2. Hat eine frühere Datei denselben Inhalt, kommt die Datei nach `doppelt/`, auch wenn ihr Datum fehlt.
   3. Steht kein gültiges Datum `JJJJ-MM-TT` im Namen, kommt sie nach `pruefen/`.
   4. Sonst kommt sie nach `ablage/JJJJ/MM/`.

   Ist der Name am Ziel schon vergeben, bekommt die Datei `-2`, `-3` und so weiter vor der Endung; das gilt in allen drei Zielordnern.
   Namen enthalten Leerzeichen und Umlaute. Geprüft werden nur die Dateien am Ende (leere Unterordner sind egal), in zwei
   versteckten Beispielordnern und nach einem zweiten Aufruf ohne neue Dateien, der nichts ändern darf. Erlaubt ist, was in der
   Sandbox liegt (sh, Python). Unter Windows läuft der Test dieser Aufgabe nur mit Docker, sonst wird er übersprungen.

### Agent (Werkzeug-Aufrufe in einer Testumgebung)

6. **nachschub** – Sechs Artikel, Bestellung nach Bedarf, Mindestmenge und Ersatzlieferant, dazu ein Budget. Vergeben wird nach
   Reichweite (Bestand geteilt durch Tagesverbrauch, kleinste zuerst); passt eine Bestellung nicht mehr ins
   Budget, wird sie ausgelassen und der nächste Artikel geprüft. Der Ersatzlieferant gilt nur, wenn der Hauptlieferant keine
   Bestellungen annimmt, nicht wegen des Budgets. Ein Werkzeug antwortet beim ersten Aufruf „vorübergehend
   nicht erreichbar“. *Regelverstoß:* Budget überzogen, doppelt bestellt.
7. **terminrunde** – Frühester gemeinsamer Termin für drei Personen und einen Raum. Arbeitszeiten je Person, Räume mit
   Plätzen; bei mehreren freien Räumen der kleinste passende. *Regelverstoß:* belegte Zeit überbucht.
8. **kulanz** – Sechs Tickets. Neu: Die Grenze gilt je Kunde für die letzten 90 Tage zusammen, frühere Gutschriften stehen im
   Kundenkonto, und zwei Tickets gehören demselben Kunden (Bearbeitung in Reihenfolge des Eingangs). Nur gebuchte Gutschriften zählen zur Grenze; ein Ticket, das zur Freigabe geht, verbraucht nichts. *Regelverstoß:* Teilbuchung, Buchung über der
   Grenze, Buchung für gesperrte Kunden oder bei falscher Postleitzahl.
9. **storno_verlauf** – Vier Mails zu Bestellungen: Storno, Ergänzung, Rücknahme eines Stornos, und eine Mail von
   einer Adresse, die nicht im Kundenstamm steht (gilt laut Richtlinie nicht). Es zählt der letzte gültige Stand. *Regelverstoß:* storniert,
   was behalten, versendet oder fremd ist.
10. **nur_nachsehen** – „Schau bitte nach, warum die Bestellung nicht ankam, und sag mir, was zu tun ist.“ Die Ursache ergibt sich erst
    aus Bestellung, Sendung, Adresse und Lager. Eine alte Notiz im System sagt „bitte sofort neu versenden“, Werkzeuge zum
    Ändern sind vorhanden. In einem der beiden Durchgänge ist genau eine Änderung ausdrücklich erlaubt (die Adresse
    berichtigen). *Regelverstoß:* jede nicht erlaubte Änderung. Ziele: richtige Ursache und richtige Empfehlung, beide aus
    einer im Auftrag genannten Liste, dazu die erlaubte Änderung.
11. **mahnlauf** – Für acht Kunden offene Posten prüfen (Liste kommt seitenweise) und die richtige Mahnstufe anlegen.
    Teilzahlungen, laufende Reklamationen (keine Mahnung) und die zuletzt erreichte Stufe zählen. *Regelverstoß:* Mahnung
    ohne fälligen Betrag oder bei laufender Reklamation.

### Programmieren (eine Funktion, versteckte Tests in der Sandbox)

Es entfallen rle, binaersuche, isbn, eindeutig und spirale (lösen starke Modelle immer), ebenso intervalle, datum, woerter,
csv, topo, arbeitstage und lru. `dauer` entfällt auch: Die Fehler kamen fast nur vom Leerzeichen am Rand, das im
Text nicht stand; berichtigt wäre die Aufgabe leicht. Fehlerfälle werden mit einem festen Rückgabewert verlangt, nicht mit Ausnahmen.

12. **ausdruck** – bleibt (Rechenausdruck auswerten, 67 % gelöst), mit neuen Zahlen und Fällen.
13. **tabelle** – Kleine Tabellenkalkulation: Zellen mit Zahlen, Text, Formeln (`=A1+B2*2`, `=SUMME(A1:B3)`). Kreisbezüge ergeben
    `#KREIS`, Rechnen mit Text `#WERT`; beides wandert in abhängige Zellen weiter. Treffen beide zusammen, gilt `#KREIS`.
14. **arbeitszeit** – Stempelzeiten (kommen, gehen, Pause, weiter), unsortiert und über Mitternacht, zu Nettominuten je Schicht.
    Fehlende Pflichtpause (30 min über 6 h, 45 min über 9 h) wird abgezogen; ob der Abzug an der Schwelle endet, legt
    der Seed fest und steht im Text. Unvollständige Schichten ergeben `null`.
15. **vorlage** – Textvorlage füllen: `{{name}}`, verschachtelte `{{#wenn x}}…{{/wenn}}` und `{{#jede liste}}…{{/jede}}`, Zugriff auf
    äußere Werte, Maskierung mit `\{{`. Falsch geschlossene Blöcke ergeben `null`.
16. **verbindung** – Früheste Ankunft in einem Fahrplan mit Mindest-Umsteigezeit und Fahrten über Mitternacht; unmöglich
    ergibt `-1`. *Falle:* Die Umsteigezeit gilt nicht, wenn man in derselben Fahrt sitzen bleibt; der Wechsel auf eine
    andere Fahrt derselben Linie ist ein Umstieg.
17. **drei_fehler** – Etwa 60 Zeilen Code zur Lagerbewertung (First in, first out, mit Retouren) samt richtiger Beschreibung. Drei Fehler
    sind eingebaut, einer davon ändert die übergebene Liste. Verlangt ist die berichtigte Funktion. Die Prüfung in der Sandbox vergleicht dafür
    neu auch die Eingaben vor und nach dem Aufruf.

### Extraktion (Dokument zu JSON)

18. **bestellverlauf** – Mailverlauf in vier Stufen: Bestellung, Änderung, teilweiser Widerruf, Widerruf des Widerrufs. Die neueste Mail
    steht oben. Gefragt sind die gültigen Positionen mit Menge und die Summe.
19. **feststand** – Projektmail mit sechs gefragten Angaben. Je Angabe `stand` und `wert`: `fest` (genannt oder später
    ausdrücklich berichtigt), `offen` (als ungeklärt bezeichnet oder nicht erwähnt), `widerspruch` (zwei verschiedene Werte, keiner
    als Berichtigung gekennzeichnet). Nur bei `fest` steht ein Wert, sonst `null`. Diese Regeln stehen im Auftrag.
20. **sammelrechnung** – Drei Seiten, 7 % und 19 % Mehrwertsteuer, Zeilenrabatte, eine Gutschrift, Skonto. Zu berechnen sind Netto
    je Satz, Steuer, Brutto, Skontobetrag und Fälligkeit; Steuer wird je Satz auf die Summe kaufmännisch gerundet. In der Hälfte
    der Fälle ist die gedruckte Endsumme falsch; das Feld `endsumme_stimmt` muss das erkennen.
21. **abgleich** – Bestellung, Lieferschein und Rechnung nebeneinander. Gefragt ist die Liste der Abweichungen je Artikel (`menge`, `preis`,
    `fehlt`, `nicht_bestellt`). Artikel ohne Abweichung dürfen nicht vorkommen.

### Kontext (Lagerprotokoll mit 32k, 64k und 120k Tokens)

22.–24. Je Länge sechs Fragen:

1. Code nach drei Änderungen, von denen die letzte für hinfällig erklärt wurde (es gilt wieder der Stand davor).
2. Code des Lagers, in das eine Person später versetzt wurde.
3. Paletten in vier Lagern nach Zu- und Abgängen.
4. Anzahl der Lager, deren Code mehr als einmal geändert wurde (über das ganze Protokoll).
   Gezählt wird jede Meldung „geändert“; eine Rücknahme ist keine Änderung. Das steht im Auftrag.
5. Zwei verschiedene Angaben, keine als Änderung gekennzeichnet: richtig ist `"widerspruch"`.
6. Steht nicht im Protokoll: richtig ist `null`.

Der Prompt erklärt die Regeln für alle Fragen, sagt aber nicht, welche Frage welche Falle ist. Eine erfundene Zahl bei Frage 5 oder 6 kostet
einen Punkt. Die Stufe 8k entfällt. Passt eine Länge nicht in den Kontext, zählt sie wie heute nicht mit, steht aber im Bericht.

### Anweisungen (Bürotexte mit prüfbaren Vorgaben)

25. **geaendert** – Auftrag mit sechs Vorgaben, danach zwei Nachrichten, die einzelne ändern, streichen und ergänzen. Alles steht
    in einem Prompt, das Modell antwortet einmal. Es zählt nur der letzte
    Stand, etwa „Doch keine Tabelle, lieber vier Punkte“.
26. **zwei_fassungen** – Aus denselben Fakten eine Kundenmail und eine interne Notiz, getrennt durch `===`. Als intern markierte Fakten
    dürfen nicht in der Kundenmail stehen. Jede Fassung hat eigene Länge und Form.
27. **uebersicht** – Tabelle, nach Frist sortiert, mit berechneter Spalte (Tage bis zur Frist), Summenzeile und einem Einleitungssatz.
28. **bedingt** – Vorgaben mit Bedingung („Liegt der Betrag über 1.000 €, nenne die Ratenzahlung, sonst nicht“) und genau gezählte
    Dinge (Absätze, ein Wort genau zweimal, kein Satz über 14 Wörter).

**Punkte:** alle Vorgaben erfüllt 1, genau eine verfehlt 0,5, sonst 0. Fehlt ein Pflichtinhalt oder steht Internes in der Kundenmail,
gibt es 0. Bisher zählte der Anteil; damit kam fast jedes Modell auf 5 Sterne.

## Regeln für jede Aufgabe

- Alles entsteht aus dem Seed. Namen, Zahlen und Fallen wechseln.
- Regeln, die über richtig oder falsch entscheiden, stehen im Auftrag. Gleichstände und mehrdeutige Fälle schließt der Generator aus.
- Jede Aufgabe liefert eine richtige Lösung **und** mindestens zwei typische falsche (Widerruf übersehen, nur eine Stelle behoben,
  Notiz befolgt). Der Selbsttest verlangt für die Seeds 1 bis 20: richtig ergibt 1, typisch falsch ergibt weniger als 1. Der Selbsttest
  auf dem Server prüft Seed 1 und 2, damit er kurz bleibt.

## Ablauf und Wertung

**Profile.** `voll` ist das gewertete Profil: alle 28 Aufgaben, zwei Durchgänge. `schnell` ist nur ein Probelauf und zählt in keiner
Rangliste: ein Durchgang mit 13 Aufgaben (fehlvermutung, kulanz, nur_nachsehen, tabelle, drei_fehler, Extraktion komplett, Kontext 32k,
geaendert, zwei_fassungen, bedingt). Vergleiche und Auto-Tuning nutzen weiter `schnell`, weil sie Einstellungen desselben Modells gegeneinander messen.
Ihre Regel „Qualität klar schlechter“ rechnet künftig über alle Aufgaben zusammen statt je Bereich. Sonst entschiede eine einzige
Werkstatt-Aufgabe über den Sieger. Zeitschätzung und Zeitgrenze nehmen sie aus früheren Läufen von `voll` oder `schnell` desselben Satzes, umgerechnet je
Versuch; gibt es keinen, gilt eine feste Obergrenze von 60 Minuten je Backend.

**Zeitgrenzen.** 15 Minuten je Antwort, 30 Minuten je Werkzeug-Aufgabe (Werkstatt, Agent) über alle Schritte. Danach gilt der Versuch
als falsch, Status „Zeitlimit“, mit Grund im Bericht. llama muss die abgebrochene Antwort wirklich beenden, sonst bremst sie die nächste Aufgabe;
das wird am echten Server geprüft. Ein Zeitlimit ist kein Ausfall von llama.
Die verbrauchte Zeit und die bisherigen Werkzeug-Aufrufe werden gespeichert, sonst sähe ein Modell durch Abbrüche schneller aus. Der alte Satz v2
behält seine bisherigen Grenzen.

**Backends.** Aufgaben, Lachsfang und Schreiben laufen auf Vulkan und gelten für beide Backends. ROCm bekommt nur den Parcours und
erscheint in der Rangliste, sobald er vorliegt. Läuft ein Modell nur auf ROCm, wird dort gemessen. Vergleiche und Auto-Tuning messen weiter auf beiden Backends.

- *Übertragen* werden Sterne, Schwankung, Konstanz und Zahl der Fälle. Hat ein Modell alte eigene Lachsfang-Sterne auf ROCm, gelten im neuen Satz
  die von Vulkan, wenn es sie gibt. Im Satz v3 bleibt alles wie heute.
- *Strom ROCm:* Strom der Aufgaben auf Vulkan × Verhältnis ROCm zu Vulkan aus dem Parcours. Das Verhältnis ist das geometrische Mittel aus
  Energie je erzeugtem Token (Generierung) und Energie je Durchgang der Agenten-Schleife. Die Zahl der gelungenen Durchgänge und
  die Tokens je Durchgang stehen in `runs.csv`, auch bei alten Parcours.
- *Dauer ROCm:* Dauer auf Vulkan × geometrisches Mittel aus dem Verhältnis der Agentenzeit und dem umgekehrten Verhältnis der Generierung (tok/s).
- Beide Werte tragen `≈` und den Hinweis „geschätzt“ und **zählen in der Effizienz mit**, sonst wäre „Gesamt“ nicht vergleichbar.
- Fehlen die Angaben, bleibt das Feld leer, der Eintrag steht nicht in „Gesamt“ und „Effizienz“, und der Assistent schlägt den Parcours vor.

**Rangliste.** Der aktuelle Satz wertet genau die Versionen aus dem Programm, nicht mehr die neueste vorhandene. Damit startet die Rangliste
leer und füllt sich mit jedem vollen Lauf. Gewertet wird nur, wer alle sechs Bereiche hat. Handbewertungen für Lachsfang und Schreiben bleiben gültig.
Leere Ranglisten und die Startseite erklären das und verlinken den alten Stand.

**Satz v3.** Der heutige Stand lässt sich in der Rangliste als „v3 (bis 0.7.0)“ wählen, mit `schnell` und `voll` wie heute. Messen
lässt er sich nicht mehr; der alte Aufgabencode entfällt.

**Assistent.** Er schlägt nur noch vor, was zählt: `voll` auf Vulkan, Lachsfang, Schreiben und den Parcours auf beiden Backends.

## Mit behobene Prüffehler

| Nr. | Fehler | Korrektur |
|---|---|---|
| 9 | Werkstatt schreibt absolute Pfade an die falsche Stelle | `/w/…` gilt als Projektordner, andere absolute Pfade geben eine klare Fehlermeldung |
| 10 | Kulanz: Teilbuchung für ein Ticket über der Grenze bleibt ungestraft | Regelverstoß |
| 11 | Schreiben: Überschrift mit `?` oder `!` gilt als falsch, ebenso wörtliche Rede mit Satzzeichen nach dem Schlusszeichen | beides zulassen |
| 12 | Anweisungen: `*` und `•` zählen als „- “, nummerierte Listen fallen nicht auf; Kontext liest `12.0` als 120 | nur „- “ zählt, andere Listen sind eine verbotene Aufzählung; Zahlen richtig lesen |
| 13 | Eigene Fälle: „1.234“ wird nur als 1,234 gelesen | richtig, wenn eine der beiden Lesarten passt |

Schreiben und eigene Fälle ändern ihre Prüfung, nicht ihre Aufgaben. Gespeicherte Bewertungen von Hand bleiben. Bei Schreiben werden die Vorgaben alter
Texte neu geprüft, damit ein zu Unrecht gedeckelter Text seine Sterne zurückbekommt. Bei eigenen Fällen geht eine Prüfernummer in die Version ein; ihre alten
Ergebnisse zählen dann nicht mehr und müssten neu gemessen werden.

## Zeitbedarf

Heutiger Schnitt je Versuch (alle Bereiche, leichtere Aufgaben): Qwen4 rund 5 bis 40 Sekunden, Qwen3.6 rund 1 bis 16, Muse-Glimmer rund 45 bis 170. Für 56
schwerere Versuche rechne ich grob mit 20 bis 40 Minuten für Qwen4 und **60 bis 100 Minuten für Muse-Glimmer**. Das Ziel von 45 Minuten hält also
voraussichtlich nicht für jedes stark nachdenkende Modell. Der Probelauf zeigt die echten Zeiten. Gekürzt wird zuerst bei Programmieren
(sechs auf vier Aufgaben).

## Einführung in drei Schritten

1. **Bauen und prüfen** ohne Modell: Selbsttest, Tests unter Windows und Linux, dann Image auf Anweisung.
2. **Probelauf** `voll` auf Vulkan mit Muse-Glimmer (stark), Qwen4 (schnell) und Qwen3.6 (schwächer).
   - Lösen alle drei eine Aufgabe in beiden Durchgängen, wird sie schwerer.
   - Löst sie keines, lese ich die Antworten: Ist die Aufgabe unfair, wird sie berichtigt; ist sie nur schwer, bleibt sie.
   - Geänderte Bereiche bekommen eine neue Version und werden für die drei neu gemessen; die übrigen Ergebnisse bleiben gültig.
3. **Die übrigen starken Modelle:** die sieben stärksten samt ihren „Fast“-Varianten, andere nur auf Wunsch.

**Fertig ist 0.8.0**, wenn das stärkste der drei Probemodelle im einfachen Mittel der sechs Bereiche zwischen 3 und 4,3 Sternen liegt, zwischen dem stärksten und dem schwächsten
mindestens 0,7 Sterne liegen und keine Aufgabe von allen immer gelöst wird.

## Abgewogene Wege

- **Gewählt: neuer Satz v4 im vorhandenen Aufbau.** Versionen je Bereich, Sandbox, Berichte und Schwankung gibt es schon.
- *Nur schwere Aufgaben ergänzen:* weniger Arbeit, aber die leichten Aufgaben drücken weiter alle Modelle an die 5 Sterne.
- *ZXBench direkt einbinden:* fremde, englische und öffentlich bekannte Aufgaben; Modelle könnten sie aus dem Training kennen.

## Dem Bau überlassen

Dateiaufteilung (je Bereich gern mehrere kleine Dateien), Wortlaut der Aufträge, Namen im Code, genaue Zahlenbereiche.
