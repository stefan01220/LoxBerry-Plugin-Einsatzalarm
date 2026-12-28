import collections
import json
import os
import sys
import tempfile
import time
import types
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "bin"), os.path.join(ROOT, "tests")]

from ea import client, commands, service as service_module, telegram, template  # noqa: E402
from ea.classify import classify  # noqa: E402
from ea.config import DEFAULTS, ConfigError, Paths, normalize_phone, read_json, validate, write_json  # noqa: E402
from ea.publisher import Publisher, broker  # noqa: E402
from ea.engine import parse_date  # noqa: E402
from fake_api import FakeApi, alarm  # noqa: E402

MAX = {"name": "Max", "phone": "0664 5550123"}
ANNA = {"name": "Anna", "phone": "+43 664 5550124"}


class FakePublisher:
    def __init__(self):
        self.values, self.connected, self.sent, self.pulses, self.removed = {}, True, [], [], []

    def sync(self):
        pass

    def set(self, name, value):
        if self.values.get(name) != value:
            self.values[name] = value
            self.sent.append((name, value))

    def watch(self, topics, receive):
        self.topics, self.receive = topics, receive

    def pulse(self, name, value):
        self.pulses.append(value)

    def remove(self, name):
        self.values.pop(name, None)
        self.removed.append(name)


class FakeTelegram:
    """Merkt sich die Nachrichten. ok legt fest, ob sie ankommen."""

    def __init__(self):
        self.sent, self.results, self.ok = [], collections.deque(), True

    def send(self, purpose, text):
        self.sent.append((purpose, text))
        self.results.append((purpose, self.ok))


class Texts(unittest.TestCase):
    def kind(self, text):
        return classify(text, DEFAULTS["kinds"])[0]

    def test_kinds(self):
        for text, kind in [
            ("B3 Wohnhausbrand", 2), ("wohnhausbrand", 2), ("T2 Verkehrsunfall Brandgasse 3", 3),
            ("Verkehrsunfall, Brandstraße 1", 3), ("S1 Gasgeruch", 4), ("Gas ausgetreten", 4),
            ("Tierrettung Schulgasse 3", 1), ("Tierrettung", 1), ("", 1), ("AB12 Kennzeichen", 1),
            ("TÜRÖFFNUNG", 3), ("Tueroeffnung", 3)]:
            self.assertEqual(self.kind(text), kind, text)

    def test_drill_only_as_word_at_start(self):
        for text in ("Probealarm", "  *** PROBEALARM ***", "Übung: Brand im Rüsthaus", "Uebung Brand", "Test"):
            self.assertEqual(self.kind(text), 5, text)
        for text in ("Brand in der Protestgasse", "Brand, keine Übung!", "Übungsplatz Brand", "Testarossa Brand"):
            self.assertEqual(self.kind(text), 2, text)

    def test_phone(self):
        for text in ("+43 (0)664 5550123", "0043 664/5550123", "0664 5550123", "+436645550123", "436645550123"):
            self.assertEqual(normalize_phone(text), "436645550123", text)
        self.assertEqual(normalize_phone("+49 171 5550123"), "491715550123")

    def test_date(self):
        self.assertEqual(parse_date("2016-01-01T17:30:21.345Z"), 1451669421)
        self.assertEqual(parse_date("2016-01-01T18:30:21+01:00"), 1451669421)
        self.assertIsNone(parse_date("gestern"))


class Settings(unittest.TestCase):
    def test_ids_stay_and_are_unique(self):
        first = validate({"persons": [{"name": "Jörg Groß", "phone": "06645550001"}]})
        self.assertEqual(first["persons"][0]["id"], "joerg_gross")
        first["persons"][0]["name"] = "Papa"
        first["persons"].insert(0, {"name": "Joerg Gross", "phone": "06645550002"})
        self.assertEqual([p["id"] for p in validate(first)["persons"]], ["joerg_gross_2", "joerg_gross"])

    def test_reserved_and_strange_names(self):
        result = validate({"persons": [{"name": "Status", "phone": "06645550001"}, {"name": "李", "phone": "06645550002"}]})
        self.assertEqual([p["id"] for p in result["persons"]], ["status_2", "person"])

    def test_errors(self):
        for raw, code in [({"persons": [{"name": "", "phone": "06645550001"}]}, "ERR_NAME"),
                          ({"persons": [{"name": "A", "phone": "12"}]}, "ERR_PHONE"),
                          ({"persons": [MAX, dict(ANNA, phone="+436645550123")]}, "ERR_PHONE_TWICE"),
                          ({"reset_minutes": 0}, "ERR_RESET"), ({"reset_minutes": "x"}, "ERR_RESET"),
                          ([], "ERR_CONFIG"), ({"persons": [dict(MAX, id="../x")]}, "ERR_CONFIG")]:
            with self.assertRaises(ConfigError) as caught:
                validate(raw)
            self.assertEqual(str(caught.exception), code)

    def test_broker(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "general.json")
            write_json(path, {"Mqtt": {"Brokerhost": "h", "Brokerport": "1", "Uselocalbroker": "0",
                                       "TlsExternalEnabled": "true", "TlsExternalValidatecert": "1"}})
            self.assertEqual((broker(path)["tls"], broker(path)["verify"]), (True, True))
            self.assertFalse(broker(os.path.join(folder, "fehlt"))["tls"])


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        folders = [os.path.join(self.temp.name, n) for n in ("config", "data", "log", "run", "system")]
        self.paths = Paths(*folders)
        self.paths.finder = os.path.join(self.temp.name, "finder.json")
        self.api = FakeApi()
        self.addCleanup(self.api.close)
        os.environ["EA_TEST_API"] = self.api.url
        self.addCleanup(os.environ.pop, "EA_TEST_API")
        self.time = time.time()
        self.jump = 0  # um so viel wurde die Uhr des LoxBerry gestellt
        self.api.clock = lambda: self.time - self.jump

    def call(self, name, **data):
        result = commands.run(name, data, self.paths)
        if name == "drill" and result["ok"] and not data.get("stop"):
            write_json(self.paths.drill, dict(read_json(self.paths.drill), t=self.time))  # Testuhr
        return result

    def login(self):
        result = self.call("login", customer="123456", username="smarthome", password="geheim")
        self.assertTrue(result["ok"], result)

    def ready(self, *persons, **more):
        self.assertTrue(self.call("save", config=dict(persons=list(persons or [MAX]), **more))["ok"])
        self.login()
        return self.start()

    def start(self):
        self.pub, self.tg = FakePublisher(), FakeTelegram()
        self.pauses = []

        def pause(seconds):
            self.pauses.append((seconds, dict(self.pub.values)))
        self.service = service_module.Service(self.paths, self.pub, now=lambda: self.time, sleep=pause,
                                              mono=lambda: self.time - self.jump, telegram=self.tg)
        self.service.tick()
        return self.service

    def step(self, seconds=10):
        self.time += seconds
        self.service.tick()

    def set_clock(self, seconds):
        self.time += seconds
        self.jump += seconds

    def value(self, name):
        return self.pub.values.get(name)


class Alarms(Base):
    def test_alarm_text_arrives_before_alarm_and_resets(self):
        self.ready(MAX, ANNA)
        self.assertEqual(self.value("max/alarm"), "0")
        self.api.alarms = [alarm("a", self.time)]
        self.pub.sent.clear()
        self.step()
        self.assertEqual(self.value("max/alarm"), "1")
        self.assertEqual(self.value("anna/alarm"), "0")
        self.assertEqual(self.value("einsatz/art"), "2")
        self.assertEqual(self.value("einsatz/adresse"), "Hauptstraße 12")
        self.assertEqual(self.value("einsatz/feuerwehr"), "FF Musterhausen")
        self.assertEqual(self.pub.sent[-1], ("max/alarm", "1"))
        self.step(59 * 60)
        self.assertEqual(self.value("max/alarm"), "1")
        self.step(70)
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/art"), self.value("einsatz/text")), ("0", "0", "-"))
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")

    def test_only_changes_are_sent(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.pub.sent.clear()
        for _ in range(5):
            self.step()
        self.assertEqual(self.pub.sent, [])

    def test_foreign_alarm_is_ignored_and_not_stored(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time, phones=("+436645559999",))]
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")
        self.assertEqual(self.value("einsatz/text"), "-")

    def test_old_alarm_at_start(self):
        self.api.alarms = [alarm("alt", self.time - 11 * 60)]
        self.ready()
        self.assertEqual(self.value("max/alarm"), "0")
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")

    def test_young_alarm_at_start(self):
        self.api.alarms = [alarm("neu", self.time - 9 * 60)]
        self.ready()
        self.assertEqual(self.value("max/alarm"), "1")

    def test_restart_keeps_alarm_without_new_trigger(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.time += 20 * 60
        self.start()
        self.assertEqual(self.value("max/alarm"), "1")
        self.assertEqual(self.pauses, [])
        self.step(41 * 60)
        self.assertEqual(self.value("max/alarm"), "0")
        self.start()
        self.assertEqual(self.value("max/alarm"), "0")

    def test_second_alarm_gives_new_edge(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.api.alarms.append(alarm("b", self.time + 10, text="T1 Unfall"))
        self.step()
        self.assertEqual([p[1]["max/alarm"] for p in self.pauses], ["0"])
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/art")), ("1", "3"))
        self.assertEqual(self.pub.sent[-1], ("max/alarm", "1"))

    def test_second_person_alerted_later(self):
        self.ready(MAX, ANNA)
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.api.alarms = [alarm("a", self.time - 10, phones=("+436645550123", "+436645550124"))]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("anna/alarm"), self.pauses), ("1", "1", []))

    def test_answer(self):
        self.ready()
        when = self.time
        for answer, value in (("pending", "0"), ("yes", "1"), ("no", "2"), ("uknown", "0")):
            self.api.alarms = [alarm("a", when, answer=answer)]
            self.step()
            self.assertEqual(self.value("max/antwort"), value)

    def test_drill_text_is_off_by_default(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time, text="Probealarm")]
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")

    def test_new_person_does_not_trigger_old_alarm(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time, phones=("+436645550124",))]
        self.step()
        self.time += 20 * 60
        self.call("save", config={"persons": [MAX, ANNA]})
        self.step()
        self.assertEqual(self.value("anna/alarm"), "0")

    def test_very_old_alarm_reappearing_while_running(self):
        self.ready()
        self.api.alarms = [alarm("uralt", self.time - 30 * 86400)]
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")

    def test_broken_alarm_does_not_block_others(self):
        self.ready()
        self.api.alarms = [None, {"alarmId": "x", "recipients": 5}, {}, alarm("a", self.time)]
        self.step()
        self.assertEqual(self.value("max/alarm"), "1")

    def test_alarm_without_address_and_long_text(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time, text="Brand\n" + "ä" * 500, address=None)]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/adresse")), ("1", "-"))
        self.assertEqual(len(self.value("einsatz/text")), 150)

    def test_removed_person_is_cleaned_even_after_restart(self):
        self.ready(MAX, ANNA)
        config = self.call("config")["config"]
        config["persons"].pop()
        self.call("save", config=config)
        self.start()
        self.assertEqual(self.pub.removed, ["anna/alarm", "anna/antwort", "anna/alarm_unterwegs"])


HOME = dict(MAX, presence={"topic": "UniFi/presence", "path": ["groups", "Max", "anyone"]})


class AtHome(Base):
    def home(self, state):
        self.pub.receive("UniFi/presence", json.dumps({"anyone": True, "groups": {"Max": {"anyone": state}}}))

    def alert(self, key="a"):
        self.api.alarms = [alarm(key, self.time)]
        self.step()
        return self.value("max/alarm"), self.value("max/alarm_unterwegs"), self.value("einsatz/art")

    def test_home_away_unknown(self):
        self.ready(HOME)
        self.assertEqual(self.pub.topics, ["UniFi/presence"])
        self.home(False)
        self.step()
        self.assertEqual(self.alert(), ("0", "1", "0"))
        self.home(True)  # kommt während des Einsatzes heim: das Haus bleibt ruhig
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")
        self.assertEqual(self.alert("b"), ("1", "1", "2"))

    def test_unknown_presence_alerts(self):
        self.ready(HOME)
        self.assertEqual(self.alert(), ("1", "0", "2"))
        self.pub.receive("UniFi/presence", "kaputt")
        self.step()
        self.assertEqual(self.alert("b")[0], "1")

    def test_short_dropout_counts_as_home(self):
        self.ready(HOME)
        self.home(True)
        self.step()
        self.home(False)
        self.step(9 * 60)
        self.assertEqual(self.alert()[0], "1")
        self.step(3700)
        self.assertEqual(self.alert("b"), ("0", "1", "0"))

    def test_last_state_from_finder_after_restart(self):
        write_json(self.paths.finder, {"incoming": {"UniFi/presence": {"p": '{"groups":{"Max":{"anyone":false}}}', "t": 1}}})
        self.ready(HOME)
        self.assertEqual(self.alert()[0], "0")

    def test_away_without_news_for_a_day_alerts(self):
        self.ready(HOME)
        self.home(False)
        self.step()
        self.step(23 * 3600)
        self.assertEqual(self.alert(), ("0", "1", "0"))
        self.step(3600)
        self.assertEqual(read_json(self.paths.status)["stale"], ["max"])
        self.assertEqual(self.alert("b")[0], "1")
        self.home(False)  # der Absender lebt wieder
        self.step(3700)
        self.assertEqual(read_json(self.paths.status)["stale"], [])
        self.assertEqual(self.alert("c"), ("0", "1", "0"))

    def test_regular_away_messages_keep_it_quiet(self):
        self.ready(HOME)
        for _ in range(60):
            self.home(False)
            self.step(3600)
        self.assertEqual(self.alert(), ("0", "1", "0"))

    def test_home_never_gets_stale(self):
        self.ready(HOME)
        self.home(True)
        self.step(72 * 3600)
        self.assertEqual((self.service.home, self.service.stale), ({"max": True}, []))

    def test_repeated_retained_value_is_no_news(self):
        text = '{"groups":{"Max":{"anyone":false}}}'
        self.ready(HOME)
        self.pub.receive("UniFi/presence", text)
        self.step()
        self.step(20 * 3600)
        self.pub.receive("UniFi/presence", text, True)  # neue Verbindung zum Broker
        self.step(5 * 3600)
        self.assertEqual(self.service.stale, ["max"])
        self.pub.receive("UniFi/presence", text.replace("}}}", "},\"n\":1}}"), True)  # in der Pause geändert
        self.step()
        self.assertEqual(self.service.stale, [])

    def test_age_survives_restart_and_clock_change(self):
        text = '{"groups":{"Max":{"anyone":false}}}'
        write_json(self.paths.finder, {"incoming": {"UniFi/presence": {"p": text}}})
        self.ready(HOME)
        self.step(20 * 3600)
        write_json(self.paths.finder, {"incoming": {"UniFi/presence": {"p": text.replace("false", "true")}}})  # hinkt nach
        self.start()
        self.pub.receive("UniFi/presence", text, True)
        self.step()
        self.assertEqual(self.service.stale, [])
        self.set_clock(48 * 3600)
        self.step()
        self.assertEqual(self.service.stale, [])
        self.step(5 * 3600)
        self.assertEqual(self.service.stale, ["max"])

    def test_state_file_is_not_written_for_every_message(self):
        self.time = self.time // 3600 * 3600 + 60
        self.ready(HOME)
        self.home(False)
        self.step()
        before = self.service.saved
        for _ in range(20):
            self.home(False)
            self.step()
        self.assertEqual(self.service.saved, before)

    def test_person_without_presence_is_unaffected(self):
        self.ready(HOME, ANNA)
        self.home(False)
        self.step()
        self.api.alarms = [alarm("a", self.time, phones=("+436645550123", "+436645550124"))]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("anna/alarm")), ("0", "1"))

    def test_drill_works_while_away(self):
        self.ready(HOME)
        self.home(False)
        self.step()
        self.call("drill", kind=2)
        self.step(1)
        self.assertEqual(self.value("max/alarm"), "1")

    def test_candidates(self):
        write_json(self.paths.finder, {"incoming": {
            "UniFi/presence": {"p": '{"anyone":true,"count":2,"groups":{"Max":{"anyone":true,"count":7}}}'},
            "UniFi/clients/Handy": {"p": '{"connected":false,"ip":"1.2.3.4"}'}, "ble/uhr/home": {"p": "1"},
            "shelly/power": {"p": "1"}, "einsatzalarm/x/home": {"p": "1"}, "kaputt": None}})
        found = [(c["topic"], c["path"], c["home"]) for c in self.call("presence")["candidates"]]
        self.assertEqual(found, [("UniFi/presence", ["groups", "Max", "anyone"], True), ("UniFi/presence", ["anyone"], True),
                                 ("UniFi/clients/Handy", ["connected"], False), ("ble/uhr/home", [], True)])

    def test_invalid_source(self):
        for source in ({"topic": "a/#"}, {"topic": ""}, "x", {"topic": "a", "path": "b"}):
            self.assertEqual(self.call("save", config={"persons": [dict(MAX, presence=source)]})["error"], "ERR_PRESENCE")


class Radio(Base):
    def test_radio_follows_alarm(self):
        self.ready(MAX, radio={"active": True, "minutes": 5})
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.assertEqual(self.value("einsatz/funk"), "1")
        self.start()
        self.assertEqual(self.value("einsatz/funk"), "1")
        self.step(301)
        self.assertEqual((self.value("einsatz/funk"), self.value("max/alarm")), ("0", "1"))

    def test_radio_off_by_default_when_away_and_after_stop(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.assertEqual(self.value("einsatz/funk"), "0")
        self.call("save", config={"persons": [HOME], "radio": {"active": True, "minutes": 5}})
        self.step()
        self.pub.receive("UniFi/presence", '{"groups":{"Max":{"anyone":false}}}')
        self.step()
        self.api.alarms = [alarm("b", self.time)]
        self.step()
        self.assertEqual(self.value("einsatz/funk"), "0")
        self.call("drill", kind=2)
        self.step(1)
        self.assertEqual(self.value("einsatz/funk"), "1")
        self.call("drill", stop=True)
        self.step(1)
        self.assertEqual(self.value("einsatz/funk"), "0")

    def test_by_hand(self):
        self.ready()
        for on, value in ((True, "1"), (False, "0")):
            self.call("radio", on=on)
            self.step(1)
            self.assertEqual((self.value("einsatz/funk"), self.value("max/alarm")), (value, "0"))


class Faults(Base):
    def test_outage(self):
        self.ready()
        self.assertEqual(self.value("status/verbunden"), "1")
        self.api.mode = "drop"
        self.step()
        self.assertEqual(self.value("status/verbunden"), "1")  # ein Aussetzer ist noch keine Störung
        self.step(60)
        self.assertEqual(self.value("status/verbunden"), "0")
        self.api.mode = "ok"
        self.api.alarms = [alarm("a", self.time - 15 * 60)]
        self.step()
        self.assertEqual((self.value("status/verbunden"), self.value("max/alarm")), ("1", "1"))

    def test_bad_answers_do_not_end_alarm(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        for mode in ("garbage", "redirect", "500", "403"):
            self.api.mode = mode
            self.step(70)
            self.assertEqual(self.value("max/alarm"), "1", mode)
            self.assertNotEqual(self.service.error, "", mode)
        self.assertNotIn("/umgeleitet", self.api.requests)

    def test_server_asks_to_slow_down(self):
        self.ready()
        self.api.mode = "429"
        self.step()
        count = len(self.api.requests)
        self.step(110)
        self.assertEqual(len(self.api.requests), count)
        self.step(20)
        self.assertEqual(len(self.api.requests), count + 1)

    def test_session_end_and_new_login(self):
        self.ready()
        self.api.session = "anderer"
        self.step()
        self.assertEqual((self.value("status/verbunden"), self.service.error), ("0", "SESSION_ENDED"))
        count = len(self.api.requests)
        self.step()
        self.assertEqual(len(self.api.requests), count)
        self.step(300)  # nur selten nachfragen
        self.assertEqual((len(self.api.requests), self.value("status/verbunden")), (count + 1, "0"))
        self.login()
        self.step()
        self.assertEqual(self.value("status/verbunden"), "1")

    def test_single_wrong_401_heals(self):
        self.ready()
        session, self.api.session = self.api.session, "Störung"
        self.step()
        self.api.session = session
        self.api.alarms = [alarm("a", self.time + 200)]
        self.step(310)
        self.assertEqual((self.value("status/verbunden"), self.value("max/alarm")), ("1", "1"))

    def test_clock_set_back(self):
        self.ready()
        self.step()
        self.set_clock(-3600)
        self.step(1)
        self.api.alarms = [alarm("a", self.api.clock())]
        self.step()
        self.assertEqual((self.value("status/verbunden"), self.value("max/alarm")), ("1", "1"))
        beats = len(self.pub.pulses)
        self.step(60)
        self.assertEqual(len(self.pub.pulses), beats + 1)

    def test_clock_set_forward_keeps_alarm(self):
        self.ready(radio={"active": True, "minutes": 10})
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.set_clock(7200)
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/funk")), ("1", "1"))
        self.step(3600)
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/funk")), ("0", "0"))

    def test_wrong_clock_of_the_loxberry(self):
        for wrong in (7200, -7200, 40 * 86400):
            with self.subTest(wrong):
                self.set_clock(wrong)
                self.api.alarms = [alarm("alt%d" % wrong, self.api.clock() - 3600)]
                self.ready()
                self.assertEqual(self.value("max/alarm"), "0")  # alter Alarm beim Start
                self.api.alarms = [alarm("neu%d" % wrong, self.api.clock())]
                self.step()
                self.assertEqual(self.value("max/alarm"), "1")
                self.service.engine.finish()
                self.step()
                self.set_clock(-self.jump)

    def test_short_duration_and_outage(self):
        self.ready(reset_minutes=5)
        self.api.alarms = [alarm("a", self.time + 1)]
        self.step(330)
        self.assertEqual(self.value("max/alarm"), "1")

    def test_damaged_settings_keep_alarming(self):
        self.ready()
        with open(self.paths.config, "w") as handle:
            handle.write("{kaputt")
        os.utime(self.paths.config, (1, 1))
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.assertEqual((self.value("status/verbunden"), self.value("max/alarm")), ("0", "1"))
        self.assertEqual(self.call("status")["status"]["error"], "CONFIG")
        self.start()  # nach einem Neustart sind sie weg, das darf nicht wie „alles gut“ aussehen
        self.assertEqual((self.value("status/verbunden"), self.pub.removed), ("0", []))
        self.call("save", config={"persons": [MAX]})
        self.step()
        self.assertEqual((self.value("status/verbunden"), self.service.error), ("1", ""))

    def test_full_card_does_not_stop_alarms(self):
        self.ready()
        write, service_module.write_json = service_module.write_json, self.full_card
        self.addCleanup(setattr, service_module, "write_json", write)
        self.api.alarms = [alarm("a", self.time)]
        with self.assertRaises(OSError):
            self.step()
        self.assertEqual(self.value("max/alarm"), "1")
        self.assertEqual(self.status_written, 1)

    status_written = 0

    def full_card(self, path, data):
        if path == self.paths.state:
            raise OSError("voll")
        self.status_written += 1

    def test_broker_settings_changed(self):
        def general(password):
            write_json(self.paths.general, {"Mqtt": {"Brokeruser": "u", "Brokerpass": password}})
            os.utime(self.paths.general, ns=(1, self.count))
            self.count += 1
        self.count = 1
        general("alt")
        self.ready()
        self.service.broker_settings = broker(self.paths.general)
        self.service.general_mark = 1
        general("alt")
        self.step()
        self.assertTrue(self.service.running)
        with open(self.paths.general, "w") as handle:
            handle.write("{halb")
        self.step()
        self.assertTrue(self.service.running)
        general("neu")
        self.step()
        self.assertEqual((self.service.running, self.service.restart), (False, True))

    def test_heartbeat_once_a_minute_also_without_session(self):
        self.start()
        for _ in range(12):
            self.step(10)
        self.assertEqual(self.pub.pulses, ["1", "2", "3"])
        self.assertEqual(self.value("status/verbunden"), "0")

    def test_nothing_private_in_log_and_files(self):
        with self.assertLogs("einsatzalarm", "INFO") as logs:
            self.ready()
            self.api.alarms = [alarm("a", self.time, phones=("+436645550123", "+436645559999"))]
            self.step()
            self.api.mode = "500"
            self.step()
            self.api.mode, self.api.session = "ok", "x"
            self.step(130)
        text = "\n".join(logs.output)
        stored = ""
        for path in (self.paths.state, self.paths.status):
            with open(path, encoding="utf-8") as handle:
                stored += handle.read()
        for secret in ("sitzung-", "geheim", "Geheim Name", "5559999"):
            self.assertNotIn(secret, text + stored)
        for private in ("5550123", "Wohnhausbrand", "Max"):
            self.assertNotIn(private, text)
        with open(self.paths.session, encoding="utf-8") as handle:
            self.assertNotIn("geheim", handle.read())
        if os.name == "posix":
            self.assertEqual(os.stat(self.paths.session).st_mode & 0o777, 0o600)

    def test_only_reading_paths_are_used(self):
        self.ready()
        self.step()
        self.assertTrue(all(p.startswith("/api/alarm/v1/dashboard/") for p in self.api.requests))


ON = {"active": True}


class Telegram(Base):
    def message(self):
        self.assertEqual(len(self.tg.sent), 1, self.tg.sent)
        return self.tg.sent.pop()

    def test_off_by_default(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.api.mode = "500"
        for _ in range(80):
            self.step()
        self.assertEqual((self.tg.sent, self.value("status/verbunden")), ([], "0"))

    def test_alarm_once_without_text_and_address(self):
        self.ready(MAX, ANNA, telegram=ON)
        self.assertEqual(self.tg.sent, [])
        self.api.alarms = [alarm("a", self.time, phones=("+436645550123", "+436645550124", "+436645559999"))]
        for _ in range(3):
            self.step()
        purpose, text = self.message()
        clock = time.strftime("%H:%M", time.localtime(self.service.engine.last["time"]))
        self.assertEqual((purpose, text), ("alarm", "🔥 Brandeinsatz für Max und Anna\nFF Musterhausen, " + clock))

    def test_details_only_when_wanted(self):
        self.ready(telegram=dict(ON, details=True))
        self.api.alarms = [alarm("a", self.time), alarm("b", self.time, text="", address=None)]
        self.step()
        self.assertIn("\nB3 Wohnhausbrand\nHauptstraße 12\n", self.tg.sent[0][1])
        self.assertEqual(self.tg.sent[1][1].count("\n"), 1, self.tg.sent[1])

    def test_loxone_first(self):
        self.ready(telegram=ON)
        seen, send = [], self.tg.send
        self.tg.send = lambda *a: (seen.append(self.value("max/alarm")), send(*a))
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.assertEqual(seen, ["1"])

    def test_error_does_not_stop_anything(self):
        self.ready(telegram=ON)

        def broken(*_):
            raise RuntimeError
        self.tg.send = broken
        self.api.alarms = [alarm("a", self.time)]
        with self.assertLogs("einsatzalarm", "ERROR"):
            self.step()
        self.assertEqual(self.value("max/alarm"), "1")
        self.assertIn("max", read_json(self.paths.status)["current"]["persons"])

    def test_also_when_nobody_is_home(self):
        write_json(self.paths.finder, {"incoming": {"max/da": {"p": "0"}}})
        self.ready(dict(MAX, presence={"topic": "max/da", "path": []}), telegram=ON, away_minutes=0)
        self.step()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("max/alarm_unterwegs")), ("0", "1"))
        self.assertIn("für Max\nNicht zu Hause: Max\n", self.message()[1])

    def test_kind_switched_off_old_alarm_and_restart(self):
        self.api.alarms = [alarm("alt", self.time - 3600)]
        self.ready(telegram=ON)
        self.api.alarms.append(alarm("p", self.time, text="Probealarm"))
        self.step()
        self.assertEqual(self.tg.sent, [])
        self.api.alarms.append(alarm("a", self.time))
        self.step()
        self.message()
        self.start()
        self.step()
        self.assertEqual(self.tg.sent, [])

    def test_switching_on_during_alarm_sends_nothing_old(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time)]
        self.step()
        self.call("save", config={"persons": [MAX], "telegram": ON})
        self.step()
        self.assertEqual(self.tg.sent, [])

    def test_drill(self):
        self.ready(telegram=ON)
        self.call("drill", kind=3, text="x")
        self.step(1)
        self.assertTrue(self.message()[1].startswith("🛠 Probealarm: Technischer Einsatz für Max\n"))
        self.call("drill", kind=5)
        self.step(1)
        self.assertTrue(self.message()[1].startswith("🔔 Probealarm für Max\n"))

    def test_fault_and_recovery_once(self):
        self.ready(telegram=ON)
        self.api.mode = "500"
        for _ in range(35):
            self.step()
        self.assertEqual(self.tg.sent, [])
        for _ in range(100):
            self.step()
        self.assertIn("nicht erreichbar", self.message()[1])
        self.start()  # Neustart mitten in der Störung
        for _ in range(100):
            self.step()
        self.assertEqual(self.tg.sent, [])
        self.api.mode = "ok"
        for _ in range(60):
            self.step()
        self.assertEqual(self.message()[0], "over")

    def test_short_fault_is_not_reported(self):
        self.ready(telegram=ON)
        for mode in ("500", "ok") * 3:
            self.api.mode = mode
            for _ in range(20 if mode == "500" else 40):
                self.step()
        self.assertEqual(self.tg.sent, [])

    def test_fault_that_never_arrived(self):
        self.ready(telegram=ON)
        self.api.mode, self.tg.ok = "drop", False
        for _ in range(100):
            self.step()
        self.assertEqual([p for p, _ in self.tg.sent], ["fault"] * 3)  # nach 6, 11 und 16 Minuten
        self.api.mode, self.tg.ok, self.tg.sent = "ok", True, []
        for _ in range(60):
            self.step()
        self.assertEqual(self.tg.sent, [])

    def test_reasons(self):
        self.ready(telegram=ON)
        self.api.session = "x"
        for _ in range(50):
            self.step()
        self.assertIn("neu anmelden", self.message()[1])
        self.login()
        self.step()
        self.assertEqual(self.message()[0], "over")
        self.pub.connected = False
        for _ in range(50):
            self.step()
        self.assertIn("MQTT", self.message()[1])

    def test_no_fault_without_login_or_when_unwanted(self):
        self.call("save", config={"persons": [MAX], "telegram": ON})
        self.start()
        for _ in range(60):
            self.step()
        self.assertEqual(self.tg.sent, [])
        self.ready(telegram=dict(ON, faults=False))
        self.api.mode = "500"
        for _ in range(60):
            self.step()
        self.assertEqual(self.tg.sent, [])

    def test_clock_change_is_no_fault(self):
        self.ready(telegram=ON)
        for jump in (7200, -7200):
            self.set_clock(jump)
            self.step()
            self.step()
        self.assertEqual(self.tg.sent, [])

    def test_state_and_sender(self):
        self.paths.general = os.path.join(self.temp.name, "lb", "config", "system", "general.json")
        self.paths.telegram = os.path.join(os.path.dirname(self.paths.general), "telegram.json")
        check = lambda: self.call("telegram")
        self.assertEqual(check()["state"], "OLD")
        path = telegram.provider(self.paths)
        self.assertTrue(path.replace(os.sep, "/").endswith("/lb/sbin/notifyproviders/telegram.pl"))
        write_json(path, {})
        self.assertEqual(check()["state"], "SETUP")
        good = {"ACTIVATE_TELEGRAM": 1, "BOT_TOKEN": "123:GEHEIM", "RECIPIENTS": [{"CHAT_ID": "5"}]}
        calls, pauses = [], []
        answers = [False, True, False, False, False, False]
        sender = telegram.Telegram(self.paths, lambda p, text: (calls.append(text), answers.pop(0))[1], pauses.append)
        sender._work("alarm", "nicht eingerichtet")
        self.assertEqual((calls, list(sender.results)), ([], [("alarm", False)]))
        for part, state in (({}, "OK"), ({"ACTIVATE_TELEGRAM": "true"}, "OK"), ({"ACTIVATE_TELEGRAM": 0}, "SETUP"),
                            ({"BOT_TOKEN": ""}, "SETUP"), ({"RECIPIENTS": []}, "SETUP"), ({"RECIPIENTS": [None]}, "SETUP")):
            write_json(self.paths.telegram, dict(good, **part))
            self.assertEqual(check()["state"], state, part)
            self.assertNotIn("GEHEIM", json.dumps(check()))
        write_json(self.paths.telegram, good)
        sender.results.clear()
        for purpose in ("alarm", "alarm", "fault"):
            sender._work(purpose, purpose)
        self.assertEqual(calls, ["alarm"] * 5 + ["fault"])
        self.assertEqual([r[1] for r in sender.results], [True, False, False])
        self.assertEqual(pauses, [telegram.PAUSE] * 3)
        self.assertFalse(telegram.run_provider(self.paths, "x"))  # Datei ist kein Programm


class Unlisted(Base):
    """Alarme, bei denen BlaulichtSMS keine Empfänger mitschickt."""

    def test_silent_by_default(self):
        self.ready(telegram=ON)
        self.api.alarms = [alarm("a", self.time, phones=())]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/text"), self.tg.sent), ("0", "-", []))

    def test_alerts_every_active_person_once(self):
        self.ready(MAX, ANNA, dict(MAX, name="Eva", phone="06645550125", active=False), unlisted=True)
        self.api.alarms = [alarm("a", self.time, phones=())]
        self.step()
        self.step()
        self.assertEqual([self.value(p + "/alarm") for p in ("max", "anna", "eva")], ["1", "1", "0"])
        self.assertEqual((self.value("einsatz/art"), self.value("max/antwort"), self.pauses), ("2", "0", []))

    def test_missing_and_empty_list_are_the_same(self):
        for recipients in (None, "fehlt"):
            with self.subTest(recipients):
                self.ready(unlisted=True)
                entry = dict(alarm(str(recipients), self.time), recipients=recipients)
                if recipients == "fehlt":
                    del entry["recipients"]
                self.api.alarms = [entry]
                self.step()
                self.assertEqual(self.value("max/alarm"), "1")
                self.call("drill", stop=True)
                self.step()

    def test_alarm_for_others_stays_silent(self):
        self.ready(unlisted=True)
        self.api.alarms = [alarm("a", self.time, phones=("+436645559999",))]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("einsatz/text")), ("0", "-"))

    def test_list_that_comes_later_does_not_trigger_again(self):
        self.ready(unlisted=True)
        when = self.time
        self.api.alarms = [alarm("a", when, phones=())]
        self.step()
        self.api.alarms = [alarm("a", when, answer="yes")]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("max/antwort"), self.pauses), ("1", "1", []))

    def test_answer_stays_when_the_list_disappears(self):
        self.ready(unlisted=True)
        when = self.time
        self.api.alarms = [alarm("a", when, answer="yes")]
        self.step()
        self.api.alarms = [alarm("a", when, phones=())]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("max/antwort"), self.pauses), ("1", "1", []))

    def test_switching_on_does_not_trigger_old_alarm(self):
        self.ready()
        self.api.alarms = [alarm("a", self.time, phones=())]
        self.step()
        self.time += 20 * 60
        self.call("save", config={"persons": [MAX], "unlisted": True})
        self.step()
        self.assertEqual(self.value("max/alarm"), "0")

    def test_away_and_drill_text_count_as_usual(self):
        write_json(self.paths.finder, {"incoming": {"max/da": {"p": "0"}}})
        self.ready(dict(MAX, presence={"topic": "max/da", "path": []}), unlisted=True, away_minutes=0)
        self.api.alarms = [alarm("p", self.time, phones=(), text="Probealarm")]
        self.step()
        self.assertEqual(self.value("max/alarm_unterwegs"), "0")
        self.api.alarms = [alarm("a", self.time, phones=())]
        self.step()
        self.assertEqual((self.value("max/alarm"), self.value("max/alarm_unterwegs")), ("0", "1"))

    def test_telegram_does_not_claim_a_person_was_alerted(self):
        self.ready(telegram=ON, unlisted=True)
        self.api.alarms = [alarm("a", self.time, phones=())]
        self.step()
        self.assertEqual([t.split("\n")[:2] for _, t in self.tg.sent], [["🔥 Brandeinsatz", "Ohne Empfängerliste"]])
        self.assertTrue(read_json(self.paths.status)["current"]["unlisted"])

    def test_setting_is_strictly_yes_or_no(self):
        self.assertIs(validate({})["unlisted"], False)
        self.assertIs(validate({"unlisted": 1})["unlisted"], True)


class Commands(Base):
    def test_login_errors(self):
        call = lambda **k: self.call("login", **dict(dict(customer="123456", username="u", password="falsch"), **k))["error"]
        self.assertEqual(call(), "API_INVALID_CREDENTIALS")
        self.assertEqual(call(customer="abc"), "ERR_CUSTOMER")
        self.assertEqual(call(password=""), "ERR_LOGIN_EMPTY")
        self.api.mode = "500"
        self.assertEqual(call(), "API_HTTP")
        self.assertIsNone(read_json(self.paths.session))

    def test_drill_and_real_alarm(self):
        self.ready(MAX, ANNA)
        requests = len(self.api.requests)
        self.assertTrue(self.call("drill", kind=2, text="Test")["ok"])
        self.step(1)
        self.assertEqual((self.value("max/alarm"), self.value("anna/alarm"), self.value("einsatz/probe")), ("1", "1", "1"))
        self.assertEqual(len(self.api.requests), requests)
        self.api.alarms = [alarm("a", self.time, text="T1 Unfall")]
        self.step()
        self.assertEqual((self.value("einsatz/probe"), self.value("einsatz/art")), ("0", "3"))
        self.assertEqual(len(self.pauses), 1)
        self.call("drill", stop=True)
        self.step(1)
        self.assertEqual(self.value("max/alarm"), "0")

    def test_drill_ends_alone(self):
        self.ready()
        self.call("drill", kind=2)
        self.step(1)
        self.step(301)
        self.assertEqual(self.value("max/alarm"), "0")

    def test_drill_without_person(self):
        self.assertEqual(self.call("drill", kind=2)["error"], "ERR_NO_PERSON")
        self.assertEqual(self.call("drill", kind=9)["error"], "ERR_CONFIG")

    def test_unknown_command(self):
        self.assertFalse(self.call("rm")["ok"])

    def test_config_never_returns_session(self):
        self.login()
        result = self.call("config")
        self.assertTrue(result["logged_in"])
        self.assertNotIn("sitzung", json.dumps(result))

    def test_template(self):
        self.call("save", config={"persons": [{"name": 'Max "M" <&>', "phone": "06645550123"}]})
        result = self.call("loxone", lang="de")
        root = ET.fromstring(result["xml"].encode())
        self.assertEqual(root.get("Port"), "11883")
        first = root[0]
        self.assertEqual(first.get("Title"), 'Max "M" <&> Alarm')
        self.assertEqual(first.get("Check"), r"MQTT:\ieinsatzalarm/max_m/alarm=\i\v")
        self.assertEqual(result["inputs"][0]["name"], "einsatzalarm_max_m_alarm")

    def test_template_covers_every_value(self):
        self.ready()
        topics = {t[1] for t in template.inputs(self.service.config, "de")}
        sent = {"einsatzalarm/" + n for n in self.pub.values} | {"einsatzalarm/status/lebenszeichen"}
        self.assertEqual(topics, sent)

    def test_real_address_cannot_be_redirected(self):
        os.environ["EA_TEST_API"] = "http://127.0.0.1.example.org:80"
        self.assertEqual(client._base(), client.BASE)


class MqttClient(unittest.TestCase):
    def test_changes_and_resync(self):
        class Client:
            def __init__(self):
                self.out = []

            def __getattr__(self, name):
                return lambda *a, **k: self.out.append(a[:2]) if name == "publish" else None
        raw = Client()
        pub = Publisher({"host": "h", "port": 1, "user": "", "password": "", "tls": False}, client=raw)
        pub.set("a", "1")
        self.assertEqual(raw.out, [])
        pub._on_connect(raw, None, {}, 0)
        pub.sync()
        pub.set("a", "1")
        pub.sync()
        self.assertEqual(raw.out, [("einsatzalarm/a", "1")])

    def test_retained_flag_is_passed_on(self):
        got = []
        raw = types.SimpleNamespace(**{n: lambda *a, **k: None for n in (
            "will_set", "reconnect_delay_set", "connect_async", "loop_start", "subscribe")})
        pub = Publisher({"host": "h", "port": 1, "user": "", "password": "", "tls": False}, client=raw)
        pub.watch(["x"], lambda *a: got.append(a))
        for flag in (0, 1):
            pub._on_message(raw, None, types.SimpleNamespace(topic="x", payload=b"1", retain=flag))
        self.assertEqual(got, [("x", "1", False), ("x", "1", True)])


if __name__ == "__main__":
    unittest.main()
