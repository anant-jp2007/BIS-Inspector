"""
config.py — pipeline constants.
"""

from pathlib import Path

# ---------------- Qdrant ----------------
QDRANT_URL   = "http://localhost:6333"
COLLECTION   = "bis_chunks"

# ---------------- Embedding model ----------------
EMBED_MODEL  = "BAAI/bge-m3"
EMBED_DIM    = 1024

# ---------------- Memgraph ----------------
MEMGRAPH_URI  = "bolt://localhost:7687"
MEMGRAPH_AUTH = ("", "")     # no auth by default

# ---------------- Folders ----------------
PDF_ROOT = Path("pdf_allcommitte")            # input
OUT_ROOT = Path("pdf_allcommitte.extracted")  # output (auto-created)