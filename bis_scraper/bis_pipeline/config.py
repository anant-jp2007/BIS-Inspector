from pathlib import Path

QDRANT_URL     = "http://localhost:6333"
COLLECTION     = "bis_chunks"

MEMGRAPH_URI   = "bolt://localhost:7687"
MEMGRAPH_AUTH  = ("", "")          # no auth by default

EMBED_MODEL    = "BAAI/bge-m3"
EMBED_DIM      = 1024

DEPT_JSON_DIR  = Path("dept_comm")        # input: department standards JSON
CHUNKS_DIR     = Path("scraperPDF2")      # input: pdf_parse/extract_chunks.py output