# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Dauerlauf: abfragen, auswerten, melden."""
import json
import logging
import logging.handlers
import os
import signal
import sys
import time

from . import client as api
from .config import load, load_strict, mtime, read_json, write_json
from .engine import Engine
from .presence import Presence
from .publisher import Publisher, broker
from .telegram import Telegram, alarm_text, fault_text, TEXTS as TELEGRAM_TEXTS

POLL = 10
HEARTBEAT = 60
OFFLINE_AFTER = 60
RETRIGGER_PAUSE = 1.0
SESSION_RETRY = 5 * 60
CLOCK_JUMP = 30
FAULT_AFTER = 5 * 60  # dazu die Minute bis "nicht verbunden", zusammen sechs
FAULT_RETRY = 5 * 60
KIND_NAMES = {
    "de": ["Kein Einsatz", "Sonstiger Einsatz", "Brandeinsatz", "Technischer Einsatz", "Schadstoffeinsatz", "Probealarm"],
    "en": ["No alarm", "Other alarm", "Fire", "Technical rescue", "Hazardous material", "Drill"],
}
log = logging.getLogger("einsatzalarm")


class Service:
    def __init__(self, paths, publisher, fetch=api.fetch, now=time.time, sleep=time.sleep, mono=None, broker_settings=None, telegram=None):
        self.paths, self.publisher, self.fetch, self.now, self.sleep = paths, publisher, fetch, now, sleep
        self.mono = mono or (time.monotonic if now is time.time else now)
        self.clock = None
        self.broker_settings = broker_settings
        self.telegram = telegram or Telegram(paths)
        self.general_mark = mtime(paths.general)
        self.restart = False
        state = read_json(paths.state, {}) or {}
        config = load_strict(paths)
        self.config_broken = config is None
        self.config = load(paths) if config is None else config
        self.engine = Engine(self.config, state)
        self.presence = Presence(paths.finder, state.get("heard"))
        self.stale = []
        self.home = {}
        self._watch()
        self.known_persons = list(state.get("persons") or [])
        self.fault_told = bool(state.get("fault_told"))
        self.fault_since = self.fault_next = None
        self.telegram_last = ""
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

    def _now(self):
        """Aktuelle Zeit. Wurde die Uhr gestellt, rücken alle gemerkten Zeitpunkte mit."""
        now, mono = self.now(), self.mono()
        if self.clock:
            jump = (now - self.clock[0]) - (mono - self.clock[1])
            if abs(jump) > CLOCK_JUMP:
                log.info("Uhr wurde um %d Sekunden gestellt", jump)
                self.next_poll += jump
                self.next_beat += jump
                self.last_ok += jump if self.last_ok else 0
                self.engine.shift(jump)
                self.presence.shift(jump)
        self.clock = (now, mono)
        return now

    def _broker_changed(self):
        mark = mtime(self.paths.general)
        if self.broker_settings is None or mark == self.general_mark:
            return
        self.general_mark = mark
        general = read_json(self.paths.general)
        # Eine halb geschriebene Datei ist keine Änderung.
        if isinstance(general, dict) and general.get("Mqtt") and broker(self.paths.general) != self.broker_settings:
            log.info("Einstellungen des MQTT-Brokers geaendert, Dienst startet neu")
            self.restart, self.running = True, False

    def _reload(self):
        mark = mtime(self.paths.config)
        if mark != self.config_mark:
            self.config_mark = mark
            config = load_strict(self.paths)
            self.config_broken = config is None
            if config is None:
                # Lieber mit den alten Einstellungen weiter alarmieren als mit leeren gar nicht.
                log.error("Einstellungen sind beschaedigt, die bisherigen gelten weiter")
                return
            self.config = self.engine.config = config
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
            if self.error != "SESSION_ENDED":
                log.error("Sitzung beendet, bitte im Plugin neu anmelden")
            self.error = "SESSION_ENDED"
            # Meist hilft nur neu anmelden. War es eine Störung beim Server, geht es so von selbst weiter.
            self.next_poll = now + SESSION_RETRY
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
        if self.config_broken:
            return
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
        return (bool(self.session) and self.error != "SESSION_ENDED" and not self.config_broken
                and now - self.last_ok < OFFLINE_AFTER)

    def _fault(self, now):
        """Warum gerade keine Alarme ankommen, sonst leer. Ohne Anmeldung ist das Plugin nur nicht eingerichtet."""
        if self.config_broken:
            return "CONFIG"
        if not self.session:
            return ""
        if not self.online(now):
            return self.error or "API"
        return "" if self.publisher.connected else "MQTT"

    def _tell(self, now):
        """Telegram, immer erst nach Loxone."""
        while self.telegram.results:
            purpose, ok = self.telegram.results.popleft()
            self.telegram_last = "OK" if ok else "FAILED"
            if not ok:
                log.warning("Telegram-Nachricht nicht zugestellt")
            if purpose == "fault":
                self.fault_told = self.fault_told or ok
        news, self.engine.news = self.engine.news, []
        settings = self.config["telegram"]
        if not settings["active"]:
            self.fault_since, self.fault_told = None, False
            return
        for item in news:
            self.telegram.send("alarm", alarm_text(item, self.config, KIND_NAMES[self.language], self.engine.department, self.language))
        # Nicht die Uhrzeit, die kann gestellt werden.
        mono, reason = self.mono(), self._fault(now) if settings["faults"] else ""
        if not reason:
            if self.fault_told and self.online(now) and self.publisher.connected:
                self.telegram.send("over", TELEGRAM_TEXTS[self.language]["over"])
                self.fault_told = False
            self.fault_since = None
            return
        if self.fault_since is None:
            self.fault_since = mono
            self.fault_next = mono + FAULT_AFTER
        if not self.fault_told and mono >= self.fault_next:
            # Ohne Internet kommt auch die Meldung nicht hinaus, darum später noch einmal.
            self.fault_next = mono + FAULT_RETRY
            self.telegram.send("fault", fault_text(reason, self.language))

    def tick(self):
        now = self._now()
        self._broker_changed()
        self._reload()
        self.home = self.presence.states(self.config, now)
        if self.presence.stale != self.stale:
            self.stale = self.presence.stale
            if self.stale:
                log.warning("Seit 24 Stunden kein neuer Anwesenheitswert, Personen: %d. Alarme werden gemeldet", len(self.stale))
        fired = self._drill(now) | self._poll(now)
        now = self._now()
        self.engine.expire(now)
        self._persons()
        self.publisher.sync()
        self._publish(fired)
        self.publisher.set("status/verbunden", "1" if self.online(now) else "0")
        if now >= self.next_beat and self.publisher.connected:
            self.next_beat = now + HEARTBEAT
            self.beat = self.beat % 1000 + 1
            self.publisher.pulse("status/lebenszeichen", str(self.beat))
        try:
            self._tell(now)
        except Exception as error:  # Telegram ist nur eine Zugabe und darf nichts anderes aufhalten
            log.error("Telegram: %s", type(error).__name__)
        self._save(now)

    def _save(self, now):
        current = self.engine.current()
        write_json(self.paths.status, {
            "updated": now, "online": self.online(now), "error": "CONFIG" if self.config_broken else self.error, "last_ok": self.last_ok,
            "mqtt": self.publisher.connected, "department": self.engine.department,
            "current": current, "away": self.engine.current_away(), "home": self.home, "stale": self.stale,
            "telegram": self.telegram_last, "radio": bool(self.engine.radio_until), "last": self.engine.last, "values": dict(self.publisher.values, **{"status/lebenszeichen": str(self.beat)})})
        # Zuletzt, denn das kann bei voller Speicherkarte fehlschlagen.
        state = dict(self.engine.state(), persons=self.known_persons, heard=self.presence.saved(), fault_told=self.fault_told)
        text = json.dumps(state, sort_keys=True)
        if text != self.saved:
            write_json(self.paths.state, state)
            self.saved = text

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
    settings = broker(paths.general)
    service = Service(paths, Publisher(settings, ca_file), broker_settings=settings)

    def stop(*_):
        service.running = service.restart = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("Dienst gestartet")
    try:
        service.run()
    finally:
        service.publisher.close()
        log.info("Dienst beendet")
    if service.restart:
        os.execvp("python3", ["python3"] + sys.argv)  # gleicher Aufruf, damit service.sh ihn wieder findet
