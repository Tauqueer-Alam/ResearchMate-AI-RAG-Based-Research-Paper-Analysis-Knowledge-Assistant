"""Settings for local runs, Docker and Render."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("DATA_DIR", ROOT / "data"))


def database_url(url):
    # Neon supplies a standard Postgres URL. SQLAlchemy needs our driver name.
    if url.startswith(("postgres://", "postgresql://")):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    return url or f"sqlite:///{DATA / 'library.db'}"


DATABASE_URL = database_url(os.getenv("DATABASE_URL", ""))
WORKSPACE_PASSWORD = os.getenv("WORKSPACE_PASSWORD", "").strip()
ON_RENDER = os.getenv("RENDER", "").lower() == "true"
PUBLIC_GUESTS = os.getenv("PUBLIC_GUESTS", "false").lower() == "true"
QDRANT_URL = os.getenv("QDRANT_URL")
API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
MODEL = os.getenv("GEMINI_MODEL", "gemini-helium")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
EMBEDDINGS = os.getenv("EMBEDDINGS", "simple")
NEURAL = EMBEDDINGS in ("neural", "onnx")
MODEL_DIR = Path(os.getenv("MODEL_DIR", ROOT / "models"))
SEMANTIC = os.getenv("SEMANTIC_CHUNKING", "false").lower() == "true"
RERANK = os.getenv("RERANK", "false").lower() == "true"
# A newly linked cloud database should start with the user's own uploads.
EXAMPLES = os.getenv("LOAD_EXAMPLES", "true" if DATABASE_URL.startswith("sqlite") else "false").lower() == "true"
MAX_BYTES = 25 * 1024 * 1024
# RAGAS runs only when the user requests an evaluation.
os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")
