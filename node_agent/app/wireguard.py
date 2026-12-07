"""WireGuard / tc wrapper. The ONLY place that executes commands: `shell=False`, strict validation, timeouts."""

from __future__ import annotations

import base64
import binascii
import contextlib
import ipaddress
import json
import os
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.config import AgentSettings

try:  # pragma: no cover - platform dependent
    import fcntl
except ImportError:  # pragma: no cover - Windows dev machines
    fcntl = None  # type: ignore[assignment]

Runner = Callable[..., subprocess.CompletedProcess[str]]


class WireGuardError(Exception):
    """A wg/tc command failed."""


class ValidationError(ValueError):
    """Invalid input (rejected before any command runs)."""


@dataclass(slots=True)
class PeerInfo:
    """One peer from `wg show <if> dump`."""

    public_key: str
    endpoint: str | None
    allowed_ips: list[str]
    latest_handshake: int
    rx_bytes: int
    tx_bytes: int


def validate_public_key(key: str) -> str:
    """Accept only canonical base64 of exactly 32 bytes."""
    if not isinstance(key, str) or len(key) != 44 or not key.endswith("="):
        raise ValidationError("invalid public key")
    try:
        raw = base64.b64decode(key, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationError("invalid public key") from exc
    if len(raw) != 32 or base64.b64encode(raw).decode() != key:
        raise ValidationError("invalid public key")
    return key


def validate_host_ip(ip: str, subnet: str) -> str:
    """Validate a single host address inside `subnet` (not network/broadcast/gateway)."""
    try:
        addr = ipaddress.ip_address(ip)
        net = ipaddress.ip_network(subnet, strict=True)
    except ValueError as exc:
        raise ValidationError("invalid ip") from exc
    if addr.version != net.version or addr not in net:
        raise ValidationError("ip outside subnet")
    if addr == net.network_address or (net.version == 4 and addr == net.broadcast_address):
        raise ValidationError("ip is not a host address")
    if addr == net.network_address + 1:
        raise ValidationError("ip is the gateway address")
    return str(addr)


class WireGuard:
    """Manage peers on one WireGuard interface and persist them to its config file."""

    def __init__(self, settings: AgentSettings, runner: Runner = subprocess.run) -> None:
        self.s = settings
        self._runner = runner
        self._lock = threading.Lock()

    # ------------------------------------------------------------ commands
    def _run(self, args: list[str], *, check: bool = True) -> str:
        try:
            proc = self._runner(
                args, shell=False, timeout=self.s.command_timeout, capture_output=True, text=True, check=False
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise WireGuardError(f"{Path(args[0]).name} failed: {type(exc).__name__}") from exc
        if check and proc.returncode != 0:
            raise WireGuardError(f"{Path(args[0]).name} exited {proc.returncode}: {(proc.stderr or '').strip()[:200]}")
        return proc.stdout or ""

    def _wg(self, *args: str) -> str:
        return self._run([self.s.wg_bin, *args])

    # -------------------------------------------------------------- reads
    def is_up(self) -> bool:
        """Whether the interface exists."""
        try:
            self._wg("show", self.s.interface, "public-key")
            return True
        except WireGuardError:
            return False

    def public_key(self) -> str:
        """Interface public key."""
        return validate_public_key(self._wg("show", self.s.interface, "public-key").strip())

    def listen_port(self) -> int:
        """Interface listen port."""
        out = self._wg("show", self.s.interface, "listen-port").strip()
        return int(out) if out.isdigit() else self.s.listen_port

    def peers(self) -> list[PeerInfo]:
        """Parse `wg show <if> dump` (first line is the interface)."""
        lines = self._wg("show", self.s.interface, "dump").strip().splitlines()
        result: list[PeerInfo] = []
        for line in lines[1:]:
            cols = line.split("\t")
            if len(cols) < 8:
                continue
            result.append(
                PeerInfo(
                    public_key=cols[0],
                    endpoint=None if cols[2] == "(none)" else cols[2],
                    allowed_ips=[] if cols[3] == "(none)" else cols[3].split(","),
                    latest_handshake=int(cols[4] or 0),
                    rx_bytes=int(cols[5] or 0),
                    tx_bytes=int(cols[6] or 0),
                )
            )
        return result

    # ------------------------------------------------------------- writes
    def add_peer(self, public_key: str, ip4: str, ip6: str | None = None, rate_mbps: int | None = None) -> None:
        """Add or update a peer (idempotent), apply optional shaping, persist."""
        key = validate_public_key(public_key)
        ip4 = validate_host_ip(ip4, self.s.subnet)
        allowed = [f"{ip4}/32"]
        if ip6:
            if not self.s.subnet6:
                raise ValidationError("ipv6 not enabled on this node")
            allowed.append(f"{validate_host_ip(ip6, self.s.subnet6)}/128")
        if rate_mbps is not None and not 1 <= rate_mbps <= 10000:
            raise ValidationError("invalid rate")
        with self._lock:
            # Another peer must not hold the same address (would hijack its traffic).
            for peer in self.peers():
                if peer.public_key != key and f"{ip4}/32" in peer.allowed_ips:
                    raise ValidationError("ip already assigned to another peer")
            self._wg("set", self.s.interface, "peer", key, "allowed-ips", ",".join(allowed))
            if self.s.shaping_enabled:
                shaper = Shaper(self)
                if rate_mbps:
                    shaper.apply(key, ip4, rate_mbps)
                else:
                    shaper.remove(key)
            self.persist()

    def remove_peer(self, public_key: str) -> bool:
        """Remove a peer (idempotent). Returns True if it existed."""
        key = validate_public_key(public_key)
        with self._lock:
            existed = any(p.public_key == key for p in self.peers())
            if existed:
                self._wg("set", self.s.interface, "peer", key, "remove")
            if self.s.shaping_enabled:
                Shaper(self).remove(key)
            self.persist()
            return existed

    # -------------------------------------------------------- persistence
    @contextlib.contextmanager
    def _file_lock(self) -> Iterator[None]:
        lock_path = Path(self.s.lock_path)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+") as fh:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def render_config(self, current: str, peers: list[PeerInfo]) -> str:
        """Keep everything before the first [Peer] section and rewrite peers from live state."""
        head_lines: list[str] = []
        for line in current.splitlines():
            if line.strip().lower() == "[peer]":
                break
            head_lines.append(line)
        head = "\n".join(head_lines).rstrip() + "\n"
        blocks = [
            f"\n[Peer]\nPublicKey = {p.public_key}\nAllowedIPs = {', '.join(p.allowed_ips)}\n"
            for p in sorted(peers, key=lambda p: p.public_key)
            if p.allowed_ips
        ]
        return head + "".join(blocks)

    def persist(self) -> None:
        """Atomically rewrite the config file (temp file + fsync + rename) under a file lock."""
        path = Path(self.s.config_path)
        with self._file_lock():
            current = path.read_text() if path.exists() else ""
            content = self.render_config(current, self.peers())
            fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".wg-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as fh:
                    fh.write(content)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.chmod(tmp, 0o600)
                os.replace(tmp, path)
            except BaseException:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
                raise


class Shaper:
    """Per-peer bandwidth caps with tc: HTB class for download, ingress police for upload."""

    def __init__(self, wg: WireGuard) -> None:
        self.wg = wg
        self.s = wg.s

    def _tc(self, *args: str, check: bool = True) -> None:
        self.wg._run([self.s.tc_bin, *args], check=check)

    def _class_id(self, ip4: str) -> int:
        net = ipaddress.ip_network(self.s.subnet)
        return int(ipaddress.ip_address(ip4)) - int(net.network_address) + 1

    def _state(self) -> dict[str, Any]:
        path = Path(self.s.shaping_state_path)
        return json.loads(path.read_text()) if path.exists() else {}

    def _save(self, state: dict[str, Any]) -> None:
        path = Path(self.s.shaping_state_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        os.replace(tmp, path)

    def ensure_root(self) -> None:
        """Create the root HTB (unclassified traffic is not shaped) and the ingress qdisc."""
        iface = self.s.interface
        self._tc("qdisc", "replace", "dev", iface, "root", "handle", "1:", "htb", "default", "0")
        self._tc("qdisc", "replace", "dev", iface, "handle", "ffff:", "ingress")

    def apply(self, public_key: str, ip4: str, mbps: int) -> None:
        """Cap a peer to `mbps` in both directions."""
        self.ensure_root()
        iface, cid = self.s.interface, self._class_id(ip4)
        rate = f"{int(mbps)}mbit"
        self._tc(
            "class", "replace", "dev", iface, "parent", "1:", "classid", f"1:{cid:x}", "htb", "rate", rate, "ceil", rate
        )
        self._tc(
            "filter", "replace", "dev", iface, "parent", "1:", "protocol", "ip", "prio", "10",
            "handle", f"0x{cid:x}", "flower", "dst_ip", ip4, "classid", f"1:{cid:x}",
        )  # fmt: skip
        self._tc(
            "filter", "replace", "dev", iface, "parent", "ffff:", "protocol", "ip", "prio", "10",
            "handle", f"0x{cid:x}", "flower", "src_ip", ip4,
            "action", "police", "rate", rate, "burst", "256k", "conform-exceed", "drop",
        )  # fmt: skip
        state = self._state()
        state[public_key] = {"ip": ip4, "mbps": int(mbps)}
        self._save(state)

    def remove(self, public_key: str) -> None:
        """Remove a peer's caps (ignores missing rules)."""
        state = self._state()
        entry = state.pop(public_key, None)
        if entry is None:
            return
        iface, cid = self.s.interface, self._class_id(entry["ip"])
        handle = f"0x{cid:x}"
        self._tc(
            "filter",
            "del",
            "dev",
            iface,
            "parent",
            "1:",
            "protocol",
            "ip",
            "prio",
            "10",
            "handle",
            handle,
            "flower",
            check=False,
        )
        self._tc(
            "filter",
            "del",
            "dev",
            iface,
            "parent",
            "ffff:",
            "protocol",
            "ip",
            "prio",
            "10",
            "handle",
            handle,
            "flower",
            check=False,
        )
        self._tc("class", "del", "dev", iface, "classid", f"1:{cid:x}", check=False)
        self._save(state)

    def restore(self) -> int:
        """Re-apply saved caps after a reboot (tc rules are not persistent)."""
        live = {p.public_key for p in self.wg.peers()}
        state = self._state()
        applied = 0
        for key, entry in list(state.items()):
            if key in live:
                self.apply(key, entry["ip"], int(entry["mbps"]))
                applied += 1
            else:
                state.pop(key)
        self._save(state)
        return applied


def peer_to_dict(peer: PeerInfo) -> dict[str, Any]:
    """JSON-friendly peer."""
    return asdict(peer)
