# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Meldungen über die Telegram-Einstellungen des LoxBerry. Der Bot-Token bleibt dort, das Plugin liest ihn nicht aus."""
import collections
import json
import os
import subprocess
import threading
import time

from .config import KIND_DRILL, read_json
from .engine import EMPTY

TRIES = 3
PAUSE = 15
TIMEOUT = 150  # der LoxBerry wartet je Empfänger bis zu zehn Sekunden
SIGNS = {1: "🚨", 2: "🔥", 3: "🛠", 4: "☣️", 5: "🔔"}
TEXTS = {
    "de": {"alarm": "%s für %s", "and": " und ", "away": "Nicht zu Hause: %s", "unlisted": "Ohne Empfängerliste", "drill": "Probealarm: %s",
           "fault": "⚠️ Einsatzalarm: Seit einigen Minuten können keine Alarme empfangen werden.",
           "SESSION_ENDED": "BlaulichtSMS hat die Anmeldung beendet. Bitte im Plugin neu anmelden.",
           "CONFIG": "Die Einstellungen des Plugins sind beschädigt.",
           "MQTT": "Der MQTT-Broker ist nicht erreichbar, Loxone bekommt keine Alarme.",
           "API": "BlaulichtSMS ist nicht erreichbar.",
           "over": "✅ Einsatzalarm: Alarme können wieder empfangen werden."},
    "en": {"alarm": "%s for %s", "and": " and ", "away": "Not at home: %s", "unlisted": "Without a list of recipients", "drill": "Drill: %s",
           "fault": "⚠️ Einsatzalarm: no alarms can be received for several minutes.",
           "SESSION_ENDED": "BlaulichtSMS has ended the session. Please log in again in the plugin.",
           "CONFIG": "The settings of the plugin are damaged.",
           "MQTT": "The MQTT broker cannot be reached, Loxone gets no alarms.",
           "API": "BlaulichtSMS cannot be reached.",
           "over": "✅ Einsatzalarm: alarms can be received again."},
}


def _on(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on", "enabled", "enable", "checked", "select", "selected")


def provider(paths):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(paths.general))), "sbin", "notifyproviders", "telegram.pl")


def state(paths):
    """OK, OLD (LoxBerry kann es noch nicht) oder SETUP (dort noch nicht eingerichtet)."""
    if not os.path.isfile(provider(paths)):
        return "OLD"
    settings = read_json(paths.telegram, {})
    if not isinstance(settings, dict) or not _on(settings.get("ACTIVATE_TELEGRAM")) or not settings.get("BOT_TOKEN"):
        return "SETUP"
    people = settings.get("RECIPIENTS")
    return "OK" if isinstance(people, list) and any(isinstance(p, dict) and p.get("CHAT_ID") for p in people) else "SETUP"


def _join(names, texts):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + texts["and"] + names[-1]


def alarm_text(item, config, kind_names, department, language):
    texts, names = TEXTS[language], {p["id"]: p["name"] for p in config["persons"]}
    title = kind_names[item["kind"]]
    if item["drill"] and item["kind"] != KIND_DRILL:
        title = texts["drill"] % title
    if item.get("unlisted"):
        lines = [SIGNS[item["kind"]] + " " + title, texts["unlisted"]]  # nicht behaupten, wer alarmiert wurde
    else:
        lines = [SIGNS[item["kind"]] + " " + texts["alarm"] % (title, _join([names.get(p, p) for p in item["persons"]], texts))]
    if config["telegram"]["details"]:
        lines += [t for t in (item["text"], item["address"]) if t != EMPTY]
    if item["away"]:
        lines.append(texts["away"] % _join([names.get(p, p) for p in item["away"]], texts))
    lines.append(", ".join(x for x in (department, time.strftime("%H:%M", time.localtime(item["time"]))) if x))
    return "\n".join(lines)


def fault_text(reason, language):
    texts = TEXTS[language]
    return texts["fault"] + "\n" + texts.get(reason, texts["API"])


def run_provider(paths, text):
    """True: mindestens ein Empfänger hat die Nachricht bekommen."""
    home = os.path.dirname(os.path.dirname(os.path.dirname(paths.general)))
    env = dict(os.environ, LBHOMEDIR=home, PERL5LIB=os.path.join(home, "libs", "perllib"))
    # Der LoxBerry entfernt alles, was wie ein HTML-Tag aussieht. Im Alarmtext soll nichts fehlen.
    message = {"SEVERITY": 6, "MESSAGE": text.replace("<", "‹").replace(">", "›")}
    try:
        done = subprocess.run([provider(paths), json.dumps(message)], env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=TIMEOUT)
        answer = json.loads(done.stdout.decode("utf-8"))
        return bool(answer.get("ok")) or any(r.get("ok") for r in answer.get("results") or [])
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return False


class Telegram:
    """Sendet im Hintergrund, damit ein langsames Telegram nie den Alarm in Loxone aufhält."""

    def __init__(self, paths, run=run_provider, sleep=time.sleep):
        self.paths, self.run, self.sleep = paths, run, sleep
        self.results = collections.deque()  # (Zweck, angekommen)
        self.lock = threading.Lock()

    def send(self, purpose, text):
        threading.Thread(target=self._work, args=(purpose, text), daemon=True).start()

    def _work(self, purpose, text):
        ok = False
        with self.lock:
            ready = state(self.paths) == "OK"
            for attempt in range((TRIES if purpose == "alarm" else 1) if ready else 0):
                if attempt:
                    self.sleep(PAUSE)
                ok = self.run(self.paths, text)
                if ok:
                    break
        self.results.append((purpose, ok))
