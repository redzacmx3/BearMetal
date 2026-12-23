# Auto-Tuning – Entwurf

Stand 23.12.2026, vom Nutzer im Chat freigegeben („alles komplett implementieren, auch ki“).

**Ziel:** Ein Knopf je Modell sucht aus Anleitungen, Erfahrungsberichten und eigenen Messungen gute Kombinationen von
Einstellungen, misst sie schrittweise und schlägt ein geprüftes Paket zum Übernehmen vor. Mehr Tempo ohne messbaren
Qualitätsverlust und ohne deutlich mehr Strom. Einzelvergleiche bleiben für die Feinarbeit.

**Ansatz:** Greedy statt aller Kombinationen: Jeder Schritt baut auf dem bisher besten Stand auf.
Verworfen: volles Raster (Tage), nur Einzelwerte ohne Messung (Angaben gelten meist für NVIDIA).

**Schritte:** Referenz → Startpaket (Drafter, Batch 1024, Anleitung, Sampling; scheitert es, die Teile einzeln) →
KI-Vorschläge → Entwurfsmodus → Entwurfslänge → KV-Cache → Kontext → Endkontrolle mit Aufgaben „schnell“.

**Annahme einer Variante:** kein Abbruch; auf keinem Backend klar (≥ 5 %) langsamer als Stand und Referenz; höchstens
10 % mehr Energie als die Referenz; 1,5 GB VRAM frei (oder weniger als der jetzige Stand, wenn der schon darüber liegt);
dazu ein Gewinn: ein Tempo-Maß ≥ 5 % besser im Mittel der Backends oder ≥ 1 GB weniger VRAM. Kontext braucht keinen
Tempo-Gewinn.

**Endkontrolle:** Sind die Sterne klar schlechter, wird ohne die qualitätswirksamen Änderungen (Sampling, KV-Cache) neu
geprüft; sonst gibt es keinen Sieger.

**Lokale KI (abwählbar):** Ein Modell vom eigenen llama-server liest Modellkarte, Unsloth-Anleitung, llama.cpp-Doku,
Diskussionen auf Hugging Face und Issues von llama.cpp. Diese Texte sind fremd und nicht vertrauenswürdig: Die KI darf
nur Werte aus einer festen Liste (`autotuning.OPTIONEN`) nennen, jeder Vorschlag braucht ein wörtliches Zitat aus den
Quellen (wird geprüft), und jeder wird gemessen. Fällt die KI aus, läuft alles ohne sie weiter.

**Ablage:** `results/vergleich/<Lauf>/vergleich.json` mit `einstellung = auto`; Listen, „Übernehmen“ und das Aufräumen
der Testeinträge teilt sich das Auto-Tuning mit den Vergleichen.
