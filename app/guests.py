"""Private guest libraries. The cookie is the browser's only access credential."""
from collections import deque
from hashlib import sha256
from secrets import token_urlsafe
from threading import Lock
from time import monotonic, time

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Mapped, mapped_column

from . import config, retrieval
from .database import Base, Chunk, Collection, Paper, Run, Session, Setting

DAY = 86400
LIFETIME = 30 * DAY
COOKIE = "__Host-researchmate" if config.ON_RENDER else "researchmate"
DAILY_PER_GUEST = 10
DAILY_TOTAL = 100
new_sessions = deque()
session_lock = Lock()


def limit_new_sessions():
    # One worker serves this small public deployment. Keep bursts of bots bounded.
    with session_lock:
        now = monotonic()
        while new_sessions and new_sessions[0] < now - 60:
            new_sessions.popleft()
        if len(new_sessions) >= 60:
            raise HTTPException(429, "Many visitors are joining. Try again in a minute.")
        new_sessions.append(now)


class Guest(Base):
    __tablename__ = "guest_sessions"
    id: Mapped[str] = mapped_column(primary_key=True)
    expires: Mapped[int] = mapped_column(index=True)
    day: Mapped[int] = mapped_column(default=0)
    requests: Mapped[int] = mapped_column(default=0)


def connect_guest(db, request, response):
    """Only opening the library can start a new session."""
    now = int(time())
    token = request.cookies.get(COOKIE, "")
    guest = db.get(Guest, sha256(token.encode()).hexdigest()) if token else None
    if guest is None or guest.expires <= now:
        if request.method != "GET" or request.url.path != "/api/library":
            raise HTTPException(401, "Open the library with cookies enabled to start a guest session.")
        limit_new_sessions()
        token = token_urlsafe(32)
        guest = Guest(id=sha256(token.encode()).hexdigest(), expires=0)
        db.add(guest)

    # Renew at most once a day. Store only a digest of the random browser token.
    if guest.expires <= now + LIFETIME - DAY:
        guest.expires = now + LIFETIME
        db.commit()
        response.set_cookie(COOKIE, token, max_age=LIFETIME, path="/",
                            httponly=True, secure=config.ON_RENDER, samesite="lax")
    db.info["workspace_id"] = guest.id


def clear_library(db, index):
    """This session is already scoped by the database's workspace filter."""
    owner = db.info["workspace_id"]
    chunks = db.scalars(select(Chunk)).all()
    # Delete children before their parent rows to respect foreign keys.
    for model in (Chunk, Run, Paper, Collection):
        db.execute(delete(model).where(model.workspace_id == owner))
    db.execute(delete(Guest).where(Guest.id == owner))
    db.commit()
    if chunks:
        retrieval.remove_chunks(index, chunks)


def clean_expired(index):
    # Work in small batches. Never return these sessions to a visitor.
    with Session() as admin:
        expired = admin.scalars(select(Guest.id).where(Guest.expires <= int(time())).limit(50)).all()
    for owner in expired:
        with Session(info={"workspace_id": owner}) as db:
            clear_library(db, index)


def check_storage(db, size):
    count, used = db.execute(select(func.count(), func.sum(Paper.size))).one()
    if count >= 15 or (used or 0) + size > config.MAX_BYTES:
        raise ValueError("Guest libraries allow 15 PDFs and 25 MB total. Remove a paper to make room.")


def check_capacity(db, paper):
    # The free instance keeps its vector index in memory. Bound both disk and RAM.
    if db.scalar(select(func.count()).select_from(Chunk)) > 1200:
        raise ValueError("This would exceed the guest text limit. Try a shorter PDF.")
    with Session() as admin:
        used = admin.scalar(select(func.sum(Paper.size))) or 0
        chunks = admin.scalar(select(func.count()).select_from(Chunk))
    if used + paper.size > 150 * 1024 * 1024 or chunks + len(paper.chunks) > 6000:
        raise ValueError("The public server is at capacity. Try again later.")


def reserve_ai(db):
    """Count AI actions in the database so restarting the server cannot reset the quota."""
    if not config.API_KEY:
        return
    today = int(time()) // DAY
    guest = db.get(Guest, db.info["workspace_id"], with_for_update=True, populate_existing=True)
    if not guest:
        raise HTTPException(401, "Reopen the library to start a guest session.")
    if guest.day != today:
        guest.day, guest.requests = today, 0
    if guest.requests >= DAILY_PER_GUEST:
        raise HTTPException(429, "This guest library has used its 10 daily AI requests. Try again tomorrow.")
    # One daily counter across all browsers prevents cookie resets from removing the site limit.
    counter = db.get(Setting, "daily-ai", with_for_update=True)
    day, count = map(int, counter.value.split(":"))
    if day != today:
        count = 0
    if count >= DAILY_TOTAL:
        raise HTTPException(429, "The public AI quota is used up for today. Try again tomorrow.")
    guest.requests += 1
    counter.value = f"{today}:{count + 1}"
    db.commit()
