# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Einstellungen: prüfen, laden, sicher schreiben."""
import copy
import json
import os
import re
import tempfile
import unicodedata

KIND_NONE, KIND_OTHER, KIND_FIRE, KIND_TECH, KIND_HAZMAT, KIND_DRILL = range(6)

DEFAULTS = {
    "persons": [],
    "reset_minutes": 60,
    "away_minutes": 10,
    "unlisted": False,  # Alarme ohne Empfängerliste melden
    "radio": {"active": False, "minutes": 10},
    "telegram": {"active": False, "details": False, "faults": True},
    "kinds": {
        "1": {"active": True, "words": []},
        "2": {"active": True, "words": ["B1", "B2", "B3", "B4", "Brand", "Rauch", "Feuer"]},
        "3": {"active": True, "words": ["T1", "T2", "T3", "Unfall", "Bergung", "Türöffnung"]},
        "4": {"active": True, "words": ["S1", "S2", "S3", "Gas", "Gasgeruch", "Gasaustritt", "Chemie", "Ölspur"]},
        "5": {"active": False, "words": ["Probealarm", "Probe", "Testalarm", "Test", "Übung", "Übungsalarm"]},
    },
}


class ConfigError(ValueError):
    """Fehler, dessen Text ein Schlüssel der Sprachdatei ist."""


def normalize_phone(value):
    """'+43 (0)664 5550123', '0043664...' und '0664...' ergeben '43664...'."""
    text = str(value or "").replace("(0)", "").strip()
    digits = re.sub(r"[^0-9]", "", text)
    if text.startswith("+"):
        return digits
    if digits.startswith("00"):
        return digits[2:]
    if digits.startswith("0"):
        return "43" + digits[1:]
    return digits


def slug(name):
    text = name.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:30] or "person"


# Diese Namen sind im MQTT-Baum schon belegt.
RESERVED = {"einsatz", "status"}


def _number(value, low, high, error):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ConfigError(error)
    if not low <= number <= high:
        raise ConfigError(error)
    return number


def _presence(value):
    """Woran man erkennt, ob die Person zu Hause ist. None: jeder Alarm zählt."""
    if not value:
        return None
    topic = value.get("topic") if isinstance(value, dict) else None
    path = value.get("path", []) if isinstance(value, dict) else None
    if not isinstance(topic, str) or not topic.strip() or len(topic) > 200 or re.search(r"[#+\x00-\x1f]", topic):
        raise ConfigError("ERR_PRESENCE")
    if not isinstance(path, list) or len(path) > 8 or not all(isinstance(x, str) and 0 < len(x) <= 100 for x in path):
        raise ConfigError("ERR_PRESENCE")
    return {"topic": topic.strip(), "path": path}


def validate(raw):
    """Gibt vollständige, geprüfte Einstellungen zurück oder wirft ConfigError."""
    if not isinstance(raw, dict):
        raise ConfigError("ERR_CONFIG")
    result = copy.deepcopy(DEFAULTS)
    result["reset_minutes"] = _number(raw.get("reset_minutes", 60), 5, 720, "ERR_RESET")

    result["away_minutes"] = _number(raw.get("away_minutes", 10), 0, 120, "ERR_AWAY")
    result["unlisted"] = bool(raw.get("unlisted", False))
    radio = raw.get("radio") if isinstance(raw.get("radio"), dict) else {}
    result["radio"] = {"active": bool(radio.get("active", False)),
                       "minutes": _number(radio.get("minutes", 10), 1, 720, "ERR_RADIO")}

    given = raw.get("telegram") if isinstance(raw.get("telegram"), dict) else {}
    result["telegram"] = {key: bool(given.get(key, value)) for key, value in DEFAULTS["telegram"].items()}

    persons = raw.get("persons", [])
    if not isinstance(persons, list) or len(persons) > 20:
        raise ConfigError("ERR_CONFIG")
    ids, phones = set(RESERVED), set()
    # Bestehende Kennungen zuerst reservieren, sie sind Eingänge in Loxone.
    kept = [p.get("id") for p in persons if isinstance(p, dict) and p.get("id")]
    if len(kept) != len(set(kept)):
        raise ConfigError("ERR_CONFIG")
    for person in persons:
        if not isinstance(person, dict):
            raise ConfigError("ERR_CONFIG")
        name = re.sub(r"\s+", " ", str(person.get("name") or "")).strip()
        phone = str(person.get("phone") or "").strip()
        number = normalize_phone(phone)
        if not name or len(name) > 40:
            raise ConfigError("ERR_NAME")
        if not 8 <= len(number) <= 15:
            raise ConfigError("ERR_PHONE")
        if number in phones:
            raise ConfigError("ERR_PHONE_TWICE")
        phones.add(number)
        pid = person.get("id")
        if pid:
            if not isinstance(pid, str) or not re.fullmatch(r"[a-z0-9_]{1,34}", pid) or pid in RESERVED:
                raise ConfigError("ERR_CONFIG")
        else:
            base = pid = slug(name)
            count = 2
            while pid in ids or pid in kept:
                pid = "%s_%d" % (base, count)
                count += 1
        ids.add(pid)
        result["persons"].append(
            {"id": pid, "name": name, "phone": "+" + number, "active": bool(person.get("active", True)),
             "presence": _presence(person.get("presence"))})

    kinds = raw.get("kinds", {})
    if not isinstance(kinds, dict):
        raise ConfigError("ERR_CONFIG")
    for key, target in result["kinds"].items():
        given = kinds.get(key)
        if not isinstance(given, dict):
            continue
        target["active"] = bool(given.get("active", target["active"]))
        words = given.get("words", target["words"])
        if not isinstance(words, list) or len(words) > 60:
            raise ConfigError("ERR_WORDS")
        clean = []
        for word in words:
            word = re.sub(r"\s+", " ", str(word)).strip()
            if len(word) > 40:
                raise ConfigError("ERR_WORDS")
            if len(word) >= 2 and word.casefold() not in [w.casefold() for w in clean]:
                clean.append(word)
        target["words"] = [] if key == "1" else clean
    return result


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Schreibt vollständig oder gar nicht, lesbar nur für den eigenen Benutzer."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=folder, prefix=".tmp_")  # mkstemp legt mit 0600 an
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def mtime(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


class Paths:
    """Alle Dateien des Plugins. Die Ordner gibt LoxBerry vor."""

    def __init__(self, config, data, log, run, system):
        self.config = os.path.join(config, "einsatzalarm.json")
        self.session = os.path.join(data, "session.json")
        self.state = os.path.join(data, "state.json")
        self.log = os.path.join(log, "einsatzalarm.log")
        self.status = os.path.join(run, "status.json")  # Arbeitsspeicher, schont die SD-Karte
        self.drill = os.path.join(run, "drill.json")
        self.finder = "/dev/shm/mqttfinder.json"  # vom LoxBerry: zuletzt gesehene MQTT-Werte
        self.general = os.path.join(system, "general.json")
        self.telegram = os.path.join(system, "telegram.json")
        self.gateway = os.path.join(system, "mqttgateway.json")

    @classmethod
    def from_env(cls, bindir):
        """bindir ist <LoxBerry>/bin/plugins/<Ordner>."""
        folder = os.path.basename(bindir)
        home = os.environ.get("LBHOMEDIR") or os.path.abspath(os.path.join(bindir, "..", "..", ".."))
        shm = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()
        run = os.environ.get("EA_RUN_DIR") or os.path.join(shm, "%s_%s" % (folder, getattr(os, "getuid", int)()))
        os.makedirs(run, mode=0o700, exist_ok=True)
        if hasattr(os, "getuid") and os.stat(run).st_uid != os.getuid():
            raise RuntimeError("Laufzeitordner gehoert einem anderen Benutzer")
        return cls(os.path.join(home, "config", "plugins", folder), os.path.join(home, "data", "plugins", folder),
                   os.path.join(home, "log", "plugins", folder), run, os.path.join(home, "config", "system"))


def load_strict(paths):
    """Wie load, gibt aber None zurück, wenn die Datei da und nicht brauchbar ist."""
    if not os.path.exists(paths.config):
        return copy.deepcopy(DEFAULTS)
    try:
        return validate(read_json(paths.config))
    except ConfigError:
        return None


def load(paths):
    raw = read_json(paths.config, {})
    try:
        return validate(raw)
    except ConfigError:
        return copy.deepcopy(DEFAULTS)
