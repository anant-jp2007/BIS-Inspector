"""Application configuration, service connections, and embedding model lifecycle."""

from neo4j import GraphDatabase
from pathlib import Path
from pydantic_settings import BaseSettings
from qdrant_client import QdrantClient
import logging
import threading


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
log = logging.getLogger("bis-api")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
GENERATED_DIR = BASE_DIR / "generated_tenders"
UPLOAD_DIR = BASE_DIR / "uploaded_tenders"
GENERATED_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)


class Settings(BaseSettings):
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_COLLECTION: str = "bis_chunks_hybrid"
    MEMGRAPH_URI: str = "bolt://localhost:7687"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000"
    DENSE_MODEL: str = "BAAI/bge-m3"
    SPARSE_MODEL: str = "Qdrant/bm25"

    # LLM. Provider is detected from the key prefix (gsk_ = Groq, xai- = xAI, sk-or- = OpenRouter)
    # or from OPENAI_BASE_URL, so any OpenAI-compatible key works.
    OPENAI_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENAI_API_KEY: str = ""
    LLM_MODEL: str = "openai/gpt-oss-120b"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = ""
    XAI_API_KEY: str = ""
    XAI_MODEL: str = "grok-3-mini"
    LLM_PROVIDER: str = "auto"  # auto | groq | openrouter | xai

    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB: str = "bis_demo"
    JWT_SECRET: str = "bis-demo-secret-change-me"
    JWT_DAYS: int = 7

    TENDER_MAX_MB: int = 25
    TENDER_LLM_TIMEOUT_S: int = 90
    MEMGRAPH_TIMEOUT_S: int = 5
    CHAT_MAX_HISTORY: int = 12
    CHAT_CONTEXT_CHUNKS: int = 10
    CERT_DIR: str = "data/certificates"  # scraped BIS certification JSON files
    LATEX_COMPILER: str = ""   # optional explicit path to pdflatex/xelatex/tectonic
    LATEX_REMOTE: bool = False  # fallback: compile on texlive.net when no local engine exists
    COMPLIANCE_JSON: str = "data/compliance.json"
    REVISION_JSON: str = "data/revision.json"

    class Config:
        env_file = str(Path(__file__).resolve().parent / ".env")
        extra = "ignore"


settings = Settings()

_qdrant = QdrantClient(url=settings.QDRANT_URL, timeout=20)
_memgraph = GraphDatabase.driver(
    settings.MEMGRAPH_URI,
    auth=("", ""),
    connection_timeout=settings.MEMGRAPH_TIMEOUT_S,
)
_dense = None
_sparse = None
_MODEL_LOCK = threading.Lock()


def dense_model():
    global _dense
    if _dense is None:
        with _MODEL_LOCK:
            if _dense is None:
                from sentence_transformers import SentenceTransformer
                log.info("loading dense model %s", settings.DENSE_MODEL)
                _dense = SentenceTransformer(settings.DENSE_MODEL)
    return _dense


def sparse_model():
    global _sparse
    if _sparse is None:
        with _MODEL_LOCK:
            if _sparse is None:
                from fastembed import SparseTextEmbedding
                log.info("loading sparse model %s", settings.SPARSE_MODEL)
                _sparse = SparseTextEmbedding(model_name=settings.SPARSE_MODEL)
    return _sparse
