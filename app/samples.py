"""Open-access PDFs that everyone can read without copying them into each library."""
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from . import config, retrieval
from .ingest import build_paper
from .schemas import PaperView

# Unmodified ACL Anthology papers. See output/pdf/README.md for credits and licenses.
CATALOG = [
    ("D19-1410", "Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks",
     "Reimers & Gurevych", 2019, "Embeddings", "How does Sentence-BERT speed up similarity search?"),
    ("2020.emnlp-main.550", "Dense Passage Retrieval for Open-Domain Question Answering",
     "Karpukhin et al.", 2020, "Retrieval", "How does dense passage retrieval compare with BM25?"),
    ("2021.eacl-main.74", "Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering",
     "Izacard & Grave", 2021, "Generation", "How does Fusion-in-Decoder combine multiple passages?"),
]


def load(index):
    """Build the three shared papers once, using the same model as normal uploads."""
    papers = {}
    for code, title, authors, year, topic, question in CATALOG:
        filename = code + ".pdf"
        data = (config.ROOT / "output" / "pdf" / filename).read_bytes()
        paper = build_paper(data, filename, sha256(data).hexdigest(), id="sample-" + code,
                            title=title, authors=authors, year=year, starred=False)
        paper.sample = {"topic": topic, "question": question, "source": f"https://aclanthology.org/{code}/"}
        # No SQL insert occurs for a sample, so give each passage a stable Qdrant ID.
        for chunk in paper.chunks:
            chunk.paper_id = paper.id
            chunk.id = str(uuid5(NAMESPACE_URL, f"{paper.sample['source']}#{chunk.position}"))
        retrieval.index_chunks(index, paper.chunks)
        papers[paper.id] = paper
    return papers


def describe(paper):
    return {**PaperView.model_validate(paper).model_dump(), "sample": paper.sample}
