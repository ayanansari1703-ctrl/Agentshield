"""Dependencies that every protected route uses."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.roles import Role
from app.core.security import decode_access_token
from app.db.base import get_db
from app.db.models import User

# auto_error=False so a missing or malformed header becomes our 401, not a 403.
_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Resolve the bearer token to an active user, or refuse the request with 401."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    try:
        user_id = decode_access_token(credentials.credentials, settings)
    except InvalidTokenError:
        raise unauthorized from None
    user = db.get(User, user_id)
    # The role is read from the database, never from the token, so it cannot be stale or forged.
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_role(*roles: Role) -> Callable[..., User]:
    """Restrict a route to some roles, e.g. Depends(require_role(Role.MANAGER))."""

    def role_checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            allowed = ", ".join(sorted(role.value for role in roles))
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Requires role: {allowed}")
        return user

    return role_checker
