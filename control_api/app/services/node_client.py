"""HTTP client for the node agent running on each VPN server."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
import structlog

from app.core.config import get_settings
from app.core.security import decrypt_secret

log = structlog.get_logger(__name__)


class NodeError(Exception):
    """The node agent could not be reached or rejected the request."""


@dataclass(slots=True)
class NodePeerStat:
    """One row of `wg show wg0 dump` as returned by the agent."""

    public_key: str
    allowed_ips: list[str]
    latest_handshake: int
    rx_bytes: int
    tx_bytes: int


class NodeClient:
    """Async client for one node agent. Retries idempotent calls on transport errors / 5xx."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float | None = None,
        retries: int | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = base_url.rstrip("/")
        self._headers = {"X-Agent-Key": api_key}
        self._timeout = httpx.Timeout(timeout or settings.node_timeout_sec)
        self._retries = settings.node_retries if retries is None else retries
        self._transport = transport
        self._verify: str | bool = settings.node_ca_bundle or True

    @classmethod
    def for_server(cls, agent_url: str, agent_api_key_encrypted: str) -> NodeClient:
        """Build a client from a server row (decrypts the agent key)."""
        return cls(agent_url, decrypt_secret(agent_api_key_encrypted))

    async def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        last_exc: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                async with httpx.AsyncClient(
                    base_url=self.base_url,
                    headers=self._headers,
                    timeout=self._timeout,
                    transport=self._transport,
                    verify=self._verify,
                ) as client:
                    resp = await client.request(method, path, json=json)
                if resp.status_code >= 500:
                    raise NodeError(f"node returned {resp.status_code}")
                if resp.status_code >= 400:
                    # Client errors are not retried.
                    raise _NonRetryable(f"node rejected request: {resp.status_code}")
                return resp.json() if resp.content else None
            except _NonRetryable as exc:
                raise NodeError(str(exc)) from exc
            except (httpx.HTTPError, NodeError, ValueError) as exc:
                last_exc = exc
                if attempt < self._retries:
                    await asyncio.sleep(0.2 * (2**attempt))
        log.warning("node_request_failed", node=self.base_url, path=path, error=str(last_exc))
        raise NodeError(str(last_exc)) from last_exc

    async def health(self) -> dict[str, Any]:
        """GET /health."""
        return dict(await self._request("GET", "/health"))

    async def info(self) -> dict[str, Any]:
        """GET /info → public_key, listen_port, subnet, subnet6."""
        return dict(await self._request("GET", "/info"))

    async def add_peer(
        self,
        public_key: str,
        allowed_ip: str,
        allowed_ip6: str | None = None,
        rate_limit_mbps: int | None = None,
    ) -> None:
        """POST /peers (idempotent on the agent)."""
        body: dict[str, Any] = {"public_key": public_key, "allowed_ip": allowed_ip}
        if allowed_ip6:
            body["allowed_ip6"] = allowed_ip6
        if rate_limit_mbps:
            body["rate_limit_mbps"] = rate_limit_mbps
        await self._request("POST", "/peers", json=body)

    async def remove_peer(self, public_key: str) -> None:
        """DELETE /peers/{public_key} (idempotent on the agent)."""
        await self._request("DELETE", f"/peers/{quote(public_key, safe='')}")

    async def list_peers(self) -> list[NodePeerStat]:
        """GET /peers."""
        data = await self._request("GET", "/peers")
        return [
            NodePeerStat(
                public_key=p["public_key"],
                allowed_ips=list(p.get("allowed_ips", [])),
                latest_handshake=int(p.get("latest_handshake", 0)),
                rx_bytes=int(p.get("rx_bytes", 0)),
                tx_bytes=int(p.get("tx_bytes", 0)),
            )
            for p in data.get("peers", [])
        ]


class _NonRetryable(Exception):
    pass
