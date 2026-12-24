# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Eingänge für Loxone: Liste für die Oberfläche und Vorlage für Loxone Config."""
from xml.sax.saxutils import quoteattr

from .config import read_json
from .publisher import PREFIX

TEXTS = {
    "de": {"alarm": "%s Alarm", "antwort": "%s Antwort", "alarm_unterwegs": "%s Alarm unterwegs", "einsatz/funk": "Funk ein", "einsatz/art": "Einsatzart", "einsatz/probe": "Probealarm",
           "status/verbunden": "Verbunden", "status/lebenszeichen": "Lebenszeichen", "einsatz/art_name": "Name der Einsatzart",
           "einsatz/text": "Alarmtext", "einsatz/adresse": "Adresse", "einsatz/feuerwehr": "Feuerwehr", "einsatz/zeit": "Uhrzeit des Alarms"},
    "en": {"alarm": "%s alarm", "antwort": "%s reply", "alarm_unterwegs": "%s alarm while away", "einsatz/funk": "Radio on", "einsatz/art": "Kind of alarm", "einsatz/probe": "Drill",
           "status/verbunden": "Connected", "status/lebenszeichen": "Heartbeat", "einsatz/art_name": "Name of the kind",
           "einsatz/text": "Alarm text", "einsatz/adresse": "Address", "einsatz/feuerwehr": "Fire department", "einsatz/zeit": "Time of the alarm"},
}
NUMBERS = ("einsatz/art", "einsatz/funk", "einsatz/probe", "status/verbunden", "status/lebenszeichen")
STRINGS = ("einsatz/art_name", "einsatz/text", "einsatz/adresse", "einsatz/feuerwehr", "einsatz/zeit")


def inputs(config, language):
    """Alle Eingänge als (Titel, Topic, ist Text)."""
    texts = TEXTS[language]
    result = []
    for person in config["persons"]:
        for part in ("alarm", "alarm_unterwegs", "antwort"):
            result.append((texts[part] % person["name"], PREFIX + person["id"] + "/" + part, False))
    result += [(texts[name], PREFIX + name, False) for name in NUMBERS]
    result += [(texts[name], PREFIX + name, True) for name in STRINGS]
    return result


def gateway(path, general):
    main = (read_json(path, {}) or {}).get("Main") or {}
    port = str(main.get("udpport") or "11883")
    version = str(((read_json(general, {}) or {}).get("Mqtt") or {}).get("Gatewayversion") or "1")
    # Fassung 2 gibt nur weiter, was dort ausdrücklich abonniert ist.
    return {"version": version, "port": port if port.isdigit() else "11883",
            "udp": str(main.get("use_udp", "")).lower() in ("1", "true", "yes", "on", "enabled"),
            "http": str(main.get("use_http", "")).lower() in ("1", "true", "yes", "on", "enabled")}


def build(config, language, port):
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             '<VirtualInUdp Title="Einsatzalarm" Comment="LoxBerry MQTT Gateway" Address="" Port=%s>' % quoteattr(port)]
    for title, topic, is_text in inputs(config, language):
        if is_text:
            continue  # Text kann ein UDP-Eingang nicht aufnehmen
        digital = topic.endswith(("/alarm", "/alarm_unterwegs", "/funk", "/probe", "/verbunden"))
        top = "1" if digital else "1000"
        lines.append(
            '\t<VirtualInUdpCmd Title=%s Comment=%s Address="" Check=%s Signed="true" Analog="true" SourceValLow="0" '
            'DestValLow="0" SourceValHigh="%s" DestValHigh="%s" DefVal="0" MinVal="0" MaxVal="%s"/>'
            % (quoteattr(title), quoteattr(topic), quoteattr("MQTT:\\i" + topic + "=\\i\\v"), top, top, top))
    lines.append("</VirtualInUdp>")
    return "\r\n".join(lines) + "\r\n"
