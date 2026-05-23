import logging
import logging.config
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# ── Logging setup (before any app imports so startup messages are captured) ────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
_startup_log = logging.getLogger("parseqri.startup")

from app.routes.health import router as health_router
from app.routes.auth import router as auth_router
from app.routes.db import router as db_router
from app.routes.query import router as query_router
from app.routes.csv import router as csv_router
from app.db.database import engine, test_connection
from app.db import models
from app.services.cache_service import init_chroma


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _startup_log.info("=== ParseQRi startup sequence ===")

    # ── 1. PostgreSQL connectivity ─────────────────────────────────────────
    _startup_log.info("[1/3] Testing PostgreSQL connection …")
    try:
        test_connection()
        _startup_log.info("[1/3] PostgreSQL connected ✓")
    except Exception as exc:
        _startup_log.critical(
            "[1/3] PostgreSQL UNREACHABLE — cannot start: %s", exc
        )
        raise RuntimeError(f"PostgreSQL connection failed: {exc}") from exc

    # ── 2. Create / verify DB tables ───────────────────────────────────────
    _startup_log.info("[2/3] Creating / verifying database tables …")
    try:
        models.Base.metadata.create_all(bind=engine)
        _startup_log.info("[2/3] Database tables ready ✓")
    except Exception as exc:
        _startup_log.critical("[2/3] Table creation FAILED: %s", exc)
        raise RuntimeError(f"Database table setup failed: {exc}") from exc

    # ── 3. ChromaDB initialisation ─────────────────────────────────────────
    _startup_log.info("[3/3] Initialising ChromaDB …")
    try:
        init_chroma()
        _startup_log.info("[3/3] ChromaDB initialised ✓")
    except Exception as exc:
        # ChromaDB is non-fatal — the app can still serve /health and /auth
        _startup_log.error(
            "[3/3] ChromaDB init FAILED (non-fatal, schema extraction will fail): %s",
            exc,
        )

    _startup_log.info("=== ParseQRi startup complete — ready to serve ===")
    yield
    _startup_log.info("=== ParseQRi shutdown ===")


app = FastAPI(
    title="ParseQRi API",
    description="Enterprise-grade Text-to-SQL backend",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust this depending on frontend URL in production, e.g. ["http://localhost:5173"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/health", tags=["health"])
app.include_router(auth_router,   prefix="/auth",   tags=["auth"])
app.include_router(db_router,     prefix="/db",     tags=["database"])
app.include_router(query_router,  prefix="/query",  tags=["query"])
app.include_router(csv_router,    prefix="/csv",    tags=["csv"])


@app.get("/", tags=["root"])
def root():
    return {"message": "ParseQRi backend is running", "version": "0.4.0"}
