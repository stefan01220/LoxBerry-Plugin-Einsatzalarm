#!/bin/bash
# Aufruf: service.sh start|stop|restart|status
BINDIR="$(cd "$(dirname "$0")" && pwd)"
if [ -z "$LBHOMEDIR" ] && [ -r /etc/environment ]; then
  set -a; . /etc/environment; set +a
fi
export LBHOMEDIR="${LBHOMEDIR:-$(cd "$BINDIR/../../.." && pwd)}"

# Beim Systemstart und bei der Installation läuft das Skript als root, der Dienst nie.
if [ "$(id -u)" = "0" ]; then
  exec su loxberry -s /bin/bash -c "LBHOMEDIR='$LBHOMEDIR' /bin/bash '$BINDIR/service.sh' '$1'"
fi

PROGRAM="$BINDIR/einsatzalarm.py"
pids() { pgrep -u "$(id -u)" -f "^python3 $PROGRAM daemon\$"; }

start() {
  [ -f "$PROGRAM" ] || exit 0
  if [ -n "$(pids)" ]; then echo "<INFO> Einsatzalarm is already running"; return 0; fi
  setsid nohup python3 "$PROGRAM" daemon > /dev/null 2>&1 < /dev/null &
  sleep 2
  if [ -n "$(pids)" ]; then echo "<OK> Einsatzalarm started"; else echo "<ERROR> Einsatzalarm did not start"; return 1; fi
}

stop() {
  local running; running="$(pids)"
  [ -n "$running" ] || return 0
  kill $running 2>/dev/null
  # Eine laufende Abfrage darf bis zu zehn Sekunden dauern.
  for _ in $(seq 1 30); do [ -n "$(pids)" ] || break; sleep 0.5; done
  running="$(pids)"; [ -n "$running" ] && kill -9 $running 2>/dev/null
  echo "<OK> Einsatzalarm stopped"
}

case "$1" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) [ -n "$(pids)" ] && echo running || { echo stopped; exit 3; } ;;
  *) echo "Usage: $0 start|stop|restart|status"; exit 2 ;;
esac
