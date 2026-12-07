"""Node agent settings (environment variables prefixed with AGENT_)."""

from __future__ import annotations

import ipaddress
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    """Configuration for the node agent."""

    model_config = SettingsConfigDict(env_prefix="AGENT_", env_file="/etc/vpn-agent/agent.env", extra="ignore")

    api_key: str = Field(min_length=32)
    interface: str = Field(default="wg0", pattern=r"^[a-zA-Z0-9_.-]{1,15}$")
    config_path: str = "/etc/wireguard/wg0.conf"
    lock_path: str = "/run/vpn-agent/wg.lock"
    subnet: str = "10.8.0.0/22"
    subnet6: str = "fd42:42:42::/64"
    listen_port: int = 51820
    shaping_enabled: bool = False
    shaping_state_path: str = "/var/lib/vpn-agent/shaping.json"
    wg_bin: str = "/usr/bin/wg"
    tc_bin: str = "/usr/sbin/tc"
    command_timeout: float = 5.0
    log_level: str = "INFO"

    @field_validator("subnet")
    @classmethod
    def _v4(cls, v: str) -> str:
        net = ipaddress.ip_network(v, strict=True)
        if net.version != 4:
            raise ValueError("subnet must be IPv4")
        return str(net)

    @field_validator("subnet6")
    @classmethod
    def _v6(cls, v: str) -> str:
        if not v:
            return ""
        net = ipaddress.ip_network(v, strict=True)
        if net.version != 6:
            raise ValueError("subnet6 must be IPv6")
        return str(net)


@lru_cache
def get_settings() -> AgentSettings:
    """Cached settings."""
    return AgentSettings()
