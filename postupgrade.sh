#!/bin/bash
umask 077
HOME_LB="${5:-$LBHOMEDIR}"
mkdir -p "$HOME_LB/data/plugins/$3"
RESULT=0
restore() { [ ! -f "sicherung/$1" ] || cp -p "sicherung/$1" "$HOME_LB/$2/plugins/$3/$1" || RESULT=1; }
restore einsatzalarm.json config "$3"
restore session.json data "$3"
restore state.json data "$3"
rm -rf sicherung
[ $RESULT = 0 ] && echo "<OK> Settings restored" || echo "<ERROR> Settings could not be restored"
exit $RESULT
