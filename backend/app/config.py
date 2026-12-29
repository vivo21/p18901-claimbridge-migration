from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("CLAIMBRIDGE_DB", str(ROOT / "var" / "claimbridge.sqlite3"))).resolve()
LEGACY_DB_PATH = Path(
    os.environ.get("CLAIMBRIDGE_LEGACY_DB", str(ROOT / "legacy" / "claimbridge.db"))
).resolve()
FRONTEND_DIST = ROOT / "frontend" / "dist"
SCHEMA_VERSION = 2
