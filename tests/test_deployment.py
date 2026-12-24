"""Deployment contract checks that do not require a database or Vercel account."""
import base64
import importlib
import json
import secrets
import ssl
import tomllib
from pathlib import Path

import pytest

from config import ROOT, settings


@pytest.fixture
def deployment(monkeypatch):
    for name in ("VERCEL_ENV", "DB_SSL_CA_B64"):
        monkeypatch.delenv(name, raising=False)
    for key, value in {
        "VERCEL": "1", "COOKIE_SECURE": "0", "SECRET_KEY": secrets.token_hex(32),
        "DB_HOST": "mysql.example.org", "DB_PORT": "25060", "DB_NAME": "eventsphere",
        "DB_USER": "example_app", "DB_PASSWORD": secrets.token_hex(24),
    }.items():
        monkeypatch.setenv(key, value)
    return monkeypatch


def test_remote_requires_ca_even_outside_vercel(deployment):
    for flag in ("1", "0"):
        deployment.setenv("VERCEL", flag)
        with pytest.raises(RuntimeError, match="DB_SSL_CA_B64"):
            settings()
    deployment.setenv("DB_HOST", "127.0.0.1")
    local = settings()
    assert "ssl_ca" not in local["DB"] and not local["SESSION_COOKIE_SECURE"]


@pytest.mark.parametrize("key,value", [
    ("DB_HOST", "mysql://bad/path"), ("DB_HOST", "example.org:4000"),
    ("DB_USER", "root"), ("DB_USER", "test.root"), ("DB_USER", " "), ("COOKIE_SECURE", "yes"),
    ("DB_HOST", ""), ("DB_HOST", "localhost"), ("DB_PORT", "65536"), ("DB_PORT", "bad"),
    ("DB_NAME", ""), ("DB_USER", ""), ("DB_PASSWORD", ""), ("SECRET_KEY", "short"),
    ("DB_SSL_CA_B64", "invalid!"), ("DB_SSL_CA_B64", base64.b64encode(b"not PEM").decode()),
])
def test_configuration_fails_closed(deployment, key, value):
    deployment.setenv(key, value)
    with pytest.raises(RuntimeError, match=key):
        settings()


def test_vercel_entrypoint_and_assets(deployment):
    # Use a public trust anchor from the OS, never a real deployment credential.
    der = ssl.create_default_context().get_ca_certs(binary_form=True)[0]
    pem = ssl.DER_cert_to_PEM_cert(der).encode()
    deployment.setenv("DB_SSL_CA_B64", base64.b64encode(pem).decode())
    deployment.setattr("mysql.connector.connect", lambda **kw: pytest.fail("Unexpected DB connection"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert project["project"]["dependencies"] == (ROOT / "requirements.txt").read_text().splitlines()
    version = (ROOT / ".python-version").read_text().strip()
    assert version == "3.12" and project["project"]["requires-python"] == f"=={version}.*"
    module, attr = project["tool"]["vercel"]["entrypoint"].split(":")
    vercel = json.loads((ROOT / "vercel.json").read_text())
    assert vercel["framework"] == "flask" and module + ".py" in vercel["functions"]
    app = getattr(importlib.import_module(module), attr)
    db = app.config["DB"]
    assert db["port"] == 25060 and db["host"] == "mysql.example.org"
    assert db["ssl_verify_cert"] and db["ssl_verify_identity"] and not db["ssl_disabled"]
    assert Path(db["ssl_ca"]).read_bytes() == pem
    assert app.config["SESSION_COOKIE_SECURE"] and not app.debug
    client = app.test_client()
    for asset in ("css/style.css", "js/script.js", "campus.svg", "css/planner.css", "js/planner.js"):
        with client.get("/static/" + asset) as response:
            assert response.status_code == 200
            assert response.data == (ROOT / "public/static" / asset).read_bytes()
    assert client.get("/.env").status_code == 404
    assert client.get("/config.py").status_code == 404
    assert client.post("/login").status_code == 400


@pytest.mark.parametrize("key", ["DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "SECRET_KEY"])
def test_missing_deployment_setting(deployment, key):
    deployment.delenv(key)
    with pytest.raises(RuntimeError, match=key):
        settings()


def test_starter_configuration(deployment):
    deployment.setenv("DB_HOST", "example.tidbcloud.com")
    deployment.delenv("DB_PORT")
    with pytest.raises(RuntimeError, match="prefix"):
        settings()
    deployment.setenv("DB_USER", "testprefix.campus_app")
    der = ssl.create_default_context().get_ca_certs(binary_form=True)[0]
    pem = ssl.DER_cert_to_PEM_cert(der).encode()
    deployment.setenv("DB_SSL_CA_B64", base64.b64encode(pem).decode())
    db = settings()["DB"]
    assert db["port"] == 4000 and db["user"] == "testprefix.campus_app"
    assert db["ssl_verify_cert"] and db["ssl_verify_identity"] and not db["ssl_disabled"]
    assert db["time_zone"] == "+05:30" and db["collation"] == "utf8mb4_unicode_ci"
    deployment.setenv("DB_SSL_CA_B64", base64.b64encode(pem + b"PRIVATE KEY").decode())
    with pytest.raises(RuntimeError, match="public PEM"):
        settings()
    deployment.setenv("VERCEL", "0")
    deployment.delenv("DB_HOST")
    deployment.delenv("DB_SSL_CA_B64")
    assert settings()["DB"]["port"] == 3306
