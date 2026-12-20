import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from app import audit
from app.config import get_settings
from app.deps import CurrentUser, DbSession, client_ip, limiter
from app.models import Merchant, RefreshToken, Role, User
from app.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)

router = APIRouter(prefix="/v1", tags=["autenticação"])

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/v1/auth"
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def normalize_email(value: str) -> str:
    return value.strip().lower()


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    nif: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9]+$")
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    phone: str = Field(min_length=9, max_length=30, pattern=r"^\+?[\d\s-]+$")
    password: str = Field(min_length=8, max_length=128)

    _email = field_validator("email")(normalize_email)

    @field_validator("name", "nif", "phone")
    @classmethod
    def strip(cls, value: str) -> str:
        return value.strip()


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)

    _email = field_validator("email")(normalize_email)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class MerchantOut(BaseModel):
    id: uuid.UUID
    name: str
    nif: str
    email: str
    phone: str
    status: str


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    merchant: MerchantOut | None


def me_out(user: User, merchant: Merchant | None) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        role=Role(user.role),
        merchant=MerchantOut.model_validate(merchant, from_attributes=True) if merchant else None,
    )


def issue_tokens(db: DbSession, response: Response, user: User) -> TokenOut:
    settings = get_settings()
    refresh = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
        )
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.is_prod,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )
    return TokenOut(
        access_token=create_access_token(user.id, user.role, user.merchant_id),
        expires_in=settings.access_token_minutes * 60,
    )


def revoke_all_refresh_tokens(db: DbSession, user_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


@router.post("/auth/register", status_code=status.HTTP_201_CREATED, response_model=MeOut)
@limiter.limit(lambda: get_settings().register_rate_limit)
def register(request: Request, body: RegisterIn, db: DbSession) -> MeOut:
    """Cria o comerciante e o utilizador dono (owner), que entra com o email do comerciante."""
    conflict = HTTPException(
        status.HTTP_409_CONFLICT, "Já existe uma conta com este NIF ou este email."
    )
    taken = db.scalar(
        select(Merchant.id).where(or_(Merchant.nif == body.nif, Merchant.email == body.email))
    ) or db.scalar(select(User.id).where(User.email == body.email))
    if taken:
        raise conflict

    merchant = Merchant(name=body.name, nif=body.nif, email=body.email, phone=body.phone)
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        role=Role.OWNER.value,
    )
    try:
        db.add(merchant)
        db.flush()
        user.merchant_id = merchant.id
        db.add(user)
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict from None
    audit.record(db, "register", "merchant", merchant.id, user.id, client_ip(request))
    db.commit()
    return me_out(user, merchant)


@router.post("/auth/login", response_model=TokenOut)
@limiter.limit(lambda: get_settings().login_rate_limit)
def login(request: Request, response: Response, body: LoginIn, db: DbSession) -> TokenOut:
    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(user.password_hash if user else None, body.password):
        audit.record(db, "login_failed", "user", user.id if user else None, ip=client_ip(request))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email ou password incorrectos.")
    if not user.active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Esta conta está desactivada.")

    user.last_login_at = datetime.now(UTC)
    tokens = issue_tokens(db, response, user)
    audit.record(db, "login", "user", user.id, user.id, client_ip(request))
    db.commit()
    return tokens


@router.post("/auth/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> TokenOut:
    invalid = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Sessão inválida ou expirada. Inicie sessão novamente."
    )
    if not refresh_token:
        raise invalid
    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(refresh_token))
        .with_for_update()
    )
    if stored is None:
        raise invalid

    now = datetime.now(UTC)
    if stored.revoked_at is not None:
        # Um token já rodado voltou a aparecer: alguém o copiou. Fecha todas as sessões.
        revoke_all_refresh_tokens(db, stored.user_id)
        audit.record(db, "refresh_reuse", "user", stored.user_id, ip=client_ip(request))
        db.commit()
        raise invalid
    user = db.get(User, stored.user_id)
    if stored.expires_at <= now or user is None or not user.active:
        raise invalid

    stored.revoked_at = now
    tokens = issue_tokens(db, response, user)
    db.commit()
    return tokens


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> None:
    if refresh_token:
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.token_hash == hash_refresh_token(refresh_token),
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=datetime.now(UTC))
        )
        db.commit()
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser, db: DbSession) -> MeOut:
    merchant = db.get(Merchant, user.merchant_id) if user.merchant_id else None
    return me_out(user, merchant)
