#!/bin/bash
# Prüfung in einem Wegwerf-Container mit echtem LoxBerry-Code. $1 = LoxBerry-Quellen. Nicht auf einem echten LoxBerry starten.
set -eu
[ "${EA_CONTAINER:-}" = 1 ] || { echo "nur im Container"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"; P=einsatzalarm; L=/opt/loxberry
fail() { echo "FEHLER: $*"; cat $L/log/plugins/$P/*.log /tmp/php.log 2>/dev/null | tail -30; exit 1; }
useradd -m -d $L -s /bin/bash loxberry 2>/dev/null || true
mkdir -p $L; cp -r "$1"/. $L/
install_plugin() {
  mkdir -p $L/system/daemons/plugins
  for d in bin config templates; do rm -rf "$L/$d/plugins/$P"; mkdir -p "$L/$d/plugins/$P"; cp -r "$SRC/$d/." "$L/$d/plugins/$P/"; done
  rm -rf $L/webfrontend/htmlauth/plugins/$P $L/data/plugins/$P; mkdir -p $L/webfrontend/htmlauth/plugins/$P $L/data/plugins/$P $L/log/plugins/$P
  cp -r "$SRC/webfrontend/htmlauth/." $L/webfrontend/htmlauth/plugins/$P/
  cp "$SRC/daemon/daemon" $L/system/daemons/plugins/$P; cp "$SRC/cron/cron.05min" $L/system/cron/cron.05min/$P
  sed -i "s#REPLACELBPBINDIR#$L/bin/plugins/$P#g" $L/system/daemons/plugins/$P $L/system/cron/cron.05min/$P
  chown -R loxberry:loxberry $L
}
install_plugin
cp -n $L/config/system/general.json.default $L/config/system/general.json
python3 - <<PY
import json
p="$L/config/system/general.json";d=json.load(open(p));d["Mqtt"].update(Brokeruser="loxberry",Brokerpass="testkennwort");d["Base"]["Lang"]="de";json.dump(d,open(p,"w"))
PY
chown loxberry $L/config/system/general.json
printf '{"incoming":{"UniFi/presence":{"p":"{\\"groups\\":{\\"Joerg\\":{\\"anyone\\":true}}}","t":1}}}' > /dev/shm/mqttfinder.json; chmod 644 /dev/shm/mqttfinder.json
mosquitto_passwd -b -c /tmp/pw loxberry testkennwort; chmod 644 /tmp/pw
printf 'listener 1883\npassword_file /tmp/pw\n' > /tmp/m.conf; mosquitto -c /tmp/m.conf -d
echo "LBHOMEDIR=$L" >> /etc/environment
cat > /tmp/fake.py <<PY
import sys,time,os;sys.path.insert(0,"$SRC/tests")
from fake_api import FakeApi,alarm
a=FakeApi(9999)
while 1:
    if os.path.exists("/tmp/alarm") and not a.alarms:a.alarms=[alarm("x",time.time())]
    time.sleep(.2)
PY
python3 /tmp/fake.py & export EA_TEST_API=http://127.0.0.1:9999
for f in $(find $L/webfrontend/htmlauth/plugins/$P -name '*.php'); do php -l $f; done
bash $L/system/daemons/plugins/$P || true
D() { pgrep -u loxberry -fc "einsatzalarm.py daemon" || true; }
[ "$(D)" = 1 ] || fail "Dienst startet nicht als loxberry"
su loxberry -c "bash $L/system/cron/cron.05min/$P"; [ "$(D)" = 1 ] || fail "Dienst doppelt"
su loxberry -c "cd $L/webfrontend/htmlauth && LBHOMEDIR=$L EA_TEST_API=$EA_TEST_API php -d include_path=.:$L/libs/phplib -d display_errors=1 -S 127.0.0.1:8080 >/tmp/php.log 2>&1 &"
sleep 1; U=http://127.0.0.1:8080/plugins/$P
curl -s $U/index.php > /tmp/index.html; grep -q 'id="ea-data"' /tmp/index.html || fail "Seite"; grep -q 'Wer soll das Haus wecken' /tmp/index.html || fail "Texte"
grep -iE 'Fatal error|Warning:|Parse error|Deprecated:' /tmp/index.html | head -5 || true
grep -E 'Fatal error|Uncaught' /tmp/index.html && fail "PHP-Fehler"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST $U/api.php?cmd=config)" = 403 ] || fail "Schutz gegen fremde Seiten"
api() { curl -s -X POST -H 'X-Einsatzalarm: 1' -d "$2" "$U/api.php?cmd=$1"; }
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'X-Einsatzalarm: 1' "$U/api.php?cmd=daemon")" = 400 ] || fail "Befehlsliste"
api login '{"customer":"123456","username":"smarthome","password":"geheim"}' | grep -q '"ok": true' || fail "Anmeldung"
api save '{"config":{"persons":[{"name":"Jörg","phone":"0664 5550123","presence":{"topic":"UniFi/presence","path":["groups","Joerg","anyone"]}}],"away_minutes":0,"radio":{"active":true,"minutes":10}}}' | grep -q joerg || fail "Speichern"
[ "$(stat -c %a:%U $L/data/plugins/$P/session.json)" = 600:loxberry ] || fail "Rechte der Sitzung"
sub() { mosquitto_sub -u loxberry -P testkennwort -t "einsatzalarm/$1" -C 1 -W 5 || true; }
waitfor() { for _ in $(seq 1 40); do [ "$(sub "$1")" = "$2" ] && return 0; sleep .5; done; fail "$1 ist nicht $2"; }
waitfor status/verbunden 1; waitfor joerg/alarm 0
api presence '{}' | grep -q '"Joerg"' || fail "Vorschläge"; api status '{}' | grep -q '"joerg": true' || fail "Anwesenheit aus dem Finder"
W() { mosquitto_pub -u loxberry -P testkennwort -t UniFi/presence -m "{\"groups\":{\"Joerg\":{\"anyone\":$1}}}"; sleep 2; }
W false; api status '{}' | grep -q '"joerg": false' || fail "Abwesenheit über MQTT"
W true; api status '{}' | grep -q '"joerg": true' || fail "Anwesenheit über MQTT"
mosquitto_sub -v -u loxberry -P testkennwort -t 'einsatzalarm/#' -R > /tmp/seq & touch /tmp/alarm
waitfor joerg/alarm 1; waitfor einsatz/art 2; waitfor einsatz/funk 1; waitfor joerg/alarm_unterwegs 0; sleep 1; echo "Reihenfolge:"; cat /tmp/seq
[ "$(grep -v lebenszeichen /tmp/seq | tail -1)" = "einsatzalarm/joerg/alarm 1" ] || fail "Alarm kommt nicht zuletzt"
api status '{}' | grep -q '"running": true' || fail "Status"
pkill -9 -u loxberry -f "einsatzalarm.py daemon"; waitfor status/verbunden 0; echo "Absturz wird gemeldet"
su loxberry -c "bash $L/system/cron/cron.05min/$P"; waitfor status/verbunden 1; waitfor joerg/alarm 1; echo "Neustart durch Cron"
cp $L/data/plugins/$P/session.json /tmp/vorher
W=$(mktemp -d); cp -r "$SRC/." $W; chown -R loxberry $W
su loxberry -c "cd $W && bash preupgrade.sh t $P $P 0.1.0 $L $W" || fail "preupgrade"; [ "$(D)" = 0 ] || fail "Dienst läuft beim Update"
install_plugin; su loxberry -c "cd $W && bash postupgrade.sh t $P $P 0.1.0 $L $W" || fail "postupgrade"
(cd $W && bash postroot.sh t $P $P 0.1.0 $L $W)
cmp /tmp/vorher $L/data/plugins/$P/session.json || fail "Anmeldung nach Update verloren"
waitfor status/verbunden 1; waitfor joerg/alarm 1; echo "Update behält Anmeldung, Einstellungen und Alarm"
# Anwesenheit seit zwei Tagen ohne neuen Wert, der Broker wiederholt nur den aufgehobenen
PW=testkennwort; hold() { mosquitto_pub -u loxberry -P $PW -t UniFi/presence ${1:-} -m '{"groups":{"Joerg":{"anyone":false}}}'; sleep 2; }
hold -r; api status '{}' | grep -q '"stale": \[\]' || fail "frischer Wert gilt als alt"
pkill -u loxberry -f "einsatzalarm.py daemon"; sleep 2
python3 - <<PY
import json
p="$L/data/plugins/$P/state.json";d=json.load(open(p));assert "UniFi/presence" in d["heard"];d["heard"]["UniFi/presence"]-=2*86400;json.dump(d,open(p,"w"))
PY
su loxberry -c "bash $L/system/cron/cron.05min/$P"; waitfor status/verbunden 1; sleep 2
api status '{}' | grep -q '"stale": \["joerg"\]' || fail "Alter Anwesenheitswert nicht erkannt"
hold; api status '{}' | grep -q '"joerg": false' || fail "Neuer Wert hebt es nicht auf"; echo "Veraltete Anwesenheit wird erkannt"
# Neues Kennwort beim Broker: der Dienst muss sich ohne Zutun neu verbinden
PID1=$(pgrep -u loxberry -f "einsatzalarm.py daemon"); mosquitto_passwd -b /tmp/pw loxberry neueskennwort; pkill mosquitto; sleep 1; mosquitto -c /tmp/m.conf -d
python3 - <<PY
import json
p="$L/config/system/general.json";d=json.load(open(p));d["Mqtt"]["Brokerpass"]="neueskennwort";json.dump(d,open(p,"w"))
PY
sub() { mosquitto_sub -u loxberry -P neueskennwort -t "einsatzalarm/$1" -C 1 -W 5 || true; }
waitfor status/verbunden 1; waitfor joerg/alarm 1; [ "$(D)" = 1 ] || fail "Dienst nach Brokerwechsel"
[ "$PID1" = "$(pgrep -u loxberry -f "einsatzalarm.py daemon")" ] || fail "Dienst hat sich nicht selbst neu gestartet"; echo "Neues Broker-Kennwort wird übernommen"
# Telegram: echter Versand des LoxBerry, nur api.telegram.org ist nachgestellt
if [ -f $L/sbin/notifyproviders/telegram.pl ]; then
api telegram '{}' | grep -q '"SETUP"' || fail "Telegram gilt schon als eingerichtet"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=api.telegram.org -addext subjectAltName=DNS:api.telegram.org -keyout /tmp/tg.key -out /tmp/tg.crt 2>/dev/null
cat /tmp/tg.crt >> /etc/ssl/certs/ca-certificates.crt; echo "127.0.0.1 api.telegram.org" >> /etc/hosts
cat > /tmp/tg.py <<'PY'
import json,os,ssl
from http.server import BaseHTTPRequestHandler,HTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        b=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        bad=os.path.exists("/tmp/tgfail") or b["chat_id"]=="666"
        open("/tmp/tg.log","a",encoding="utf-8").write(json.dumps([self.path,b["chat_id"],bad,b["text"]],ensure_ascii=False)+"\n")
        r=json.dumps({"ok":False,"description":"kaputt"} if bad else {"ok":True,"result":{}}).encode()
        self.send_response(400 if bad else 200);self.send_header("Content-Length",str(len(r)));self.end_headers();self.wfile.write(r)
s=HTTPServer(("127.0.0.1",443),H);c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);c.load_cert_chain("/tmp/tg.crt","/tmp/tg.key");s.socket=c.wrap_socket(s.socket,server_side=True);s.serve_forever()
PY
: > /tmp/tg.log; python3 /tmp/tg.py & sleep 1
echo '{"ACTIVATE_TELEGRAM":1,"BOT_TOKEN":"123:TGTOKEN","RECIPIENTS":[{"NAME":"A","CHAT_ID":"5"},{"NAME":"B","CHAT_ID":"666"}]}' > $L/config/system/telegram.json
chown loxberry $L/config/system/telegram.json; chmod 600 $L/config/system/telegram.json
api telegram '{}' > /tmp/tgstate; grep -q '"OK"' /tmp/tgstate || fail "Telegram nicht erkannt"; grep -q TGTOKEN /tmp/tgstate && fail "Token in der Antwort"
tgwait() { for _ in $(seq 1 60); do grep -qF "$1" /tmp/tg.log && return 0; sleep .5; done; cat /tmp/tg.log; fail "Telegram: $1"; }
tgcfg() { api config '{}' | python3 -c "import json,sys;c=json.load(sys.stdin)['config'];c['telegram']={'active':True,'details':$1,'faults':True};print(json.dumps({'config':c}))" > /tmp/c; api save "$(cat /tmp/c)" | grep -q '"active": true' || fail "Telegram einschalten"; sleep 3; }
[ ! -s /tmp/tg.log ] || fail "Telegram sendet ungefragt"
tgcfg False; [ ! -s /tmp/tg.log ] || fail "Telegram meldet alten Einsatz"
api drill '{"kind":3,"text":"Geheimtext <A&B>"}' >/dev/null; tgwait '🛠 Probealarm: Technischer Einsatz für Jörg\nFF Musterhausen, '
sleep 5; grep -q Geheimtext /tmp/tg.log && fail "Alarmtext ohne Erlaubnis verschickt"
[ "$(grep -c . /tmp/tg.log)" = 2 ] || fail "Ein kaputter Empfänger führt zu Wiederholungen"
api status '{}' | grep -q '"telegram": "OK"' || fail "Ergebnis fehlt"
touch /tmp/tgfail; tgcfg True; api drill '{"kind":2,"text":"Brand <A&B> Größe"}' >/dev/null
tgwait '🔥 Probealarm: Brandeinsatz für Jörg\nBrand ‹A&amp;B› Größe\n'; rm /tmp/tgfail
tgwait '"5", false, "ℹ️ <b>Info'; for _ in $(seq 1 60); do grep 'Größe' /tmp/tg.log | grep -q '"5", false' && break; sleep .5; done
grep 'Größe' /tmp/tg.log | grep -q '"5", false' || fail "Kein zweiter Versuch"; cat /tmp/tg.log
grep -r TGTOKEN $L/log/plugins/$P $L/data/plugins/$P $L/config/plugins/$P /dev/shm/${P}_* && fail "Token beim Plugin"
echo "Telegram über den LoxBerry"
else [ "${EA_OLD:-}" = 1 ] || fail "LoxBerry ohne Telegram"; api telegram '{}' | grep -q '"OLD"' || fail "alter LoxBerry"; fi
grep -rE 'geheim|kennwort|Größe|TGTOKEN|sitzung-|5550123|Wohnhaus' $L/log/plugins/$P && fail "Privates im Protokoll"
sed "s#REPLACELBPBINDIR#$L/bin/plugins/$P#" "$SRC/uninstall/uninstall" | bash; [ "$(D)" = 0 ] || fail "Dienst nach Deinstallation"
cat $L/log/plugins/$P/einsatzalarm.log; echo "ALLES GUT"
