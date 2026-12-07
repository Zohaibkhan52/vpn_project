"""Seed plans and (optionally) a sample server: `python -m scripts.seed [--sample-server]`."""

import argparse
import asyncio

from app.core.config import get_settings
from app.core.security import encrypt_secret, generate_wg_keypair
from app.db.session import dispose_engine, get_session_factory
from app.models import Plan, Server
from app.models.enums import ServerStatus
from app.repositories import PlanRepository

PLANS = [
    {"code": "free", "name": "Free", "max_devices": 1, "allows_premium_servers": False,
     "free_session_minutes": None, "free_daily_data_mb": None},
    {"code": "monthly", "name": "Premium Monthly", "max_devices": 3, "allows_premium_servers": True,
     "store_product_id_android": "vpn_premium_monthly", "store_product_id_ios": "vpn.premium.monthly"},
    {"code": "yearly", "name": "Premium Yearly", "max_devices": 5, "allows_premium_servers": True,
     "store_product_id_android": "vpn_premium_yearly", "store_product_id_ios": "vpn.premium.yearly"},
]  # fmt: skip


async def seed(sample_server: bool) -> None:
    """Upsert plans; insert a sample (maintenance) server for local development."""
    async with get_session_factory()() as session:
        repo = PlanRepository(session)
        for data in PLANS:
            plan = await repo.get_by_code(str(data["code"]))
            if plan is None:
                session.add(Plan(**data))
                print(f"created plan {data['code']}")
            else:
                for key, value in data.items():
                    setattr(plan, key, value)
                print(f"updated plan {data['code']}")
        if sample_server:
            session.add(
                Server(
                    name="Sample 1",
                    country_code="DE",
                    city="Frankfurt",
                    hostname="sample.invalid",
                    public_ip="192.0.2.10",
                    wg_port=51820,
                    wg_public_key=generate_wg_keypair()[1],
                    subnet="10.8.0.0/22",
                    ipv6_subnet="fd42:42:42::/64",
                    dns=get_settings().wg_default_dns,
                    agent_url="https://192.0.2.10:8443",
                    agent_api_key_encrypted=encrypt_secret("sample-agent-key-not-real-000000000000"),
                    status=ServerStatus.MAINTENANCE,
                    is_active=True,
                )
            )
            print("created sample server (status=maintenance; register real nodes via the admin API)")
        await session.commit()
    await dispose_engine()


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-server", action="store_true")
    asyncio.run(seed(parser.parse_args().sample_server))


if __name__ == "__main__":
    main()
