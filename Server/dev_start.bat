@echo off
REM Starts the BIS demo stack: Docker services, FastAPI backend, Next.js frontend.
cd /d "%~dp0"
echo [1/4] Starting Docker services (qdrant, memgraph, mongo)...
docker compose up -d
echo [2/4] Installing backend requirements...
where uv >nul 2>nul
if not errorlevel 1 (
    uv pip install --python ".venv\Scripts\python.exe" -r "bis_api\requirements.txt"
    if errorlevel 1 ".venv\Scripts\python.exe" -m pip install -r "bis_api\requirements.txt"
) else (
    ".venv\Scripts\python.exe" -m pip install -r "bis_api\requirements.txt"
)
if errorlevel 1 (
    echo ERROR: Backend requirements could not be installed.
    exit /b 1
)
where pdflatex >nul 2>nul && echo pdflatex found || echo WARNING: pdflatex not on PATH - PDF compile will fail
echo [3/4] Starting backend on :8000 ...
start "BIS backend" cmd /k "cd /d %~dp0bis_api && ..\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000 > ..\backend.log 2>&1"
echo [4/4] Starting frontend on :3000 ...
start "BIS frontend" cmd /k "cd /d %~dp0bis_web && call npm install --no-audit --no-fund && npm run dev > ..\frontend.log 2>&1"
echo Done. Logs: backend.log, frontend.log
