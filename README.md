# BIS  Inspector

**Problem Statement ID:** 26108 · **Theme:** Smart Automation · **Category:** Software
**Team:** AADDAT (Team ID: 173483) · **Event:** Smart India Hackathon 2026

---
<p align="center">
  <strong>AI-Powered Recommendation Engine for Identifying Applicable Indian Standards</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/SIH-2026-blue?style=for-the-badge" />
  <img src="https://img.shields.io/badge/PS-26108-orange?style=for-the-badge" />
  <img src="https://img.shields.io/badge/Team-AADDAT-success?style=for-the-badge" />
  <img src="https://img.shields.io/badge/Status-Demo%20Ready-brightgreen?style=for-the-badge" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" />
  <img src="https://img.shields.io/badge/Next.js-000000?style=flat-square&logo=nextdotjs&logoColor=white" />
  <img src="https://img.shields.io/badge/Qdrant-DC244C?style=flat-square&logo=qdrant&logoColor=white" />
  <img src="https://img.shields.io/badge/Memgraph-B23C4A?style=flat-square&logo=neo4j&logoColor=white" />
  <img src="https://img.shields.io/badge/MongoDB-47A248?style=flat-square&logo=mongodb&logoColor=white" />
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/LaTeX-008080?style=flat-square&logo=latex&logoColor=white" />
</p>


## System Architecture

![Tender Inspector Architecture](./docs/assets/architecture.png)






## Table of Contents

1. [Introduction](#1-introduction)
2. [The Problem](#2-the-problem)
3. [Data Extraction — Quality & Scalability](#3-data-extraction--quality--scalability)
4. [System Architecture](#4-system-architecture)
5. [Tech Stack](#5-tech-stack)
6. [Feasibility & Viability](#6-feasibility--viability)
7. [Repository Layout](#7-repository-layout)
8. [How to Start](#8-how-to-start)
9. [Testing the Pipeline](#9-testing-the-pipeline)
10. [Troubleshooting](#10-troubleshooting)
11. [Team](#11-team)

---

## 1. Introduction

**BIS  Inspector** is an AI-driven assistant that helps government procurement officers discover the *right* Indian Standards (IS) for any product they are tendering — including the test methods, sampling standards, safety standards and cross-referenced documents that are easy to miss.

Given a plain-language product description (e.g. *"Portland cement OPC 43 grade"* or *"HDPE pipes for potable water"*) the system:

- **Understands context** — extracts product, use case and procurement intent.
- **Retrieves** the applicable standards from the full BIS corpus using a **hybrid engine** (exact · lexical · sparse · dense).
- **Maps relationships** via a **Memgraph knowledge graph** — related IS, normative references, test methods, safety, sampling, installation.
- **Detects versions** — flags outdated or superseded IS numbers.
- **Builds a structured tender** with scope, technical clauses, QA, marking and packaging — and exports it as a **PDF / LaTeX** document.

The system is already deployed on two BIS departments end-to-end (**CED — Civil Engineering**, **AYD — Ayurveda**) with the full document pipeline working.

---

## 2. The Problem

| Problem | Consequence |
|---|---|
| **Too many standards** — one product can map to 5–10+ IS documents | Reviewers miss applicable ones |
| **Related standards are hidden** — test, safety, terminology, sampling are elsewhere | Tenders cite only the product standard |
| **Outdated references** — withdrawn / superseded IS numbers | Non-compliant tenders |
| **Manual review is slow** — requirements scattered across hundreds of pages | Days of work per tender |
| **Specifications are hand-written** | Inconsistent, error-prone clauses |

---

## 3. Data Extraction — Quality & Scalability

Our pipeline is built around the *true source of truth* — the BIS corpus itself — not synthetic or scraped prose. This is what makes recommendations trustworthy.

### 3.1 Sources

| Source | What we take | Why it matters |
|---|---|---|
| **BIS Know Your Standards (KYSP)** | Per-standard metadata: number, title, status, amendments, cross-refs, committee, department | Structured ground truth for every IS |
| **Internet Archive (BIS PDFs)** | Full-text PDFs of individual Indian Standards | Clause-level content, not just metadata |
| **BIS Compulsory Certification Master List** | Scheme-I/II/IV/X products + their IS numbers | Mandatory-certification flag |
| **BIS Hallmarking Scheme** | IS 1417, IS 2112, IS 1418, IS 2113, IS 15820, IS 17278 | Hallmarking-specific compliance |
| **CPPP (eprocure.gov.in)** | Real published tenders, BOQs, specs | Real-world validation + demo evidence |

### 3.2 Extraction Pipeline

1. **PDF Parsing** — layout-aware extraction preserves headings, tables, figures and annexures. Tables are converted to Markdown for LLM readability.
2. **Data Cleaning & Normalization** — whitespace, hyphenation, header/footer removal, duplicate merges across revisions.
3. **Canonical Standard IDs** — every chunk carries a stable `standard_id` (e.g. `IS 4984:2016`) so it can be filtered, joined and cited deterministically.
4. **Metadata Enrichment** — every chunk is tagged with:
   ```
   uid · standard_id · standard_title · dept · committee
   group → subgroup → subsubgroup   (technical classification)
   ministry → department → standard  (administrative classification)
   kind ∈ {section, table, clause, annexure, reference}
   hierarchy_path · heading · page
   ```
5. **Section & Clause Chunking** — chunks follow the document's own hierarchy (`4 PACKING, STORAGE AND MARKING → 4.4 BIS Certification Marking`) so retrieved evidence is always traceable.
6. **Dual-Vector Indexing** — each chunk gets a **1024-d dense vector** (BGE-M3) **and** a **sparse lexical vector** (BGE-M3 lexical weights) with **IDF modifier** in Qdrant — see [§4.2](#42-hybrid-retrieval-engine).

### 3.3 Current Scale

- **~18,785** chunks indexed live across **2 departments** (AYD, CED).
- Typical chunk size: 400–1500 tokens, table chunks preserved as Markdown.
- Full pipeline is **dept-agnostic** — adding a new department means ingesting its PDFs; no schema or code changes are needed.

### 3.4 Why It Scales

- **Stateless, one-shot ingestion** — Qdrant points are created from JSON; re-running `ingest.py` is idempotent (deterministic UUIDs from `uid`).
- **Metadata pre-filtering** — retrieval narrows the search space by `dept` / committee / group before ANN, cutting the candidate pool by orders of magnitude as the corpus grows.
- **Hybrid retrieval** — as the corpus scales, dense-only drift is compensated by sparse lexical matching and exact `standard_id` lookup.
- **Knowledge graph separation** — Memgraph handles relationships independently from vector storage, so relationship queries never degrade retrieval latency.
- **Compute efficiency** — only the top-K fused chunks reach the LLM (~70% lower token cost vs. naive full-corpus RAG).

---

## 4. System Architecture

Six-stage pipeline, from raw input to compiled PDF.

```
┌────────────────────────────────────────────────────────────────────────────┐
│ 1. INPUT            │ 2. PROCESSING        │ 3. HYBRID RETRIEVAL           │
│ ─────────────────── │ ──────────────────── │ ──────────────────────────    │
│ • Chat (NL)         │ • Clean / normalize  │ • Query understanding (LLM)   │
│ • Tender form       │ • Canonical IS IDs   │   ├─ Extract product ctx      │
│ • Uploaded PDF      │ • Metadata tags      │   ├─ Detect dept / group      │
│                     │ • Section chunking   │   └─ Expand synonyms          │
│                     │ • Dual-vector embed  │ • Exact IS number match       │
│                     │                      │ • BM25 / sparse lexical       │
│                     │                      │ • Semantic (dense)            │
│                     │                      │ • RRF fusion → top-K          │
└─────────────────────┴──────────────────────┴───────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────────┐
│ 4. KNOWLEDGE GRAPH  │ 5. AI RECOMMENDATION │ 6. TENDER BUILDER             │
│ ─────────────────── │ ──────────────────── │ ──────────────────────────    │
│ • Standard → Standard (ref, supersedes)     │ • Scope                       │
│ • Standard → Test Method                    │ • Applicable IS               │
│ • Standard → Safety / Sampling              │ • Technical clauses           │
│ • Standard → Committee / Ministry           │ • QA / Inspection             │
│ • Group → Subgroup → Sub-subgroup           │ • Marking & Packaging         │
│ • Graph traversal → expand candidates       │ • Referred standards          │
│                                             │ • LaTeX → PDF compile         │
└────────────────────────────────────────────────────────────────────────────┘
```

### 4.1 Data Processing & Standard Organization

Two independent hierarchies are maintained — one administrative, one technical — and every chunk links to both.

```
Administrative (Ministry Path)          Technical (Group Path)
─────────────────────────────           ──────────────────────
Ministry → Department → Standard        Group → Subgroup → Sub-subgroup → Standard
```

Each standard is also tagged with a **type** so the recommendation engine can reason about it:

`Product spec · Test method · Sampling · Terminology · Safety · Installation / Maintenance · Allied / Supporting`

### 4.2 Hybrid Retrieval Engine

Four parallel retrieval paths, fused with **Reciprocal Rank Fusion (RRF)**:

| Path | Signal | When it wins |
|---|---|---|
| **Exact IS Number Match** | Literal `standard_id` filter | User typed "IS 8112" |
| **Lexical (BM25)** | Token overlap | Rare domain terms ("aflatoxin", "SDR 21") |
| **Sparse (BGE-M3 lexical)** | Learned term weights | Partial keyword overlap |
| **Semantic (BGE-M3 dense)** | Meaning | Paraphrases ("hard hat" ≈ "safety helmet") |

RRF fusion: `score(d) = Σ 1 / (k + rank_i(d))` with `k = 60`. Scale-free, no tuning required, robust across all four signals.

### 4.3 Knowledge Graph (Memgraph)

Stores the *why* behind standard relationships. Traversed at query time to expand the candidate set.

- **Normative references** — IS A cites IS B, so B is pulled even if it never matched the query directly.
- **Version chains** — superseded → current, so outdated citations can be flagged.
- **Administrative + technical classification** — for scope-aware filtering.
- **Standard types** — product / test / sampling / safety, so a "missing test method" can be diagnosed.

### 4.4 AI Recommendation & Tender Intelligence

1. User query → LLM extracts `{product_name, description, quantity, dept}`.
2. Hybrid retrieval returns top-K chunks.
3. Graph expansion fetches cross-referenced standards.
4. LLM synthesizes a structured tender:
   - Scope
   - Applicable standards (primary + referred)
   - Technical specification / clauses
   - QA / inspection
   - Marking & packaging
   - Referred standards with one-line purpose
5. LaTeX render → PDF (remote or local Tectonic).

### 4.5 API Surface

| Endpoint | Purpose |
|---|---|
| `GET /health` | Service + DB connectivity |
| `POST /search-only` | Retrieval only — no LLM call (free to test) |
| `POST /tender` | Single-clause generation |
| `POST /tender/full` | Full tender document (primary + referred + LLM) |

---

## 5. Tech Stack

| Layer | Technology |
|---|---|
| **Document parsing** | Python, PyPDF, layout-aware extraction |
| **Vector store** | Qdrant — dense (1024-d) + sparse (BM25 / lexical, IDF) |
| **Knowledge graph** | Memgraph (Cypher) |
| **Embeddings** | BGE-M3 (dense + sparse in one model) |
| **Reranking** | RRF fusion in Qdrant |
| **LLM** | Groq / OpenRouter (free-tier compatible) |
| **Backend API** | FastAPI (Python) |
| **Frontend** | Next.js + Tailwind CSS |
| **Document output** | LaTeX → PDF (Tectonic) |
| **Persistent store** | MongoDB (users, chats, tenders, selections) |

---

## 6. Feasibility & Viability

**Operational** — Fits existing procurement workflows. Officers interact via chat or form; the system handles retrieval, analysis and tender drafting in one place.

**Economic** — Built entirely on open-source components (Qdrant, Memgraph, BGE-M3, Tectonic, Next.js, FastAPI). No licensing cost. Only LLM inference is metered — and the hybrid retrieval keeps token usage ~70% lower than naive RAG.

**Computational** — Only relevant standards and sections reach the LLM. At 18k+ chunks, end-to-end tender generation completes in seconds on a laptop.

**Market** — Government procurement via GeM alone has crossed **₹17.72 lakh crore** since inception, with **3.48 crore+** procurement orders as of Feb 2026.

---

## 7. Repository Layout

```
Server/
├── bis_api/                 # Active FastAPI application
├── bis_web/                 # Active Next.js application
│   ├── src/app/             # App Router page entry points
│   ├── src/features/        # Dashboard, chat, standards, and tenders
│   ├── src/components/      # Shared UI, grouped by domain
│   └── src/lib/             # API client, types, and utilities
├── legacy_api/              # Historical API versions
├── compose.deploy.yml       # Containerized application and dependencies
├── docker-compose.yml       # Development data services
└── dev_start.bat            # Existing Windows startup
bis_scraper/
├── collection/               # Catalogue collection scripts
├── enrichment/               # Standards-enrichment variants
├── bis_pipeline/             # Ingestion and embeddings
├── pdf_parse/                # PDF parsing
└── certificates/             # Certification data scripts
docs/assets/                  # Architecture assets
legacy/web/                   # Earlier Next.js prototype
```

---

## 8. How to Start

All commands run from **`D:\CODE\bis\Server`** in Command Prompt or PowerShell.

### 8.0 One-time checks

- **Docker Desktop** installed and running (whale icon → "Engine running").
- Python venv exists at `Server\.venv`.
- Node.js installed (`node -v`).
- `bis_api\.env` holds the Groq key, DB URLs and `LATEX_REMOTE=true`.

### 8.1 Quick way — one command

```bat
cd /d D:\CODE\bis\Server
dev_start.bat
```

`dev_start.bat` performs four actions:

1. `docker compose up -d` — starts Qdrant, Memgraph, Memgraph Lab, MongoDB.
2. Installs backend extras (`pymongo`, `bcrypt`, `pyjwt`).
3. Opens a window for the **backend** (FastAPI on port **8000**).
4. Opens a window for the **frontend** (Next.js).

Wait ~20–40 s, then open **http://localhost:3000**.
If port 3000 is busy, Next.js auto-picks **3001** — check `frontend.log`.

### 8.2 Manual way — three terminals

**Terminal 1 — databases**
```bat
cd /d D:\CODE\bis\Server
docker compose up -d
docker compose ps
```

**Terminal 2 — backend**
```bat
cd /d D:\CODE\bis\Server\bis_api
..\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

**Terminal 3 — frontend**
```bat
cd /d D:\CODE\bis\Server\bis_web
npm install
npm run dev
```

### 8.3 Verify everything is up

| What | URL / Command | Expected |
|---|---|---|
| Backend health | `http://localhost:8000/health` | JSON: `qdrant / memgraph / mongo ok` |
| API docs (Swagger) | `http://localhost:8000/docs` | Swagger page |
| Frontend | `http://localhost:3000` (or `3001`) | BIS  Inspector dashboard |
| Qdrant dashboard | `http://localhost:6333/dashboard` | Collection `bis_chunks` |
| Memgraph Lab | `http://localhost:3005` | Quick connect → `MATCH (n) RETURN count(n);` |
| MongoDB (Compass) | `mongodb://localhost:27017` | DB `bis_demo` |

Demo login credentials: `bis_api\data\demo_accounts.json`.

### 8.4 Stopping

- Close the backend and frontend windows (or `Ctrl+C`).
- `docker compose stop` — stops databases, **keeps data**.
- ❌ **Never** run `docker compose down -v` — it deletes Qdrant and Mongo volumes. Memgraph has no volume, so even a plain `down` wipes the graph. Always use `stop`.

---

## 9. Testing the Pipeline

Once backend is up, test the retrieval + generation chain directly.

### 9.1 Retrieval only (no LLM cost)

```powershell
$body = '{"products":[{"product_name":"Portland cement OPC 43 grade","product_description":"For structural concrete work","quantity":"1000 bags","dept":"CED"}],"include_debug":true}'
Invoke-RestMethod -Uri http://127.0.0.1:8000/search-only -Method Post -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 10
```

### 9.2 Full tender (retrieval + LLM + referred standards)

```powershell
$body = '{"products":[{"product_name":"Portland cement OPC 43 grade","product_description":"For structural concrete work","quantity":"1000 bags","dept":"CED"}],"include_debug":true}'
Invoke-RestMethod -Uri http://127.0.0.1:8000/tender/full -Method Post -ContentType "application/json" -Body $body | ConvertTo-Json -Depth 10
```

Expected output shape:
```json
{
  "results": [{
    "product_name": "Portland cement OPC 43 grade",
    "dept": "CED",
    "primary_standards": ["IS 8112:2013", "IS 269", "..."],
    "referred_standards": ["IS 4031", "IS 1489", "..."],
    "tender_document": "1. SCOPE\n...\n6. REFERRED STANDARDS\n...",
    "retrieved_chunks": [],
    "referred_chunks": []
  }]
}
```

### 9.3 Other CED test inputs

```
Portland cement OPC 43 grade
TMT steel bars Fe 500D
HDPE pipes for water supply
Burnt clay bricks class 10
Coarse aggregate 20mm
Structural steel E350
```

### 9.4 Other AYD test inputs

```
Herbal extract for medicinal use
Ashwagandha root powder
Aflatoxin contamination limits
```

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| "Another next dev server is already running" | Open the port it prints (usually 3001), or `taskkill /PID <pid> /F` and restart |
| Port 8000 already in use | `netstat -ano \| findstr :8000` → `taskkill /PID <pid> /F` |
| Docker errors / "cannot connect to Docker daemon" | Start Docker Desktop and wait until ready |
| Graph page is empty | Memgraph lost data (container recreated). Re-run the graph import script |
| PDF compile fails | Keep `LATEX_REMOTE=true` in `bis_api\.env`. Local binary at `bis_api\bin\tectonic.exe` |
| `Wrong input: Not existing vector name` | Check Qdrant collection's vector names — currently `dense` / `sparse` |
| `No appropriate index for faceting` | Create a payload index on `dept` / `standard_id` |
| Referred chunks empty | `standard_id` needs a **TEXT** payload index for partial match (`IS 269` → `IS 269 : 2015`) |

---

## 11. Team

**AADDAT** — Team ID **173483**

| Member | Role |
|---|---|
| **Abhishek Ojha** | Team Lead |
| **Tanvi Patidar** | Member |
| **Anant Parmar** | Member |
| **Dhiraj Kushwaha** | Member |
| **Dhairya Maru** | Member |
| **Arjun Sharma** | Member |

---

*Smart India Hackathon 2026 · Problem Statement 26108 · Smart Automation · Software*
