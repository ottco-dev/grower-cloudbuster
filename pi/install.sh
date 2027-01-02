#!/bin/sh
# Raspberry Pi: richtet Grower-Cloudbuster als Dienst ein, der nach jedem Hochfahren von selbst läuft.
# Als normaler Benutzer starten: sh pi/install.sh   Darf beliebig oft laufen, auch zum Aktualisieren.
set -eu

NAME=grower-cloudbuster
UNIT=/etc/systemd/system/$NAME.service
PORT=4200
NEED_MB=600

say() { printf '%s\n' "$*"; }
warn() { printf 'Achtung: %s\n' "$*" >&2; }
die() { printf 'Abbruch: %s\n' "$*" >&2; exit 1; }

cd "$(dirname "$0")/.."
DIR=$(pwd -P)

# ── Passt der Rechner? ───────────────────────────────────────
[ "$(id -u)" -ne 0 ] || die "Bitte als normaler Benutzer starten, ohne sudo davor."
[ "$(uname -s)" = Linux ] && [ -d /run/systemd/system ] || die "Das hier ist für den Raspberry Pi (Linux mit systemd). Auf anderen Rechnern: start.sh"
command -v apt-get >/dev/null 2>&1 || die "Das hier braucht Raspberry Pi OS oder Debian."
command -v sudo >/dev/null 2>&1 || die "Es fehlt sudo."
[ -f pyproject.toml ] && [ -d cloudbuster ] || die "Der Programmordner ist nicht vollständig: $DIR"
[ "$(getconf LONG_BIT)" = 64 ] || die "Das System hat nur 32 Bit. Bitte die SD-Karte mit Raspberry Pi OS (64-bit) neu beschreiben."
USER_NAME=$(id -un)
HOME_DIR=$(getent passwd "$USER_NAME" | cut -d: -f6)
DATA=$HOME_DIR/.config/.grower-cloudbuster
case "$DIR$HOME_DIR" in *[!A-Za-z0-9/._-]*) die "Der Ordnername darf keine Leerzeichen, Umlaute oder Sonderzeichen haben: $DIR" ;; esac
for d in "$DIR" "$HOME_DIR"; do
  [ -w "$d" ] || die "In $d darf $USER_NAME nicht schreiben."
  free=$(df -Pk "$d" | awk 'NR == 2 { print int($4 / 1024) }')
  [ "$free" -ge "$NEED_MB" ] || die "Zu wenig Platz in $d: $free MB frei, nötig sind $NEED_MB MB."
done

say "Grower-Cloudbuster wird eingerichtet. Beim ersten Mal dauert das einige Minuten."
sudo -v || die "Ohne sudo-Rechte geht es nicht."

# ── Pakete ───────────────────────────────────────────────────
updated=""
apt_install() {
  if [ -z "$updated" ]; then sudo apt-get update -qq; updated=1; fi
  sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "$@" >/dev/null
}
command -v bluetoothctl >/dev/null 2>&1 || apt_install bluez
command -v python3 >/dev/null 2>&1 || apt_install python3

# ── Bluetooth ────────────────────────────────────────────────
sudo systemctl enable -q --now bluetooth.service || warn "Der Bluetooth-Dienst startet nicht. Nachsehen mit: systemctl status bluetooth"

# Gibt die gesperrten Bluetooth-Einträge aus; $1 ist soft (per Software) oder hard (per Schalter).
bt_blocked() {
  for r in /sys/class/rfkill/rfkill*; do
    [ -r "$r/type" ] && [ "$(cat "$r/type")" = bluetooth ] && [ "$(cat "$r/$1")" = 1 ] && printf '%s\n' "$r"
  done
  return 0
}
for r in $(bt_blocked soft); do
  say "Bluetooth war gesperrt und wird freigegeben."
  echo 0 | sudo tee "$r/soft" >/dev/null || true
done
[ -z "$(bt_blocked soft)$(bt_blocked hard)" ] || warn "Bluetooth ist noch gesperrt (rfkill). Hilfe: docs/raspberry-pi.md"
adapter=""
for h in /sys/class/bluetooth/hci*; do [ -e "$h" ] && adapter=$h; done
if [ -n "$adapter" ]; then
  timeout 10 bluetoothctl power on >/dev/null 2>&1 || warn "Bluetooth ließ sich nicht einschalten. Hilfe: docs/raspberry-pi.md"
else
  warn "Kein Bluetooth gefunden. Nötig ist ein eingebautes Bluetooth, ein USB-Stick oder ein ESP32. Es geht trotzdem weiter."
fi

# ── Python 3.12 oder neuer und das Programm ──────────────────
# Ab 3.15 fehlen noch fertige Pakete (geprüft im Dezember 2026), dann bräuchte der Pi einen Compiler.
fits() { "$1" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info[:2] <= (3, 14))' >/dev/null 2>&1; }

# Eine .venv vom PC oder mit unpassendem Python läuft hier nicht und wird neu gebaut.
if [ -e .venv ] || [ -L .venv ]; then
  fits .venv/bin/python || { say "Die vorhandene .venv passt nicht zu diesem Rechner und wird neu gebaut."; rm -rf .venv; }
fi
py=""
for p in python3.13 python3.12 python3.14 python3; do
  if command -v "$p" >/dev/null 2>&1 && fits "$p"; then py=$p; break; fi
done
UV=""
if [ -n "$py" ]; then
  "$py" -c 'import ensurepip, venv' >/dev/null 2>&1 || apt_install python3-venv
else
  # Raspberry Pi OS Bookworm hat Python 3.11. uv holt ein neueres, ohne das vom System anzufassen.
  UV=$(command -v uv || true)
  [ -n "$UV" ] || UV=$HOME_DIR/.local/bin/uv
  if [ ! -x "$UV" ]; then
    say "Das Python dieses Systems passt nicht. uv wird geholt und bringt ein passendes mit."
    { command -v curl >/dev/null 2>&1 && [ -e /etc/ssl/certs/ca-certificates.crt ]; } || apt_install curl ca-certificates
    tmp=$(mktemp)
    curl -LsSf -o "$tmp" https://astral.sh/uv/install.sh || { rm -f "$tmp"; die "uv ließ sich nicht laden. Hat der Pi Internet?"; }
    UV_INSTALL_DIR=$HOME_DIR/.local/bin UV_NO_MODIFY_PATH=1 sh "$tmp" || { rm -f "$tmp"; die "uv ließ sich nicht installieren."; }
    rm -f "$tmp"
  fi
fi
say "Das Programm wird eingerichtet …"
if [ -n "$UV" ]; then
  [ -x .venv/bin/python ] || "$UV" venv -q --python 3.13 .venv
  "$UV" pip install -q --python .venv/bin/python -e . || die "Die Bausteine ließen sich nicht einrichten. Hat der Pi Internet?"
else
  .venv/bin/python -m pip --version >/dev/null 2>&1 || "$py" -m venv --clear .venv
  .venv/bin/python -m pip install -q --disable-pip-version-check --prefer-binary -e . || die "Die Bausteine ließen sich nicht einrichten. Hat der Pi Internet?"
fi
# Vor dem Umzug den Dienst anhalten. Im Dienst selbst ist das Heimverzeichnis schreibgeschützt.
if [ -d "$HOME_DIR/.grower-cloudbuster" ] && [ ! -e "$DATA" ]; then
  if [ -f "$UNIT" ]; then sudo systemctl stop "$NAME.service"; fi
  .venv/bin/python -c 'from cloudbuster.store import default_folder; default_folder()'
fi
mkdir -p "$DATA"
chmod 700 "$DATA"

# ── Dienst ───────────────────────────────────────────────────
tmp=$(mktemp)
cat > "$tmp" <<UNIT_END
[Unit]
Description=Grower-Cloudbuster (Grow-Geräte ohne Cloud)
Documentation=file://$DIR/docs/raspberry-pi.md
Wants=network-online.target bluetooth.service
After=network-online.target bluetooth.service time-sync.target

[Service]
User=$USER_NAME
SupplementaryGroups=bluetooth
WorkingDirectory=$DIR
# Der Pi kennt nach einem Stromausfall die Uhrzeit nicht. Nur kurz nach dem Hochfahren höchstens eine Minute darauf warten.
ExecStartPre=-/bin/sh -c 'n=0; read -r up rest </proc/uptime; [ \$\${up%%%%.*} -lt 180 ] || exit 0; while [ \$\$n -lt 60 ] && [ "\$\$(timedatectl show -p NTPSynchronized --value)" = no ]; do sleep 1; n=\$\$((n+1)); done'
ExecStart=$DIR/.venv/bin/python -m cloudbuster --lan --no-browser --port $PORT
# Die normale Ausgabe enthält den Zugangscode und gehört nicht ins Protokoll. Fehler stehen im Journal.
StandardOutput=null
StandardError=journal
Restart=on-failure
RestartSec=10
TimeoutStartSec=120
TimeoutStopSec=30

# Der Dienst darf nur in seinen Datenordner schreiben. Bluetooth läuft über D-Bus (AF_UNIX).
UMask=0077
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$DATA
PrivateTmp=yes
PrivateDevices=yes
ProtectClock=yes
ProtectControlGroups=yes
ProtectHostname=yes
ProtectKernelLogs=yes
ProtectKernelModules=yes
ProtectKernelTunables=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK AF_BLUETOOTH
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
SystemCallArchitectures=native

[Install]
WantedBy=multi-user.target
UNIT_END
sudo install -m 644 "$tmp" "$UNIT"
rm -f "$tmp"
sudo systemctl daemon-reload
sudo systemctl enable -q $NAME.service
say "Der Dienst startet …"
sudo systemctl restart $NAME.service || true

# ── Läuft es wirklich? ───────────────────────────────────────
answers() {
  systemctl is-active -q $NAME.service && .venv/bin/python - "$PORT" <<'PY' 2>/dev/null
import sys, urllib.request
page = urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/login", timeout=5).read()
sys.exit(b"Grower-Cloudbuster" not in page)
PY
}
n=0
until answers; do
  n=$((n + 1))
  if [ $n -ge 45 ]; then
    sudo journalctl -u $NAME.service -n 20 --no-pager >&2 || true
    die "Der Dienst antwortet nicht. Die letzten Meldungen stehen darüber."
  fi
  sleep 2
done

case "$(timedatectl show -p Timezone --value 2>/dev/null)" in
  UTC|Etc/UTC) warn "Die Zeitzone steht auf UTC, Uhrzeit-Regeln laufen dann verschoben. Ändern mit: sudo timedatectl set-timezone Europe/Berlin   danach: sudo systemctl restart $NAME" ;;
esac
code=$(.venv/bin/python -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["code"])' "$DATA/config.json")
ip=$(.venv/bin/python -c 'from cloudbuster.__main__ import my_address; print(my_address())')
say ""
say "Fertig. Grower-Cloudbuster läuft und startet nach jedem Hochfahren von selbst."
say "  Adresse:      http://$ip:$PORT"
if systemctl is-active -q avahi-daemon.service; then say "  oder:         http://$(hostname).local:$PORT"; fi
say "  Zugangscode:  $code"
say "  Daten:        $DATA"
say "Nur im Heimnetz benutzen, nicht ins Internet freigeben."
