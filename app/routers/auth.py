from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user, get_token_payload
from ..security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

DEFAULT_CATEGORIES = [("Food & Dining", "#f97316"), ("Transport", "#0ea5e9"), ("Shopping", "#ec4899"),
                      ("Bills & Utilities", "#eab308"), ("Rent", "#8b5cf6"), ("Entertainment", "#14b8a6"),
                      ("Health", "#ef4444"), ("Education", "#6366f1"), ("Other", "#64748b")]


def _token_out(user: m.User) -> dict:
    token, _ = create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.post("/register", response_model=schemas.TokenOut, status_code=status.HTTP_201_CREATED)
def register(body: schemas.RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(m.User).filter(m.User.email == email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = m.User(email=email, full_name=body.full_name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    db.add_all(m.Category(user_id=user.id, name=n, color=c, kind="expense") for n, c in DEFAULT_CATEGORIES)
    db.commit()
    db.refresh(user)
    return _token_out(user)


def _authenticate(db: Session, email: str, password: str) -> m.User:
    user = db.query(m.User).filter(m.User.email == email.lower()).first()
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        # same message for unknown email and wrong password: no user enumeration
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return user


@router.post("/login", response_model=schemas.TokenOut)
def login(body: schemas.LoginIn, db: Session = Depends(get_db)):
    return _token_out(_authenticate(db, body.email, body.password))


@router.post("/token", include_in_schema=True, summary="OAuth2 form login (used by Swagger 'Authorize')")
def token_form(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = _authenticate(db, form.username, form.password)
    token, _ = create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: dict = Depends(get_token_payload), user: m.User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    exp = datetime.fromtimestamp(payload["exp"], tz=timezone.utc).replace(tzinfo=None)
    db.add(m.RevokedToken(jti=payload["jti"], expires_at=exp))
    db.commit()


@router.get("/me", response_model=schemas.UserOut)
def me(user: m.User = Depends(get_current_user)):
    return user
