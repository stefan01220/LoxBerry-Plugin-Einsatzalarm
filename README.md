# Einsatzalarm für BlaulichtSMS (LoxBerry-Plugin)

Wird Max von seiner Feuerwehr über BlaulichtSMS alarmiert, weiß es das Haus: Loxone bekommt Person, Einsatzart, Alarmtext und Adresse. Ob dann das Licht angeht, die Rollos hochfahren oder eine Durchsage kommt, legst du in Loxone fest.

> **Komfortfunktion, kein Ersatz für SMS, Pager oder Sirene.** Kein Produkt von BlaulichtSMS.

**Stand 0.4.0:** Entwicklungsversion. Geprüft mit einer nachgestellten BlaulichtSMS-Schnittstelle, noch nicht mit der echten.

## Voraussetzungen
- LoxBerry ab Version 3 mit eingerichtetem MQTT Gateway
- Ein **eigener Einsatzmonitor** nur für dieses Plugin. Ihn legt der Administrator der Feuerwehr auf start.blaulichtsms.net an. BlaulichtSMS erlaubt je Einsatzmonitor nur eine Anmeldung. Mit dem Zugang aus dem Feuerwehrhaus würde der Bildschirm dort abgemeldet.
- Die Zustimmung der Feuerwehr, denn die Alarme enthalten Daten anderer Mitglieder.

## Einrichten
1. **Zugang:** Kundennummer, Name und Kennwort des Einsatzmonitors eintragen und anmelden.
2. **Personen:** Handynummer eintragen, auf der die Alarm-SMS ankommt.
3. **Einsatzarten:** Stichwörter eurer Feuerwehr prüfen und mit einem eigenen Text ausprobieren.
4. **Anwesenheit (freiwillig):** Bei der Person auswählen, woran man erkennt, dass sie zu Hause ist. Dann löst ein Alarm nur aus, wenn sie da ist.
5. **Loxone:** Eingänge anlegen, dann einen Probealarm auslösen. Er geht nur an Loxone, nie an BlaulichtSMS.

## Automatische Updates
LoxBerry sucht selbst nach neuen Versionen. Ob sie gleich installiert oder nur gemeldet werden, stellst du in der Plugin-Verwaltung bei **Automatische Updates** ein. Anmeldung und Einstellungen bleiben erhalten.

Wer 0.1.0 installiert hat, muss diese Version einmal von Hand installieren. Danach geht es von selbst.

## Werte
Alle Namen beginnen mit `einsatzalarm/`. In Loxone wird `/` zu `_`.

| Name | Wert |
|---|---|
| `<person>/alarm` | 1 während eines Alarms, sonst 0 |
| `<person>/alarm_unterwegs` | 1, wenn die Person alarmiert wurde, aber nicht zu Hause war |
| `<person>/antwort` | 0 offen, 1 kommt, 2 kommt nicht |
| `einsatz/art` | 0 keiner, 1 Sonstiger, 2 Brand, 3 Technisch, 4 Schadstoff, 5 Probealarm |
| `einsatz/art_name`, `text`, `adresse`, `feuerwehr`, `zeit` | Texte, ohne Einsatz `-` |
| `einsatz/funk` | 1, solange der Funk laufen soll |
| `einsatz/probe` | 1 bei einem Probealarm |
| `status/verbunden` | 1, wenn Alarme empfangen werden können |
| `status/lebenszeichen` | ändert sich jede Minute |

Text und Adresse werden immer vor dem Alarm gesendet. Kommt während eines Alarms ein zweiter Einsatz, geht der Alarm für eine Sekunde auf 0 und wieder auf 1.

## Wichtig in Loxone
- **Störung melden:** Lass dich warnen, wenn das Lebenszeichen sechs Minuten ausbleibt oder `verbunden` auf 0 steht.
- **Garagentor:** Nie allein durch den Alarm öffnen, nur bei Anwesenheit oder nach einer Bestätigung.
- **MQTT Gateway 2:** Neuere LoxBerry geben nur Werte weiter, die im Gateway bei den Subscriptions eingetragen sind. Trage dort die Topics ein, die du brauchst.
- **MQTT Gateway begrenzen:** Leitet das Gateway sehr viele Werte weiter, kann der Miniserver den LoxBerry vorübergehend sperren (Fehler 429). Dann kommen auch Alarme nicht an. Gib im Gateway nur weiter, was du brauchst.

## Anwesenheit
Das Plugin misst nicht selbst, sondern liest einen beliebigen MQTT-Wert: WLAN aus dem UniFi-Presence-Plugin, einen Bluetooth-Wert, die Handy-Ortung oder einen Wert aus Loxone. Es schlägt passende Werte vor.

- **Zu Hause:** Der Alarm löst aus.
- **Unterwegs:** Das Haus bleibt still, auch wenn die Person während des Einsatzes heimkommt. Nur `alarm_unterwegs` geht auf 1.
- **Unbekannt:** Der Alarm löst aus. Im Zweifel wird gemeldet.
- **24 Stunden kein neuer Wert:** „Unterwegs“ gilt dann als unbekannt, und der Alarm löst aus. Die Anwesenheit könnte ausgefallen sein. Viele Plugins senden nur bei Änderungen, deshalb kann das auch auf Reisen eintreten. Schalte die Person dafür im Plugin aus.
- **Kurze Aussetzer:** Anfangs 10 Minuten lang gilt die Person noch als anwesend, weil Handys im Schlaf aus dem WLAN fallen.
- **Probealarm:** Er löst immer aus.

## Telegram
Unter „Telegram“ kannst du Einsätze zusätzlich aufs Handy melden lassen. Das Plugin nutzt den Bot und die Empfänger, die im LoxBerry unter Telegram eingerichtet sind, und hat keinen eigenen Zugang. Dafür muss der LoxBerry Telegram schon können.

- **Inhalt:** Einsatzart, Person, Feuerwehr und Uhrzeit. Alarmtext und Adresse nur, wenn du es einschaltest, denn sie gehen dann über die Server von Telegram.
- **Unterwegs:** Die Nachricht kommt auch, wenn niemand zu Hause ist und das Haus still bleibt.
- **Störungen:** Können sechs Minuten lang keine Alarme empfangen werden, kommt eine Nachricht, und eine zweite, sobald es wieder geht. Ist das Internet ausgefallen, kommt auch sie nicht an. Fällt der LoxBerry selbst aus, meldet das nur Loxone über das Lebenszeichen.

## Funk
Ist „Funk einschalten“ aktiv, geht `einsatz/funk` bei einem Alarm für die eingestellte Zeit auf 1. Den Ton spielt Loxone über den Audioserver ab, zum Beispiel von einem Line-Eingang. Das Plugin überträgt selbst keinen Ton.

## Verhalten
- Abfrage alle 10 Sekunden. Bittet der Server um eine Pause, hält sich das Plugin daran.
- Ohne passendes Stichwort kommt der Alarm als „Sonstiger Einsatz“.
- Bei manchen Alarmen schickt BlaulichtSMS keine Empfängerliste mit. Anfangs meldet das Plugin sie nicht. Unter „Personen“ kannst du „Trotzdem melden“ einschalten, dann gelten sie für alle eingeschalteten Personen.
- Probealarme zählen nur, wenn das Wort am Textanfang steht. Sie sind anfangs ausgeschaltet.
- Alarme, die beim Start älter als 10 Minuten sind, lösen nichts aus. Für das Alter zählt die Uhr von BlaulichtSMS, falls die des LoxBerry falsch geht.
- Lehnt BlaulichtSMS die Sitzung ab, steht `verbunden` auf 0. Das Plugin versucht es alle 5 Minuten weiter, meist musst du dich aber neu anmelden.

## Datenschutz
- Das Kennwort wird nur zum Anmelden benutzt und nicht gespeichert. Gespeichert wird die Sitzung, lesbar nur für den LoxBerry-Benutzer.
- Namen und Nummern anderer Alarmierter werden sofort verworfen. Das Protokoll enthält keine Namen, Nummern oder Alarmtexte.
- Das Plugin liest nur. Es kann keine Alarme auslösen.

## Copyright
© 2026 Stefan Regenfelder. Alle Rechte vorbehalten.

## Entwicklung
```
python tests/test_einsatzalarm.py
python tests/dev_server.py
```
