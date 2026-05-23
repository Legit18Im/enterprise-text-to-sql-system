from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.db.models import DatabaseConfig
from app.schemas.db import DatabaseConfigCreate
from app.utils.crypto import encrypt_secret, decrypt_secret
from app.connectors.mssql import test_connection as mssql_test


def create_db_config(
    db: Session,
    user_id: int,
    payload: DatabaseConfigCreate,
) -> DatabaseConfig:
    """Encrypt the password and persist the DB config."""
    encrypted_pw = encrypt_secret(payload.password)

    config = DatabaseConfig(
        user_id=user_id,
        name=payload.name,
        db_type=payload.db_type,
        host=payload.host,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        encrypted_password=encrypted_pw,
        driver=payload.driver,
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def get_user_db_configs(db: Session, user_id: int) -> list[DatabaseConfig]:
    return (
        db.query(DatabaseConfig)
        .filter(DatabaseConfig.user_id == user_id, DatabaseConfig.is_active.is_(True))
        .order_by(DatabaseConfig.created_at.desc())
        .all()
    )


def get_db_config(db: Session, config_id: int, user_id: int) -> DatabaseConfig:
    config = (
        db.query(DatabaseConfig)
        .filter(DatabaseConfig.id == config_id, DatabaseConfig.user_id == user_id)
        .first()
    )
    if not config:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Database config {config_id} not found.",
        )
    return config


def test_db_config(
    db_type: str,
    host: str,
    port: int,
    database: str,
    username: str,
    password: str,
    driver: str | None = None,
) -> dict:
    """
    Route the test request to the appropriate connector.
    Currently supports MSSQL; extend with elif blocks for PostgreSQL / MySQL.
    """
    if db_type == "mssql":
        return mssql_test(host, port, database, username, password, driver)

    # Placeholder for other connectors (Phase 2+)
    return {
        "success": False,
        "message": f"Connector for '{db_type}' is not yet implemented.",
        "latency_ms": None,
    }


def decrypt_db_password(config: DatabaseConfig) -> str:
    return decrypt_secret(config.encrypted_password)
