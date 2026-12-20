import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.deps import DbSession, MerchantUser, OwnerUser, client_ip
from app.log import mask_iban
from app.models import MerchantAccount, Role, User
from app.pipeline.checks.iban import InvalidIban, bank_code, validate_iban
from app.routers.auth import EMAIL_PATTERN, normalize_email, revoke_all_refresh_tokens
from app.security import hash_password, iban_hmac

router = APIRouter(prefix="/v1/merchant", tags=["comerciante"])

OPERATOR_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Operador não encontrado.")
ACCOUNT_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Conta não encontrada.")


class OperatorIn(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=128)

    _email = field_validator("email")(normalize_email)


class OperatorOut(BaseModel):
    id: uuid.UUID
    email: str
    active: bool
    last_login_at: datetime | None
    created_at: datetime


class AccountIn(BaseModel):
    iban: str = Field(max_length=40)
    label: str | None = Field(default=None, max_length=100)


class AccountOut(BaseModel):
    id: uuid.UUID
    iban_masked: str
    bank_code: str
    label: str | None
    created_at: datetime


def own_operator(db: DbSession, owner: User, operator_id: uuid.UUID) -> User:
    operator = db.scalar(
        select(User).where(
            User.id == operator_id,
            User.merchant_id == owner.merchant_id,
            User.role == Role.OPERATOR.value,
        )
    )
    if operator is None:
        raise OPERATOR_NOT_FOUND
    return operator


@router.get("/operators", response_model=list[OperatorOut])
def list_operators(owner: OwnerUser, db: DbSession):
    return db.scalars(
        select(User)
        .where(User.merchant_id == owner.merchant_id, User.role == Role.OPERATOR.value)
        .order_by(User.created_at)
    ).all()


@router.post("/operators", status_code=status.HTTP_201_CREATED, response_model=OperatorOut)
def create_operator(request: Request, body: OperatorIn, owner: OwnerUser, db: DbSession):
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um utilizador com este email.")
    operator = User(
        merchant_id=owner.merchant_id,
        email=body.email,
        password_hash=hash_password(body.password),
        role=Role.OPERATOR.value,
    )
    try:
        db.add(operator)
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Já existe um utilizador com este email."
        ) from None
    audit.record(db, "operator_created", "user", operator.id, owner.id, client_ip(request))
    db.commit()
    db.refresh(operator)
    return operator


@router.post("/operators/{operator_id}/deactivate", response_model=OperatorOut)
def deactivate_operator(request: Request, operator_id: uuid.UUID, owner: OwnerUser, db: DbSession):
    operator = own_operator(db, owner, operator_id)
    operator.active = False
    revoke_all_refresh_tokens(db, operator.id)
    audit.record(db, "operator_deactivated", "user", operator.id, owner.id, client_ip(request))
    db.commit()
    return operator


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(user: MerchantUser, db: DbSession):
    return db.scalars(
        select(MerchantAccount)
        .where(MerchantAccount.merchant_id == user.merchant_id)
        .order_by(MerchantAccount.created_at)
    ).all()


@router.post("/accounts", status_code=status.HTTP_201_CREATED, response_model=AccountOut)
def add_account(request: Request, body: AccountIn, owner: OwnerUser, db: DbSession):
    try:
        iban = validate_iban(body.iban)
    except InvalidIban as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None

    account = MerchantAccount(
        merchant_id=owner.merchant_id,
        iban_hmac=iban_hmac(iban),
        iban_masked=mask_iban(iban),
        bank_code=bank_code(iban),
        label=body.label,
    )
    try:
        db.add(account)
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta conta já está registada.") from None
    audit.record(db, "account_added", "merchant_account", account.id, owner.id, client_ip(request))
    db.commit()
    db.refresh(account)
    return account


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_account(request: Request, account_id: uuid.UUID, owner: OwnerUser, db: DbSession):
    account = db.scalar(
        select(MerchantAccount).where(
            MerchantAccount.id == account_id, MerchantAccount.merchant_id == owner.merchant_id
        )
    )
    if account is None:
        raise ACCOUNT_NOT_FOUND
    db.delete(account)
    audit.record(
        db, "account_removed", "merchant_account", account_id, owner.id, client_ip(request)
    )
    db.commit()
