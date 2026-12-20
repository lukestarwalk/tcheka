import logging
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.db import get_db
from app.deps import limiter
from app.log import setup_logging
from app.routers import admin, auth, disputes, merchant, reports, verifications

setup_logging()
logger = logging.getLogger(__name__)

DESCRIPTION = """
API de verificação de comprovativos de transferência bancária.

Vereditos (`verdict`) e o campo `result` usado pelo front-end:
`issued_by_bank` e `consistent` -> `clear`; `suspicious` e `reused` -> `irregular`;
estado `unreadable` -> `inconclusive`. `confirmed` está reservado (sem integração bancária).

Dinheiro sempre em cêntimos (inteiro). Datas em UTC (ISO 8601); apresentar em `Africa/Luanda`.
"""

app = FastAPI(title="Tcheka API", version="0.1.0", description=DESCRIPTION)
app.state.limiter = limiter
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
for module in (auth, merchant, verifications, reports, disputes, admin):
    app.include_router(module.router)

STATUS_MESSAGES = {
    400: "Pedido inválido.",
    401: "Precisa de iniciar sessão.",
    403: "Não tem permissão para esta operação.",
    404: "Recurso não encontrado.",
    405: "Método não permitido neste endereço.",
    413: "O ficheiro é demasiado grande.",
    415: "Tipo de conteúdo não suportado.",
}

VALIDATION_MESSAGES = {
    "missing": "Campo obrigatório.",
    "string_too_short": "Tem de ter pelo menos {min_length} caracteres.",
    "string_too_long": "Pode ter no máximo {max_length} caracteres.",
    "string_pattern_mismatch": "Formato inválido.",
    "string_type": "Tem de ser texto.",
    "uuid_parsing": "Identificador inválido.",
    "json_invalid": "O corpo do pedido não é JSON válido.",
    "int_parsing": "Tem de ser um número inteiro.",
    "enum": "Valor não permitido.",
    "literal_error": "Valor não permitido.",
    "greater_than_equal": "Tem de ser pelo menos {ge}.",
    "less_than_equal": "Pode ser no máximo {le}.",
    "datetime_from_date_parsing": "Data inválida.",
    "datetime_parsing": "Data inválida.",
}


@app.exception_handler(StarletteHTTPException)
def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    # Os erros levantados pelo próprio FastAPI/Starlette trazem a frase em inglês do código HTTP.
    if detail == HTTPStatus(exc.status_code).phrase:
        detail = STATUS_MESSAGES.get(exc.status_code, "Não foi possível processar o pedido.")
    return JSONResponse({"detail": detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Não se devolve o valor recebido: pode ser uma password ou um IBAN.
    errors = []
    for error in exc.errors():
        if error["type"] == "value_error":
            # Mensagens dos nossos validadores, já em português.
            template = str(error["ctx"]["error"]).replace("{", "{{").replace("}", "}}")
        else:
            template = VALIDATION_MESSAGES.get(error["type"], "Valor inválido.")
        errors.append(
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "message": template.format(**error.get("ctx", {})),
            }
        )
    return JSONResponse({"detail": "Dados inválidos.", "errors": errors}, status_code=422)


@app.exception_handler(RateLimitExceeded)
def rate_limited(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        {"detail": "Demasiadas tentativas. Aguarde um pouco e tente novamente."}, status_code=429
    )


@app.exception_handler(Exception)
def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("erro não tratado em %s %s", request.method, request.url.path)
    return JSONResponse(
        {"detail": "Ocorreu um erro interno. Tente novamente mais tarde."}, status_code=500
    )


@app.get("/health", tags=["sistema"])
def health(db: Annotated[Session, Depends(get_db)]):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("health: base de dados indisponível")
        return JSONResponse(
            status_code=503, content={"status": "degraded", "database": "indisponível"}
        )
    return {"status": "ok", "database": "ok"}
