import hashlib
import io
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdf.generic import DictionaryObject, IndirectObject

from app.config import get_settings

MAGIC = {b"%PDF-": "pdf", b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg"}


class IntakeError(ValueError):
    pass


@dataclass
class IntakeResult:
    kind: str
    sha256: str
    size: int
    pages: int | None


def detect_kind(data: bytes) -> str:
    for magic, kind in MAGIC.items():
        if data.startswith(magic):
            return kind
    raise IntakeError("Formato não suportado. Envie um PDF, PNG ou JPG.")


def _resolve(obj):
    return obj.get_object() if isinstance(obj, IndirectObject) else obj


def _has_active_content(reader: PdfReader) -> bool:
    root = _resolve(reader.trailer["/Root"])
    names = _resolve(root.get("/Names")) or {}
    if "/JavaScript" in names or "/EmbeddedFiles" in names:
        return True
    open_action = _resolve(root.get("/OpenAction"))
    if isinstance(open_action, DictionaryObject) and open_action.get("/S") == "/JavaScript":
        return True
    if "/AA" in root:
        return True
    for page in reader.pages:
        if "/AA" in page:
            return True
        for annot in _resolve(page.get("/Annots")) or []:
            annot = _resolve(annot)
            action = _resolve(annot.get("/A"))
            if annot.get("/Subtype") == "/FileAttachment":
                return True
            if isinstance(action, DictionaryObject) and action.get("/S") in (
                "/JavaScript",
                "/Launch",
            ):
                return True
    return False


def _check_pdf(data: bytes) -> int:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise IntakeError("PDF protegido por password ou cifrado. Envie o PDF original.")
        pages = len(reader.pages)
        active = _has_active_content(reader)
    except IntakeError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError):
        raise IntakeError("O PDF está danificado ou não é válido.") from None
    if active:
        raise IntakeError("O PDF contém JavaScript ou ficheiros embutidos e não é aceite.")
    max_pages = get_settings().max_pdf_pages
    if pages == 0 or pages > max_pages:
        raise IntakeError(f"O PDF tem de ter entre 1 e {max_pages} páginas.")
    return pages


def _check_image(data: bytes) -> None:
    max_pixels = get_settings().max_image_pixels
    # Evita "decompression bombs": o Pillow recusa imagens acima deste limite ao abrir.
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > max_pixels:
                raise IntakeError("A imagem tem demasiados píxeis.")
            image.verify()
    except IntakeError:
        raise
    except Image.DecompressionBombError:
        raise IntakeError("A imagem tem demasiados píxeis.") from None
    except (OSError, SyntaxError, ValueError):
        raise IntakeError("A imagem está danificada ou não é válida.") from None


def inspect_file(data: bytes) -> IntakeResult:
    if not data:
        raise IntakeError("O ficheiro está vazio.")
    if len(data) > get_settings().max_upload_bytes:
        raise IntakeError("O ficheiro é demasiado grande.")
    kind = detect_kind(data)
    pages = _check_pdf(data) if kind == "pdf" else None
    if kind != "pdf":
        _check_image(data)
    return IntakeResult(kind, hashlib.sha256(data).hexdigest(), len(data), pages)


def store_file(data: bytes, kind: str) -> Path:
    # Nome aleatório: o nome original pode ter dados pessoais e não é preciso.
    folder = get_settings().storage_dir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.{kind}"
    path.write_bytes(data)
    return path


def ela_map_path(file_path: Path) -> Path:
    return file_path.with_name(f"{file_path.stem}-ela.png")


def delete_stored_files(file_path: str | None) -> None:
    if not file_path:
        return
    path = Path(file_path)
    path.unlink(missing_ok=True)
    ela_map_path(path).unlink(missing_ok=True)
