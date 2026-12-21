# EngiPad-Prüfstein: Beispielaufgaben (Format)

Dieses Beispiel zeigt das Format für tools/ai_benchmark.py. Die eigenen
Aufgaben stehen in tasks.md daneben (nicht im Repository).

Jede Aufgabe beginnt mit `## Kennung Titel`. Danach der Aufgabentext, wie
ihn die KI bekommt. Unter `Ergebnisse:` je gesuchtem Wert eine Zeile:

    - R_a: Bedeutung = Sollwert als EngiPad-Wert (Toleranz %)
    - R_b: Bedeutung = Sollwert (Toleranz %, Betrag)

`Betrag`: das Vorzeichen zählt nicht. Werte in degC werden über die
Differenz verglichen. Die KI bekommt Namen und Bedeutungen, nie die
Sollwerte. Eine Zeile `Anmerkung: ...` unter den Ergebnissen ist nur für
Menschen.

## BSP-1 Biegebalken

Ein Einfeldträger der Länge 3 m mit Rechteckquerschnitt (Breite 80 mm, Höhe 160 mm) trägt in der Mitte eine Einzelkraft von 12 kN.

Bestimmen Sie das größte Biegemoment und die größte Biegespannung.

Ergebnisse:
- R_a: größtes Biegemoment = 9'kNm (1 %)
- R_b: größte Biegespannung = 26.367'MPa (1 %)

## BSP-2 Wasser erwärmen

2 kg Wasser werden bei 1 bar von 20 °C auf 80 °C erwärmt. Verwenden Sie die Stoffwerte aus CoolProp.

Welche Wärme ist nötig, und welche Temperatur hat das Wasser am Ende in Kelvin?

Ergebnisse:
- R_a: zugeführte Wärme = 502.1'kJ (1 %)
- R_b: Endtemperatur = 80'degC (1 %)

Anmerkung: R_b prüft den Vergleich über die Differenz (degC).
