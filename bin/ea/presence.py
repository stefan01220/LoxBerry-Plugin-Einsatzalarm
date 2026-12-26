# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Anwesenheit aus beliebigen MQTT-Werten: WLAN, Bluetooth, Handy-Ortung oder Loxone selbst."""
import json
import re

from .config import read_json

YES = {"1", "true", "yes", "on", "ja", "home", "zuhause", "present", "anwesend", "online", "connected"}
NO = {"0", "false", "no", "off", "nein", "away", "not_home", "absent", "abwesend", "offline", "disconnected", ""}
LIKELY = re.compile(r"presen|anwes|anyone|zuhause|home|connected|unifi|bluetooth|\bble\b|wlan|geofence|owntracks", re.I)


def truth(value):
    """True, False oder None, wenn der Wert nichts Eindeutiges sagt."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    text = str(value).strip().lower() if value is not None else None
    return True if text in YES else False if text in NO else None


def pick(payload, path):
    """Wert aus einer Nachricht holen, path ist die Liste der Felder in einem JSON-Text."""
    if not path:
        return truth(payload)
    try:
        value = json.loads(payload)
        for key in path:
            value = value[key]
    except (ValueError, KeyError, TypeError, IndexError):
        return None
    return None if isinstance(value, (dict, list)) else truth(value)


def _leaves(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _leaves(child, path + (str(key),))
    elif not isinstance(value, list):
        yield path, value


def candidates(finder_path):
    """Vorschläge aus dem MQTT Finder des LoxBerry, die wahrscheinlichsten zuerst."""
    found = []
    for topic, entry in ((read_json(finder_path, {}) or {}).get("incoming") or {}).items():
        payload = entry.get("p") if isinstance(entry, dict) else None
        if payload is None or topic.startswith("einsatzalarm/"):
            continue
        try:
            value = json.loads(payload)
        except (ValueError, TypeError):
            value = payload
        for path, leaf in _leaves(value):
            name = topic + "/" + "/".join(path)
            state = truth(leaf)
            simple = isinstance(leaf, bool) or str(leaf).strip().lower() in (YES | NO) - {""}
            if state is not None and simple and LIKELY.search(name):
                rank = (0 if re.search(r"group|person", name, re.I) else 1 if path and path[-1] == "anyone" else 2, name)
                found.append((rank, {"topic": topic, "path": list(path), "home": state}))
    return [item for _, item in sorted(found, key=lambda x: x[0])[:100]]


class Presence:
    def __init__(self, finder_path):
        self.finder_path = finder_path
        self.payloads = {}
        self.last_home = {}

    def topics(self, config):
        return sorted({p["presence"]["topic"] for p in config["persons"] if p["presence"]})

    def seed(self, config):
        """Viele Plugins senden nur bei Änderung. Den letzten Stand kennt der MQTT Finder."""
        known = (read_json(self.finder_path, {}) or {}).get("incoming") or {}
        for topic in self.topics(config):
            entry = known.get(topic)
            if topic not in self.payloads and isinstance(entry, dict) and isinstance(entry.get("p"), str):
                self.payloads[topic] = entry["p"]

    def receive(self, topic, payload):
        self.payloads[topic] = payload

    def shift(self, seconds):
        self.last_home = {key: value + seconds for key, value in self.last_home.items()}

    def states(self, config, now):
        """Je Person True, False oder None (unbekannt). Ein kurzer WLAN-Aussetzer zählt nicht als weg."""
        result = {}
        for person in config["persons"]:
            source = person["presence"]
            if not source:
                continue
            state = pick(self.payloads.get(source["topic"]), source["path"])
            key = (person["id"], source["topic"], tuple(source["path"]))
            if state:
                self.last_home[key] = now
            elif state is False and now - self.last_home.get(key, float("-inf")) < config["away_minutes"] * 60:
                state = True
            result[person["id"]] = state
        return result
