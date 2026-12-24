"""Turn PDF bytes into page-numbered chunks, then store their embeddings."""
import hashlib
import re
from pathlib import Path
from threading import Lock
from unicodedata import normalize

import numpy as np
import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import select

from . import config
from .database import Chunk, Paper
from .embeddings import MODEL, embed

# PyMuPDF must not be used from two threads at the same time.
pdf_lock = Lock()
splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=130)


def clean(text):
    text = normalize("NFKC", text).replace("\x00", "")
    return " ".join(text.split())


def read_pdf(data, filename):
    if len(data) > config.MAX_BYTES:
        raise ValueError("The PDF exceeds 25 MB.")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Choose a valid PDF file.")
    try:
        with pdf_lock, pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise ValueError("Remove the password before uploading this PDF.")
            if len(pdf) > 500:
                raise ValueError("Split this PDF into files of 500 pages or fewer.")
            meta = pdf.metadata or {}
            pages = []
            total = 0
            for page in pdf:
                text = page.get_text(flags=pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_DEHYPHENATE)
                total += len(text)
                if total > 2_000_000:
                    raise ValueError("Split this PDF into smaller files.")
                pages.append(text)
    except (RuntimeError, pymupdf.FileDataError) as error:
        raise ValueError("The PDF is damaged or unreadable.") from error
    if not any(page.strip() for page in pages):
        raise ValueError("No readable text. Run OCR on scanned pages before uploading.")

    title = clean(meta.get("title") or "")
    if not title or title.lower() == "untitled":
        title = next((clean(s) for s in pages[0].splitlines() if 8 <= len(s) <= 180), "")
    date = re.search(r"(19|20)\d\d", meta.get("creationDate") or "")
    return {
        "title": (title or Path(filename).stem)[:400],
        "authors": clean(meta.get("author") or "")[:500],
        "year": int(date.group()) if date else None,
        "pages": len(pages),
    }, pages


def split_page(page):
    # Never cross a page boundary. This keeps the citation accurate.
    text = clean(page)
    if not config.SEMANTIC or len(text) < 500:
        return splitter.split_text(text)

    sentences = re.split(r"(?<=[.!?])\s+", text)
    vectors = embed(sentences)
    groups = [sentences[0]]
    for i in range(1, len(sentences)):
        similarity = np.dot(vectors[i - 1], vectors[i])
        if len(groups[-1]) > 350 and similarity < 0.35:
            groups.append(sentences[i])
        else:
            groups[-1] += " " + sentences[i]
    return [part for group in groups for part in splitter.split_text(group)]


def make_paper(db, data, filename, collection_id=None, **overrides):
    digest = hashlib.sha256(data).hexdigest()
    if db.scalar(select(Paper.id).where(Paper.digest == digest)):
        raise ValueError("This PDF is already in your library.")
    paper = build_paper(data, filename, digest, collection_id, **overrides)
    db.add(paper)
    db.flush()
    return paper


def build_paper(data, filename, digest, collection_id=None, **overrides):
    """Extract and split both uploaded papers and read-only examples."""
    metadata, pages = read_pdf(data, filename)
    metadata.update(overrides)
    paper = Paper(**metadata, pdf=data, size=len(data), digest=digest,
                  filename=filename, collection_id=collection_id)
    parts = [(number, part) for number, page in enumerate(pages, 1) for part in split_page(page)]
    if not parts:
        raise ValueError("No searchable passages found.")
    vectors = embed([text for number, text in parts])
    for i, (page, text) in enumerate(parts):
        paper.chunks.append(Chunk(position=i, page=page, text=text,
                                  vector=vectors[i].tobytes(), model=MODEL))
    return paper
