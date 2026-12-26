# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Übergabe an den MQTT-Broker des LoxBerry. Das MQTT Gateway reicht an den Miniserver weiter."""
import threading
import time

from .config import read_json

PREFIX = "einsatzalarm/"


def enabled(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on", "enabled")


def broker(general_path):
    mqtt = (read_json(general_path, {}) or {}).get("Mqtt") or {}
    result = {"host": mqtt.get("Brokerhost") or "localhost", "port": int(mqtt.get("Brokerport") or 1883),
              "user": mqtt.get("Brokeruser") or "", "password": mqtt.get("Brokerpass") or "", "tls": False}
    # Der eingebaute Broker nimmt lokal immer auch unverschlüsselt an.
    if not enabled(mqtt.get("Uselocalbroker", "1")) and enabled(mqtt.get("TlsExternalEnabled", "0")):
        result.update(tls=True, verify=enabled(mqtt.get("TlsExternalValidatecert", "0")))
    return result


class Publisher:
    """Merkt sich alle Werte, sendet nur Änderungen und nach jeder neuen Verbindung alles einmal."""

    def __init__(self, settings, ca_file=None, client=None):
        self.values = {}
        self.connected = False
        self._resync = threading.Event()
        self._topics, self._receive = [], None
        if client is None:
            import paho.mqtt.client as mqtt
            if hasattr(mqtt, "CallbackAPIVersion"):
                client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
            else:
                client = mqtt.Client()
        self.client = client
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        if settings["user"]:
            client.username_pw_set(settings["user"], settings["password"])
        if settings["tls"]:
            import os
            import ssl
            use_ca = ca_file if ca_file and os.path.exists(ca_file) else None
            if settings["verify"]:
                client.tls_set(ca_certs=use_ca)
            else:
                client.tls_set(ca_certs=use_ca, cert_reqs=ssl.CERT_NONE)
                client.tls_insecure_set(True)
        # Stirbt der Dienst, meldet der Broker selbst die Störung.
        client.will_set(PREFIX + "status/verbunden", "0", qos=1, retain=True)
        client.reconnect_delay_set(1, 30)
        client.connect_async(settings["host"], settings["port"], keepalive=30)
        client.loop_start()

    def _on_connect(self, client, userdata, flags, rc, *rest):
        self.connected = rc == 0
        if rc == 0:
            for topic in self._topics:
                client.subscribe(topic, 1)
            self._resync.set()

    def _on_message(self, client, userdata, message):
        if self._receive:
            self._receive(message.topic, message.payload.decode("utf-8", "replace"), bool(message.retain))

    def watch(self, topics, receive):
        """Fremde Werte mitlesen, zum Beispiel die Anwesenheit."""
        self._receive = receive
        old, self._topics = self._topics, list(topics)
        if self.connected:
            for topic in set(old) - set(topics):
                self.client.unsubscribe(topic)
            for topic in set(topics) - set(old):
                self.client.subscribe(topic, 1)

    def _on_disconnect(self, *args):
        self.connected = False

    def sync(self):
        """Nach einer neuen Verbindung alle bekannten Werte erneut senden."""
        if self._resync.is_set():
            self._resync.clear()
            for name, value in self.values.items():
                self._send(name, value)

    def set(self, name, value):
        if self.values.get(name) != value:
            self.values[name] = value
            self._send(name, value)

    def pulse(self, name, value):
        """Lebenszeichen: nicht aufheben, sonst sähe ein alter Wert frisch aus."""
        if self.connected:
            self.client.publish(PREFIX + name, value, qos=0, retain=False)

    def remove(self, name):
        if self.values.pop(name, None) is not None and self.connected:
            self.client.publish(PREFIX + name, "", qos=1, retain=True)

    def _send(self, name, value):
        if self.connected:
            self.client.publish(PREFIX + name, value, qos=1, retain=True)

    def close(self):
        self.set("status/verbunden", "0")
        if self.connected:
            time.sleep(0.5)  # Der Hintergrundfaden braucht kurz zum Senden
        self.client.disconnect()
        self.client.loop_stop()
