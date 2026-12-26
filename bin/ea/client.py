# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Zugriff auf die Dashboard-Schnittstelle: anmelden und lesen, sonst nichts.

Fehlertexte enthalten absichtlich nie die Adresse, denn darin steht die Sitzung."""
import json
import os
import socket
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.parse import quote

BASE = "https://api.blaulichtsms.net/blaulicht"
MAX_BYTES = 5 * 1024 * 1024


class ApiError(Exception):
    def __init__(self, code, retry_after=0):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class SessionEnded(ApiError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Kennwort und Sitzung nie an eine andere Adresse geben


def _base():
    # Nur für Tests, und nur auf den eigenen Rechner umlenkbar.
    test = os.environ.get("EA_TEST_API", "")
    return test if test.startswith("http://127.0.0.1:") else BASE


def _call(path, body=None):
    request = urllib.request.Request(_base() + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Accept": "application/json", "Content-Type": "application/json",
                                              "User-Agent": "LoxBerry-Einsatzalarm"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10) as answer:
            raw = answer.read(MAX_BYTES + 1)
            date = answer.headers.get("Date")
    except urllib.error.HTTPError as error:
        status = error.code
        retry = error.headers.get("Retry-After", "") if error.headers else ""
        error.close()
        if status == 401:
            raise SessionEnded("SESSION_ENDED") from None
        raise ApiError("HTTP_%d" % status, int(retry) if retry.isdigit() else 0) from None
    except (urllib.error.URLError, socket.timeout, OSError, HTTPException, ValueError):
        raise ApiError("NETWORK") from None
    if len(raw) > MAX_BYTES:
        raise ApiError("BAD_ANSWER")
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise ApiError("BAD_ANSWER") from None
    if not isinstance(data, dict):
        raise ApiError("BAD_ANSWER")
    data["serverTime"] = _seconds(date)
    return data


def _seconds(date):
    try:
        return parsedate_to_datetime(date).timestamp()
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def login(customer, username, password):
    try:
        data = _call("/api/alarm/v1/dashboard/login",
                     {"username": username, "password": password, "customerId": customer})
    except SessionEnded:
        raise ApiError("INVALID_CREDENTIALS") from None
    session = data.get("sessionId")
    if not data.get("success") or not isinstance(session, str) or not session:
        code = data.get("error")
        raise ApiError(code if code in ("INVALID_CREDENTIALS", "MISSING_INPUT_DATA", "MISSING_PASSWORD",
                                        "MISSING_CUSTOMERID", "MISSING_USERNAME") else "BAD_ANSWER")
    return session


def fetch(session):
    data = _call("/api/alarm/v1/dashboard/" + quote(session, safe=""))
    if not isinstance(data.get("alarms"), list):
        raise ApiError("BAD_ANSWER")
    return data
