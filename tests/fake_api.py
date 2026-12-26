"""Nachgestellte Dashboard-Schnittstelle nach der öffentlichen Dokumentation. Alle Daten erfunden."""
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def alarm(key, when, text="B3 Wohnhausbrand", phones=("+436645550123",), answer="pending", address="Hauptstraße 12"):
    return {"alarmId": key, "alarmDate": iso(when), "endDate": None, "authorName": "Leitstelle", "alarmText": text,
            "alarmGroups": [], "needsAcknowledgement": True, "usersAlertedCount": len(phones), "audioUrl": None,
            "geolocation": {"address": address, "coordinates": {"lat": 46.6, "lon": 13.8}} if address else None,
            "recipients": [{"id": p, "name": "Geheim Name", "msisdn": p, "participation": answer,
                            "participationMessage": None, "functions": []} for p in phones]}


class FakeApi:
    def __init__(self, port=0):
        self.session, self.count, self.alarms = None, 0, []
        self.mode = "ok"  # ok, 500, 429, garbage, redirect, drop
        self.requests = []
        self.clock = time.time  # Uhr des Servers
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def date_time_string(self, timestamp=None):
                return super().date_time_string(outer.clock())

            def log_message(self, *args):
                pass

            def reply(self, code, body, headers=()):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def special(self):
                if outer.mode == "drop":
                    self.connection.close()
                elif outer.mode == "garbage":
                    self.reply(200, b"<html>Wartung</html>")
                elif outer.mode == "redirect":
                    self.reply(302, b"", [("Location", "/umgeleitet")])
                elif outer.mode in ("500", "429", "403"):
                    self.reply(int(outer.mode), b"", [("Retry-After", "120")])
                else:
                    return False
                return True

            def do_POST(self):
                outer.requests.append(self.path)
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.special():
                    return
                if self.path != "/api/alarm/v1/dashboard/login":
                    return self.reply(404, {})
                if body.get("password") != "geheim":
                    return self.reply(200, {"success": False, "sessionId": None, "error": "INVALID_CREDENTIALS"})
                outer.count += 1
                outer.session = "sitzung-%d" % outer.count  # nur eine Sitzung gleichzeitig
                self.reply(200, {"success": True, "sessionId": outer.session, "error": None})

            def do_GET(self):
                outer.requests.append(self.path)
                if self.special():
                    return
                if not outer.session or self.path != "/api/alarm/v1/dashboard/" + outer.session:
                    return self.reply(401, {})
                self.reply(200, {"customerId": "123456", "customerName": "FF Musterhausen", "username": "smarthome",
                                 "integrations": [], "alarms": outer.alarms, "infos": []})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
