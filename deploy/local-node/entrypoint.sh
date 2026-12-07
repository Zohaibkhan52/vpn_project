#!/bin/sh
# LOCAL DEVELOPMENT ONLY. Brings up wg0 with NAT, then runs the node agent over plain
# HTTP on 8443 (published to 127.0.0.1 only, so only the local control API can call it).
set -eu

: "${AGENT_API_KEY:?AGENT_API_KEY is required}"
WG_IF=${AGENT_INTERFACE:-wg0}
WG_PORT=${AGENT_LISTEN_PORT:-51820}
SUBNET=${AGENT_SUBNET:-10.8.0.0/22}
SUBNET6=${AGENT_SUBNET6:-fd42:42:42::/64}
CONF=/etc/wireguard/${WG_IF}.conf
GW4="${SUBNET%.*}.1/${SUBNET#*/}"
GW6="${SUBNET6%%::*}::1/${SUBNET6#*/}"

mkdir -p /etc/wireguard /run/vpn-agent /var/lib/vpn-agent

# Keep the server key (and the peer list) across restarts: /etc/wireguard is a volume.
if [ ! -f "$CONF" ]; then
  umask 077
  KEY=$(wg genkey)
  cat >"$CONF" <<EOF
[Interface]
PrivateKey = ${KEY}
Address = ${GW4}, ${GW6}
ListenPort = ${WG_PORT}
PostUp = iptables -t nat -A POSTROUTING -s ${SUBNET} -o eth0 -j MASQUERADE; ip6tables -t nat -A POSTROUTING -s ${SUBNET6} -o eth0 -j MASQUERADE || true
PostDown = iptables -t nat -D POSTROUTING -s ${SUBNET} -o eth0 -j MASQUERADE; ip6tables -t nat -D POSTROUTING -s ${SUBNET6} -o eth0 -j MASQUERADE || true
EOF
  echo "generated new WireGuard server key"
fi

wg-quick down "$WG_IF" 2>/dev/null || true
wg-quick up "$WG_IF"
echo "wireguard up: public key $(wg show "$WG_IF" public-key), port $WG_PORT"

export AGENT_WG_BIN="$(command -v wg)" AGENT_TC_BIN="$(command -v tc)"
exec uvicorn app.main:app --host 0.0.0.0 --port 8443 --no-server-header --log-level info
