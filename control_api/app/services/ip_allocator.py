"""Per-server IP allocation (lowest free host) guarded by a Postgres advisory lock."""

from __future__ import annotations

import asyncio
import ipaddress
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import PeerRepository

# In-process locks used when the database has no advisory locks (SQLite in tests / demo).
_local_locks: dict[uuid.UUID, asyncio.Lock] = {}


class SubnetExhaustedError(Exception):
    """No free host address is left in the server subnet."""


def _lock_key(server_id: uuid.UUID) -> int:
    """Signed 64-bit advisory lock key derived from the server id."""
    return int.from_bytes(server_id.bytes[:8], "big", signed=True)


@asynccontextmanager
async def server_ip_lock(session: AsyncSession, server_id: uuid.UUID) -> AsyncIterator[None]:
    """Serialise allocation per server until the surrounding transaction ends.

    On Postgres a transaction-scoped advisory lock is taken (released on commit/rollback).
    Callers must therefore commit or roll back *inside* this context.
    """
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _lock_key(server_id)})
        yield
        return
    lock = _local_locks.setdefault(server_id, asyncio.Lock())
    async with lock:
        yield


def pick_lowest_free(subnet: str, used: Iterable[str]) -> str:
    """Return the lowest host IP in `subnet`, skipping network, the .1 gateway, broadcast and `used`."""
    net = ipaddress.ip_network(subnet, strict=False)
    if net.version != 4:
        raise ValueError("server subnet must be IPv4")
    used_ints = {int(ipaddress.ip_address(ip)) for ip in used}
    first = int(net.network_address) + 2  # .0 network, .1 gateway (wg0 on the node)
    last = int(net.broadcast_address) - 1
    for candidate in range(first, last + 1):
        if candidate not in used_ints:
            return str(ipaddress.IPv4Address(candidate))
    raise SubnetExhaustedError(subnet)


def ipv6_for(ipv4: str, subnet4: str, subnet6: str | None) -> str | None:
    """Map an IPv4 host to the same host offset inside the server's IPv6 ULA subnet."""
    if not subnet6:
        return None
    net4 = ipaddress.ip_network(subnet4, strict=False)
    net6 = ipaddress.ip_network(subnet6, strict=False)
    offset = int(ipaddress.ip_address(ipv4)) - int(net4.network_address)
    return str(net6.network_address + offset)


async def allocate_ip(session: AsyncSession, server_id: uuid.UUID, subnet: str) -> str:
    """Allocate the lowest free IPv4 in a server subnet. Call inside `server_ip_lock`."""
    used = await PeerRepository(session).used_ips(server_id)
    return pick_lowest_free(subnet, used)
