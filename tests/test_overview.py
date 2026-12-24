"""A request for a whole PDF should work even without a single matching keyword."""
import json
import re

import httpx

from app import analysis, config, overview, retrieval
from conftest import pdf_bytes


def upload_notes(client, pages):
    data = pdf_bytes("Course notes", *pages)
    result = client.post("/api/papers", files=[("files", ("notes.pdf", data, "application/pdf"))])
    return result.json()["added"][0]["id"]


def test_general_and_focused_questions():
    for question in ["summarize the whole pdf", "Summarise this document.",
                     "Give me a brief overview of the entire paper", "What is this PDF about?",
                     "Please summarize these notes in 5 bullet points", "Summary"]:
        assert overview.is_overview(question), question
    for question in ["Summarize unit 1", "Summarize page 20", "What is solar energy?",
                     "Summarize the results of the paper", "Summarize the PDF's limitations"]:
        assert not overview.is_overview(question), question


def test_summarize_selected_notes_without_keyword_search(client, papers, monkeypatch):
    def unexpected_search(*args):
        raise AssertionError("Whole-document requests must bypass question retrieval")

    monkeypatch.setattr(retrieval, "retrieve", unexpected_search)
    key = upload_notes(client, [
        "UNIT I 1. Sound is a wave that travels through a medium.",
        "Vibrations determine the pitch of a sound.",
        "UNIT II 1. Light travels at a finite speed.",
        "A prism splits light into its component colors.",
    ])
    response = client.post("/api/chat", json={
        "question": "summarize the whole pdf",
        "paper_ids": [key],
        "history": [{"question": "What about turbines?", "answer": "An unrelated topic."}],
    })
    assert response.status_code == 200
    result = response.json()
    assert result["pages_read"] == 4
    assert result["mode"] == "Local excerpts"
    answer = result["sections"]["Answer"]
    assert "Unit I\n" in answer and "Unit II\n" in answer
    assert "Sound" in answer and "prism" in answer and "turbines" not in answer
    assert [s["page"] for s in result["sources"]] == [1, 2, 3, 4]
    assert all(s["paper_id"] == key for s in result["sources"])
    saved = client.get("/api/analytics").json()["runs"][0]
    assert saved["answer"] == answer and saved["sources"] == result["sources"]


def test_long_pdf_has_evidence_from_every_unit_and_valid_links(client, monkeypatch):
    starts = {1: "UNIT I", 14: "UNIT II", 39: "UNIT III", 93: "UNIT IV"}
    pages = [f"notes.example Page {i} {starts.get(i, '')} Lesson {i} discusses electricity and waves."
             for i in range(1, 108)]
    key = upload_notes(client, pages)

    def simulate(instructions, content):
        evidence = json.loads(content)["evidence"]
        assert [item["page"] for item in evidence] == list(range(1, 108))
        assert [evidence[i-1]["section"] for i in starts] == ["Unit I", "Unit II", "Unit III", "Unit IV"]
        return {group: [{"text": f"Lesson {page} covers waves.", "citations": [page]}]
                for group, page in zip(["Unit I", "Unit II", "Unit III", "Unit IV"], [1, 26, 77, 107])}

    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(analysis, "gemini_json", simulate)
    result = client.post("/api/chat", json={"question": "Summarize the whole PDF"}).json()
    assert result["mode"] == "Gemini"
    assert result["pages_read"] == 107
    assert re.findall(r"\[\d+\]", result["sections"]["Answer"]) == ["[1]", "[2]", "[3]", "[4]"]
    assert [s["page"] for s in result["sources"]] == [1, 26, 77, 107]
    assert all(s["paper_id"] == key for s in result["sources"])


def test_empty_model_summary_falls_back_to_cited_text(client, papers, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(analysis, "gemini_json", lambda *args: {"Overview": []})
    result = client.post("/api/chat", json={"question": "summarize it", "paper_ids": [papers[0]["id"]]}).json()
    assert "solar" in result["sections"]["Answer"].lower()
    assert "[1]" in result["sections"]["Answer"] and result["warning"]


def test_multiple_documents_stay_in_scope(client, papers):
    prompt = {"question": "Summarize the selected papers"}
    assert client.post("/api/chat", json=prompt).status_code == 422
    ids = [p["id"] for p in papers]
    result = client.post("/api/chat", json={**prompt, "paper_ids": ids}).json()
    assert {s["paper_id"] for s in result["sources"]} == set(ids)
    assert result["pages_read"] == 3


def test_rate_limited_model_still_returns_summary(client, papers, monkeypatch):
    def limited(*args):
        request = httpx.Request("POST", "https://example.org")
        httpx.Response(429, request=request).raise_for_status()

    monkeypatch.setattr(config, "API_KEY", "test-only")
    monkeypatch.setattr(analysis, "gemini_json", limited)
    response = client.post("/api/chat", json={"question": "summarize the whole pdf", "paper_ids": [papers[0]["id"]]})
    result = response.json()
    assert "429" in result["warning"] and result["mode"] == "Local excerpts"
    assert result["pages_read"] == 2 and "92 percent" in result["sections"]["Answer"]
    assert result["sources"][1]["page"] == 2
