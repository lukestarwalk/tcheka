import io
import re
from datetime import datetime, timedelta
from typing import Any

from PIL import Image
from pypdf import PdfReader

from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal

EXIF_SOFTWARE = 0x0131
EXIF_MAKE = 0x010F
EXIF_MODEL = 0x0110
XMP_AGENT_RE = re.compile(r"softwareAgent[\"'>=\s]+([^\"'<]+)", re.IGNORECASE)


def _matching_editor(value: str | None, editors: list[str]) -> str | None:
    if not value:
        return None
    lowered = value.lower()
    return next((editor for editor in editors if editor in lowered), None)


def read_pdf_metadata(data: bytes) -> dict[str, Any]:
    reader = PdfReader(io.BytesIO(data))
    info = reader.metadata
    xmp_agents: list[str] = []
    try:
        root = reader.trailer["/Root"].get_object()
        if "/Metadata" in root:
            xml = root["/Metadata"].get_object().get_data().decode("utf-8", "ignore")
            xmp_agents = [agent.strip() for agent in XMP_AGENT_RE.findall(xml)]
    except (KeyError, ValueError, AttributeError):
        xmp_agents = []

    def date(attr: str) -> datetime | None:
        try:
            return getattr(info, attr) if info else None
        except ValueError:
            return None

    return {
        "producer": str(info.producer) if info and info.producer else None,
        "creator": str(info.creator) if info and info.creator else None,
        "created_at": date("creation_date"),
        "modified_at": date("modification_date"),
        "xmp_agents": xmp_agents,
    }


def check_pdf_metadata(
    rules: Rules, metadata: dict[str, Any], expected_producers: list[str]
) -> list[Signal]:
    config = rules.section("metadata")
    signals: list[Signal] = []
    tools = [metadata.get("producer"), metadata.get("creator"), *metadata.get("xmp_agents", [])]
    editor = next(
        (found for tool in tools if (found := _matching_editor(tool, config["pdf_editors"]))),
        None,
    )
    if editor:
        signals.append(
            rules.signal(
                "EDITOR_IN_METADATA",
                SignalCategory.FORENSIC,
                "O PDF foi gravado por um programa de edição de documentos.",
                details={"editor": editor},
            )
        )

    producer = (metadata.get("producer") or "").lower()
    if expected_producers and not any(expected in producer for expected in expected_producers):
        signals.append(
            rules.signal(
                "PRODUCER_UNEXPECTED",
                SignalCategory.FORENSIC,
                "O programa que gerou o PDF não é o que este banco costuma usar.",
            )
        )

    created, modified = metadata.get("created_at"), metadata.get("modified_at")
    margin = timedelta(minutes=config["mod_date_margin_minutes"])
    if created and modified and _comparable(created, modified) and modified > created + margin:
        signals.append(
            rules.signal(
                "PDF_MODIFIED_AFTER_CREATION",
                SignalCategory.FORENSIC,
                "O PDF foi modificado depois de ter sido criado.",
                details={"minutes": int((modified - created).total_seconds() // 60)},
            )
        )
    return signals


def _comparable(a: datetime, b: datetime) -> bool:
    return (a.tzinfo is None) == (b.tzinfo is None)


def check_image_metadata(rules: Rules, data: bytes, kind: str) -> list[Signal]:
    config = rules.section("metadata")
    with Image.open(io.BytesIO(data)) as image:
        exif = image.getexif()
        software = exif.get(EXIF_SOFTWARE)
        has_camera = bool(exif.get(EXIF_MAKE) or exif.get(EXIF_MODEL))

    signals: list[Signal] = []
    editor = _matching_editor(str(software) if software else None, config["image_editors"])
    if editor:
        signals.append(
            rules.signal(
                "EDITOR_IN_METADATA",
                SignalCategory.FORENSIC,
                "A imagem foi gravada por um programa de edição de imagem.",
                details={"editor": editor},
            )
        )
    # Capturas de ecrã são PNG e não trazem marca/modelo de câmara.
    if kind == "png" and has_camera:
        signals.append(
            rules.signal(
                "CAMERA_EXIF_ON_SCREENSHOT",
                SignalCategory.FORENSIC,
                "A captura de ecrã tem dados de câmara fotográfica, o que é invulgar.",
            )
        )
    return signals
