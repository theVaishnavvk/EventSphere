import atexit
import base64
import os
import re
import ssl
import tempfile
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent


def on_vercel():
    return os.getenv("VERCEL") == "1" or bool(os.getenv("VERCEL_ENV"))


if not on_vercel():
    load_dotenv(ROOT / ".env", interpolate=False)


LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def tidb_cloud(host):
    return host.lower().rstrip(".").endswith(".tidbcloud.com")


def identifier(name):
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", name):
        raise ValueError("Invalid database name")
    return f"`{name}`"


@lru_cache(maxsize=1)
def ca_file(encoded):
    """Connector/Python requires a path. Only the temporary directory is writable on Vercel."""
    try:
        pem = base64.b64decode(encoded, validate=True).decode("ascii")
        if "PRIVATE KEY" in pem or "-----BEGIN CERTIFICATE-----" not in pem:
            raise ValueError
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=pem)
    except (ValueError, ssl.SSLError):
        raise RuntimeError("DB_SSL_CA_B64 must encode a public PEM CA bundle") from None
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".pem", delete=False) as ca:
        atexit.register(Path(ca.name).unlink, missing_ok=True)
        ca.write(pem.encode("ascii"))
    return ca.name


def settings():
    deployed = on_vercel()
    host = os.getenv("DB_HOST", "" if deployed else "127.0.0.1").strip()
    local = host.lower() in LOOPBACK
    if (not host or (deployed and local) or
            (not local and not re.fullmatch(r"[a-zA-Z0-9.-]+", host))):
        raise RuntimeError("Set DB_HOST to the MySQL provider hostname")
    try:
        port = int(os.getenv("DB_PORT", "4000" if tidb_cloud(host) else "3306"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise RuntimeError("DB_PORT must be between 1 and 65535") from None
    if not all(os.getenv(key, "").strip() for key in ("DB_NAME", "DB_USER", "DB_PASSWORD")):
        raise RuntimeError("Configure DB_NAME, DB_USER and DB_PASSWORD")
    user = os.environ["DB_USER"]
    if user != user.strip() or user.lower().split(".")[-1] == "root":
        raise RuntimeError("DB_USER must be a restricted application account")
    if tidb_cloud(host) and not re.fullmatch(r"[^.\s]+\.\S+", user):
        raise RuntimeError("DB_USER must include the TiDB Cloud Starter account prefix")
    if os.getenv("COOKIE_SECURE", "0") not in {"0", "1"}:
        raise RuntimeError("COOKIE_SECURE must be 0 or 1")
    if len(os.getenv("SECRET_KEY", "").strip()) < 32:
        raise RuntimeError("Configure a random SECRET_KEY of at least 32 characters")
    name = os.environ["DB_NAME"]
    identifier(name)
    tls = {}
    ca = os.getenv("DB_SSL_CA_B64", "").strip()
    if ca:
        tls = dict(ssl_ca=ca_file(ca), ssl_disabled=False,
                   ssl_verify_cert=True, ssl_verify_identity=True)
    elif deployed or not local:
        raise RuntimeError("DB_SSL_CA_B64 is required for remote MySQL")
    return dict(
        SECRET_KEY=os.environ["SECRET_KEY"],
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=deployed or os.getenv("COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=128 * 1024,
        DB=dict(host=host, port=port, database=name, **tls,
                user=user, password=os.environ["DB_PASSWORD"],
                time_zone="+05:30", charset="utf8mb4", collation="utf8mb4_unicode_ci",
                connection_timeout=5,
                sql_mode="STRICT_ALL_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ONLY_FULL_GROUP_BY"),
    )
