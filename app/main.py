"""HTTP routes. Run with python -m uvicorn app.main:app."""
import asyncio
import secrets
from base64 import b64encode
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.concurrency import run_in_threadpool
from plotly.offline import get_plotlyjs
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as Database

from . import analysis, config, focus, metrics, overview, retrieval, samples, schemas
from .database import Base, Chunk, Collection, Paper, Run, Session, Setting, engine, get_db
from .examples import import_examples
from .ingest import make_paper

if config.PUBLIC_GUESTS:
    from . import guests

STATIC = config.ROOT / "static"
DB = Annotated[Database, Depends(get_db)]


@asynccontextmanager
async def lifespan(app):
    if config.ON_RENDER:
        if not config.PUBLIC_GUESTS and not config.WORKSPACE_PASSWORD:
            raise RuntimeError("Set WORKSPACE_PASSWORD in Render before going online.")
        if engine.name != "postgresql":
            raise RuntimeError("Connect DATABASE_URL to PostgreSQL for durable storage on Render.")
    config.DATA.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    with Session() as db:
        if not config.PUBLIC_GUESTS:
            import_examples(db)
        elif not db.get(Setting, "daily-ai"):
            db.add(Setting(key="daily-ai", value="0:0"))
            db.commit()
        app.state.index = retrieval.open_index(db)
    app.state.samples = samples.load(app.state.index) if config.PUBLIC_GUESTS else {}
    app.state.upload_lock = asyncio.Lock()
    app.state.next_cleanup = 0
    yield
    app.state.index.close()
    engine.dispose()


app = FastAPI(title="ResearchMate AI", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def protect_workspace(request: Request, call_next):
    path = request.url.path
    if not config.PUBLIC_GUESTS and config.WORKSPACE_PASSWORD and path != "/healthz":
        expected = b64encode(f"researcher:{config.WORKSPACE_PASSWORD}".encode())
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "basic" or not secrets.compare_digest(token.encode(), expected):
            return Response(status_code=401, headers={
                "WWW-Authenticate": 'Basic realm="ResearchMate", charset="UTF-8"',
                "Cache-Control": "no-store",
            })
    # Other websites should not trigger uploads or paid model requests.
    if request.method != "GET" and request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return Response(status_code=403)
    if config.PUBLIC_GUESTS and path == "/api/library" and perf_counter() >= app.state.next_cleanup:
        app.state.next_cleanup = perf_counter() + 900
        await run_in_threadpool(guests.clean_expired, app.state.index)
    if config.PUBLIC_GUESTS and path == "/api/papers" and request.method == "POST":
        length = request.headers.get("content-length")
        if length and (not length.isdecimal() or int(length) > config.MAX_BYTES + 1024 * 1024):
            return JSONResponse({"detail": "Guest libraries allow 25 MB total."}, status_code=413)
        if app.state.upload_lock.locked():
            return JSONResponse({"detail": "Another upload is being indexed. Try again shortly."}, status_code=429)
        async with app.state.upload_lock:
            response = await call_next(request)
    else:
        response = await call_next(request)
    # Revalidate the page and its modules together after an app update.
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    elif path == "/" or (path.startswith("/static/") and path.endswith((".js", ".css"))):
        response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response


@app.get("/healthz", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/plotly.js")
def plotly():
    return Response(get_plotlyjs(), media_type="application/javascript",
                    headers={"Cache-Control": "private, max-age=86400"})


def require(db, table, item_id):
    item = db.get(table, item_id)
    if item is None:
        raise HTTPException(404, f"{table.__name__} not found.")
    return item


def read_paper(db, key):
    # Only read routes use this lookup. Edits and deletes require an owned SQL row.
    return app.state.samples.get(key) or require(db, Paper, key)


def selected_papers(db, ids):
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Select different papers.")
    papers = [read_paper(db, key) for key in ids] if ids else db.scalars(select(Paper)).all()
    if not papers:
        raise HTTPException(422, "Upload a paper first.")
    return papers


@app.get("/api/library")
def library(db: DB):
    papers = db.scalars(select(Paper).order_by(Paper.added.desc()))
    collections = db.scalars(select(Collection).order_by(Collection.created))
    return {
        "papers": [schemas.PaperView.model_validate(p) for p in papers],
        "samples": [samples.describe(p) for p in app.state.samples.values()],
        "collections": [schemas.CollectionView.model_validate(c) for c in collections],
        "settings": {
            "guest": config.PUBLIC_GUESTS,
            "gemini": config.MODEL if config.API_KEY else None,
            "ragas": bool(config.API_KEY and find_spec("ragas")),
            "embeddings": retrieval.MODEL, "semantic": config.SEMANTIC,
            "rerank": config.RERANK, "database": engine.name,
            "qdrant": "Server" if config.QDRANT_URL else "Embedded",
        },
    }


@app.delete("/api/workspace")
def clear_guest_workspace(db: DB, response: Response):
    if not config.PUBLIC_GUESTS:
        raise HTTPException(404, "Guest mode is off.")
    guests.clear_library(db, app.state.index)
    response.delete_cookie(guests.COOKIE, path="/", secure=config.ON_RENDER, httponly=True)
    return {"cleared": True}


@app.get("/api/search")
def search(db: DB, q: str, sample: bool = False):
    # Full text hits supplement title, author and year matches in the browser.
    query = q.strip().lower()[:200]
    if not query:
        return []
    if sample:
        return [paper.id for paper in app.state.samples.values()
                if any(query in chunk.text.lower() for chunk in paper.chunks)]
    return db.scalars(select(Chunk.paper_id).where(
        func.lower(Chunk.text).contains(query, autoescape=True)).distinct()).all()


def save_collection(db, form, collection):
    match = db.scalar(select(Collection).where(func.lower(Collection.name) == form.name.lower()))
    if match and match.id != collection.id:
        raise HTTPException(409, "A collection with this name already exists.")
    collection.name = form.name
    collection.color = form.color
    db.add(collection)
    db.commit()
    return schemas.CollectionView.model_validate(collection)


@app.post("/api/collections", status_code=201)
def create_collection(form: schemas.CollectionForm, db: DB):
    if config.PUBLIC_GUESTS and db.scalar(select(func.count()).select_from(Collection)) >= 30:
        raise HTTPException(422, "Guest libraries allow up to 30 collections.")
    return save_collection(db, form, Collection())


@app.put("/api/collections/{key}")
def edit_collection(key: str, form: schemas.CollectionForm, db: DB):
    return save_collection(db, form, require(db, Collection, key))


@app.delete("/api/collections/{key}")
def delete_collection(key: str, db: DB):
    collection = require(db, Collection, key)
    db.execute(update(Paper).where(Paper.collection_id == key).values(collection_id=None))
    db.delete(collection)
    db.commit()
    return {"deleted": key}


@app.post("/api/papers")
def upload(db: DB, files: list[UploadFile] = File(...), collection_id: str | None = Form(None)):
    if collection_id:
        require(db, Collection, collection_id)
    if len(files) > 15:
        raise HTTPException(422, "Choose up to 15 PDFs at once.")
    added, errors = [], []
    for file in files:
        name = Path(file.filename or "paper.pdf").name.replace("\x00", "")[:240]
        try:
            data = file.file.read(config.MAX_BYTES + 1)
            if config.PUBLIC_GUESTS:
                guests.check_storage(db, len(data))
            paper = make_paper(db, data, name, collection_id or None)
            if config.PUBLIC_GUESTS:
                guests.check_capacity(db, paper)
            retrieval.index_chunks(app.state.index, paper.chunks)
            db.commit()
            added.append(schemas.PaperView.model_validate(paper))
        except (ValueError, IntegrityError) as error:
            db.rollback()
            message = str(error) if isinstance(error, ValueError) else "Duplicate PDF."
            errors.append({"file": name, "message": message})
    return {"added": added, "errors": errors}


@app.patch("/api/papers/{key}", response_model=schemas.PaperView)
def edit_paper(key: str, form: schemas.PaperEdit, db: DB):
    paper = require(db, Paper, key)
    if form.collection_id is not None:
        require(db, Collection, form.collection_id)
    for field, value in form.model_dump(exclude_unset=True).items():
        if value is None and field not in ("year", "collection_id"):
            raise HTTPException(422, "Missing paper details.")
        setattr(paper, field, value)
    db.commit()
    return paper


@app.get("/api/papers/{key}/pdf")
def pdf(key: str, db: DB):
    return Response(read_paper(db, key).pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{key}.pdf"',
                             "X-Content-Type-Options": "nosniff"})


@app.delete("/api/papers/{key}")
def delete_paper(key: str, db: DB):
    paper = require(db, Paper, key)
    retrieval.remove_chunks(app.state.index, paper.chunks)
    # Remove saved excerpts too, so deleted content cannot resurface in analytics.
    for run in db.scalars(select(Run)):
        if any(s["paper_id"] == key for s in run.sources) or key in (run.relevant or []):
            db.delete(run)
    db.delete(paper)
    db.commit()
    return {"deleted": key}


def answer_question(form, papers, db):
    pages = focus.select_pages(form.question, papers)
    compare_papers = pages is None and analysis.is_comparison(form.question)
    summarize = focus.wants_summary(form.question) if pages is not None else overview.is_overview(form.question)
    if compare_papers and not 2 <= len(papers) <= 5:
        raise HTTPException(422, "Use Choose papers to select two to five PDFs for comparison.")
    if summarize and not form.paper_ids and len(papers) > 1:
        raise HTTPException(422, "Use Choose papers to select the PDFs you want summarized.")

    if config.PUBLIC_GUESTS:
        guests.reserve_ai(db)
    if pages is not None and not any(pages.values()):
        return {"mode": "Local excerpts", "sections": {"Answer": analysis.MISSING}, "sources": [],
                "warning": "No readable text matched that page, unit or chapter. Check the PDF page numbers or headings."}
    if compare_papers:
        return analysis.compare(papers, form.question)
    if summarize:
        return overview.summarize(papers, form.question, pages)
    details = analysis.paper_details(form.question, papers)
    if details:
        return details

    history = [turn.model_dump() for turn in form.history]
    search = focus.LOCATION.sub(" ", form.question).strip() if pages is not None else form.question
    sources = retrieval.retrieve(db, app.state.index, papers, search, history, selected_pages=pages)
    return analysis.answer(form.question, sources, history)


@app.post("/api/chat")
def chat(form: schemas.Chat, db: DB):
    start = perf_counter()
    papers = selected_papers(db, form.paper_ids)
    result = answer_question(form, papers, db)
    elapsed = round((perf_counter() - start) * 1000)
    run = Run(question=form.question, answer=result["sections"]["Answer"], sources=result["sources"],
              scope=[p.id for p in papers], mode=result["mode"], latency_ms=elapsed)
    db.add(run)
    db.commit()
    return {**result, "id": run.id, "latency_ms": elapsed}


@app.post("/api/papers/{key}/summary")
def summary(key: str, db: DB):
    paper = read_paper(db, key)
    if config.PUBLIC_GUESTS:
        guests.reserve_ai(db)
    return analysis.summarize(paper)


@app.post("/api/compare")
def compare(form: schemas.Comparison, db: DB):
    papers = selected_papers(db, form.paper_ids)
    if config.PUBLIC_GUESTS:
        guests.reserve_ai(db)
    return analysis.compare(papers)


@app.get("/api/analytics")
def analytics(db: DB):
    runs = db.scalars(select(Run).order_by(Run.created.desc()).limit(100)).all()
    return {"runs": [schemas.RunView.model_validate(r) for r in runs], **metrics.aggregate(runs)}


def score_retrieval(run, relevant):
    if not relevant:
        raise HTTPException(422, "Reload Analytics and select at least one relevant paper to calculate all three scores.")
    if not set(relevant).issubset(run.scope):
        raise HTTPException(422, "Only papers in the original search can be relevant.")
    metrics.grade(run, relevant)


@app.put("/api/runs/{key}/review", response_model=schemas.RunView)
def review(key: str, form: schemas.Review, db: DB):
    run = require(db, Run, key)
    score_retrieval(run, form.relevant)
    if form.faithfulness is not None:
        run.faithfulness = form.faithfulness
        run.judge = "Human"
    db.commit()
    return run


@app.post("/api/runs/{key}/ragas", response_model=schemas.RunView)
def evaluate(key: str, db: DB, form: schemas.RetrievalLabels | None = None):
    run = require(db, Run, key)
    if not config.API_KEY or not find_spec("ragas"):
        raise HTTPException(503, "Install requirements-ai.txt and configure GEMINI_API_KEY first.")
    # Reruns can reuse saved labels. Never assume every retrieved paper is relevant.
    score_retrieval(run, form.relevant if form else run.relevant)
    # Preserve these two scores even if the external evaluation is unavailable.
    db.commit()
    if not run.sources or run.answer == analysis.MISSING:
        raise HTTPException(422, "Precision and recall saved. There are no claims to evaluate for faithfulness.")
    if config.PUBLIC_GUESTS:
        guests.reserve_ai(db)
    try:
        run.faithfulness = metrics.ragas_score(run)
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        raise HTTPException(502, f"Precision and recall saved. Gemini returned HTTP {status} while scoring faithfulness.") from error
    except Exception as error:
        raise HTTPException(502, "Precision and recall saved. RAGAS could not score faithfulness. Check the model and API access.") from error
    run.judge = "RAGAS"
    db.commit()
    return run
