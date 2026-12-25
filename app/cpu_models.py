"""Small, quantized MiniLM models for the hosted Docker image."""
from functools import lru_cache
from threading import Lock

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from . import config

# Run just one small batch at a time, even if several guests are searching.
cpu = Lock()


@lru_cache(maxsize=2)
def load(name):
    folder = config.MODEL_DIR / name
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()  # Pad to the longest item in this batch only.
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    model = ort.InferenceSession(str(folder / "model.onnx"), options,
                                 providers=["CPUExecutionProvider"])
    return tokenizer, model


def predict(name, texts):
    """Encode passages, or score (question, passage) pairs for reranking."""
    batches = []
    for start in range(0, len(texts), 4):
        with cpu:
            tokenizer, model = load(name)
            tokens = tokenizer.encode_batch(texts[start:start + 4])
            inputs = {
                "input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
                "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64),
                "token_type_ids": np.array([t.type_ids for t in tokens], dtype=np.int64),
            }
            output = model.run(None, inputs)[0]
            if name == "reranker":
                batches.append(output[:, 0])
            else:
                # Average the real tokens, ignoring padding. Normalize for cosine search.
                mask = inputs["attention_mask"][:, :, None].astype(np.float32)
                vectors = (output * mask).sum(axis=1) / mask.sum(axis=1)
                lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
                batches.append(vectors / np.maximum(lengths, 1e-12))
    return np.concatenate(batches)
