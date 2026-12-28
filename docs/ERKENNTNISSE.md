# Bisherige Erkenntnisse

Ergebnisse der Läufe auf dem eigenen Server (AMD Radeon AI PRO R9700, 32 GB). Die Rohdaten liegen in
`results/` auf dem Server und sind nicht im Repository. Stand: 28.12.2026.

## Satz v4: zehn Modelle (Läufe 20261224-1225, 20261224-2215, 20261227-1715)

Profil `voll`, nur Vulkan, je Aufgabe zwei Durchgänge. Qualität aus der Rangliste (mit Lachsfang und Schreiben), Dauer ohne diese beiden.

| Modell | Qualität | Code | Extraktion | Kontext | Agent | Anweisungen | Werkstatt | Dauer |
|---|---|---|---|---|---|---|---|---|
| Muse-Glimmer-1.5-30B | 4,83 | 4,4 | 5,0 | 4,7 | 5,0 | 5,0 | 5,0 | ≈ 80 min |
| Qwen4 | 3,61 | 3,1 | 5,0 | 2,4 | 3,8 | 5,0 | 3,0 | 46 min |
| Inkling-2-Mini - Fast | 3,56 | 1,9 | 4,4 | 4,0 | 3,6 | 4,4 | 4,5 | 121 min |
| Inkling-2-Mini - Q8 | 3,50 | 1,9 | 4,4 | 3,1 | 4,4 | 4,1 | 3,0 | 392 min |
| Qwen3.8-27B - Coding | 3,32 | 0,6 | 5,0 | 0,8 ¹ | 4,1 | 5,0 | 4,5 | 294 min |
| gemma-chat | 3,32 | 3,8 | 3,8 | 0,8 ¹ | 3,8 | 4,7 | 2,5 | 89 min |
| Inkling-2-Mini | 3,30 | 1,9 | 5,0 | 2,2 | 3,8 | 4,7 | 2,5 | 353 min |
| Qwen4 - Fast | 1,92 | 0,6 | 1,3 | 0,6 | 2,8 | 0,6 | 3,5 | 25 min |
| Qwen3.6 (ohne Denken) | 1,23 | 0,6 | 0,6 | 1,1 | 1,5 | 0,3 | 2,0 | 21 min |
| Qwen3.8-27B - Fast | 1,20 | 0,0 | 1,3 | 1,8 | 1,7 | 0,3 | 1,0 | 55 min |

¹ Durch die `ctx-size` begrenzt: gemma-chat 32768 (64k und 120k passen nicht), Qwen3.8-27B - Coding 65536 (120k passt nicht, bei 64k
bleibt zu wenig Platz zum Denken).

- Platz 2 bis 7 liegen innerhalb der Streuung (± 0,4 bis 0,65). Sicher sind nur Glimmer an der Spitze und der Abstand der drei Modelle am Ende.
- Inkling-2-Mini und Q8 verlieren vor allem durch zu langes Denken (Token- und Zeitgrenze). „Fast“ ist dreimal so schnell und nicht schlechter.
- Inkling (nicht Q8) und einmal gemma-chat rechnen den Nachschub richtig aus und melden „bestellt“, rufen das Bestellwerkzeug aber nie auf.

**Abgleich** (28.12.2026, Artificial Analysis v5.1.1, LiveBench Release 2026-12-16): Reihenfolge Glimmer, Qwen4, Inkling-2-Mini, Qwen4 - Fast wie
öffentlich (rho +1,00 bei n = 4). LiveBench gesamt, Coding und Research +1,00, Agentic +0,50, jeweils n = 3. Bei Extraktion haben alle drei 5,0.
Das ist wegen der wenigen Modelle nur ein Hinweis.

## Großer Lauf 20261206-0122 (Satz v2)

Profil `voll`, Token-Grenze 16384, 8 Modelle × Vulkan und ROCm, 1.440 Versuche.

| Modell | bestes Backend | Ø Sterne | Generierung tok/s (Vulkan / ROCm) |
|---|---|---|---|
| Inkling-2-Mini - Q8 | Vulkan | 4,89 ¹ | – |
| Inkling-2-Mini - Fast | ROCm | 4,84 | – |
| Inkling-2-Mini | ROCm | 4,74 | 47 / 55 |
| Qwen4 | Vulkan | 4,57 | 119 / 95 |
| Qwen3.8-27B | ROCm | 4,01 | 55 / 47 |
| Qwen4 - Fast | Vulkan | 3,09 | – |
| Qwen3.8-27B - Fast | ROCm | 2,36 | – |
| Qwen3.6 | Vulkan | 2,33 | 122 / 109 |

¹ Kontext nur bis 32k gewertet: Die Stufen 64k und 120k passten nicht in die damalige `ctx-size` von 32768.

**Was sich daraus ergibt:**

- **Vulkan gegen ROCm:** kein Qualitätsunterschied (gepaart +0,04 ± 0,11 Sterne). Die Wahl des Backends ist
  eine reine Tempo-Frage: Qwen-Modelle sind auf Vulkan schneller, Inkling auf ROCm.
- **Energie je gelöster Aufgabe:** Qwen4 auf Vulkan 0,9 Wh, Inkling-2-Mini - Fast 1,7 Wh, Qwen3.8-27B 10,7 Wh.
- **Langer Kontext:** Inkling-2-Mini - Fast bis 120k fehlerfrei, Qwen4 bis 64k fehlerfrei und bei 120k zu 67 %.
- **Agent:** Die Inkling-Familie liegt in allen Szenarien nahe 5,0.
- **Qwen3.8-27B** scheiterte bei langem Kontext fast nur am Token-Limit (Denkphase zu lang), nicht an falschen
  Antworten. Seit v3 gilt je Modell `n-predict` aus der `models.ini`; ein neuer Lauf muss zeigen, ob das hilft.

**Empfehlung nach diesem Lauf:** Inkling-2-Mini - Fast auf ROCm als Standard; Qwen4 auf Vulkan, wenn Tempo
zählt; Qwen4 - Fast für einfachen Chat. Qwen3.8-27B und Qwen3.6 lohnen sich nicht.

## Inkling-2-Mini - Q8 mit größerem Kontext (Lauf 20261207-0904)

`ctx-size` von 32768 auf 131072 erhöht. Ergebnis im Bereich `kontext` (v3, Vulkan, Profil `voll`):

- keine Stufe mehr „zu lang“, VRAM-Spitze 30,8 GB von 31,9 GB, Laden in 39 s
- alle zu Ende gebrachten Antworten richtig, auch bei 120k und bei der unbeantwortbaren Frage
- 2 von 12 Versuchen liefen in die Grenze von 32.768 Tokens (Denkphase verrannt), daher 4,17 Sterne

Der größere Kontext bleibt. Mehr `n-predict` hilft hier nicht, das Muster ist eine Endlosschleife im Denken.

## Werkstatt in Docker (Lauf 20261207-1028)

Erster Test der Werkstatt auf dem Server: Qwen4 - Fast löste beide Aufgaben im Profil `schnell` vollständig
(fail-to-pass und pass-to-pass grün, 6–7 Werkzeug-Aufrufe, 25 s). Sandbox, Werkzeuge und Bewertung funktionieren.
Ob die Werkstatt starke Modelle trennt, zeigt erst ein Lauf im Profil `voll`.

## v3-Lauf der Shortlist (Lauf 20261207-1034)

Profil `voll`, nur Vulkan, Bereiche extraktion, kontext, agent, anweisungen, werkstatt (Werkstatt v1).

| Modell | Ø Sterne | ± | konst. | tok/s | Ø min je Aufgabe | Ø Wh je Aufgabe |
|---|---|---|---|---|---|---|
| Inkling-2-Mini | 4,84 | 0,11 | 96 % | 47 | 21,2 | 81,6 |
| Qwen4 | 4,79 | 0,16 | 86 % | 116 | 4,7 | 18,4 |
| Inkling-2-Mini - Q8 | 4,79 | 0,14 | 84 % | 40 | 26,1 | 98,0 |
| Inkling-2-Mini - Fast | 4,61 | 0,22 | 86 % | 47 | 8,1 | 30,8 |
| Qwen4 - Fast | 3,82 | 0,42 | 50 % | 95 | 2,2 | 5,5 |

- **Qwen4 und Inkling-2-Mini sind gleichauf** (Unterschied kleiner als die Schwankung). Qwen4 ist rund 2,5-mal so
  schnell und braucht ein Viertel der Energie, deshalb ist Qwen4 auf Vulkan jetzt der Standard.
- **Inkling-2-Mini** ist am beständigsten und löste alle Agent-Aufgaben; erste Wahl, wenn Agenten zuverlässig
  laufen müssen.
- **Inkling-2-Mini - Q8** bringt gegenüber Q4 nichts, braucht aber mehr VRAM und Zeit.
- **Inkling-2-Mini - Fast** änderte in der Werkstatt zweimal vorhandene Tests (0 Punkte); bei langen Texten
  weiter fehlerfrei.
- **Qwen4 - Fast** taugt für Chat und einfachen Code, verrechnet sich aber bei Dokumenten und langem Kontext.
- **Werkstatt v1 war zu leicht:** 4 von 5 Modellen hatten 5,0. Daraus entstand Werkstatt v2 mit schwereren Fällen.

## Abgleich mit öffentlichen Ranglisten

Verglichen mit dem Artificial Analysis Intelligence Index v5 und LiveBench 2.0 (Release 2026-11-06),
je Modell das bessere Backend aus dem Lauf 20261206-0122:

| Quelle / Kategorie | unser Bereich | Spearman rho | n |
|---|---|---|---|
| Artificial Analysis, gesamt | Ø Sterne | +0,63 | 4 |
| LiveBench, gesamt | Ø Sterne | +0,50 | 3 |
| LiveBench, Research | kontext | +1,00 | 3 |
| LiveBench, Agentic | agent | 0,00 | 3 |
| LiveBench, Coding | code | −0,50 | 3 |
| LiveBench, Data Analysis | extraktion | −0,87 | 3 |

Die grobe Reihenfolge stimmt: Die großen Modelle liegen vor den Fast-Varianten, Qwen3.8-27B ist das
schwächste der drei großen. Die eine echte Abweichung: Bei uns liegt Inkling-2-Mini knapp vor Qwen4, öffentlich
ist es umgekehrt. Die Abstände bei uns sind aber winzig und viele Werte liegen an der Decke von 5,0; bei nur
3 Modellen kippt ein einziger Platztausch das Vorzeichen. Mögliche Gründe für die Abweichung: deutsche
Aufgaben, Token-Grenze 16k, Q4-Quantisierung, Backend.

Folgerung: Die v2-Aufgaben trennen die Spitze nicht mehr. Dafür ist v3 mit schwereren Bereichen da; die
Shortlist muss damit noch gemessen werden.

## Offen

- Werkstatt v2 für die Shortlist im Profil `voll` auf Vulkan messen; die übrigen Bereiche bleiben gültig.
- Für einen aussagekräftigen Abgleich mehr Modelle messen, die auch öffentlich bewertet sind (z. B. Qwen3.8-27B).
- Parcours-Läufe fehlen noch; das Tempo beruht bisher nur auf tok/s der Aufgaben.
