#!/bin/bash
# Läuft als letzter Schritt, erst dann sind Einstellungen und Pakete da.
/bin/bash "${5:-$LBHOMEDIR}/bin/plugins/$3/service.sh" restart
exit 0
