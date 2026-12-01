import logging
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db
from app.log import setup_logging

setup_logging()
logger = logging.getLogger(__name__)

app = FastAPI(title="Tcheka API", version="0.1.0")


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
