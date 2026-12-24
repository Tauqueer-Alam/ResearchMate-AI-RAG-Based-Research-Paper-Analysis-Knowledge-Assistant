"""Validate incoming requests and limit what goes back to the browser."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Form(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", from_attributes=True)


class CollectionForm(Form):
    name: str = Field(min_length=1, max_length=50)
    color: Literal["purple", "blue", "teal", "orange", "pink", "red"]


class CollectionView(CollectionForm):
    id: str


class PaperEdit(Form):
    title: str | None = Field(default=None, min_length=1, max_length=400)
    authors: str | None = Field(default=None, max_length=500)
    year: int | None = Field(default=None, ge=1000, le=2100)
    collection_id: str | None = None
    starred: bool | None = None


class PaperView(PaperEdit):
    id: str
    pages: int
    filename: str
    size: int


class Turn(Form):
    question: str = Field(max_length=1500)
    answer: str = Field(max_length=10000)


class Chat(Form):
    question: str = Field(min_length=1, max_length=1500)
    paper_ids: list[str] = Field(default_factory=list)
    history: list[Turn] = Field(default_factory=list, max_length=4)


class Comparison(Form):
    paper_ids: list[str] = Field(min_length=2, max_length=5)


class RetrievalLabels(Form):
    relevant: list[str] = Field(min_length=1)


class Review(RetrievalLabels):
    faithfulness: float | None = Field(default=None, ge=0, le=1)


class RunView(Form):
    """Return the answer and scores without internal workspace identifiers."""
    id: str
    created: datetime
    question: str
    answer: str
    sources: list
    scope: list
    mode: str
    latency_ms: int
    relevant: list | None
    precision: float | None
    recall: float | None
    faithfulness: float | None
    judge: str | None
