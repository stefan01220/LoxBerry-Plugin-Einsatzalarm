# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Befehle der Oberfläche. Eingabe und Ausgabe sind JSON, das Kennwort kommt nur über stdin."""
import os
import re
import time

from . import client as api
from . import template
from .presence import candidates
from .classify import classify
from .telegram import state as telegram_state
from .config import ConfigError, load, read_json, validate, write_json


def _config(paths, data):
    session = read_json(paths.session, {}) or {}
    return {"config": load(paths), "account": {k: session.get(k, "") for k in ("customer", "username")},
            "logged_in": bool(session.get("session"))}


def _status(paths, data):
    status = read_json(paths.status, {}) or {}
    status["running"] = time.time() - status.get("updated", 0) < 30
    status["now"] = time.time()
    return {"status": status}


def _save(paths, data):
    config = validate(data.get("config"))
    write_json(paths.config, config)
    return {"config": config}


def _classify(paths, data):
    kinds = validate({"kinds": data.get("kinds", {})})["kinds"]
    kind, word = classify(str(data.get("text", ""))[:500], kinds)
    return {"kind": kind, "word": word, "active": kinds[str(kind)]["active"]}


def _login(paths, data):
    customer, username, password = (str(data.get(k) or "") for k in ("customer", "username", "password"))
    customer, username = customer.strip(), username.strip()
    if not re.fullmatch(r"\d{3,12}", customer):
        raise ConfigError("ERR_CUSTOMER")
    if not username or not password:
        raise ConfigError("ERR_LOGIN_EMPTY")
    session = api.login(customer, username, password)
    write_json(paths.session, {"customer": customer, "username": username, "session": session})
    return {}


def _logout(paths, data):
    session = read_json(paths.session, {}) or {}
    session.pop("session", None)
    write_json(paths.session, session)
    return {}


def _drill(paths, data):
    if data.get("stop"):
        write_json(paths.drill, {"stop": True})
        return {}
    kind = data.get("kind")
    if kind not in (1, 2, 3, 4, 5):
        raise ConfigError("ERR_CONFIG")
    if not any(p["active"] for p in load(paths)["persons"]):
        raise ConfigError("ERR_NO_PERSON")
    write_json(paths.drill, {"t": time.time(), "kind": kind, "text": str(data.get("text", ""))[:200],
                             "address": str(data.get("address", ""))[:200]})
    return {}


def _radio(paths, data):
    write_json(paths.drill, {"radio": bool(data.get("on"))})
    return {}


def _presence(paths, data):
    return {"candidates": candidates(paths.finder)}


def _telegram(paths, data):
    return {"state": telegram_state(paths)}


def _loxone(paths, data):
    language = "en" if data.get("lang") == "en" else "de"
    config = load(paths)
    gateway = template.gateway(paths.gateway, paths.general)
    return {"gateway": gateway, "xml": template.build(config, language, gateway["port"]),
            "inputs": [{"title": t, "topic": n, "name": n.replace("/", "_"), "text": s}
                       for t, n, s in template.inputs(config, language)]}


COMMANDS = {"config": _config, "status": _status, "save": _save, "classify": _classify, "login": _login,
            "logout": _logout, "drill": _drill, "loxone": _loxone,
            "radio": _radio, "presence": _presence, "telegram": _telegram}


def run(name, data, paths):
    if name not in COMMANDS or not isinstance(data, dict):
        return {"ok": False, "error": "ERR_CONFIG"}
    try:
        return dict(COMMANDS[name](paths, data), ok=True)
    except ConfigError as error:
        return {"ok": False, "error": str(error)}
    except api.ApiError as error:
        return {"ok": False, "error": "API_" + ("HTTP" if error.code.startswith("HTTP_") else error.code)}
    except OSError:
        return {"ok": False, "error": "ERR_WRITE"}
