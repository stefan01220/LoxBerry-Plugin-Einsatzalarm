"""Entscheidet, wer alarmiert ist. Ohne Netz und ohne eigene Uhr, damit alles prüfbar ist."""
import re
from datetime import datetime, timezone

from .classify import classify
from .config import KIND_DRILL, KIND_NONE, normalize_phone

START_MAX_AGE = 10 * 60
KEEP_HANDLED = 48 * 3600
DRILL_SECONDS = 5 * 60
EMPTY = "-"  # Leerer Text würde den Wert im MQTT-Broker löschen
ANSWERS = {"yes": 1, "no": 2}


def parse_date(value):
    """UTC-Zeit der Schnittstelle in Sekunden, sonst None."""
    match = re.match(r"(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:?\d\d)?$", str(value or ""))
    if not match:
        return None
    zone = (match.group(3) or "Z").replace("Z", "+0000").replace(":", "")
    try:
        return datetime.strptime(match.group(1) + match.group(2) + zone, "%Y-%m-%d%H:%M:%S%z").timestamp()
    except ValueError:
        return None


def clean(text, limit):
    text = re.sub(r"[\x00-\x20\x7f]+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


class Engine:
    def __init__(self, config, state=None):
        self.config = config
        state = state if isinstance(state, dict) else {}
        self.handled = state.get("handled") if isinstance(state.get("handled"), dict) else {}
        self.active = [a for a in state.get("active", []) if isinstance(a, dict) and "until" in a]
        self.last = state.get("last") if isinstance(state.get("last"), dict) else None
        self.department = state.get("department") or ""

    def state(self):
        return {"handled": self.handled, "active": self.active, "last": self.last, "department": self.department}

    def process(self, data, now, first):
        """Verarbeitet eine Antwort. Gibt (ausgelöste Personen, Zahl unlesbarer Alarme) zurück."""
        self.department = clean(data.get("customerName"), 60) or self.department
        fired, broken, present = set(), 0, set()
        for alarm in data.get("alarms") or []:
            try:
                present.add(str(alarm["alarmId"]))
                fired |= self._one(alarm, now, first)
            except (KeyError, TypeError, AttributeError, ValueError):
                broken += 1
        for key in list(self.handled):
            if key not in present and now - self.handled[key]["t"] > KEEP_HANDLED:
                del self.handled[key]
        return fired, broken

    def _one(self, alarm, now, first):
        key = str(alarm["alarmId"])
        numbers = {}
        for person in alarm.get("recipients") or []:
            if isinstance(person, dict) and person.get("msisdn"):
                numbers[normalize_phone(person["msisdn"])] = ANSWERS.get(person.get("participation"), 0)
        mine = {}
        for person in self.config["persons"]:
            number = normalize_phone(person["phone"])
            if person["active"] and number in numbers:
                mine[person["id"]] = numbers[number]

        entry = next((a for a in self.active if a["id"] == key), None)
        if entry:
            for pid in entry["persons"]:
                if pid in mine:
                    entry["persons"][pid] = mine[pid]
        known = self.handled.get(key, {}).get("p", [])
        new = [pid for pid in mine if pid not in known]
        if not new:
            return set()

        when = parse_date(alarm.get("alarmDate"))
        when = now if when is None else min(when, now)
        text = clean(alarm.get("alarmText"), 150)
        location = alarm.get("geolocation")
        address = clean(location.get("address"), 100) if isinstance(location, dict) else ""
        kind, _ = classify(text, self.config["kinds"])
        # Erst wenn alles lesbar war, gilt der Alarm als erledigt.
        self.handled[key] = {"t": when, "p": known + new}
        limit = START_MAX_AGE if first else self.config["reset_minutes"] * 60
        info = {"kind": kind, "text": text or EMPTY, "address": address or EMPTY, "time": when}
        if not self.last or when >= self.last["time"]:
            self.last = info
        if now - when > limit or not self.config["kinds"][str(kind)]["active"]:
            return set()
        if entry:
            entry["persons"].update({pid: mine[pid] for pid in new})
        else:
            self.active.append(dict(info, id=key, drill=False, persons={pid: mine[pid] for pid in new},
                                    until=now + self.config["reset_minutes"] * 60))
        return set(new)

    def start_drill(self, kind, now, text, address=""):
        self.stop_drill()
        people = [p["id"] for p in self.config["persons"] if p["active"]]
        self.active.append({"id": "drill", "drill": True, "kind": kind, "text": clean(text, 150) or EMPTY,
                            "address": clean(address, 100) or EMPTY, "time": now,
                            "persons": {pid: 0 for pid in people}, "until": now + DRILL_SECONDS})
        return set(people)

    def stop_drill(self):
        self.active = [a for a in self.active if not a["drill"]]

    def finish(self):
        """Laufende Alarme von Hand beenden."""
        self.active = []

    def expire(self, now):
        self.active = [a for a in self.active if a["until"] > now]

    def current(self):
        """Der neueste Alarm, ein echter geht immer vor."""
        return max(self.active, key=lambda a: (not a["drill"], a["time"]), default=None)

    def values(self, names):
        """Werte in Sendereihenfolge: erst die Beschreibung, dann der Alarm selbst."""
        now = self.current()
        kind = now["kind"] if now else KIND_NONE
        result = [
            ("einsatz/art", str(kind)),
            ("einsatz/art_name", names[kind]),
            ("einsatz/text", now["text"] if now else EMPTY),
            ("einsatz/adresse", now["address"] if now else EMPTY),
            ("einsatz/feuerwehr", self.department or EMPTY),
            ("einsatz/zeit", datetime.fromtimestamp(now["time"]).strftime("%d.%m.%Y %H:%M") if now else EMPTY),
            ("einsatz/probe", "1" if now and (now["drill"] or kind == KIND_DRILL) else "0"),
        ]
        for person in self.config["persons"]:
            entries = [a for a in self.active if person["active"] and person["id"] in a["persons"]]
            newest = max(entries, key=lambda a: (not a["drill"], a["time"]), default=None)
            result.append((person["id"] + "/antwort", str(newest["persons"][person["id"]]) if newest else "0"))
            result.append((person["id"] + "/alarm", "1" if newest else "0"))
        return result
