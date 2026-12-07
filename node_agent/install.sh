#!/usr/bin/env bash
# Provision a VPN node: WireGuard (IPv4 + IPv6), forwarding, NAT/NAT66 via nftables, and the node agent.
#
# Usage (as root, from the repository's node_agent directory):
#   CONTROL_API_IP=203.0.113.10 ./install.sh
#
# Optional environment:
#   AGENT_API_KEY     (generated if empty — printed at the end; paste it in the admin "create server" call)
#   WG_SUBNET         default 10.8.0.0/22
#   WG_SUBNET6        default fd42:42:42::/64   (set to "" to disable IPv6 inside the tunnel)
#   WG_PORT           default 51820
#   AGENT_PORT        default 8443
#   PUBLIC_IFACE      auto-detected from the default route
#   PUBLIC_IP         auto-detected from PUBLIC_IFACE; set it on clouds where the NIC has only a private IP
#   AGENT_TLS_CERT / AGENT_TLS_KEY   existing certificate; otherwise a self-signed one is generated
#   SHAPING_ENABLED   "true" to enable per-peer tc speed caps (free tier)
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root" >&2; exit 1; }
: "${CONTROL_API_IP:?set CONTROL_API_IP to the public IP of the control API (agent allow-list)}"

WG_IF=wg0
WG_SUBNET=${WG_SUBNET:-10.8.0.0/22}
WG_SUBNET6=${WG_SUBNET6-fd42:42:42::/64}
WG_PORT=${WG_PORT:-51820}
AGENT_PORT=${AGENT_PORT:-8443}
PUBLIC_IFACE=${PUBLIC_IFACE:-$(ip -o -4 route show to default | awk '{print $5}' | head -n1)}
AGENT_API_KEY=${AGENT_API_KEY:-$(head -c 48 /dev/urandom | base64 | tr -d '/+=' | head -c 64)}
SHAPING_ENABLED=${SHAPING_ENABLED:-false}
SRC_DIR=$(cd "$(dirname "$0")" && pwd)
INSTALL_DIR=/opt/vpn-agent
# Clouds with 1:1 NAT (Oracle, AWS, GCP) only put a private IP on the NIC: pass PUBLIC_IP explicitly there.
PUBLIC_IP=${PUBLIC_IP:-$(ip -o -4 addr show dev "$PUBLIC_IFACE" | awk '{print $4}' | cut -d/ -f1 | head -n1)}

gw4() { python3 -c "import ipaddress,sys;n=ipaddress.ip_network(sys.argv[1]);print(f'{n.network_address+1}/{n.prefixlen}')" "$1"; }

echo "==> Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends wireguard wireguard-tools nftables iproute2 python3 python3-venv openssl ca-certificates

echo "==> Enabling IPv4/IPv6 forwarding"
cat >/etc/sysctl.d/99-vpn.conf <<EOF
net.ipv4.ip_forward = 1
net.ipv6.conf.all.forwarding = 1
net.ipv4.conf.all.rp_filter = 2
EOF
sysctl --system >/dev/null

echo "==> Creating WireGuard interface ${WG_IF}"
umask 077
mkdir -p /etc/wireguard
if [[ ! -f /etc/wireguard/${WG_IF}.conf ]]; then
  PRIV=$(wg genkey)
  ADDRESSES=$(gw4 "$WG_SUBNET")
  if [[ -n "$WG_SUBNET6" ]]; then
    ADDRESSES="${ADDRESSES}, ${WG_SUBNET6%%/*}1/${WG_SUBNET6##*/}"
  fi
  cat >/etc/wireguard/${WG_IF}.conf <<EOF
[Interface]
PrivateKey = ${PRIV}
Address = ${ADDRESSES}
ListenPort = ${WG_PORT}
EOF
fi

echo "==> Configuring nftables (NAT, NAT66, firewall)"
mkdir -p /etc/nftables.d
cat >/etc/nftables.d/vpn.nft <<EOF
table inet vpn
delete table inet vpn
table inet vpn {
  chain input {
    type filter hook input priority 0; policy accept;
    udp dport ${WG_PORT} accept
    tcp dport ${AGENT_PORT} ip saddr ${CONTROL_API_IP} accept
    tcp dport ${AGENT_PORT} drop
  }
  chain forward {
    type filter hook forward priority 0; policy drop;
    ct state established,related accept
    iifname "${WG_IF}" oifname "${WG_IF}" drop comment "client isolation"
    iifname "${WG_IF}" oifname "${PUBLIC_IFACE}" accept
  }
  chain postrouting {
    type nat hook postrouting priority 100; policy accept;
    ip saddr ${WG_SUBNET} oifname "${PUBLIC_IFACE}" masquerade
$( [[ -n "$WG_SUBNET6" ]] && echo "    ip6 saddr ${WG_SUBNET6} oifname \"${PUBLIC_IFACE}\" masquerade" )
  }
}
EOF
grep -q 'include "/etc/nftables.d/\*.nft"' /etc/nftables.conf 2>/dev/null || echo 'include "/etc/nftables.d/*.nft"' >>/etc/nftables.conf
nft -f /etc/nftables.d/vpn.nft
systemctl enable --now nftables

systemctl enable "wg-quick@${WG_IF}"
systemctl restart "wg-quick@${WG_IF}"

echo "==> Installing node agent to ${INSTALL_DIR}"
id vpn-agent >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin vpn-agent
mkdir -p "$INSTALL_DIR" /etc/vpn-agent /var/lib/vpn-agent
rm -rf "${INSTALL_DIR}/app"
cp -r "${SRC_DIR}/app" "${INSTALL_DIR}/app"
python3 -m venv "${INSTALL_DIR}/venv"
"${INSTALL_DIR}/venv/bin/pip" install --quiet --upgrade pip
"${INSTALL_DIR}/venv/bin/pip" install --quiet -r "${SRC_DIR}/requirements.txt"

if [[ -z "${AGENT_TLS_CERT:-}" ]]; then
  AGENT_TLS_CERT=/etc/vpn-agent/tls.crt
  AGENT_TLS_KEY=/etc/vpn-agent/tls.key
  if [[ ! -f "$AGENT_TLS_CERT" ]]; then
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3650 \
      -keyout "$AGENT_TLS_KEY" -out "$AGENT_TLS_CERT" -subj "/CN=${PUBLIC_IP}" \
      -addext "subjectAltName=IP:${PUBLIC_IP}" >/dev/null 2>&1
  fi
fi

cat >/etc/vpn-agent/agent.env <<EOF
AGENT_API_KEY=${AGENT_API_KEY}
AGENT_INTERFACE=${WG_IF}
AGENT_CONFIG_PATH=/etc/wireguard/${WG_IF}.conf
AGENT_SUBNET=${WG_SUBNET}
AGENT_SUBNET6=${WG_SUBNET6}
AGENT_LISTEN_PORT=${WG_PORT}
AGENT_SHAPING_ENABLED=${SHAPING_ENABLED}
AGENT_WG_BIN=$(command -v wg)
AGENT_TC_BIN=$(command -v tc)
EOF

# The agent rewrites wg0.conf: give it the directory, nothing else.
chown -R vpn-agent:vpn-agent /etc/wireguard /var/lib/vpn-agent
chmod 700 /etc/wireguard
chmod 600 /etc/wireguard/${WG_IF}.conf
chown root:vpn-agent /etc/vpn-agent /etc/vpn-agent/agent.env "$AGENT_TLS_KEY" "$AGENT_TLS_CERT"
chmod 750 /etc/vpn-agent
chmod 640 /etc/vpn-agent/agent.env "$AGENT_TLS_KEY" "$AGENT_TLS_CERT"

cat >/etc/systemd/system/vpn-agent.service <<EOF
[Unit]
Description=VPN node agent
After=network-online.target wg-quick@${WG_IF}.service
Wants=network-online.target

[Service]
User=vpn-agent
Group=vpn-agent
WorkingDirectory=${INSTALL_DIR}
EnvironmentFile=/etc/vpn-agent/agent.env
ExecStart=${INSTALL_DIR}/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${AGENT_PORT} --ssl-certfile ${AGENT_TLS_CERT} --ssl-keyfile ${AGENT_TLS_KEY} --no-server-header --log-level warning
Restart=always
RestartSec=2
# Only CAP_NET_ADMIN (needed by wg / tc); nothing else.
AmbientCapabilities=CAP_NET_ADMIN
CapabilityBoundingSet=CAP_NET_ADMIN
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RuntimeDirectory=vpn-agent
StateDirectory=vpn-agent
ReadWritePaths=/etc/wireguard /var/lib/vpn-agent
Environment=AGENT_LOCK_PATH=/run/vpn-agent/wg.lock

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now vpn-agent

echo
echo "================ Node ready ================"
echo "Public IP        : ${PUBLIC_IP}"
echo "WireGuard port   : udp/${WG_PORT}"
echo "Agent URL        : https://${PUBLIC_IP}:${AGENT_PORT}"
echo "Agent API key    : ${AGENT_API_KEY}"
echo "Server public key: $(wg show ${WG_IF} public-key)"
echo
echo "Agent TLS certificate (append to the control API's NODE_CA_BUNDLE file):"
cat "$AGENT_TLS_CERT"
