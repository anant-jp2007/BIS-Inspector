# BIS Inspector — databases, credentials and how to look inside them

Everything runs locally in Docker from `D:\CODE\bis\Server\docker-compose.yml`.
`dev_start.bat` runs `docker compose up -d`, so all of these start together.

| Store | What it holds | Address | Login | GUI to browse it |
|---|---|---|---|---|
| **MongoDB 7** | users, chats, messages, tender drafts, generated tenders, analyses, activity, searches | `mongodb://localhost:27017` | **none** (no auth in dev) | **MongoDB Compass** |
| **Qdrant** | vector index of standard PDFs (dense `bge-m3` + sparse BM25) | `http://localhost:6333` | none | Qdrant dashboard: http://localhost:6333/dashboard |
| **Memgraph** | BIS catalogue graph (Department → Committee → Standard, Group → SubGroup → SubSubGroup, `REFERS_TO`, sections, tables) | `bolt://localhost:7687` | none (user and password empty) | Memgraph Lab: http://localhost:3005 |

The backend reads its settings from `bis_api/.env`. Defaults (from `main.py`) apply when a key is missing:

```env
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=bis_chunks
MEMGRAPH_URI=bolt://localhost:7687
MONGO_URI=mongodb://localhost:27017      # default, not in .env yet
MONGO_DB=bis_demo                        # default database name
JWT_SECRET=bis-demo-secret-change-me     # signs login tokens; change it for anything public
LATEX_REMOTE=true                        # texlive.net fallback if Tectonic fails
```

---

## 1. MongoDB: yes, you can open it in Compass

1. Install **MongoDB Compass** (free) from mongodb.com/products/compass.
2. Click **New connection**, paste `mongodb://localhost:27017` and click **Connect**. No username or password is needed.
3. Open the **`bis_demo`** database. It appears after the first signup, chat or tender. Its collections:

| Collection | One document is… | Useful fields |
|---|---|---|
| `users` | an account | `email`, `name`, `organization`, `password_hash` (bcrypt, never the plain password), `basket` (current tender basket), `token_version` (bumped on logout) |
| `chat_sessions` | a conversation | `title`, `language`, `updated_at`, `message_count` |
| `messages` | one chat turn | `session_id`, `role`, `content`, `recommendations`, `citations` |
| `projects` | a tender **draft** in progress | `title`, `data.form`, `data.standards`, `status` |
| `tenders` | a generated tender **or** a tender analysis (`kind: generated / analysis`) | `title`, `standards`, `generated.sections`, `latex`, `pdf_path`, `coverage`, `mentioned_standards` |
| `activity` | a timeline event | `kind`, `label`, `ref`, `created_at` |
| `searches` | a recent search or recommendation query | `query`, `kind`, `top` |

**PDFs are not stored in MongoDB.** Only their paths are:
- compiled tenders: `bis_api\generated_tenders\<tender_id>\<tender_id>.pdf` (and `.tex`)
- uploaded tenders for analysis: `bis_api\uploaded_tenders\<tender_id>.pdf`

**Where the data physically lives:** in a Docker named volume, `server_mongo_data`. You can see it in Docker Desktop → *Volumes*. It survives `docker compose restart` and `docker compose down`, but **not** `docker compose down -v`.

### Optional: add a password to MongoDB
The dev setup has no authentication, which is fine because the port is only exposed on your machine. To add a password:
1. In `docker-compose.yml`, under `mongo:`, add
   ```yaml
   environment:
     MONGO_INITDB_ROOT_USERNAME: tender
     MONGO_INITDB_ROOT_PASSWORD: <choose-a-password>
   ```
2. Root users are only created on an **empty** volume. Either start fresh (`docker compose down`, then `docker volume rm server_mongo_data`; this deletes accounts, chats and tenders) or create the user yourself in Compass → *mongosh* with `db.getSiblingDB("admin").createUser({user:"tender", pwd:"...", roles:["root"]})`.
3. In `bis_api/.env`, set `MONGO_URI=mongodb://tender:<password>@localhost:27017/?authSource=admin`.
4. In Compass, connect with the same URI.

---

## 2. Qdrant (vector database)
- Open **http://localhost:6333/dashboard** → *Collections* → **`bis_chunks`**.
- Each point is one section or table chunk of a standard PDF. Its payload holds `standard_id`, `dept`, `kind`, `heading_number`, `heading_title`, `hierarchy_path`, `page_numbers` and `text`. Each point has two vectors: `dense` and `sparse`.
- Current size: about 18,800 points across 567 standards (AYD and CED PDFs).
- Useful filter in the dashboard: `{"must":[{"key":"standard_id","match":{"value":"IS 18082:2022"}}]}`.
- The data lives in the Docker volume `server_qdrant_data`. To add more departments later, run `processed_chunks_ministrywise/04_ingest_qdrant.py --dept <DEPT>`. The app picks up new standards on restart; nothing is hard-coded to AYD/CED.

---

## 3. Memgraph (graph database)
- I added **Memgraph Lab** to `docker-compose.yml` (container `memgraph-lab`). After running `docker compose up -d`, open **http://localhost:3005**, choose *Quick connect* (host `memgraph`, port `7687`, no user or password). Alternatively, install the Memgraph Lab desktop app and connect to `localhost:7687`.
- Queries to try in Lab:
  ```cypher
  // department → committees → standards
  MATCH (d:Department {alias:'CED'})-[:HAS_COMMITTEE]->(c:Committee)-[:HAS_STANDARD]->(s:Standard)
  RETURN d, c, s LIMIT 60;

  // what IS 18082 cites
  MATCH (s:Standard {is_number:'IS 18082:2022'})-[r:REFERS_TO]->(x) RETURN s, r, x;

  // section tree of an ingested standard
  MATCH (s:Standard {is_number:'IS 18082:2022'})-[:HAS_SECTION|HAS_CHILD*1..3]->(sec) RETURN s, sec LIMIT 80;
  ```
- Current contents: 24,329 `Standard`, 394 `Committee`, 17 `Department`, 38 `Group`, 180 `SubGroup`, 669 `SubSubGroup`, 11,044 `Section` and 10,239 `Table` nodes, and 142,107 `REFERS_TO` relationships.
- ⚠️ **The `memgraph` service has no Docker volume.** Its data lives inside the container, so `docker compose down` (or deleting the container) **wipes the graph**. `restart`, `stop` and `start` are safe. Before changing the `memgraph` service, back it up: in Lab or mgconsole run `CREATE SNAPSHOT;`, or re-run your graph build scripts afterwards.

---

## 4. Certification data (new)
- Your scraped files are copied to `bis_api\data\certificates\` (Scheme‑I, Scheme‑II/CRS, Scheme‑IV, Scheme‑X, Hallmarking). The originals in `bis_scraper\certificates` are untouched.
- The backend loads them on startup and matches by IS number and part, ignoring the edition year. They power the certification chips, the *Compliance & revision* tab, the Compare table and the *Certification* row of the tender coverage matrix.
- To refresh: re-run your scrapers, copy the new JSON into `bis_api\data\certificates\` (or set `CERT_DIR=` in `bis_api/.env` to point at `bis_scraper\certificates` directly), then restart the backend.

## 5. Quick health check
Open **http://localhost:8000/health** (or http://localhost:3001/api/health). It reports Qdrant, Memgraph, Mongo, the LLM endpoint and the LaTeX engine in one JSON response.
