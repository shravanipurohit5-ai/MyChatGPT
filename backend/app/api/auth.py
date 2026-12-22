

import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import User

from backend.app.schemas.auth import (
    UserRegister,
    UserLogin,
    TokenResponse,
    UserResponse
)

from backend.app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    verify_access_token
)


router = APIRouter(prefix="/api", tags=["Authentication"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login", auto_error=False)


def _cookie_secure() -> bool:
    return os.getenv("COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes") or \
        os.getenv("APP_ENV", "").strip().lower() == "production"


# REGISTER API
@router.post("/register", response_model=UserResponse)
def register_user(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    email = str(user_data.email).strip().lower()

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered"
        )

    new_user = User(
        name=user_data.name.strip(),
        email=email,
        password_hash=hash_password(user_data.password)
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to register user"
        )

    return new_user


# LOGIN API
@router.post("/login", response_model=TokenResponse)
def login_user(
    user_data: UserLogin,
    response: Response,
    db: Session = Depends(get_db)
):
    email = str(user_data.email).strip().lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if not user or not user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if not verify_password(
        user_data.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    access_token = create_access_token(
        data={"sub": str(user.id)}
    )

    # Also set an HttpOnly cookie so page scripts never need to read the
    # token (Bearer header is still accepted for API clients and tests).
    from backend.app.core.config import ACCESS_TOKEN_EXPIRE_MINUTES

    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        user=user
    )



# GET CURRENT AUTHENTICATED USER
def get_current_user(
    request: Request,
    response: Response,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
):
    # Accept the Bearer header, falling back to the HttpOnly cookie set
    # at login (so browsers need not store tokens readable by scripts).
    effective_token = token or request.cookies.get("access_token")
    if not effective_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"}
        )

    payload = verify_access_token(effective_token)

    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    user_id = payload.get("sub")

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload"
        )

    try:
        user_id = int(user_id)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload"
        )

    current_user = db.query(User).filter(
        User.id == user_id
    ).first()

    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )

    # Upgrade Bearer-only sessions: (re)set the HttpOnly cookie so the
    # browser can also load authenticated resources (e.g. /api/files).
    if request.cookies.get("access_token") != effective_token:
        from backend.app.core.config import ACCESS_TOKEN_EXPIRE_MINUTES

        response.set_cookie(
            key="access_token",
            value=effective_token,
            httponly=True,
            samesite="lax",
            secure=_cookie_secure(),
            max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            path="/",
        )

    return current_user


# CURRENT USER PROFILE API
@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return current_user


# LOGOUT API
@router.post("/logout")
def logout_user(
    response: Response,
    current_user: User = Depends(get_current_user),
):
    # Stateless JWTs cannot be revoked server-side without a denylist;
    # the client discards its copy and we clear the cookie here. Requests
    # without a valid token/cookie are rejected by get_current_user.
    response.delete_cookie(key="access_token", path="/")
    return {"message": "Logged out successfully"}
