"""Optional real papers for trying the app. Download with python -m app.examples."""
from urllib.request import urlopen

from sqlalchemy import select

from . import config
from .database import Collection, Setting
from .ingest import make_paper

FOLDER = config.DATA / "examples"
COLORS = {"Deep Learning": "purple", "NLP": "blue", "Computer Vision": "teal", "Generative AI": "orange"}
# arXiv identifier, title, short author credit, year, collection, starred
PAPERS = [
    ("1706.03762", "Attention Is All You Need", "Vaswani et al.", 2017, "Deep Learning", True),
    ("2005.11401", "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
     "Lewis et al.", 2020, "NLP", True),
    ("1512.03385", "Deep Residual Learning for Image Recognition",
     "He et al.", 2016, "Computer Vision", False),
    ("1810.04805", "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
     "Devlin et al.", 2019, "NLP", False),
    ("2006.11239", "Denoising Diffusion Probabilistic Models", "Ho et al.", 2020, "Generative AI", True),
    ("2004.04906", "Dense Passage Retrieval for Open-Domain Question Answering",
     "Karpukhin et al.", 2020, "NLP", False),
    ("2010.11929", "An Image Is Worth 16x16 Words: Transformers for Image Recognition at Scale",
     "Dosovitskiy et al.", 2021, "Computer Vision", False),
    ("1412.6980", "Adam: A Method for Stochastic Optimization", "Kingma & Ba", 2015, "Deep Learning", False),
]


def import_examples(db):
    # Record the import so that deleting an example is permanent.
    if not config.EXAMPLES or not FOLDER.exists() or db.get(Setting, "examples"):
        return
    collections = {c.name: c for c in db.scalars(select(Collection))}
    for name, color in COLORS.items():
        if name not in collections:
            collections[name] = Collection(name=name, color=color)
            db.add(collections[name])
    db.flush()
    for code, title, authors, year, name, star in reversed(PAPERS):
        path = FOLDER / f"{code}.pdf"
        if path.exists():
            print("Indexing", title, flush=True)
            try:
                make_paper(db, path.read_bytes(), path.name, collections[name].id,
                           title=title, authors=authors, year=year, starred=star)
            except ValueError as error:
                print("Skipping", code, error)
    db.add(Setting(key="examples", value="loaded"))
    db.commit()


if __name__ == "__main__":
    FOLDER.mkdir(exist_ok=True, parents=True)
    for code, title, *_ in PAPERS:
        path = FOLDER / f"{code}.pdf"
        if not path.exists():
            print("Downloading", title)
            with urlopen(f"https://arxiv.org/pdf/{code}", timeout=60) as response:
                data = response.read(config.MAX_BYTES + 1)
            if not data.startswith(b"%PDF-") or len(data) > config.MAX_BYTES:
                raise ValueError(f"Invalid download for {code}")
            path.write_bytes(data)
    print("Restart ResearchMate to import the examples.")
