import logging
import re

IBAN_RE = re.compile(r"\bAO\d{2}(?:\s?\d){21}\b")
EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
PHONE_RE = re.compile(r"(?<![\d•])(?:(?:\+|00)244[\s-]?)?9\d{2}[\s-]?\d{3}[\s-]?(\d{3})(?!\d)")


def mask_iban(iban: str) -> str:
    digits = re.sub(r"\s", "", iban)
    return f"{digits[:4]} •••• •••• •••• •••• {digits[-4:]}"


def mask_personal_data(text: str) -> str:
    # A ordem importa: os dígitos de um IBAN também parecem um telefone.
    text = IBAN_RE.sub(lambda m: mask_iban(m.group(0)), text)
    text = EMAIL_RE.sub(r"\1•••@\2", text)
    return PHONE_RE.sub(r"9•• ••• \1", text)


def _mask_value(value):
    return mask_personal_data(value) if isinstance(value, str) else value


class PersonalDataFilter(logging.Filter):
    # Mascara a mensagem e cada argumento em separado, sem os juntar: o formatter de
    # acesso do uvicorn precisa de record.args intacto.
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _mask_value(record.msg)
        if isinstance(record.args, dict):
            record.args = {k: _mask_value(v) for k, v in record.args.items()}
        elif record.args:
            record.args = tuple(_mask_value(a) for a in record.args)
        return True


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(PersonalDataFilter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    # Os loggers do uvicorn têm handlers próprios e não passam pelo root.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, PersonalDataFilter) for f in logger.filters):
            logger.addFilter(PersonalDataFilter())
