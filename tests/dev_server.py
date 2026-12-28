"""Vorschau der Oberfläche ohne LoxBerry: python tests/dev_server.py [port]. Zugang: 123456 / smarthome / geheim"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from test_einsatzalarm import ROOT, FakeApi, FakePublisher, Paths, alarm, commands, service_module

api = FakeApi()
os.environ["EA_TEST_API"] = api.url
api.alarms = [alarm("alt", time.time() - 3 * 86400)]
folder = tempfile.mkdtemp()
paths = Paths(*[os.path.join(folder, n) for n in ("config", "data", "log", "run", "system")])
paths.finder = os.path.join(folder, "finder.json")
FINDER = {"UniFi/presence": {"p": '{"anyone":true,"groups":{"Max":{"anyone":true},"Anna":{"anyone":false}}}'}, "bluetooth/max/home": {"p": "1"}}
commands.write_json(paths.finder, {"incoming": FINDER})
commands.telegram_state = lambda paths: "SETUP" if "setup" in sys.argv else "OK"
threading.Thread(target=service_module.Service(paths, FakePublisher()).run, daemon=True).start()


class Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        name = url.path.strip("/")
        if name in ("app.js", "style.css"):
            with open(os.path.join(ROOT, "webfrontend", "htmlauth", name), "rb") as handle:
                return self.send(handle.read(), "text/javascript" if name == "app.js" else "text/css")
        if name == "alarm":
            api.alarms = [alarm("neu%d" % time.time(), time.time(), **({"phones": ()} if url.query == "ohne" else {}))]
            return self.send(b"ok", "text/plain")
        query = parse_qs(url.query)
        lang = "en" if "en" in query.get("lang", []) else "de"
        with open(os.path.join(ROOT, "templates", "lang", lang + ".json"), encoding="utf-8") as handle:
            data = json.dumps({"lang": lang, "log": "#", "texts": json.load(handle)}).replace("<", "\\u003c")
        self.send(('<!DOCTYPE html><html class="%s"><meta name="viewport" content="width=device-width"><link rel="stylesheet" href="style.css">'
                   '<body><div id="ea"></div><script type="application/json" id="ea-data">%s</script><script src="app.js"></script>'
                   % ("theme-glass" if "dark" in query else "", data)).encode(), "text/html")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        command = parse_qs(urlparse(self.path).query)["cmd"][0]
        self.send(json.dumps(commands.run(command, body, paths)).encode(), "application/json")


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8765), Page).serve_forever()
