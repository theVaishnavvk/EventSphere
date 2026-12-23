import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def identifier(name):
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", name):
        raise ValueError("Invalid database name")
    return f"`{name}`"


def settings():
    name = os.environ["DB_NAME"]
    identifier(name)
    if not os.environ.get("DB_PASSWORD") or len(os.environ.get("SECRET_KEY", "")) < 32:
        raise RuntimeError("Configure DB_PASSWORD and a strong SECRET_KEY in .env")
    return dict(
        SECRET_KEY=os.environ["SECRET_KEY"],
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=128 * 1024,
        DB=dict(host=os.getenv("DB_HOST", "127.0.0.1"),
                port=int(os.getenv("DB_PORT", "3306")), database=name,
                user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                time_zone="+05:30", charset="utf8mb4", connection_timeout=5,
                sql_mode="STRICT_ALL_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ONLY_FULL_GROUP_BY"),
    )
