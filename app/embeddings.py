"""Represent text with word features or with MiniLM sentence embeddings."""
import re
from functools import lru_cache
from zlib import crc32

import numpy as np

from . import config

MODEL = "sentence-transformers/all-MiniLM-L6-v2" if config.NEURAL else "words-v1"
if config.EMBEDDINGS == "onnx":
    MODEL += " (ONNX int8)"
DIMENSIONS = 384 if config.NEURAL else 1024
STOP = set("""a an the this these those that by of to is it in on at and or as be from with for
what how where when why which are was were who their our we do does did about can could have has
its they them me tell paper papers authors study studies according explain describe compare across
between there into you your give show main key summarize please""".split())


def words(text):
    return [w for w in re.findall(r"[^\W_]+", text.lower()) if len(w) > 1 and w not in STOP]


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL, device="cpu")


@lru_cache(maxsize=1)
def reranker():
    from sentence_transformers import CrossEncoder
    local = config.DATA / "reranker"
    model = str(local) if (local / "model.safetensors").exists() else "cross-encoder/ms-marco-MiniLM-L-6-v2"
    return CrossEncoder(model, device="cpu")


def rerank(pairs):
    if config.EMBEDDINGS == "onnx":
        from .cpu_models import predict
        return predict("reranker", pairs)
    return reranker().predict(pairs)


def embed(texts):
    if not texts:
        return np.empty((0, DIMENSIONS), dtype=np.float32)
    if config.EMBEDDINGS == "onnx":
        from .cpu_models import predict
        return predict("encoder", texts)
    if config.NEURAL:
        return encoder().encode(texts, normalize_embeddings=True, show_progress_bar=False)

    # A tiny offline baseline. Equal words always land in the same column.
    matrix = np.zeros((len(texts), DIMENSIONS), dtype="float32")
    for row, text in enumerate(texts):
        for word in words(text):
            column = crc32(word.encode()) % DIMENSIONS
            matrix[row, column] += 1
    lengths = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.maximum(lengths, 1)


def as_array(chunk):
    return np.frombuffer(chunk.vector, dtype="float32")
