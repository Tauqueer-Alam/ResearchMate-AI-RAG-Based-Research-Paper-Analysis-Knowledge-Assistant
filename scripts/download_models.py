"""Download public, pinned MiniLM weights at Docker build time, without credentials."""
from hashlib import sha256
from pathlib import Path
from time import sleep
from urllib.request import urlopen

# Each entry contains a repository, revision, tokenizer checksum and model checksum.
MODELS = {
    "encoder": (
        "sentence-transformers/all-MiniLM-L6-v2",
        "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
        "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
    ),
    "reranker": (
        "cross-encoder/ms-marco-MiniLM-L-2-v2",
        "1b5cd67b15209f24824c50370e0397743aa9b787",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
        "2c7f4c682cf9320acb3748c619b2e21d24ef460e2f96b98b0ab6b190c5eb2ca9",
    ),
}


def download(url, target, checksum):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=90) as response:
                data = response.read()
            break
        except OSError:
            if attempt == 2:
                raise
            sleep(2)
    if sha256(data).hexdigest() != checksum:
        raise ValueError(f"Unexpected checksum for {target}")
    target.write_bytes(data)


if __name__ == "__main__":
    for name, (repo, revision, tokenizer, weights) in MODELS.items():
        folder = Path("models") / name
        folder.mkdir(parents=True, exist_ok=True)
        base = f"https://huggingface.co/{repo}/resolve/{revision}/"
        download(base + "tokenizer.json", folder / "tokenizer.json", tokenizer)
        download(base + "onnx/model_quint8_avx2.onnx", folder / "model.onnx", weights)
