"""DEVELOPMENT ONLY: register the local Docker VPN node (deploy/docker-compose.local-node.yml).

    python -m scripts.register_local_node --public-ip 192.168.0.56 --agent-key <AGENT_API_KEY>

Fetches the public key / port / subnet from the agent (like the admin "create server" call),
upserts a server row for it and deactivates the seed's placeholder "Sample 1" server.
Real nodes are registered through the admin API.
"""

import argparse
import asyncio
import ipaddress

from sqlalchemy import select, update

from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.security import encrypt_secret, is_valid_wg_key
from app.db.session import dispose_engine, get_session_factory
from app.models import Peer, Server
from app.models.enums import ServerStatus
from app.services.node_client import NodeClient
from app.services.server_service import ServerService

LOCAL_HOSTNAME = "local-node.dev"
SAMPLE_HOSTNAME = "sample.invalid"


async def register(public_ip: str, agent_url: str, agent_key: str, name: str, ipv6: bool = False) -> None:
    """Upsert the local node and make it the only active server."""
    if get_settings().env != "development":
        raise SystemExit("refusing to run outside ENV=development")
    info = await NodeClient(agent_url, agent_key).info()
    public_key = str(info.get("public_key", ""))
    if not is_valid_wg_key(public_key):
        raise SystemExit(f"agent returned an invalid public key: {public_key!r}")

    async with get_session_factory()() as session:
        rows = (await session.execute(select(Server))).scalars().all()
        for row in rows:
            if row.hostname == SAMPLE_HOSTNAME and row.is_active:
                row.is_active = False
                print("deactivated placeholder server 'Sample 1'")
        server = next((r for r in rows if r.hostname == LOCAL_HOSTNAME), None)
        if server is None:
            server = Server(hostname=LOCAL_HOSTNAME)
            session.add(server)
        server.name = name
        server.country_code = "PK"
        server.city = "Local"
        server.public_ip = str(ipaddress.ip_address(public_ip))
        server.wg_port = int(info.get("listen_port", 51820))
        server.wg_public_key = public_key
        server.subnet = str(ipaddress.ip_network(str(info["subnet"]), strict=False))
        # Docker Desktop gives the container no IPv6 uplink, so hand out IPv4 only. The client config
        # still routes ::/0 into the tunnel (dropped there), so IPv6 cannot leak around the VPN.
        subnet6 = info.get("subnet6") if ipv6 else None
        server.ipv6_subnet = str(ipaddress.ip_network(subnet6, strict=False)) if subnet6 else None
        server.dns = get_settings().wg_default_dns
        server.agent_url = agent_url.rstrip("/")
        server.agent_api_key_encrypted = encrypt_secret(agent_key)
        server.status = ServerStatus.ONLINE
        server.is_active = True
        server.is_premium = False
        if server.ipv6_subnet is None and server.id is not None:
            # Sessions issued while IPv6 was on are reused on reconnect: drop their IPv6 address too.
            cleared = await session.execute(
                update(Peer).where(Peer.server_id == server.id, Peer.assigned_ip6.is_not(None)).values(assigned_ip6=None)
            )
            if cleared.rowcount:
                print(f"cleared IPv6 from {cleared.rowcount} existing session(s): reconnect to get the new config")
        await session.commit()
        await ServerService(session, get_cache()).invalidate_cache()
        print(f"registered '{name}' -> {server.public_ip}:{server.wg_port} (id {server.id})")
    await dispose_engine()


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--public-ip", required=True, help="IP phones use to reach WireGuard (this PC's LAN IP)")
    parser.add_argument("--agent-key", required=True, help="AGENT_API_KEY from deploy/local-node/.env")
    parser.add_argument("--agent-url", default="http://127.0.0.1:8443")
    parser.add_argument("--name", default="Local Dev Node")
    parser.add_argument("--ipv6", action="store_true", help="also hand out IPv6 (only if the node has an IPv6 uplink)")
    args = parser.parse_args()
    asyncio.run(register(args.public_ip, args.agent_url, args.agent_key, args.name, args.ipv6))


if __name__ == "__main__":
    main()
