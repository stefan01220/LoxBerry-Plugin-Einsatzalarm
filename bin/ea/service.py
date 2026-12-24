# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Dauerlauf: abfragen, auswerten, melden."""
import json
import logging
import logging.handlers
import os
import signal
import time

from . import client as api
from .config import load, mtime, read_json, write_json
from .engine import Engine
from .presence import Presence
from .publisher import Publisher, broker

POLL = 10
HEARTBEAT = 60
OFFLINE_AFTER = 60
RETRIGGER_PAUSE = 1.0
KIND_NAMES = {
    "de": ["Kein Einsatz", "Sonstiger Einsatz", "Brandeinsatz", "Technischer Einsatz", "Schadstoffeinsatz", "Probealarm"],
    "en": ["No alarm", "Other alarm", "Fire", "Technical rescue", "Hazardous material", "Drill"],
}
log = logging.getLogger("einsatzalarm")


class Service:
    def __init__(self, paths, publisher, fetch=api.fetch, now=time.time, sleep=time.sleep):
        self.paths, self.publisher, self.fetch, self.now, self.sleep = paths, publisher, fetch, now, sleep
        state = read_json(paths.state, {}) or {}
        self.config = load(paths)
        self.engine = Engine(self.config, state)
        self.presence = Presence(paths.finder)
        self.home = {}
        self._watch()
        self.known_persons = list(state.get("persons") or [])
        self.saved = None
        self.config_mark = mtime(paths.config)
        self.session_mark = mtime(paths.session)
        self.session = (read_json(paths.session, {}) or {}).get("session")
        self.first = True
        self.error = "" if self.session else "NO_SESSION"
        self.last_ok = 0
        self.next_poll = 0
        self.next_beat = 0
        self.beat = 0
        self.language = self._language()
        self.running = True

    def _watch(self):
        self.presence.seed(self.config)
        self.publisher.watch(self.presence.topics(self.config), self.presence.receive)

    def _language(self):
        base = (read_json(self.paths.general, {}) or {}).get("Base") or {}
        return "de" if str(base.get("Lang", "de")).lower().startswith("de") else "en"

    def _reload(self):
        mark = mtime(self.paths.config)
        if mark != self.config_mark:
            self.config_mark = mark
            self.config = self.engine.config = load(self.paths)
            self.language = self._language()
            self._watch()
            # Ein alter Einsatz soll nicht auslösen, nur weil jemand neu eingetragen wurde.
            self.first = True
            self.next_poll = 0
            log.info("Einstellungen neu gelesen")
        mark = mtime(self.paths.session)
        if mark != self.session_mark:
            self.session_mark = mark
            self.session = (read_json(self.paths.session, {}) or {}).get("session")
            self.error = "" if self.session else "NO_SESSION"
            self.first = True
            self.last_ok = 0
            self.next_poll = 0
            log.info("Anmeldung geaendert")

    def _drill(self, now):
        request = read_json(self.paths.drill)
        if not isinstance(request, dict):
            return set()
        os.unlink(self.paths.drill)
        if "radio" in request:
            self.engine.radio(bool(request["radio"]), now)
            log.info("Funk von Hand %s", "eingeschaltet" if request["radio"] else "ausgeschaltet")
            return set()
        if request.get("stop"):
            self.engine.finish()
            log.info("Alarm von Hand beendet")
            return set()
        if now - request.get("t", 0) > 30:
            return set()  # liegen gebliebene Anforderung
        log.info("Probealarm ausgeloest")
        return self.engine.start_drill(int(request["kind"]), now, request.get("text", ""), request.get("address", ""))

    def _poll(self, now):
        if not self.session or now < self.next_poll:
            return set()
        self.next_poll = now + POLL
        try:
            data = self.fetch(self.session)
        except api.SessionEnded:
            self.session = None
            self.error = "SESSION_ENDED"
            log.error("Sitzung beendet, bitte im Plugin neu anmelden")
            return set()
        except api.ApiError as error:
            if error.code != self.error:
                log.warning("Abfrage fehlgeschlagen: %s", error.code)
            self.error = error.code
            if error.code.startswith("HTTP_"):
                self.next_poll = now + min(300, max(60, error.retry_after))
            return set()
        if self.error:
            log.info("Abfrage funktioniert wieder")
        self.error = ""
        self.last_ok = now
        fired, broken = self.engine.process(data, now, self.first, self.home)
        self.first = False
        if broken:
            log.warning("%d Alarm(e) in der Antwort waren unlesbar", broken)
        if fired:
            log.info("Alarm ausgeloest, betroffene Personen: %d", len(fired))
        return fired

    def _publish(self, fired):
        values = self.engine.values(KIND_NAMES[self.language])
        send = self.publisher.set
        # Steht der Alarm schon auf 1, braucht Loxone für den neuen Einsatz eine neue Flanke.
        again = [pid for pid in fired if self.publisher.values.get(pid + "/alarm") == "1"]
        for pid in again:
            send(pid + "/alarm", "0")
        if again:
            self.sleep(RETRIGGER_PAUSE)
        for name, value in values:
            send(name, value)

    def _persons(self):
        current = [p["id"] for p in self.config["persons"]]
        if self.publisher.connected:
            for pid in self.known_persons:
                if pid not in current:
                    # Auch nach einem Neustart aufräumen, der Broker hebt die Werte auf.
                    for name in (pid + "/alarm", pid + "/antwort", pid + "/alarm_unterwegs"):
                        self.publisher.values.setdefault(name, "")
                        self.publisher.remove(name)
            self.known_persons = current
        else:
            self.known_persons += [pid for pid in current if pid not in self.known_persons]

    def online(self, now):
        return bool(self.session) and now - self.last_ok < OFFLINE_AFTER

    def tick(self):
        now = self.now()
        self._reload()
        self.home = self.presence.states(self.config, now)
        fired = self._drill(now) | self._poll(now)
        now = self.now()
        self.engine.expire(now)
        self._persons()
        self.publisher.sync()
        self._publish(fired)
        self.publisher.set("status/verbunden", "1" if self.online(now) else "0")
        if now >= self.next_beat and self.publisher.connected:
            self.next_beat = now + HEARTBEAT
            self.beat = self.beat % 1000 + 1
            self.publisher.pulse("status/lebenszeichen", str(self.beat))
        self._save(now)

    def _save(self, now):
        state = dict(self.engine.state(), persons=self.known_persons)
        text = json.dumps(state, sort_keys=True)
        if text != self.saved:
            write_json(self.paths.state, state)
            self.saved = text
        current = self.engine.current()
        write_json(self.paths.status, {
            "updated": now, "online": self.online(now), "error": self.error, "last_ok": self.last_ok,
            "mqtt": self.publisher.connected, "department": self.engine.department,
            "current": current, "away": self.engine.current_away(), "home": self.home,
            "radio": bool(self.engine.radio_until), "last": self.engine.last, "values": dict(self.publisher.values, **{"status/lebenszeichen": str(self.beat)})})

    def run(self):
        while self.running:
            started = time.monotonic()
            try:
                self.tick()
            except Exception as error:  # Der Dienst darf an einem einzelnen Fehler nicht sterben
                log.error("Unerwarteter Fehler: %s", type(error).__name__)
            self.sleep(max(0.1, 1 - (time.monotonic() - started)))


def setup_log(paths):
    os.makedirs(os.path.dirname(paths.log), exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(paths.log, maxBytes=200000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def single_instance(paths):
    """Zwei Dienste gleichzeitig würden sich gegenseitig überschreiben."""
    import fcntl
    handle = open(os.path.join(os.path.dirname(paths.status), "dienst.lock"), "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit(0)
    return handle


def main(paths):
    lock = single_instance(paths)  # noqa: F841, bleibt bis zum Ende offen
    setup_log(paths)
    ca_file = os.path.join(os.path.dirname(paths.general), "mqtt_external_ca.crt")
    service = Service(paths, Publisher(broker(paths.general), ca_file))

    def stop(*_):
        service.running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("Dienst gestartet")
    try:
        service.run()
    finally:
        service.publisher.close()
        log.info("Dienst beendet")
