"""Node agent fixtures: a fake `subprocess.run` that emulates `wg` and `tc` and records every call."""

import os
import subprocess
from typing import Any

os.environ.setdefault("AGENT_API_KEY", "k" * 40)

import pytest

SERVER_PUB = "c2VydmVyLXB1YmxpYy1rZXktMzItYnl0ZXMtbG9uZyE="  # base64 of 32 bytes


class FakeRunner:
    """Emulates the subset of `wg`/`tc` the agent uses; records argument lists and kwargs."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.kwargs: list[dict[str, Any]] = []
        self.peers: dict[str, str] = {}
        self.fail_on: str | None = None
        self.timeout = False

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        self.kwargs.append(kwargs)
        if self.timeout:
            raise subprocess.TimeoutExpired(args, 5)
        if self.fail_on and self.fail_on in args:
            return subprocess.CompletedProcess(args, 1, "", "boom")
        out = ""
        if args[0].endswith("wg") and args[1] == "show":
            what = args[3]
            if what == "public-key":
                out = SERVER_PUB + "\n"
            elif what == "listen-port":
                out = "51820\n"
            elif what == "dump":
                lines = [f"privkey\t{SERVER_PUB}\t51820\toff"]
                for key, ips in self.peers.items():
                    lines.append(f"{key}\t(none)\t198.51.100.7:4242\t{ips}\t1700000000\t100\t200\t25")
                out = "\n".join(lines) + "\n"
        elif args[0].endswith("wg") and args[1] == "set":
            key = args[4]
            if args[5] == "remove":
                self.peers.pop(key, None)
            else:
                self.peers[key] = args[6]
        return subprocess.CompletedProcess(args, 0, out, "")

    def wg_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c[1] == "set"]


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner()


@pytest.fixture
def agent_settings(tmp_path: Any) -> Any:
    from app.config import AgentSettings

    conf = tmp_path / "wg0.conf"
    conf.write_text("[Interface]\nPrivateKey = privkey\nAddress = 10.8.0.1/22, fd42:42:42::1/64\nListenPort = 51820\n")
    return AgentSettings(
        api_key="k" * 40,
        config_path=str(conf),
        lock_path=str(tmp_path / "wg.lock"),
        shaping_state_path=str(tmp_path / "shaping.json"),
        wg_bin="/usr/bin/wg",
        tc_bin="/usr/sbin/tc",
    )


@pytest.fixture
def wg(agent_settings: Any, runner: FakeRunner) -> Any:
    from app.wireguard import WireGuard

    return WireGuard(agent_settings, runner=runner)
