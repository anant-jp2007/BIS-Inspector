"""Assemble the FastAPI API and install application-wide handlers."""

import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

if __package__:
    from .routes.auth import router as auth_router
    from .routes.chat import router as chat_router
    from .routes.diagnostics import router as diagnostics_router
    from .routes.search import router as search_router
    from .routes.standards import router as standards_router
    from .routes.system import router as system_router
    from .routes.tenders import router as tenders_router
    from .routes.workspace import router as workspace_router
    from .runtime import dense_model, log, settings, sparse_model
    from .services.catalogue import _load_catalogue, _load_indexed_ids
else:
    from routes.auth import router as auth_router
    from routes.chat import router as chat_router
    from routes.diagnostics import router as diagnostics_router
    from routes.search import router as search_router
    from routes.standards import router as standards_router
    from routes.system import router as system_router
    from routes.tenders import router as tenders_router
    from routes.workspace import router as workspace_router
    from runtime import dense_model, log, settings, sparse_model
    from services.catalogue import _load_catalogue, _load_indexed_ids


app = FastAPI(title="BIS Inspector API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _warm_up():
    """Load catalogue, indexed-id map and embedding models in the background."""
    def work():
        _load_catalogue()
        _load_indexed_ids()
        try:
            dense_model()
            sparse_model()
            log.info("embedding models ready")
        except Exception as exc:
            log.warning("model warm-up failed: %s", exc)
    threading.Thread(target=work, daemon=True).start()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request, exc):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "detail": str(exc)[:500]},
    )


# This order matches the original route declarations, including path catch-alls.
app.include_router(system_router)
app.include_router(search_router)
app.include_router(chat_router)
app.include_router(standards_router)
app.include_router(auth_router)
app.include_router(workspace_router)
app.include_router(tenders_router)
app.include_router(diagnostics_router)
