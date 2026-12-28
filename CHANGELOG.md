# Änderungen

## 0.4.0
- Alarme ohne Empfängerliste lassen sich melden, auf Wunsch und anfangs ausgeschaltet. Sie gelten dann für alle eingeschalteten Personen

## 0.3.0
- Einsätze zusätzlich per Telegram melden, über die Telegram-Einstellungen des LoxBerry. Anfangs ausgeschaltet
- Alarmtext und Adresse gehen nur mit, wenn du es einschaltest
- Auch Störungen werden gemeldet: wenn sechs Minuten lang keine Alarme empfangen werden können, und wenn es wieder geht

## 0.2.3
- „Unterwegs“ gilt nach 24 Stunden ohne neuen Anwesenheitswert als unbekannt, der Alarm löst dann aus. So bleibt das Haus nicht still, wenn die Anwesenheit ausgefallen ist
- Bei längeren Reisen die Person im Plugin ausschalten

## 0.2.2
Alarme konnten in seltenen Fällen fehlen, obwohl das Plugin „verbunden“ meldete. Behoben:
- Die Uhr des LoxBerry geht falsch oder wird gestellt
- Die Einstellungen sind beschädigt: die bisherigen gelten weiter, und die Störung wird gemeldet
- Benutzer oder Kennwort des MQTT-Brokers ändern sich: der Dienst verbindet sich neu
- BlaulichtSMS lehnt die Sitzung nur vorübergehend ab: das Plugin versucht es alle 5 Minuten weiter
- Bei einer Alarmdauer unter 10 Minuten nach einem kurzen Ausfall des Internets

## 0.2.1
- Automatische Updates über LoxBerry
- Update von 0.1.0 behält Anmeldung und Einstellungen, statt ein zweites Plugin anzulegen

## 0.2.0 (nicht veröffentlicht)
- Auslösen nur bei Anwesenheit, je Person einstellbar
- Neuer Wert „Funk ein“
- Neue Oberfläche mit Flammen
- Hinweise für das MQTT Gateway 2

## 0.1.0 (nicht veröffentlicht)
- Erste Version
