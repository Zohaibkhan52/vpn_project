"""WireGuard wrapper: exact argv, validation before execution, persistence, shaping."""

import base64
import json
from typing import Any

import pytest

from app.wireguard import Shaper, ValidationError, WireGuardError, validate_host_ip, validate_public_key

KEY = base64.b64encode(b"\x01" * 32).decode()
KEY2 = base64.b64encode(b"\x02" * 32).decode()


def test_validate_public_key() -> None:
    assert validate_public_key(KEY) == KEY
    for bad in ["", "x" * 44, KEY[:-1], base64.b64encode(b"\x01" * 31).decode(), KEY + "A", "-" + KEY[1:],
                "AAAA AAAA" + KEY[9:], f"{KEY[:40]}\n==", "$(reboot)" + KEY[9:]]:  # fmt: skip
        with pytest.raises(ValidationError):
            validate_public_key(bad)


def test_validate_host_ip() -> None:
    assert validate_host_ip("10.8.0.2", "10.8.0.0/22") == "10.8.0.2"
    for bad in [
        "10.8.0.0",
        "10.8.0.1",
        "10.8.3.255",
        "10.9.0.2",
        "fd42::2",
        "10.8.0.2/32",
        "not-an-ip",
        "10.8.0.2; rm -rf /",
    ]:
        with pytest.raises(ValidationError):
            validate_host_ip(bad, "10.8.0.0/22")
    assert validate_host_ip("fd42:42:42::2", "fd42:42:42::/64") == "fd42:42:42::2"


def test_add_peer_exact_args_and_persist(wg: Any, runner: Any, agent_settings: Any) -> None:
    wg.add_peer(KEY, "10.8.0.2", "fd42:42:42::2")
    assert runner.wg_calls() == [
        ["/usr/bin/wg", "set", "wg0", "peer", KEY, "allowed-ips", "10.8.0.2/32,fd42:42:42::2/128"]
    ]
    for kwargs in runner.kwargs:
        assert kwargs["shell"] is False and kwargs["timeout"] == 5.0 and kwargs["capture_output"] is True
    conf = open(agent_settings.config_path).read()
    assert conf.startswith("[Interface]\nPrivateKey = privkey\n")
    assert f"[Peer]\nPublicKey = {KEY}\nAllowedIPs = 10.8.0.2/32, fd42:42:42::2/128\n" in conf

    # idempotent: same call again yields the same state and file
    wg.add_peer(KEY, "10.8.0.2", "fd42:42:42::2")
    assert open(agent_settings.config_path).read() == conf


def test_invalid_input_runs_no_command(wg: Any, runner: Any) -> None:
    with pytest.raises(ValidationError):
        wg.add_peer("bad", "10.8.0.2")
    with pytest.raises(ValidationError):
        wg.add_peer(KEY, "10.8.0.1")
    with pytest.raises(ValidationError):
        wg.add_peer(KEY, "10.8.0.2", rate_mbps=0)
    with pytest.raises(ValidationError):
        wg.remove_peer("../../etc/passwd" + "A" * 28)
    assert runner.calls == []


def test_ip_conflict_rejected(wg: Any, runner: Any) -> None:
    wg.add_peer(KEY, "10.8.0.2")
    with pytest.raises(ValidationError, match="already assigned"):
        wg.add_peer(KEY2, "10.8.0.2")


def test_remove_peer_idempotent(wg: Any, runner: Any, agent_settings: Any) -> None:
    wg.add_peer(KEY, "10.8.0.2")
    assert wg.remove_peer(KEY) is True
    assert runner.wg_calls()[-1] == ["/usr/bin/wg", "set", "wg0", "peer", KEY, "remove"]
    calls_before = len(runner.wg_calls())
    assert wg.remove_peer(KEY) is False
    assert len(runner.wg_calls()) == calls_before  # nothing to remove
    assert "[Peer]" not in open(agent_settings.config_path).read()


def test_peers_dump_and_info(wg: Any, runner: Any) -> None:
    wg.add_peer(KEY, "10.8.0.2")
    peers = wg.peers()
    assert peers[0].public_key == KEY and peers[0].rx_bytes == 100 and peers[0].tx_bytes == 200
    assert peers[0].allowed_ips == ["10.8.0.2/32"] and peers[0].latest_handshake == 1700000000
    assert wg.is_up() and wg.listen_port() == 51820
    assert ["/usr/bin/wg", "show", "wg0", "dump"] in runner.calls


def test_command_failures(wg: Any, runner: Any) -> None:
    runner.fail_on = "set"
    with pytest.raises(WireGuardError):
        wg.add_peer(KEY, "10.8.0.2")
    runner.fail_on = None
    runner.timeout = True
    assert wg.is_up() is False
    with pytest.raises(WireGuardError):
        wg.public_key()


def test_shaping(wg: Any, runner: Any, agent_settings: Any) -> None:
    agent_settings.shaping_enabled = True
    wg.add_peer(KEY, "10.8.0.15", rate_mbps=10)
    tc = [c for c in runner.calls if c[0] == "/usr/sbin/tc"]
    assert ["/usr/sbin/tc", "qdisc", "replace", "dev", "wg0", "root", "handle", "1:", "htb", "default", "0"] in tc
    assert [
        "/usr/sbin/tc",
        "class",
        "replace",
        "dev",
        "wg0",
        "parent",
        "1:",
        "classid",
        "1:10",
        "htb",
        "rate",
        "10mbit",
        "ceil",
        "10mbit",
    ] in tc
    assert [
        "/usr/sbin/tc", "filter", "replace", "dev", "wg0", "parent", "1:", "protocol", "ip", "prio", "10",
        "handle", "0x10", "flower", "dst_ip", "10.8.0.15", "classid", "1:10",
    ] in tc  # fmt: skip
    state = json.loads(open(agent_settings.shaping_state_path).read())
    assert state == {KEY: {"ip": "10.8.0.15", "mbps": 10}}

    runner.calls.clear()
    assert Shaper(wg).restore() == 1
    assert any(c[1:3] == ["class", "replace"] for c in runner.calls)

    wg.remove_peer(KEY)
    assert ["/usr/sbin/tc", "class", "del", "dev", "wg0", "classid", "1:10"] in runner.calls
    assert json.loads(open(agent_settings.shaping_state_path).read()) == {}


def test_render_config_keeps_interface_section(wg: Any) -> None:
    current = "[Interface]\nPrivateKey = x\nPostUp = something\n\n[Peer]\nPublicKey = old\nAllowedIPs = 10.8.0.9/32\n"
    out = wg.render_config(current, [])
    assert out == "[Interface]\nPrivateKey = x\nPostUp = something\n"
