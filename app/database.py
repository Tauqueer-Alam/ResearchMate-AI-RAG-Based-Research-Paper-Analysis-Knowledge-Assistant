"""SQL is the source of truth. Qdrant is a search index we can rebuild."""
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Request, Response
from sqlalchemy import JSON, ForeignKey, LargeBinary, Text, UniqueConstraint, create_engine, event
from sqlalchemy.orm import (DeclarativeBase, Mapped, mapped_column, relationship,
                            sessionmaker, with_loader_criteria)

from . import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
# Public tables have their own names so private libraries stay untouched.
PREFIX = "guest_" if config.PUBLIC_GUESTS else ""


def get_db(request: Request, response: Response):
    with Session() as db:
        if config.PUBLIC_GUESTS:
            from .guests import connect_guest
            connect_guest(db, request, response)
        yield db


def new_id():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class LibraryItem:
    """The browser never supplies this field in a form or URL."""
    if config.PUBLIC_GUESTS:
        workspace_id: Mapped[str] = mapped_column(ForeignKey("guest_sessions.id"), index=True)


@event.listens_for(Session, "do_orm_execute")
def limit_to_workspace(query):
    # One filter covers list queries, object lookups, relationships and edits.
    owner = query.session.info.get("workspace_id")
    if owner:
        query.statement = query.statement.options(with_loader_criteria(
            LibraryItem, lambda item: item.workspace_id == owner, include_aliases=True))


@event.listens_for(Session, "before_flush")
def assign_workspace(db, flush_context, instances):
    if not config.PUBLIC_GUESTS:
        return
    for item in db.new:
        if isinstance(item, LibraryItem):
            item.workspace_id = db.info["workspace_id"]


class Collection(LibraryItem, Base):
    __tablename__ = PREFIX + "collections"
    if config.PUBLIC_GUESTS:
        __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(unique=not config.PUBLIC_GUESTS)
    color: Mapped[str]
    created: Mapped[datetime] = mapped_column(default=now)


class Paper(LibraryItem, Base):
    __tablename__ = PREFIX + "papers"
    if config.PUBLIC_GUESTS:
        __table_args__ = (UniqueConstraint("workspace_id", "digest"),)
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    title: Mapped[str]
    authors: Mapped[str]
    year: Mapped[int | None]
    filename: Mapped[str]
    pages: Mapped[int]
    size: Mapped[int]
    starred: Mapped[bool] = mapped_column(default=False)
    collection_id: Mapped[str | None] = mapped_column(ForeignKey(PREFIX + "collections.id"))
    added: Mapped[datetime] = mapped_column(default=now)
    # Defer loading the large binary until someone opens the PDF.
    pdf: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    digest: Mapped[str] = mapped_column(unique=not config.PUBLIC_GUESTS)
    chunks: Mapped[list["Chunk"]] = relationship(cascade="all, delete-orphan", order_by="Chunk.position")


class Chunk(LibraryItem, Base):
    __tablename__ = PREFIX + "chunks"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    paper_id: Mapped[str] = mapped_column(ForeignKey(PREFIX + "papers.id"), index=True)
    position: Mapped[int]
    page: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    model: Mapped[str]


class Run(LibraryItem, Base):
    """One question plus its evidence and optional human or RAGAS evaluation."""
    __tablename__ = PREFIX + "runs"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    created: Mapped[datetime] = mapped_column(default=now)
    question: Mapped[str]
    answer: Mapped[str]
    sources: Mapped[list] = mapped_column(JSON)
    scope: Mapped[list] = mapped_column(JSON)
    mode: Mapped[str]
    latency_ms: Mapped[int]
    relevant: Mapped[list | None] = mapped_column(JSON)
    precision: Mapped[float | None]
    recall: Mapped[float | None]
    faithfulness: Mapped[float | None]
    judge: Mapped[str | None]


class Setting(Base):
    __tablename__ = PREFIX + "settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
