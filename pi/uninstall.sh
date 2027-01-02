#!/bin/sh
# Raspberry Pi: entfernt den Dienst. Einstellungen, Verlauf und Programmordner bleiben. Darf mehrfach laufen.
set -eu

NAME=grower-cloudbuster
UNIT=/etc/systemd/system/$NAME.service
DIR=$(cd "$(dirname "$0")/.." && pwd -P)

[ "$(id -u)" -ne 0 ] || { echo "Abbruch: Bitte als normaler Benutzer starten, ohne sudo davor." >&2; exit 1; }
owner=$(id -un)
if [ -e "$UNIT" ]; then
  owner=$(sed -n 's/^User=//p' "$UNIT")
  sudo systemctl disable --now $NAME.service
  sudo rm -f "$UNIT"
  sudo systemctl daemon-reload
  sudo systemctl reset-failed $NAME.service 2>/dev/null || true
  echo "Der Dienst ist entfernt. Regeln laufen jetzt nicht mehr."
else
  echo "Es war kein Dienst eingerichtet."
fi
DATA=$(getent passwd "$owner" | cut -d: -f6)/.config/.grower-cloudbuster
if [ -d "$DATA" ]; then echo "Einstellungen und Verlauf bleiben in:  $DATA"; fi
echo "Das Programm bleibt in:                $DIR"
echo "Beide Ordner kannst du löschen, wenn du sie nicht mehr brauchst."
