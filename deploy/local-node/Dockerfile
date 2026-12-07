# LOCAL DEVELOPMENT ONLY: WireGuard + node agent in one container, so the whole
# VPN can be tested on a dev machine (Docker Desktop's Linux kernel has WireGuard).
# Real nodes are installed on a Linux VPS with node_agent/install.sh.
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends wireguard-tools iproute2 iptables procps \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/vpn-agent
COPY node_agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY node_agent/app ./app
COPY deploy/local-node/entrypoint.sh /entrypoint.sh
# Strip Windows line endings in case the file was checked out with CRLF.
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
