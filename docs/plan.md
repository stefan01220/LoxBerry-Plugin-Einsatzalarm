# Einsatzalarm: Umsetzungsplan

Grundlage: Konzept vom 24.12.2026. Noch nicht veröffentlicht.

**Aufbau:** Die gesamte Logik liegt in Python (`bin/ea`). Die PHP-Seite reicht nur JSON an `einsatzalarm.py <befehl>` weiter. So ist fast alles ohne LoxBerry testbar.

## Feste Regeln
- Python ab 3.9, nur Standardbibliothek und `python3-paho-mqtt`.
- Nur die Dashboard-Schnittstelle: Anmelden und Lesen. Nie Alarm- oder Import-Schnittstelle.
- Kennwort nur über stdin, nie speichern. Sitzung in `session.json` mit Rechten 0600.
- Nie ins Protokoll: Sitzung, Adressen mit Sitzung, Namen, Nummern, Alarmtext.
- Abfrage alle 10 s. Alarme, die beim Start älter als 10 min sind, lösen nichts aus.
- Einsatzart: 0 keiner, 1 Sonstiger, 2 Brand, 3 Technisch, 4 Schadstoff, 5 Probealarm.

## Teile
| Datei | Aufgabe |
|---|---|
| `ea/config.py` | Einstellungen prüfen, laden, sicher schreiben, Nummern vergleichen |
| `ea/classify.py` | Einsatzart aus dem Text |
| `ea/engine.py` | Wer ist alarmiert, wann auslösen, wann zurücksetzen (ohne Netz und Uhr) |
| `ea/client.py` | Anmelden und Abfragen |
| `ea/publisher.py` | MQTT, nur Änderungen |
| `ea/service.py` | Dauerlauf |
| `ea/commands.py` | Befehle der Oberfläche |
| `ea/template.py` | Vorlage für Loxone Config |

## Leicht übersehene Fälle, jeder mit Test
1. „Schulgasse“ darf nicht als Gas gelten.
2. Zweiter Einsatz während eines laufenden Alarms: Wert kurz auf 0, dann wieder 1.
3. Text, Adresse und Art gehen vor dem Alarmwert hinaus.
4. Neue Person hinzugefügt: alter Einsatz löst nicht nachträglich aus.
5. Ein fehlerhafter Alarm in der Antwort darf die übrigen nicht verhindern.
