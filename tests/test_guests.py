"""Exercise a public server in a separate process, with its own set of tables."""
import os
from pathlib import Path
import subprocess
import sys


def test_public_library(tmp_path):
    env = dict(os.environ, PUBLIC_GUESTS="true", DATA_DIR=str(tmp_path), DATABASE_URL="",
               EMBEDDINGS="simple", RERANK="false", SEMANTIC_CHUNKING="false",
               GEMINI_API_KEY="", QDRANT_URL="", RENDER="false", WORKSPACE_PASSWORD="old")
    subprocess.run([sys.executable, __file__], env=env, check=True)


def check_samples(alice, bob):
    """Public reading material has private questions and never takes up upload slots."""
    library = alice.get("/api/library").json()
    assert library["papers"] == []
    samples = library["samples"]
    assert [p["pages"] for p in samples] == [11, 13, 7]
    assert samples == bob.get("/api/library").json()["samples"]
    ids = [p["id"] for p in samples]
    for paper in samples:
        url = "/api/papers/" + paper["id"]
        pdf = alice.get(url + "/pdf")
        assert pdf.content.startswith(b"%PDF") and len(pdf.content) == paper["size"]
        assert alice.delete(url).status_code == 404
        assert alice.patch(url, json={"title": "Changed"}).status_code == 404
        assert alice.post(url + "/summary").json()["sources"]
    assert ids[1] in alice.get("/api/search?q=BM25&sample=true").json()
    assert alice.get("/api/search?q=BM25").json() == []
    answer = alice.post("/api/chat", json={
        "question": samples[1]["sample"]["question"], "paper_ids": [ids[1]],
    }).json()
    assert answer["sources"] and all(s["paper_id"] == ids[1] and 1 <= s["page"] <= 13
                                     for s in answer["sources"])
    assert bob.get("/api/analytics").json()["runs"] == []
    compared = alice.post("/api/compare", json={"paper_ids": ids}).json()
    assert len(compared["papers"]) == 3
    assert {s["paper_id"] for s in compared["sources"]} == set(ids)
    assert alice.delete("/api/workspace").status_code == 200
    assert alice.get("/api/library").json()["samples"] == samples


def check_isolation():
    import pymupdf
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app import guests, config, analysis
    from app.database import Session, Paper, Run
    from app.main import app

    def upload(browser, data):
        result = browser.post("/api/papers", files={"files": ("study.pdf", data, "application/pdf")})
        assert result.status_code == 200, result.text
        return result.json()["added"][0]["id"]

    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((30, 40), "We study solar energy. Results show solar efficiency reached 92 percent.")
        data = pdf.tobytes()

    with TestClient(app) as alice:
        bob = TestClient(app)
        assert alice.get("/").status_code == 200
        assert alice.get("/api/analytics").status_code == 401
        for browser in (alice, bob):
            response = browser.get("/api/library")
            assert response.json()["settings"]["guest"] is True
            assert "HttpOnly" in response.headers["set-cookie"]
            assert "no-store" in response.headers["cache-control"]
            assert "www-authenticate" not in response.headers
        assert alice.cookies.get(guests.COOKIE) != bob.cookies.get(guests.COOKIE)
        check_samples(alice, bob)

        folder = {"name": "Energy", "color": "blue"}
        folder_id = alice.post("/api/collections", json=folder).json()["id"]
        assert bob.get("/api/library").json()["collections"] == []
        assert bob.post("/api/collections", json=folder).status_code == 201
        assert bob.delete("/api/collections/" + folder_id).status_code == 404

        paper = upload(alice, data)
        url = "/api/papers/" + paper
        assert alice.patch(url, json={"collection_id": folder_id}).status_code == 200
        assert bob.get("/api/library").json()["papers"] == []
        assert bob.get("/api/search?q=solar").json() == []
        assert bob.get(url + "/pdf").status_code == 404
        assert bob.delete(url).status_code == 404
        assert bob.patch(url, json={"title": "Changed"}).status_code == 404
        assert bob.post(url + "/summary").status_code == 404

        query = {"question": "What was the solar efficiency?", "paper_ids": [paper]}
        assert bob.post("/api/chat", json=query).status_code == 404
        run = alice.post("/api/chat", json=query).json()
        assert run["sources"][0]["paper_id"] == paper
        assert bob.get("/api/analytics").json()["runs"] == []
        review = "/api/runs/" + run["id"]
        assert bob.put(review + "/review", json={"relevant": [paper]}).status_code == 404
        assert bob.post(review + "/ragas").status_code == 404
        assert "workspace_id" not in alice.get("/api/analytics").text

        other = upload(bob, data)
        assert paper != other
        assert bob.get("/api/search?q=solar").json() == [other]
        assert bob.patch("/api/papers/" + other, json={"collection_id": folder_id}).status_code == 404
        assert bob.post("/api/compare", json={"paper_ids": [paper, other]}).status_code == 404
        answer = bob.post("/api/chat", json={"question": query["question"]}).json()
        assert {s["paper_id"] for s in answer["sources"]} == {other}

        # Exercise the quota without ever contacting Gemini.
        config.API_KEY = "test"
        guests.DAILY_PER_GUEST = 1
        guests.DAILY_TOTAL = 2
        def offline(*args):
            raise ValueError("Simulated invalid model response")
        analysis.gemini_json = offline
        assert alice.post("/api/chat", json=query).status_code == 200
        assert alice.post("/api/chat", json=query).status_code == 429
        assert bob.post("/api/chat", json={"question": query["question"]}).status_code == 200
        guests.DAILY_PER_GUEST = 10
        assert alice.post("/api/chat", json=query).status_code == 429
        config.API_KEY = ""

        old_cookie = alice.cookies.get(guests.COOKIE)
        assert alice.delete("/api/workspace", headers={"sec-fetch-site": "cross-site"}).status_code == 403
        assert alice.delete("/api/workspace").status_code == 200
        assert alice.get("/api/library").json()["papers"] == []
        assert alice.cookies.get(guests.COOKIE) != old_cookie
        assert bob.get("/api/papers/" + other + "/pdf").status_code == 200
        assert len(bob.get("/api/analytics").json()["runs"]) == 2

        with Session() as db:
            assert db.get(Paper, paper) is None
            assert db.get(Run, run["id"]) is None
            owner = db.get(Paper, other).workspace_id
            db.get(guests.Guest, owner).expires = 1
            db.commit()
        assert bob.get("/api/papers/" + other + "/pdf").status_code == 401
        guests.clean_expired(app.state.index)
        with Session() as db:
            assert db.scalar(select(Paper)) is None
        bob.close()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    assert os.environ.get("PUBLIC_GUESTS") == "true" and os.environ.get("DATABASE_URL") == ""
    check_isolation()
