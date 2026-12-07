"""Create an admin and print the TOTP provisioning URI: `python -m scripts.create_admin --email you@example.com`.

The password is read from ADMIN_PASSWORD or prompted (never passed on the command line).
"""

import argparse
import asyncio
import getpass
import os
import sys

from app.core.cache import get_cache
from app.db.session import dispose_engine, get_session_factory
from app.services.admin_auth_service import AdminAuthService


async def create(email: str, password: str) -> None:
    """Create the admin and print the otpauth:// URI (scan it with an authenticator app)."""
    async with get_session_factory()() as session:
        _, uri = await AdminAuthService(session, get_cache()).create_admin(email, password)
    await dispose_engine()
    print("Admin created. Add this to your authenticator app (shown once):")
    print(uri)
    try:
        import qrcode  # type: ignore[import-not-found]

        qr = qrcode.QRCode()
        qr.add_data(uri)
        qr.print_ascii(invert=True)
    except ImportError:
        print("(install `qrcode` to render a terminal QR code)")


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Password (min 12 chars): ")
    if len(password) < 12:
        sys.exit("password too short")
    asyncio.run(create(args.email, password))


if __name__ == "__main__":
    main()
