"""Check that a hosted workspace is private even when a URL is guessed."""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app


def test_sign_in_protects_the_entire_workspace(client, papers, monkeypatch):
    monkeypatch.setattr(config, "WORKSPACE_PASSWORD", "a-test-only-password")
    url = "/api/papers/" + papers[0]["id"] + "/pdf"
    for path in ["/", "/api/library", url, "/api/analytics", "/docs", "/openapi.json"]:
        result = client.get(path)
        assert result.status_code == 401
        assert result.headers["www-authenticate"].startswith("Basic ")
    assert client.post("/api/chat", json={"question": "Explain"}).status_code == 401
    assert client.delete(url.removesuffix("/pdf")).status_code == 401
    assert client.get("/api/library", auth=("researcher", "incorrect")).status_code == 401
    assert client.get("/healthz").json() == {"status": "ok"}

    client.auth = ("researcher", "a-test-only-password")
    assert client.get("/").status_code == 200
    assert client.get(url).content.startswith(b"%PDF")
    library = client.get("/api/library")
    assert "no-store" in library.headers["cache-control"]
    assert config.WORKSPACE_PASSWORD not in library.text
    assert client.post("/api/chat", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_render_requires_password_and_database(monkeypatch):
    monkeypatch.setattr(config, "ON_RENDER", True)
    with pytest.raises(RuntimeError, match="WORKSPACE_PASSWORD"), TestClient(app):
        pass
    monkeypatch.setattr(config, "WORKSPACE_PASSWORD", "test")
    with pytest.raises(RuntimeError, match="DATABASE_URL"), TestClient(app):
        pass


def test_render_database_uses_the_installed_driver():
    address = "db.example.org:5432/research?sslmode=require"
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg://"):
        assert config.database_url(prefix + address) == "postgresql+psycopg://" + address
    assert config.database_url("").startswith("sqlite:///")
