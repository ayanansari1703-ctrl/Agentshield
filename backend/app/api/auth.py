from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.base import get_db
from app.db.models import User
from app.schemas.auth import LoginRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

# Verified when the username is unknown, so that case takes as long as a wrong password and the
# endpoint cannot be used to discover which usernames exist.
_DUMMY_HASH = hash_password("agentshield-unknown-user")


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    user = db.scalars(select(User).where(User.username == body.username)).first()
    password_ok = verify_password(
        user.password_hash if user is not None else _DUMMY_HASH,
        body.password.get_secret_value(),
    )
    # Rule 2: every failure ends in the same refusal.
    if user is None or not user.is_active or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TokenResponse(
        access_token=create_access_token(user.id, settings),
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserOut.model_validate(user),
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    """The signed-in user. Every route that must not be public uses get_current_user or require_role."""
    return UserOut.model_validate(current_user)
