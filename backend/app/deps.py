from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Role, User
from app.security import decode_access_token

limiter = Limiter(key_func=get_remote_address)
bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]

NOT_AUTHENTICATED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Sessão inválida ou expirada. Inicie sessão novamente.",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise NOT_AUTHENTICATED
    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise NOT_AUTHENTICATED
    # Lê sempre da BD: um utilizador desactivado perde o acesso sem esperar que o token expire.
    user = db.get(User, user_id)
    if user is None or not user.active:
        raise NOT_AUTHENTICATED
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role):
    def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Não tem permissão para esta operação.",
            )
        return user

    return check


MerchantUser = Annotated[User, Depends(require_roles(Role.OWNER, Role.OPERATOR))]
OwnerUser = Annotated[User, Depends(require_roles(Role.OWNER))]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
