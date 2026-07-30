from __future__ import annotations

import os
from pathlib import Path


V2_EDITION = "v2"


def app_root() -> Path:
    return Path(__file__).resolve().parents[2]


def app_edition() -> str:
    return os.getenv("APP_EDITION", V2_EDITION).strip().lower() or V2_EDITION


def is_v2() -> bool:
    return app_edition() == V2_EDITION


def default_database_path() -> Path:
    directory = "data-v2" if is_v2() else "data"
    filename = "app-v2.db" if is_v2() else "app.db"
    return app_root() / directory / filename


def default_uploads_path() -> Path:
    return app_root() / ("uploads-v2" if is_v2() else "uploads")


def default_exports_path() -> Path:
    return app_root() / ("exports-v2" if is_v2() else "exports")
