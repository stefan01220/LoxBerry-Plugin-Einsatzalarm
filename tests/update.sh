#!/bin/bash
# Prüft das automatische Update mit dem echten LoxBerry-Updater. Nur im Wegwerf-Container. $1 = LoxBerry-Quellen.
set -eu
[ "${EA_CONTAINER:-}" = 1 ] || { echo "nur im Container"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"; L=/opt/loxberry; WWW=/tmp/www; DB=$L/data/system/plugindatabase.json
fail() { echo "FEHLER: $*"; tail -40 $L/log/system_tmpfs/pluginsupdatecheck.log 2>/dev/null; exit 1; }
cfg() { sed -n "s/^$2=//p" "$SRC/$1" | head -1; }
V=$(cfg plugin.cfg VERSION); R=https://github.com/stefan01220/LoxBerry-Plugin-Einsatzalarm
[ "$(cfg release.cfg VERSION)" = "$V" ] || fail "Version in release.cfg"
[ "$(cfg release.cfg ARCHIVEURL)" = "$R/archive/refs/tags/v$V.zip" ] || fail "ARCHIVEURL"
[ "$(cfg release.cfg INFOURL)" = "$R/releases/tag/v$V" ] || fail "INFOURL"
grep -q "^## $V$" "$SRC/CHANGELOG.md" || fail "CHANGELOG"

id loxberry >/dev/null 2>&1 || useradd -m -d $L -s /bin/bash loxberry
mkdir -p $L $WWW; cp -r "$1"/. $L/; mkdir -p $L/data/system $L/log/system_tmpfs $L/log/system
cp -n $L/config/system/general.json.default $L/config/system/general.json
export LBHOMEDIR=$L PERL5LIB=$L/libs/perllib
# Datenbank wie nach der Installation von 0.1.0
cat > /tmp/db.pl <<'P'
use LoxBerry::System; use LoxBerry::System::PluginDB; use Config::Simple;
my ($file) = @ARGV; my $c = Config::Simple->new($file) or die "plugin.cfg";
my $rel = $c->param("AUTOUPDATE.RELEASECFG"); $rel = "" if ref $rel;
my $p = LoxBerry::System::PluginDB->plugin(author_name => $c->param("AUTHOR.NAME"), author_email => $c->param("AUTHOR.EMAIL"),
  name => $c->param("PLUGIN.NAME"), folder => $c->param("PLUGIN.FOLDER"), version => $c->param("PLUGIN.VERSION"),
  title => "Einsatzalarm", interface => "2.0", loglevels_enabled => "False", prereleasecfg => "", releasecfg => $rel,
  autoupdate => LoxBerry::System::is_enabled($c->param("AUTOUPDATE.AUTOMATIC_UPDATES")) && $rel ne "" ? 1 : 0);
print(($p->{_isnew} ? "neu" : "update") . " $p->{md5} auto=$p->{autoupdate}\n"); $p->save();
P
echo '{"plugins":{}}' > $DB
sed -e "s/^VERSION=.*/VERSION=0.1.0/" -e "s/^AUTOMATIC_UPDATES=.*/AUTOMATIC_UPDATES=false/" -e "s/^RELEASECFG=.*/RELEASECFG=/" "$SRC/plugin.cfg" > /tmp/alt.cfg
grep -q '^NAME=stefan01220$' /tmp/alt.cfg || fail "Autorname geändert, das wäre ein zweites Plugin"
A=$(perl /tmp/db.pl /tmp/alt.cfg); B=$(perl /tmp/db.pl "$SRC/plugin.cfg"); echo "$A / $B"
[ "${A%% *}" = neu ] && [ "${B%% *}" = update ] || fail "Kennung hat sich geändert"
case "$B" in *auto=3) ;; *) fail "Automatische Updates sind nach der Installation nicht an";; esac

# Eine Version 9.0.0 anbieten, als Archiv wie von GitHub
rm -rf /tmp/neu; mkdir /tmp/neu; git config --global --add safe.directory '*'
git -C "$SRC" archive --prefix=LoxBerry-Plugin-Einsatzalarm-9.0.0/ HEAD | tar x -C /tmp/neu
sed -i "s/^VERSION=.*/VERSION=9.0.0/" /tmp/neu/*/plugin.cfg
[ ! -e /tmp/neu/*/tests ] || fail "Tests im Paket"
rm -f $WWW/v9.zip; (cd /tmp/neu && zip -qr $WWW/v9.zip .)
sed -e "s/^VERSION=.*/VERSION=9.0.0/" -e "s#^ARCHIVEURL=.*#ARCHIVEURL=http://127.0.0.1:8099/v9.zip#" "$SRC/release.cfg" > $WWW/release.cfg
(cd $WWW && exec python3 -m http.server 8099 --bind 127.0.0.1 >/dev/null 2>&1) & W=$!; trap 'kill $W' EXIT; sleep 1
sed -i 's#https://raw.githubusercontent.com[^"]*release.cfg#http://127.0.0.1:8099/release.cfg#' $DB; cp $DB $DB-
# Statt zu installieren, merkt sich „sudo“ hier nur den Aufruf und das Paket
printf '#!/bin/bash\necho "$@" >> /tmp/sudo.log\nfor a in "$@"; do case $a in file=*) cp "${a#file=}" /tmp/geladen.zip;; esac; done\n' > /usr/local/bin/sudo; chmod 755 /usr/local/bin/sudo
rm -f /tmp/sudo.log /tmp/geladen.zip; touch /tmp/sudo.log; chmod 666 /tmp/sudo.log
chown -R loxberry $L; run() { (cd $L && PATH=/usr/local/bin:$PATH perl sbin/pluginsupdate.pl) >/tmp/up.log 2>&1 || { tail -20 /tmp/up.log; fail "Updater"; }; }
run
grep -q "plugininstall.pl action=autoupdate pid=$(echo "$A" | cut -d' ' -f2) " /tmp/sudo.log || fail "Update wurde nicht gestartet"
cmp $WWW/v9.zip /tmp/geladen.zip || fail "falsches Paket"
unzip -p /tmp/geladen.zip '*/plugin.cfg' | grep -q '^VERSION=9.0.0$' || fail "Paketinhalt"
# Gleiche Version: nichts tun
: > /tmp/sudo.log; sed -i "s/^VERSION=.*/VERSION=$V/" $WWW/release.cfg; run
[ ! -s /tmp/sudo.log ] || fail "Update ohne neue Version"
echo "AUTO-UPDATE GUT"
