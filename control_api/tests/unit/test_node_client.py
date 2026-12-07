"""NodeClient against a respx-mocked node agent."""

from typing import Any

import httpx
import pytest
import respx

from app.core.security import encrypt_secret, generate_wg_keypair
from app.services.node_client import NodeClient, NodeError

BASE = "https://node.example.com:8443"


@respx.mock
async def test_node_client_calls_and_headers() -> None:
    pub = generate_wg_keypair()[1]
    client = NodeClient.for_server(BASE, encrypt_secret("k" * 40))
    respx.get(f"{BASE}/health").mock(return_value=httpx.Response(200, json={"wireguard_up": True, "peer_count": 3}))
    respx.get(f"{BASE}/info").mock(return_value=httpx.Response(200, json={"public_key": pub, "subnet": "10.8.0.0/22"}))
    add = respx.post(f"{BASE}/peers").mock(return_value=httpx.Response(200, json={"status": "ok"}))
    remove = respx.delete(url__regex=rf"{BASE}/peers/.+").mock(return_value=httpx.Response(204))
    respx.get(f"{BASE}/peers").mock(
        return_value=httpx.Response(
            200,
            json={
                "peers": [
                    {
                        "public_key": pub,
                        "allowed_ips": ["10.8.0.2/32"],
                        "latest_handshake": 5,
                        "rx_bytes": 1,
                        "tx_bytes": 2,
                    }
                ]
            },
        )
    )
    assert (await client.health())["peer_count"] == 3
    assert (await client.info())["public_key"] == pub
    await client.add_peer(pub, "10.8.0.2", "fd42:42:42::2", 10)
    sent = add.calls[0].request
    assert sent.headers["X-Agent-Key"] == "k" * 40
    assert sent.read() == (
        b'{"public_key":"'
        + pub.encode()
        + b'","allowed_ip":"10.8.0.2","allowed_ip6":"fd42:42:42::2","rate_limit_mbps":10}'
    )
    await client.remove_peer(pub)
    assert "%2F" in str(remove.calls[0].request.url) or "/" not in pub  # key is URL-encoded
    peers = await client.list_peers()
    assert peers[0].rx_bytes == 1 and peers[0].allowed_ips == ["10.8.0.2/32"]


@respx.mock
async def test_node_client_retries_5xx_not_4xx() -> None:
    flaky = respx.get(f"{BASE}/health").mock(
        side_effect=[httpx.Response(502), httpx.ConnectError("boom"), httpx.Response(200, json={"wireguard_up": True})]
    )
    client = NodeClient(BASE, "k" * 40, retries=2)
    assert (await client.health())["wireguard_up"] is True
    assert flaky.call_count == 3

    rejected = respx.post(f"{BASE}/peers").mock(return_value=httpx.Response(422))
    with pytest.raises(NodeError):
        await client.add_peer("x", "10.8.0.2")
    assert rejected.call_count == 1

    respx.get(f"{BASE}/info").mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(NodeError):
        await NodeClient(BASE, "k" * 40, retries=1).info()


def test_ca_bundle_used(settings: Any) -> None:
    settings.node_ca_bundle = "/etc/ssl/nodes.pem"
    assert NodeClient(BASE, "k")._verify == "/etc/ssl/nodes.pem"
