import json

import httpx
import pytest

from app import config
from app.analysis import MISSING
from app.database import Run
from app.metrics import grade
from app.retrieval import queries
from conftest import pdf_bytes


@pytest.mark.parametrize("failure", ["temporary", "timeout", "quota"])
def test_gemini_retries_only_temporary_failures(client, papers, monkeypatch, failure):
    from app import analysis

    calls = []

    def request(url, headers, json, timeout):
        calls.append(url)
        assert timeout.read <= 20 and timeout.connect <= 5
        assert json["reasoning_effort"] == "minimal"
        if failure == "quota":
            return httpx.Response(429, request=httpx.Request("POST", url))
        if failure == "timeout" or len(calls) == 1:
            raise httpx.ReadTimeout("No response")
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": '{"Answer":[{"text":"92 percent.","citations":[1]}]}'}}]
        })

    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(config, "MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setattr(analysis, "sleep", lambda seconds: None)
    monkeypatch.setattr(httpx, "post", request)
    data = client.post("/api/chat", json={"question": "What was solar efficiency?"}).json()
    if failure == "temporary":
        assert len(calls) == 2 and data["mode"] == "Gemini"
    elif failure == "timeout":
        assert len(calls) == 2 and "timed out" in data["warning"]
        assert data["mode"] == "Local excerpts" and data["sources"]
    else:
        assert len(calls) == 1 and "429" in data["warning"]


def test_library_and_search(client, papers):
    first = papers[0]
    assert (first["authors"], first["year"], first["pages"]) == ("Ada Researcher", 2024, 2)
    assert client.get("/api/search?q=EFFICIENCY").json() == [first["id"]]
    assert client.get("/api/search?q=%25").json() == []
    assert len(client.get("/api/library").json()["papers"]) == 2
    assert client.get(f"/api/papers/{first['id']}/pdf").content.startswith(b"%PDF")
    assert "pdf" not in first and "digest" not in first
    assert client.get("/").status_code == 200


def test_upload_handles_partial_failure_and_duplicates(client):
    good = pdf_bytes("Readable", "An abstract about solar power.")
    files = [("good", good), ("copy", good), ("notpdf", b"wrong type"),
             ("scan", pdf_bytes("Empty", "")), ("broken", b"%PDF-1.4\nbad")]
    response = client.post("/api/papers", files=[
        ("files", (name + ".pdf", content, "application/pdf")) for name, content in files
    ]).json()
    assert len(response["added"]) == 1
    assert len(response["errors"]) == 4
    assert "already" in response["errors"][0]["message"]


def test_collections_and_edits(client, papers):
    data = {"name": "Energy", "color": "blue"}
    key = client.post("/api/collections", json=data).json()["id"]
    assert client.post("/api/collections", json=data).status_code == 409
    url = "/api/papers/" + papers[0]["id"]
    update = client.patch(url, json={"title": "Edited", "starred": True, "collection_id": key})
    assert update.json()["starred"]
    assert client.patch(url, json={"title": " "}).status_code == 422
    assert client.patch(url, json={"collection_id": "bad"}).status_code == 404
    client.delete("/api/collections/" + key)
    library = client.get("/api/library").json()
    assert len(library["papers"]) == 2
    assert all(p["collection_id"] is None for p in library["papers"])


def test_scoped_chat_and_review(client, papers):
    key = papers[0]["id"]
    run = client.post("/api/chat", json={"question": "What was solar efficiency?", "paper_ids": [key]}).json()
    assert "92 percent" in run["sections"]["Answer"]
    assert run["sources"][0]["page"] == 2
    assert all(s["paper_id"] == key for s in run["sources"])
    stats = client.get("/api/analytics").json()
    assert stats["chart"]["data"][0]["y"] == [run["latency_ms"]]
    assert stats["averages"]["recall"] is None
    url = "/api/runs/" + run["id"]
    assert client.put(url + "/review", json={"relevant": [papers[1]["id"]]}).status_code == 422
    assert client.post(url + "/ragas").status_code == 503
    graded = client.put(url + "/review", json={"relevant": [key], "faithfulness": 0.8}).json()
    assert graded["precision"] == graded["recall"] == 1
    assert client.get("/api/analytics").json()["averages"]["faithfulness"] == 0.8
    assert client.delete("/api/papers/" + key).status_code == 200
    assert client.get("/api/analytics").json()["runs"] == []
    assert client.get(f"/api/papers/{key}/pdf").status_code == 404


def test_unknown_query_and_invalid_scope(client, papers):
    run = client.post("/api/chat", json={"question": "Quasars?"}).json()
    assert run["sources"] == [] and run["sections"]["Answer"] == MISSING
    assert client.post("/api/chat", json={"question": " "}).status_code == 422
    assert client.post("/api/chat", json={"question": "Solar?", "paper_ids": ["missing"]}).status_code == 404


def test_summary_and_comparison(client, papers):
    ids = [p["id"] for p in papers]
    summary = client.post(f"/api/papers/{ids[0]}/summary").json()
    assert "92 percent" in summary["sections"]["Findings"]
    assert "short trial" in summary["sections"]["Limitations"]
    result = client.post("/api/compare", json={"paper_ids": ids}).json()
    assert len(result["papers"]) == 2
    assert set(result["sections"]) == {"Similarities", "Differences"}
    assert {s["paper_id"] for s in result["sources"]} == set(ids)
    assert client.post("/api/compare", json={"paper_ids": [ids[0]] * 2}).status_code == 422


def test_grading_counts_papers_once():
    run = Run(sources=[{"paper_id": i} for i in ["a", "a", "b"]])
    grade(run, ["a", "c", "d"])
    assert run.precision == 0.5 and run.recall == pytest.approx(1 / 3)


def test_ragas_calculates_all_three_in_one_request(client, papers, monkeypatch):
    from app import main

    run = client.post("/api/chat", json={"question": "Solar efficiency?"}).json()
    url = "/api/runs/" + run["id"]
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(main, "find_spec", lambda name: True)
    monkeypatch.setattr(main.metrics, "ragas_score", lambda run: 1.0)

    # Only the solar paper matched, but the reviewer expected both papers.
    labels = {"relevant": [p["id"] for p in papers]}
    scored = client.post(url + "/ragas", json=labels).json()
    assert scored["precision"] == 1.0 and scored["recall"] == 0.5
    assert scored["faithfulness"] == 1.0 and scored["judge"] == "RAGAS"
    assert sorted(labels["relevant"]) == scored["relevant"]

    # A new checkbox selection must replace previous labels, including a zero score.
    changed = client.post(url + "/ragas", json={"relevant": [papers[1]["id"]]}).json()
    assert changed["precision"] == changed["recall"] == 0
    reviewed = client.put(url + "/review", json=labels).json()
    assert reviewed["judge"] == "RAGAS" and reviewed["faithfulness"] == 1.0

    assert client.post(url + "/ragas").status_code == 200
    averages = client.get("/api/analytics").json()["averages"]
    assert averages["precision"] == 1.0 and averages["recall"] == 0.5


def test_ragas_requires_valid_labels_before_calling_gemini(client, papers, monkeypatch):
    from app import main

    run = client.post("/api/chat", json={"question": "Solar efficiency?", "paper_ids": [papers[0]["id"]]}).json()
    url = "/api/runs/" + run["id"] + "/ragas"
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(main, "find_spec", lambda name: True)
    monkeypatch.setattr(main.metrics, "ragas_score", lambda run: pytest.fail("Unexpected model call"))
    assert client.post(url).status_code == 422
    assert client.post(url, json={"relevant": []}).status_code == 422
    assert client.post(url, json={"relevant": [papers[1]["id"]]}).status_code == 422
    assert client.get("/api/analytics").json()["runs"][0]["faithfulness"] is None


def test_retrieval_scores_survive_gemini_failure(client, papers, monkeypatch):
    from app import main

    def unavailable(run):
        raise ValueError("Simulated scoring error")

    run = client.post("/api/chat", json={"question": "Solar efficiency?"}).json()
    url = "/api/runs/" + run["id"] + "/ragas"
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(main, "find_spec", lambda name: True)
    monkeypatch.setattr(main.metrics, "ragas_score", unavailable)
    response = client.post(url, json={"relevant": [papers[0]["id"]]})
    assert response.status_code == 502
    saved = client.get("/api/analytics").json()["runs"][0]
    assert saved["precision"] == saved["recall"] == 1
    assert saved["faithfulness"] is None


def test_followups_and_multi_query():
    variants = queries("And what are its limitations?", [{"question": "What is RAG?"}])
    assert "RAG" in variants[0]
    assert any("future work" in q for q in variants)


def test_ragas_faithfulness_with_simulated_model(client, papers, monkeypatch):
    pytest.importorskip("ragas")
    from app import analysis

    # Run both RAGAS steps, replacing only paid model inference.
    def simulate(instructions, prompt):
        if "StatementGeneratorOutput" in instructions:
            return {"statements": ["Efficiency was 92 percent."]}
        return {"statements": [{"statement": "Efficiency was 92 percent.",
                                "reason": "Reported on page two.", "verdict": 1}]}

    run = client.post("/api/chat", json={"question": "What was solar efficiency?"}).json()
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(analysis, "gemini_json", simulate)
    response = client.post("/api/runs/" + run["id"] + "/ragas", json={"relevant": [papers[0]["id"]]})
    assert response.status_code == 200
    assert response.json()["precision"] == response.json()["recall"] == response.json()["faithfulness"] == 1
    assert response.json()["judge"] == "RAGAS"


@pytest.mark.parametrize("citation", [1, 999])
def test_gemini_response_and_citation_guard(client, papers, monkeypatch, citation):
    # Exercise the real request/response boundary without a network or a paid key.
    def fake_post(url, headers, json, timeout):
        assert url.startswith("https://generativelanguage.googleapis.com/")
        assert "92 percent" in json["messages"][1]["content"]
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": response_text}}]
        })

    response_text = json.dumps({"Answer": [{"text": "Efficiency reached 92%.", "citations": [citation]}]})
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(httpx, "post", fake_post)
    data = client.post("/api/chat", json={"question": "What was solar efficiency?"}).json()
    if citation == 1:
        assert data["mode"] == "Gemini" and data["sections"]["Answer"].endswith("[1]")
    else:
        assert data["mode"] == "Local excerpts" and "warning" in data
        assert "[999]" not in data["sections"]["Answer"]
