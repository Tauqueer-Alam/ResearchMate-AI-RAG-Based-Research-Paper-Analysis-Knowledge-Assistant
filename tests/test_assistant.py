"""End-to-end assistant checks using generated PDFs, no network and no real library."""
import json
import re

import pytest

from app import analysis, config
from conftest import pdf_bytes


@pytest.fixture
def notes(client):
    data = pdf_bytes(
        "Physics notes [77]",
        "UNIT I Sound is a wave that travels through a medium.",
        "Vibrations determine the pitch of a sound.",
        "UNIT II Light travels at a finite speed.",
        "A prism splits light into its component colors.",
    )
    response = client.post("/api/papers", files={"files": ("notes.pdf", data)})
    return response.json()["added"][0]["id"]


def ask(client, ids, question, history=None):
    response = client.post("/api/chat", json={
        "paper_ids": ids, "question": question, "history": history or [],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    for index in re.findall(r"\[(\d+)\]", result["sections"]["Answer"]):
        assert 1 <= int(index) <= len(result["sources"])
    return result


@pytest.mark.parametrize("question,pages", [
    ("summarize the unit 1", [1, 2]),
    ("Give me a summary of Unit II in 3 bullet points", [3, 4]),
    ("What is on page 2?", [2]),
    ("Summarize pages 2-3", [2, 3]),
    ("Explain pages 1 and 3", [1, 3]),
    ("Summarize pages 1–4 in unit 2", [3, 4]),
])
def test_focus_respects_boundaries(client, notes, question, pages):
    result = ask(client, [notes], question)
    assert result["pages_read"] == len(pages)
    assert [s["page"] for s in result["sources"]] == pages
    assert result["sections"]["Answer"] != analysis.MISSING
    saved = client.get("/api/analytics").json()["runs"][0]
    assert saved["answer"] == result["sections"]["Answer"]
    assert saved["sources"] == result["sources"]


def test_requested_chapter_is_the_only_evidence_sent_to_gemini(client, monkeypatch):
    data = pdf_bytes("History", "Chapter 3 The old library was in Rome.",
                     "Chapter IV The school was in Paris.", "The school moved to Lyon.")
    key = client.post("/api/papers", files={"files": ("history.pdf", data)}).json()["added"][0]["id"]

    def generate(instructions, prompt):
        evidence = json.loads(prompt)["evidence"]
        assert [item["page"] for item in evidence] == [2, 3]
        assert "Rome" not in prompt
        return {"Overview": [{"text": "The school moved to Lyon.", "citations": [2]}]}

    monkeypatch.setattr(config, "API_KEY", "fake")
    monkeypatch.setattr(analysis, "gemini_json", generate)
    result = ask(client, [key], "Summarize chapter 4")
    assert result["sections"]["Answer"] == "The school moved to Lyon. [1]"
    assert result["sources"][0]["page"] == 3


def test_focused_question_never_uses_other_pages(client, notes):
    wanted = ask(client, [notes], "What determines pitch on page 2?")
    assert "Vibrations" in wanted["sections"]["Answer"]
    assert {s["page"] for s in wanted["sources"]} == {2}
    other = ask(client, [notes], "What determines pitch on page 4?")
    assert not other["sources"]
    missing = ask(client, [notes], "Summarize page 999")
    assert not missing["sources"] and missing["warning"]


def test_short_new_topic_does_not_inherit_old_answers(client, notes):
    history = [{"question": "What determines pitch?", "answer": "Vibrations."}]
    result = ask(client, [notes], "Quasars?", history)
    assert result["sections"]["Answer"] == analysis.MISSING
    assert not result["sources"]


def test_metadata_is_labelled_and_does_not_invent_publication_dates(client, notes, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "fake")
    monkeypatch.setattr(analysis, "gemini_json", lambda *a: pytest.fail("Unexpected external request"))
    for prompt, expected in [("Who wrote this paper?", "Ada Researcher"),
                             ("When was it published?", "2024"),
                             ("What is the title?", "Physics notes"),
                             ("How many pages does it have?", "4 pages")]:
        result = ask(client, [notes], prompt)
        assert result["sources"][0]["kind"] == "metadata"
        assert expected in result["sections"]["Answer"]
        if "2024" in expected:
            assert "creation year" in result["sections"]["Answer"]


def test_notes_have_a_useful_summary_without_research_headings(client, notes):
    result = client.post("/api/papers/" + notes + "/summary").json()
    assert result["pages_read"] == 4
    assert "Sound" in result["sections"]["Answer"] and "prism" in result["sections"]["Answer"]


def test_empty_generated_paper_summary_keeps_local_citations(client, papers, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "fake")
    monkeypatch.setattr(analysis, "gemini_json", lambda *a: {heading: [] for heading in analysis.SECTIONS})
    result = client.post("/api/papers/" + papers[0]["id"] + "/summary").json()
    assert result["mode"] == "Local excerpts" and result["warning"]
    assert "92 percent" in result["sections"]["Findings"]
    assert len(result["sources"]) == 2
    assert result["sections"]["Findings"].endswith("[2]")
    assert result["sections"]["Limitations"].endswith("[2]")


def test_wrong_numbers_are_rejected_even_with_valid_citation_ids(monkeypatch):
    sources = [{"paper_id": "one", "title": "Trial", "page": 1, "text": "We tested 1,000 examples."},
               {"paper_id": "two", "title": "Other trial", "page": 2, "text": "We tested 500 examples."}]
    monkeypatch.setattr(config, "API_KEY", "fake")
    claim = {"text": "The trial tested 500 examples.", "citations": [1]}
    monkeypatch.setattr(analysis, "gemini_json", lambda *a: {"Answer": [claim]})
    result = analysis.answer("How many examples?", sources, [])
    assert result["mode"] == "Local excerpts" and result["warning"]
    claim["text"] = "The trial tested 1000 examples."
    result = analysis.answer("How many examples?", sources, [])
    assert result["mode"] == "Gemini" and result["sections"]["Answer"].endswith("[1]")


def test_chat_comparison_covers_both_papers_even_if_model_omits_one(client, papers, monkeypatch):
    ids = [paper["id"] for paper in papers]
    monkeypatch.setattr(config, "API_KEY", "fake")
    monkeypatch.setattr(analysis, "gemini_json", lambda *a: {
        "Similarities": [], "Differences": [{"text": "Only one paper.", "citations": [1]}]})
    result = ask(client, ids, "Compare these papers")
    assert result["mode"] == "Local excerpts" and result["warning"]
    assert "Only one paper" not in result["sections"]["Answer"]
    assert set(result["outline"]) == {"Similarities", "Differences"}
    cited = re.findall(r"\[(\d+)\]", result["sections"]["Answer"])
    assert {result["sources"][int(i)-1]["paper_id"] for i in cited} == set(ids)
    assert not analysis.is_comparison("How does dense passage retrieval compare with BM25?")
    single = client.post("/api/chat", json={"question": "Compare these papers", "paper_ids": ids[:1]})
    assert single.status_code == 422
