import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps, JpegImagePlugin

from app.models import SignalCategory
from app.pipeline.extract.document import Word
from app.pipeline.scoring import Rules, Signal

# Tabela de quantização de luminância do anexo K da norma JPEG (qualidade 50).
STANDARD_LUMA = np.array(
    [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69,
     56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81,
     104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99],
    dtype=float,
)  # fmt: skip
MAD_SCALE = 1.4826
# Pisos do MAD: evitam z enormes quando a referência é quase constante. No texto é relativo
# (a escala do erro muda com a qualidade); no fundo liso é absoluto.
TEXT_MIN_MAD_RATIO = 0.05
BLOCK_MIN_MAD = 0.5
SMALL_IMAGE_PIXELS = 400_000
BLOCKINESS_JPEG_RATIO = 1.3


@dataclass
class ElaResult:
    signals: list[Signal]
    score: float
    estimated_quality: int | None
    jpeg_history: bool
    regions: list[dict[str, Any]] = field(default_factory=list)


def estimate_jpeg_quality(image: Image.Image) -> int | None:
    tables = getattr(image, "quantization", None)
    if not tables or 0 not in tables:
        return None
    luma = np.array(tables[0], dtype=float)[:64]
    # Inverso da escala do libjpeg: S = 5000/q (q < 50) ou 200 - 2q (q >= 50).
    scale = float(np.mean(luma * 100 / STANDARD_LUMA))
    quality = 5000 / scale if scale > 100 else (200 - scale) / 2
    return int(round(min(max(quality, 1), 100)))


def blockiness_ratio(gray: np.ndarray) -> float:
    """Descontinuidade nas fronteiras da grelha 8x8 comparada com o interior dos blocos."""
    diff = np.abs(np.diff(gray.astype(float), axis=1))
    if diff.shape[1] < 16:
        return 1.0
    columns = np.arange(diff.shape[1])
    boundary = diff[:, columns % 8 == 7].mean()
    interior = diff[:, columns % 8 != 7].mean()
    return float(boundary / interior) if interior > 0 else 1.0


def error_maps(image: Image.Image, qualities: list[int], subsampling: int = -1) -> list[np.ndarray]:
    """Um mapa E = max_canal(|original - recomprimida|) por qualidade.

    subsampling: o da origem quando é JPEG (-1 deixa o Pillow escolher).
    """
    original = np.asarray(image, dtype=np.int16)
    maps = []
    for quality in qualities:
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality, subsampling=subsampling)
        buffer.seek(0)
        recompressed = np.asarray(Image.open(buffer).convert("RGB"), dtype=np.int16)
        maps.append(np.abs(original - recompressed).max(axis=2).astype(np.float32))
    return maps


def robust_z(values: np.ndarray, reference: np.ndarray, min_mad: float) -> np.ndarray:
    median = np.median(reference)
    mad = max(float(np.median(np.abs(reference - median))), min_mad)
    return (values - median) / (MAD_SCALE * mad)


def text_error(errors: np.ndarray, gray: np.ndarray, word: Word) -> float | None:
    x0, top, x1, bottom = word.box
    box = gray[max(top, 0) : bottom, max(x0, 0) : x1]
    if box.size < 16:
        return None
    # Otsu dentro da caixa: só os píxeis de texto, porque os contornos dominam o erro.
    _, mask = cv2.threshold(box, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    pixels = errors[max(top, 0) : bottom, max(x0, 0) : x1][mask > 0]
    return float(pixels.mean()) if pixels.size else None


def field_z_scores(
    maps: list[np.ndarray],
    gray: np.ndarray,
    words: list[Word],
    critical: dict[str, list[Word]],
    min_reference_boxes: int,
) -> list[tuple[str, Word, float]] | None:
    """z robusto de cada palavra crítica (o maior entre as qualidades); None se inconclusivo."""
    critical_ids = {id(word) for group in critical.values() for word in group}
    scores: dict[int, float] = {}
    for errors in maps:
        measured = {id(w): text_error(errors, gray, w) for w in words}
        for group in critical.values():
            for word in group:
                value = measured.get(id(word)) or text_error(errors, gray, word)
                if value is None:
                    continue
                # Linha de base: outras palavras de altura semelhante (mesma classe de fonte).
                baseline = np.array(
                    [
                        measured[id(w)]
                        for w in words
                        if id(w) not in critical_ids
                        and measured[id(w)] is not None
                        and abs(w.height - word.height) <= 0.25 * word.height
                    ]
                )
                if baseline.size < min_reference_boxes:
                    return None
                floor = max(TEXT_MIN_MAD_RATIO * float(np.median(baseline)), 1e-3)
                z = float(robust_z(np.array([value]), baseline, floor)[0])
                scores[id(word)] = max(scores.get(id(word), z), z)
    return [
        (name, word, scores[id(word)])
        for name, group in critical.items()
        for word in group
        if id(word) in scores
    ]


def _field_anomalies(
    rules: Rules,
    maps: list[np.ndarray],
    gray: np.ndarray,
    words: list[Word],
    critical: dict[str, list[Word]],
    confidence: float,
) -> tuple[list[Signal], list[dict[str, Any]], float]:
    config = rules.section("ela")
    scores = field_z_scores(maps, gray, words, critical, config["min_reference_boxes"])
    if scores is None:
        inconclusive = rules.signal(
            "ELA_INCONCLUSIVE",
            SignalCategory.FORENSIC,
            "Não há texto suficiente para comparar o nível de erro dos campos.",
            confidence=confidence,
        )
        return [inconclusive], [], 0.0

    threshold = config["field_z_threshold"]
    base_weight = rules.weights["ELA_FIELD_ANOMALY"]
    signals: list[Signal] = []
    regions: list[dict[str, Any]] = []
    for name, word, z in scores:
        if z <= threshold:
            continue
        regions.append({"field": name, "bbox": list(word.box), "z": round(z, 2)})
        signals.append(
            rules.signal(
                "ELA_FIELD_ANOMALY",
                SignalCategory.FORENSIC,
                "Um campo do comprovativo tem um nível de compressão diferente do resto do "
                "texto, o que pode indicar edição.",
                confidence=confidence,
                weight=min(95, int(base_weight * z / threshold)),
                details={"field": name, "z": round(z, 2)},
            )
        )
    max_z = max((z for _, _, z in scores), default=0.0)
    return signals, regions, max_z


def _background_mask(shape: tuple[int, int], words: list[Word], size: int) -> np.ndarray:
    background = np.ones(shape, dtype=bool)
    for word in words:
        x0, top, x1, bottom = word.box
        background[
            max(top // size - 1, 0) : bottom // size + 2, max(x0 // size - 1, 0) : x1 // size + 2
        ] = False
    return background


def _rect_regions(
    rules: Rules, maps: list[np.ndarray], words: list[Word], confidence: float
) -> tuple[list[Signal], list[dict[str, Any]]]:
    config = rules.section("ela")
    size = config["block_size"]
    rows, cols = maps[0].shape[0] // size, maps[0].shape[1] // size
    if rows < 4 or cols < 4:
        return [], []
    background = _background_mask((rows, cols), words, size)
    if background.sum() < 16:
        return [], []

    suspicious = np.zeros((rows, cols), dtype=bool)
    for errors in maps:
        blocks = errors[: rows * size, : cols * size].reshape(rows, size, cols, size)
        means = blocks.mean(axis=(1, 3))
        # "Muito diferente" nos dois sentidos: um remendo liso tem menos erro que o fundo.
        z = robust_z(means, means[background], BLOCK_MIN_MAD)
        suspicious |= (np.abs(z) > config["block_z_threshold"]) & background
    count, _, stats, _ = cv2.connectedComponentsWithStats(
        suspicious.astype(np.uint8), connectivity=4
    )

    regions: list[dict[str, Any]] = []
    for label in range(1, count):
        x, y, width, height, area = (int(v) for v in stats[label])
        # Um rectângulo colado preenche quase toda a sua caixa; ruído disperso não.
        if area >= config["min_rect_blocks"] and area >= 0.7 * width * height:
            bbox = [x * size, y * size, (x + width) * size, (y + height) * size]
            regions.append({"field": "background", "bbox": bbox})
    if not regions:
        return [], []
    signal = rules.signal(
        "ELA_RECT_REGION",
        SignalCategory.FORENSIC,
        "Há uma zona rectangular do fundo com um nível de compressão diferente, como se tivesse "
        "sido colada por cima.",
        confidence=confidence,
        details={"regions": len(regions)},
    )
    return [signal], regions


def save_heatmap(errors: np.ndarray, regions: list[dict[str, Any]], path: Path) -> None:
    peak = float(errors.max()) or 1.0
    scaled = np.clip(errors / peak * 255, 0, 255).astype(np.uint8)
    heatmap = cv2.applyColorMap(scaled, cv2.COLORMAP_JET)
    for region in regions:
        x0, y0, x1, y1 = region["bbox"]
        cv2.rectangle(heatmap, (x0, y0), (x1, y1), (255, 255, 255), 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), heatmap)


def analyse_ela(
    rules: Rules,
    image: Image.Image,
    words: list[Word],
    critical: dict[str, list[Word]],
    heatmap_path: Path | None = None,
) -> ElaResult:
    """A ELA só levanta suspeitas: a ausência de anomalias nunca prova autenticidade."""
    config = rules.section("ela")
    is_jpeg = image.format == "JPEG"
    quality = estimate_jpeg_quality(image) if is_jpeg else None
    subsampling = JpegImagePlugin.get_sampling(image) if is_jpeg else -1
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    gray = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2GRAY)
    jpeg_history = is_jpeg or blockiness_ratio(gray) > BLOCKINESS_JPEG_RATIO

    qualities = list(config["qualities"])
    if quality is not None:
        # Ligeiramente abaixo da qualidade estimada: recomprimir à mesma qualidade quase não
        # muda nada e esconde as diferenças.
        qualities = [min(q, max(quality - 2, 50)) for q in qualities]
    maps = error_maps(rgb, sorted(set(qualities)), subsampling)

    confidence = 1.0
    if quality is not None and quality < config["low_quality_below"]:
        confidence = config["low_confidence"]
    if rgb.width * rgb.height < SMALL_IMAGE_PIXELS:
        confidence = min(confidence, config["low_confidence"])
    if not jpeg_history:
        # Captura sem perdas: a ELA conta menos e confia-se mais nas fontes.
        confidence = min(confidence, config["low_confidence"])

    field_signals, field_regions, max_z = _field_anomalies(
        rules, maps, gray, words, critical, confidence
    )
    rect_signals, rect_regions = _rect_regions(rules, maps, words, confidence)
    regions = field_regions + rect_regions
    if heatmap_path is not None:
        save_heatmap(maps[0], regions, heatmap_path)

    score = min(1.0, max_z / (2 * config["field_z_threshold"])) if max_z > 0 else 0.0
    if rect_regions:
        score = max(score, 0.5)
    return ElaResult(field_signals + rect_signals, round(score, 3), quality, jpeg_history, regions)
