"""Open-access PDFs that everyone can read without copying them into each library."""
import json
from base64 import b64decode, b64encode
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from . import config, retrieval
from .database import Chunk, Paper
from .ingest import build_paper
from .schemas import PaperView

# Unmodified ACL Anthology papers. See output/pdf/README.md for credits and licenses.
CATALOG = [
    ("D19-1410", "Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks",
     "Nils Reimers and Iryna Gurevych", 2019, "Embeddings", "How does Sentence-BERT speed up similarity search?"),
    ("2020.emnlp-main.550", "Dense Passage Retrieval for Open-Domain Question Answering",
     "Vladimir Karpukhin, Barlas Oğuz, Sewon Min, Patrick Lewis, Ledell Wu, Sergey Edunov, Danqi Chen and Wen-tau Yih",
     2020, "Retrieval", "How does dense passage retrieval compare with BM25?"),
    ("2021.eacl-main.74", "Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering",
     "Gautier Izacard and Edouard Grave", 2021, "Generation", "How does Fusion-in-Decoder combine multiple passages?"),
]


def sample_paper(filename, **metadata):
    """Use the Docker build's cached passages only for the matching model and PDF."""
    data = (config.ROOT / "output" / "pdf" / filename).read_bytes()
    digest = sha256(data).hexdigest()
    cache = config.MODEL_DIR / (filename + ".json")
    if config.EMBEDDINGS == "onnx" and config.SEMANTIC and cache.exists():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved["digest"] == digest and saved["model"] == retrieval.MODEL:
            paper = Paper(**metadata, pdf=data, size=len(data), filename=filename,
                          digest=digest, pages=saved["pages"])
            for i, (page, text, vector) in enumerate(saved["chunks"]):
                paper.chunks.append(Chunk(position=i, page=page, text=text,
                                          vector=b64decode(vector), model=retrieval.MODEL))
            return paper
    return build_paper(data, filename, digest, **metadata)


def load(index):
    """Build the three shared papers once, using the same model as normal uploads."""
    papers = {}
    for code, title, authors, year, topic, question in CATALOG:
        filename = code + ".pdf"
        paper = sample_paper(filename, id="sample-" + code, title=title,
                             authors=authors, year=year, starred=False)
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


if __name__ == "__main__":
    # Docker does the expensive work once, so a sleeping service can start quickly.
    assert config.EMBEDDINGS == "onnx" and config.SEMANTIC
    for code, *_ in CATALOG:
        paper = sample_paper(code + ".pdf")
        saved = {
            "digest": paper.digest, "model": retrieval.MODEL, "pages": paper.pages,
            "chunks": [[c.page, c.text, b64encode(c.vector).decode()] for c in paper.chunks],
        }
        cache = config.MODEL_DIR / (paper.filename + ".json")
        cache.write_text(json.dumps(saved), encoding="utf-8")
