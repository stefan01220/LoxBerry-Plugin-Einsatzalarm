#!/bin/bash
# LoxBerry löscht danach alle Ordner des Plugins. Einstellungen und Anmeldung vorher sichern.
# $3 Plugin-Ordner, $5 LoxBerry-Ordner, Arbeitsordner ist der entpackte neue Stand.
umask 077
HOME_LB="${5:-$LBHOMEDIR}"
/bin/bash "$HOME_LB/bin/plugins/$3/service.sh" stop
mkdir -p sicherung || exit 2
for file in "config/plugins/$3/einsatzalarm.json" "data/plugins/$3/session.json" "data/plugins/$3/state.json"; do
  if [ -f "$HOME_LB/$file" ]; then
    # Ohne Sicherung lieber abbrechen, als die Anmeldung zu verlieren.
    cp -p "$HOME_LB/$file" sicherung/ || exit 2
  fi
done
echo "<OK> Settings saved"
exit 0
