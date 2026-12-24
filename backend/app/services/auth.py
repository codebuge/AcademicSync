import logging

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.session import get_db
from app.db.models import User

logger = logging.getLogger(__name__)

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login",
    auto_error=False
)

# Supabase signs logins with a private key and serves the public half here.
_jwks_client = jwt.PyJWKClient(
    f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json", timeout=5
) if settings.SUPABASE_URL else None


def _verified_claims(token: str) -> dict:
    """The token's claims. Raises jwt.PyJWTError unless its signature is valid."""
    # leeway: Supabase's clock may run a few seconds ahead of this server's.
    options = {"options": {"verify_aud": False}, "leeway": 10}
    # With Supabase configured only its keys count. A shared secret must not be
    # accepted as well: anyone who learns or guesses it could sign in as anybody.
    if _jwks_client:
        key = _jwks_client.get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["ES256", "RS256"], **options)

    # Local runs and tests without Supabase.
    error = jwt.InvalidTokenError("No JWT secret configured")
    for secret in filter(None, (settings.SUPABASE_JWT_SECRET, settings.SECRET_KEY)):
        try:
            return jwt.decode(token, secret, algorithms=["HS256"], **options)
        except jwt.PyJWTError as exc:
            error = exc
    raise error


def get_current_user(
    db: Session = Depends(get_db), 
    token: str = Depends(oauth2_scheme)
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception

    try:
        payload = _verified_claims(token)
    except jwt.PyJWTError as exc:
        logger.warning("Rejected login token: %s", exc)
        raise credentials_exception

    user_id: str = payload.get("sub")
    if not user_id:
        raise credentials_exception
        
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        # If user is valid in Supabase but profile row is missing in local DB, auto-sync on the fly
        email = payload.get("email", f"{user_id}@example.com")
        user_metadata = payload.get("user_metadata") or {}
        full_name = user_metadata.get("full_name") if isinstance(user_metadata, dict) else None
        current_semester = user_metadata.get("current_semester", 1) if isinstance(user_metadata, dict) else 1

        user = User(
            id=user_id,
            email=email,
            full_name=full_name,
            role="student",  # never from user_metadata: users can edit that themselves
            current_semester=current_semester if isinstance(current_semester, int) else 1
        )
        db.add(user)
        try:
            db.commit()
            db.refresh(user)
        except Exception:
            db.rollback()
            user = db.query(User).filter(User.id == user_id).first()
            if user is None:
                raise credentials_exception
    return user

def require_role(roles: list[str]):
    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: role must be one of {roles}"
            )
        return current_user
    return dependency
