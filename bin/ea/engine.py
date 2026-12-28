# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Entscheidet, wer alarmiert ist. Ohne Netz und ohne eigene Uhr, damit alles prüfbar ist."""
import re
from datetime import datetime, timezone

from .classify import classify
from .config import KIND_DRILL, KIND_NONE, normalize_phone

START_MAX_AGE = 10 * 60
KEEP_HANDLED = 48 * 3600
DRILL_SECONDS = 5 * 60
CLOCK_TOLERANCE = 60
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
        self.radio_until = state.get("radio_until") or 0
        self.news = []  # neue Alarme, noch nicht per Telegram gemeldet

    def state(self):
        return {"handled": self.handled, "active": self.active, "last": self.last, "department": self.department,
                "radio_until": self.radio_until}

    def process(self, data, now, first, home=None):
        """Verarbeitet eine Antwort. Gibt (ausgelöste Personen, Zahl unlesbarer Alarme) zurück."""
        self.department = clean(data.get("customerName"), 60) or self.department
        fired, broken, present = set(), 0, set()
        # Geht die Uhr des LoxBerry falsch, zählt für das Alter eines Alarms die Uhr des Servers.
        server = data.get("serverTime")
        ahead = now - server if server and abs(now - server) > CLOCK_TOLERANCE else 0
        for alarm in data.get("alarms") or []:
            try:
                present.add(str(alarm["alarmId"]))
                fired |= self._one(alarm, now, first, home or {}, ahead)
            except (KeyError, TypeError, AttributeError, ValueError):
                broken += 1
        for key in list(self.handled):
            if key not in present and now - self.handled[key]["t"] > KEEP_HANDLED:
                del self.handled[key]
        if fired:
            self._radio_on(now)
        return fired, broken

    def _radio_on(self, now):
        if self.config["radio"]["active"]:
            self.radio_until = now + self.config["radio"]["minutes"] * 60

    def radio(self, on, now):
        """Funk von Hand ein- oder ausschalten, auch ohne Alarm."""
        self.radio_until = now + self.config["radio"]["minutes"] * 60 if on else 0

    def _one(self, alarm, now, first, home, ahead):
        key = str(alarm["alarmId"])
        numbers = {}
        for person in alarm.get("recipients") or []:
            if isinstance(person, dict) and person.get("msisdn"):
                numbers[normalize_phone(person["msisdn"])] = ANSWERS.get(person.get("participation"), 0)
        # Ohne Empfängerliste ist unbekannt, wer alarmiert wurde. Auf Wunsch zählt der Alarm dann für alle.
        unlisted = self.config["unlisted"] and not alarm.get("recipients")
        mine = {}
        for person in self.config["persons"]:
            number = normalize_phone(person["phone"])
            if person["active"] and (unlisted or number in numbers):
                mine[person["id"]] = numbers.get(number, 0)

        entry = next((a for a in self.active if a["id"] == key), None)
        if entry and not unlisted:
            for group in (entry["persons"], entry.get("away", {})):
                for pid in group:
                    group[pid] = mine.get(pid, group[pid])
        known = self.handled.get(key, {}).get("p", [])
        new = [pid for pid in mine if pid not in known]
        if not new:
            return set()

        when = parse_date(alarm.get("alarmDate"))
        when = now if when is None else min(when + ahead, now)
        text = clean(alarm.get("alarmText"), 150)
        location = alarm.get("geolocation")
        address = clean(location.get("address"), 100) if isinstance(location, dict) else ""
        kind, _ = classify(text, self.config["kinds"])
        # Erst wenn alles lesbar war, gilt der Alarm als erledigt.
        self.handled[key] = {"t": when, "p": known + new}
        limit = START_MAX_AGE if first else max(START_MAX_AGE, self.config["reset_minutes"] * 60)
        info = {"kind": kind, "text": text or EMPTY, "address": address or EMPTY, "time": when, "unlisted": unlisted}
        if not self.last or when >= self.last["time"]:
            self.last = info
        if now - when > limit or not self.config["kinds"][str(kind)]["active"]:
            return set()
        # Nur wer sicher weg ist, wird ausgenommen. Unbekannt zählt als zu Hause.
        away = [pid for pid in new if home.get(pid) is False]
        present = [pid for pid in new if pid not in away]
        if not entry:
            entry = dict(info, id=key, drill=False, persons={}, away={},
                         until=now + self.config["reset_minutes"] * 60)
            self.active.append(entry)
        entry["persons"].update({pid: mine[pid] for pid in present})
        entry.setdefault("away", {}).update({pid: mine[pid] for pid in away})
        self.news.append(dict(info, drill=False, persons=new, away=away))
        return set(present)

    def start_drill(self, kind, now, text, address=""):
        self.stop_drill()
        people = [p["id"] for p in self.config["persons"] if p["active"]]
        self.active.append({"id": "drill", "drill": True, "kind": kind, "text": clean(text, 150) or EMPTY,
                            "address": clean(address, 100) or EMPTY, "time": now,
                            "persons": {pid: 0 for pid in people}, "until": now + DRILL_SECONDS})
        self.news.append(dict(self.active[-1], persons=people, away=[]))
        self._radio_on(now)
        return set(people)

    def stop_drill(self):
        self.active = [a for a in self.active if not a["drill"]]

    def finish(self):
        """Laufende Alarme von Hand beenden."""
        self.active = []
        self.radio_until = 0

    def shift(self, seconds):
        """Die Uhr wurde gestellt: laufende Alarme sollen so lange dauern wie vorgesehen."""
        for alarm in self.active:
            alarm["until"] += seconds
        if self.radio_until:
            self.radio_until += seconds

    def expire(self, now):
        self.active = [a for a in self.active if a["until"] > now]
        if self.radio_until <= now:
            self.radio_until = 0

    def current_away(self):
        """Der neueste Alarm, bei dem jemand unterwegs war."""
        return max((a for a in self.active if a.get("away")), key=lambda a: a["time"], default=None)

    def current(self):
        """Der neueste Alarm mit jemandem im Haus, ein echter geht immer vor."""
        return max((a for a in self.active if a["persons"]), key=lambda a: (not a["drill"], a["time"]), default=None)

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
        result.append(("einsatz/funk", "1" if self.radio_until else "0"))
        for person in self.config["persons"]:
            away = any(person["active"] and person["id"] in a.get("away", {}) for a in self.active)
            result.append((person["id"] + "/alarm_unterwegs", "1" if away else "0"))
            entries = [a for a in self.active if person["active"] and person["id"] in a["persons"]]
            newest = max(entries, key=lambda a: (not a["drill"], a["time"]), default=None)
            result.append((person["id"] + "/antwort", str(newest["persons"][person["id"]]) if newest else "0"))
            result.append((person["id"] + "/alarm", "1" if newest else "0"))
        return result
