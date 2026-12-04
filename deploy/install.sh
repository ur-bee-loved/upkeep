#!/bin/sh
# Run on the Pi from the repository folder: sudo ./deploy/install.sh
# Optional: PORT=8090 LANG_DEFAULT=pt HOSTS=127.0.0.1,10.1.2.3 sudo -E ./deploy/install.sh
set -eu
[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
SRC=$(cd "$(dirname "$0")/.." && pwd)
PORT=${PORT:-8090}
LANG_DEFAULT=${LANG_DEFAULT:-en}
if [ -z "${HOSTS:-}" ]; then
  VPN=$(ip -4 -o addr show | awk '$2 ~ /^(zt|tailscale|wg|tun)/ {split($4,a,"/"); print a[1]; exit}')
  [ -n "$VPN" ] || echo "warning: no VPN interface found; listening on 127.0.0.1 only. Set HOSTS to add an address." >&2
  HOSTS=127.0.0.1${VPN:+,$VPN}
fi
python3 "$SRC/build.py"
id upkeep >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin upkeep
install -d -m 755 /opt/upkeep
rm -rf /opt/upkeep/dist
cp -r "$SRC/dist" /opt/upkeep/dist
install -m 644 "$SRC/server.py" /opt/upkeep/server.py
sed -e "s|@HOSTS@|$HOSTS|" -e "s|@PORT@|$PORT|" -e "s|@LANG@|$LANG_DEFAULT|" "$SRC/deploy/upkeep.service" > /etc/systemd/system/upkeep.service
systemctl daemon-reload
systemctl enable upkeep.service >/dev/null
systemctl restart upkeep.service
sleep 2
systemctl --no-pager --lines=5 status upkeep.service || true
for h in $(echo "$HOSTS" | tr ',' ' '); do echo "open: http://$h:$PORT/"; done
