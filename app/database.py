"""SQL is the source of truth. Qdrant is a search index we can rebuild."""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, LargeBinary, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from . import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with Session() as db:
        yield db


def new_id():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Collection(Base):
    __tablename__ = "collections"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(unique=True)
    color: Mapped[str]
    created: Mapped[datetime] = mapped_column(default=now)


class Paper(Base):
    __tablename__ = "papers"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    title: Mapped[str]
    authors: Mapped[str]
    year: Mapped[int | None]
    filename: Mapped[str]
    pages: Mapped[int]
    size: Mapped[int]
    starred: Mapped[bool] = mapped_column(default=False)
    collection_id: Mapped[str | None] = mapped_column(ForeignKey("collections.id"))
    added: Mapped[datetime] = mapped_column(default=now)
    # Defer loading the large binary until someone opens the PDF.
    pdf: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    digest: Mapped[str] = mapped_column(unique=True)
    chunks: Mapped[list["Chunk"]] = relationship(cascade="all, delete-orphan", order_by="Chunk.position")


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    paper_id: Mapped[str] = mapped_column(ForeignKey("papers.id"), index=True)
    position: Mapped[int]
    page: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    model: Mapped[str]


class Run(Base):
    """One question plus its evidence and optional human or RAGAS evaluation."""
    __tablename__ = "runs"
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
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]
