"""Tests must never write to your real library or call Gemini."""
import os
import tempfile

import pymupdf
import pytest
from fastapi.testclient import TestClient

sandbox = tempfile.TemporaryDirectory()
os.environ.update(DATA_DIR=sandbox.name, DATABASE_URL="", QDRANT_URL="", LOAD_EXAMPLES="false",
                  WORKSPACE_PASSWORD="", RENDER="false", PUBLIC_GUESTS="false",
                  GEMINI_API_KEY="", EMBEDDINGS="simple", RERANK="false", SEMANTIC_CHUNKING="false")

from app.database import Base, engine
from app.main import app


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    with TestClient(app) as browser:
        yield browser


def pdf_bytes(title, *pages):
    with pymupdf.open() as doc:
        for text in pages:
            doc.new_page().insert_textbox((50, 50, 550, 760), text, fontsize=11)
        doc.set_metadata({"title": title, "author": "Ada Researcher", "creationDate": "D:20240601"})
        return doc.tobytes()


@pytest.fixture
def papers(client):
    left = pdf_bytes("Solar study",
                     "We study solar panels and collect hourly measurements. We use rooftop sensors.",
                     "Our results show that solar efficiency reached 92 percent. A limitation is the short trial.")
    right = pdf_bytes("Wind study",
                      "We study offshore turbines. Our method uses coastal sensors. Wind energy output doubled.")
    response = client.post("/api/papers", files=[
        ("files", ("left.pdf", left, "application/pdf")),
        ("files", ("right.pdf", right, "application/pdf")),
    ])
    assert response.status_code == 200
    assert response.json()["errors"] == []
    return response.json()["added"]
