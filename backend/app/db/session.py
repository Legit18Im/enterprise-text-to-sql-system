from typing import Generator
from app.db.database import SessionLocal


def get_db() -> Generator:
    """
    FastAPI dependency that provides a SQLAlchemy session.
    Ensures the session is always closed after the request.

    Usage:
        @router.get("/example")
        def example(db: Session = Depends(get_db)):
            ...
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
