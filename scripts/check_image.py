"""Exercise real CPU retrieval and RAGAS offline during the Docker build."""
import os
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient


def fake_gemini(instructions, prompt):
    # The two RAGAS steps ask for claims, then for evidence verdicts.
    if "StatementGeneratorOutput" in instructions:
        return {"statements": ["SBERT produces embeddings."]}
    return {"statements": [{"statement": "SBERT produces embeddings.",
                            "reason": "Described in the abstract.", "verdict": 1}]}


def check():
    from app import analysis, config
    from app.main import app

    with TestClient(app) as client:
        library = client.get("/api/library").json()
        assert library["settings"]["semantic"] and library["settings"]["rerank"]
        sample = library["samples"][0]
        result = client.post("/api/chat", json={
            "question": sample["sample"]["question"], "paper_ids": [sample["id"]],
        }).json()
        assert result["sources"] and all(s["paper_id"] == sample["id"] for s in result["sources"])
        assert any(s["page"] == 1 for s in result["sources"])
        config.API_KEY = "offline-test"
        analysis.gemini_json = fake_gemini
        review = client.post("/api/runs/" + result["id"] + "/ragas",
                             json={"relevant": [sample["id"]]}).json()
        assert review["precision"] == review["recall"] == review["faithfulness"] == 1
        assert client.get("/api/analytics").is_success


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        os.environ.update(DATA_DIR=folder, DATABASE_URL="", QDRANT_URL="", GEMINI_API_KEY="",
                          PUBLIC_GUESTS="true", RENDER="false", LOAD_EXAMPLES="false")
        check()
    if os.name == "posix":
        import resource
        print("Docker smoke test passed. Peak memory (KiB)", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
