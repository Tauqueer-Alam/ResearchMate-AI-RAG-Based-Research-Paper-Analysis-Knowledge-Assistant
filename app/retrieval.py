"""Find relevant evidence, while keeping each search inside the selected papers."""
import re
from threading import RLock

import numpy as np
from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Plus
from sqlalchemy import select

from . import config
from .database import Chunk, PREFIX
from .embeddings import DIMENSIONS, MODEL, as_array, embed, rerank, words

INDEX = f"researchmate_{PREFIX}{DIMENSIONS}"
lock = RLock()


def index_chunks(client, chunks):
    # Small batches also keep the HTTP requests to a Qdrant server small.
    for start in range(0, len(chunks), 128):
        points = [
            models.PointStruct(id=c.id, vector=as_array(c).tolist(), payload={"paper": c.paper_id})
            for c in chunks[start:start + 128]
        ]
        with lock:
            client.upsert(INDEX, points, wait=True)


def open_index(db):
    client = QdrantClient(url=config.QDRANT_URL) if config.QDRANT_URL else QdrantClient(":memory:")
    if not client.collection_exists(INDEX):
        client.create_collection(INDEX, vectors_config=models.VectorParams(
            size=DIMENSIONS, distance=models.Distance.COSINE))
    chunks = db.scalars(select(Chunk)).all()
    # Changing embedding model? Only recompute vectors that no longer match.
    outdated = [c for c in chunks if c.model != MODEL]
    if outdated:
        for chunk, vector in zip(outdated, embed([c.text for c in outdated])):
            chunk.vector = vector.tobytes()
            chunk.model = MODEL
        db.commit()
    index_chunks(client, chunks)
    return client


def remove_chunks(client, chunks):
    with lock:
        client.delete(INDEX, models.PointIdsList(points=[c.id for c in chunks]), wait=True)


def queries(question, history):
    """Expand common research terms and resolve short follow-up questions."""
    follow_up = re.search(r"\b(it|its|they|their|them|these|those|that|also|this|and what)\b", question, re.I)
    # Short standalone questions can switch topic entirely.
    continuation = re.match(r"^(and\b|what about\b|how about\b|why\W*$|tell me more\b)", question, re.I)
    if history and (follow_up or continuation):
        question = history[-1]["question"] + " " + question
    variants = [question]
    alternatives = {
        r"\b(methods?|methodology|approach)\b": "technique architecture procedure proposed",
        r"\b(results?|findings?|performance)\b": "evaluation experiments accuracy achieved",
        r"\b(limitations?|weaknesses?|drawbacks?)\b": "challenges future work however",
        r"\brag\b": "retrieval augmented generation",
        r"\bllms?\b": "large language models",
    }
    for pattern, replacement in alternatives.items():
        if re.search(pattern, question, re.I):
            variants.append(re.sub(pattern, replacement, question, flags=re.I))
    return variants[:3]


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def compress(text, terms):
    """Keep nearby sentences around the sentence with the most query words."""
    parts = sentences(text)
    if len(parts) <= 3:
        return text
    def relevance(i):
        return (len(terms.intersection(words(parts[i]))), len(parts[i]) >= 35)
    best = max(range(len(parts)), key=relevance)
    start = max(0, best - 1)
    return " ".join(parts[start:start + 3])


def diverse_results(candidates, scores, limit):
    """MMR rewards relevance and penalizes passages similar to previous choices."""
    chosen = []
    remaining = list(candidates)
    while remaining and len(chosen) < limit:
        def utility(chunk):
            similarity = max((np.dot(as_array(chunk), as_array(other)) for other in chosen), default=0)
            same_paper = any(other.paper_id == chunk.paper_id for other in chosen)
            return 0.75 * scores[chunk.id] - 0.25 * similarity - 0.12 * same_paper
        best = max(remaining, key=utility)
        chosen.append(best)
        remaining.remove(best)
    return chosen


def retrieve(db, client, papers, question, history, limit=6, selected_pages=None):
    titles = {p.id: p.title for p in papers}
    # Sample PDFs are shared in memory. Uploaded chunks stay in the scoped database.
    uploads = [p.id for p in papers if not p.id.startswith("sample-")]
    chunks = [c for p in papers if p.id.startswith("sample-") for c in p.chunks]
    if selected_pages is not None:
        chunks = [c for p in papers for c in p.chunks if c.page in selected_pages[p.id]]
    elif uploads:
        chunks.extend(db.scalars(select(Chunk).where(Chunk.paper_id.in_(uploads))))
    if not chunks:
        return []
    tokenized = [words(c.text) for c in chunks]
    if not any(tokenized):
        return []
    bm25 = BM25Plus(tokenized, delta=0)
    scope = models.Filter(must=[models.FieldCondition(
        key="paper", match=models.MatchAny(any=list(titles)))])
    if selected_pages is not None:
        # Restrict dense search too, so higher-scoring pages cannot crowd out the request.
        scope = models.Filter(must=[models.HasIdCondition(has_id=[c.id for c in chunks])])
    variants = queries(question, history)
    terms = set(words(" ".join(variants)))
    if not terms:
        return []
    scores = {c.id: 0.0 for c in chunks}
    for query, vector in zip(variants, embed(variants)):
        # Normalize BM25 and cosine similarity before combining them.
        lexical = bm25.get_scores(words(query))
        peak = max(float(lexical.max()), 0.01)
        with lock:
            hits = client.query_points(INDEX, query=vector.tolist(), query_filter=scope,
                                       limit=40, with_payload=False).points
        dense = {hit.id: hit.score for hit in hits}
        for chunk, bm in zip(chunks, lexical):
            cosine = max(dense.get(chunk.id, 0), 0)
            if bm <= 0 and (not config.NEURAL or cosine < 0.42):
                continue
            weight = 0.6 if config.NEURAL else 0.25
            score = weight * cosine + (1 - weight) * bm / peak
            scores[chunk.id] = max(scores[chunk.id], score)

    ranked = sorted(chunks, key=lambda c: scores[c.id], reverse=True)
    candidates = [c for c in ranked[:25] if scores[c.id] >= 0.14]
    if config.RERANK and candidates:
        predictions = rerank([(variants[0], c.text) for c in candidates])
        for chunk, logit in zip(candidates, predictions):
            probability = 1 / (1 + np.exp(-float(logit)))
            scores[chunk.id] = 0.3 * scores[chunk.id] + 0.7 * probability
        strongest = max(scores[c.id] for c in candidates)
        candidates = [c for c in candidates if scores[c.id] >= strongest * 0.35]

    selected = diverse_results(candidates, scores, limit)
    return [source(c, titles[c.paper_id], compress(c.text, terms)) for c in selected]


def source(chunk, title, excerpt):
    return {"paper_id": chunk.paper_id, "title": title, "page": chunk.page, "text": excerpt}
