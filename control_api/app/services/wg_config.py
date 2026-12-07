"""WireGuard client config rendering."""

from __future__ import annotations

import ipaddress

CLIENT_KEY_PLACEHOLDER = "__CLIENT__"


def _endpoint(host: str, port: int) -> str:
    try:
        if ipaddress.ip_address(host).version == 6:
            return f"[{host}]:{port}"
    except ValueError:
        pass
    return f"{host}:{port}"


def _dns_for(dns: str, ipv6_enabled: bool) -> str:
    """Drop IPv6 resolvers when the server has no IPv6 (they would be unreachable inside the tunnel)."""
    entries = [d.strip() for d in dns.split(",") if d.strip()]
    if not ipv6_enabled:
        entries = [d for d in entries if ":" not in d]
    return ", ".join(entries)


def render_client_config(
    *,
    private_key: str | None,
    address4: str,
    address6: str | None,
    dns: str,
    mtu: int,
    server_public_key: str,
    endpoint_host: str,
    endpoint_port: int,
    keepalive: int = 25,
) -> str:
    """Render a full-tunnel client config.

    `AllowedIPs` always includes `::/0`, so IPv6 traffic is routed into the tunnel (and dropped there
    if the server has no IPv6) instead of leaking outside it.
    """
    addresses = [f"{address4}/32"]
    if address6:
        addresses.append(f"{address6}/128")
    lines = [
        "[Interface]",
        f"PrivateKey = {private_key or CLIENT_KEY_PLACEHOLDER}",
        f"Address = {', '.join(addresses)}",
    ]
    dns_value = _dns_for(dns, address6 is not None)
    if dns_value:
        lines.append(f"DNS = {dns_value}")
    lines += [
        f"MTU = {mtu}",
        "",
        "[Peer]",
        f"PublicKey = {server_public_key}",
        f"Endpoint = {_endpoint(endpoint_host, endpoint_port)}",
        "AllowedIPs = 0.0.0.0/0, ::/0",
        f"PersistentKeepalive = {keepalive}",
    ]
    return "\n".join(lines) + "\n"
