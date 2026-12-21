# How to start BIS Inspector

All commands run from `D:\CODE\bis\Server` in **Command Prompt** or **PowerShell**.

## 0. One-time checks
- **Docker Desktop** is installed and **running** (whale icon in the tray says "Engine running").
- Create a Python virtual environment at `Server\.venv` if it does not exist: run `py -3.11 -m venv .venv` from `Server`.
- Node.js is installed (`node -v`).
- `bis_api\.env` holds the Groq key (`gsk_...`), the DB URLs and `LATEX_REMOTE=true`.

## 1. The quick way (one command)
```bat
cd /d D:\CODE\bis\Server
dev_start.bat
```
This does four things:
1. `docker compose up -d` starts Qdrant, Memgraph, Memgraph Lab and MongoDB.
2. It installs the backend dependencies from `bis_api/requirements.txt`.
3. It opens a window for the **backend** (FastAPI on port 8000).
4. It opens a window for the **frontend** (Next.js).

Wait about 20–40 s, then open **http://localhost:3000**. If port 3000 is busy, Next.js picks **3001**, so check `frontend.log`.

## 2. The manual way (3 terminals)

**Terminal 1: databases**
```bat
cd /d D:\CODE\bis\Server
docker compose up -d
docker compose ps
```

**Terminal 2: backend**
```bat
cd /d D:\CODE\bis\Server\bis_api
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

**Terminal 3: frontend**
```bat
cd /d D:\CODE\bis\Server\bis_web
npm install
npm run dev
```

## 3. Check everything is up
| What | URL / command | Expected |
|---|---|---|
| Backend health | http://localhost:8000/health | JSON showing qdrant / memgraph / mongo ok |
| API docs | http://localhost:8000/docs | Swagger page |
| Frontend | http://localhost:3000 (or 3001) | Tender Inspector landing / dashboard |
| Qdrant dashboard | http://localhost:6333/dashboard | collection `bis_chunks` |
| Memgraph Lab | http://localhost:3005 | Quick connect → run `MATCH (n) RETURN count(n);` |
| MongoDB | Compass → `mongodb://localhost:27017` | db `bis_demo` |

Demo login: the account is in `bis_api\data\demo_accounts.json`.

## 4. Stopping
- Close the backend and frontend windows (or press Ctrl+C in them).
- `docker compose stop` stops the databases and **keeps the data**.
- **Don't** run `docker compose down -v`: it deletes the Qdrant and Mongo volumes. Memgraph has no volume, so even a plain `down` wipes the graph. Use `stop`.

## 5. Common problems
- **"Another next dev server is already running"**: open the port it prints (usually 3001), or run `taskkill /PID <pid> /F` and start again.
- **Port 8000 already in use**: `netstat -ano | findstr :8000`, then `taskkill /PID <pid> /F`.
- **Docker errors / "cannot connect to the Docker daemon"**: start Docker Desktop and wait until it's ready.
- **Graph page is empty**: Memgraph lost its data (a container was recreated). Re-run your graph import script.
- **PDF compile fails**: keep `LATEX_REMOTE=true` in `bis_api\.env`. Tectonic is at `bis_api\bin\tectonic.exe`.
