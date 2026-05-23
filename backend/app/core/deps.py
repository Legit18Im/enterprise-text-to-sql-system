from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.security import decode_access_token, http_bearer
from app.db.session import get_db
from app.db import models


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(http_bearer),
    db: Session = Depends(get_db),
) -> models.User:
    """
    FastAPI dependency: decode the bearer token and return the active User.
    Raises HTTP 401 if the token is invalid or the user does not exist.
    Raises HTTP 403 if the user account is inactive.
    """
    token = credentials.credentials  # raw JWT string, no "Bearer " prefix
    payload = decode_access_token(token)
    user_id: int = int(payload.get("sub"))

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )
    return user
