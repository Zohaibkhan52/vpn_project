"""Vercel entry point (demo only): exposes the control API's FastAPI `app`.

Set DEPLOY_TARGET=vercel so SQLAlchemy uses NullPool, the cache falls back to memory without
REDIS_URL, and scheduled jobs run through `/internal/cron/{job}` (see vercel.json).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "control_api"))

from app.main import app

__all__ = ["app"]
