from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.db.session import get_db
from app.core.config import settings
from app.services.cache_service import get_chroma_client

router = APIRouter()


@router.get("", summary="Full system health check")
def health_check(db: Session = Depends(get_db)):
    status_report = {
        "api": "ok",
        "postgres": "unknown",
        "chromadb": "unknown",
        "ollama_url": settings.OLLAMA_BASE_URL,
    }

    # PostgreSQL check
    try:
        db.execute(text("SELECT 1"))
        status_report["postgres"] = "ok"
    except Exception as e:
        status_report["postgres"] = f"error: {str(e)}"

    # ChromaDB check
    try:
        client = get_chroma_client()
        client.heartbeat()
        status_report["chromadb"] = "ok"
    except Exception as e:
        status_report["chromadb"] = f"error: {str(e)}"

    overall = all(v == "ok" for k, v in status_report.items() if k != "ollama_url")
    return {"status": "healthy" if overall else "degraded", "checks": status_report}
