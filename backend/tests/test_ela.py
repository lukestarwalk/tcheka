import io

import numpy as np
import pytest
from PIL import Image

from app.pipeline.checks.ela import analyse_ela, blockiness_ratio, estimate_jpeg_quality
from app.pipeline.extract.document import Word
from scripts.make_samples import (
    ReceiptData,
    _background,
    _jpeg,
    format_money,
    make_image,
    whatsapp_copy,
)

DATA = ReceiptData(amount_cents=12_500_000)


def amount_words(words: list[Word], value: str) -> dict[str, list[Word]]:
    return {"amount": [w for w in words if w.text == value]}


def scaled(words: list[Word], factor: float) -> list[Word]:
    return [
        Word(w.text, w.x0 * factor, w.top * factor, w.x1 * factor, w.bottom * factor) for w in words
    ]


def codes(result):
    return [signal.code for signal in result.signals]


def test_estimates_jpeg_quality_from_quantization_tables():
    image = Image.new("RGB", (64, 64), "white")
    for quality in (60, 75, 95):
        estimated = estimate_jpeg_quality(Image.open(io.BytesIO(_jpeg(image, quality))))
        assert abs(estimated - quality) <= 2


def test_blockiness_separates_jpeg_history_from_lossless():
    gray = np.asarray(_background(256, 256, 3).convert("L"))
    recompressed = np.asarray(
        Image.open(io.BytesIO(_jpeg(_background(256, 256, 3), 40))).convert("L")
    )
    assert blockiness_ratio(gray) < 1.3 < blockiness_ratio(recompressed)


def numeric_words(words: list[Word]) -> dict[str, list[Word]]:
    return {f"campo-{i}": [w] for i, w in enumerate(words) if any(c.isdigit() for c in w.text)}


@pytest.mark.parametrize("first_quality", [70, 75, 80, 85])
def test_genuine_receipt_has_no_field_anomaly(rules, first_quality):
    jpeg, words = make_image(DATA, first_quality=first_quality)
    image = Image.open(io.BytesIO(jpeg))
    # Todas as palavras com dígitos tratadas como campos críticos: nenhuma pode disparar.
    result = analyse_ela(rules, image, words, numeric_words(words))
    assert "ELA_FIELD_ANOMALY" not in codes(result)
    assert result.jpeg_history
    assert result.estimated_quality == 95


@pytest.mark.parametrize("first_quality", [70, 80, 85])
def test_pasted_amount_is_detected(rules, first_quality):
    jpeg, words = make_image(DATA, tamper="amount", first_quality=first_quality)
    image = Image.open(io.BytesIO(jpeg))
    new_value = format_money(DATA.amount_cents * 10)
    result = analyse_ela(rules, image, words, amount_words(words, new_value))
    assert "ELA_FIELD_ANOMALY" in codes(result)
    anomaly = next(s for s in result.signals if s.code == "ELA_FIELD_ANOMALY")
    assert anomaly.details["field"] == "amount"
    assert anomaly.details["z"] > rules.section("ela")["field_z_threshold"]
    assert result.score > 0.5


def test_whatsapp_copy_of_genuine_does_not_fire(rules):
    jpeg, words = make_image(DATA)
    copy = Image.open(io.BytesIO(whatsapp_copy(jpeg)))
    small = scaled(words, 0.8)
    result = analyse_ela(rules, copy, small, amount_words(small, format_money(DATA.amount_cents)))
    assert "ELA_FIELD_ANOMALY" not in codes(result)
    assert result.estimated_quality < 80


def test_low_quality_reduces_confidence_not_weight(rules):
    jpeg, words = make_image(DATA)
    copy = Image.open(io.BytesIO(whatsapp_copy(jpeg)))
    small = scaled(words, 0.8)
    target = amount_words(small, format_money(DATA.amount_cents))
    # Poucas caixas de referência forçam um sinal, para ver a confiança que lhe é dada.
    result = analyse_ela(rules, copy, target["amount"] + small[:3], target)
    signal = result.signals[0]
    assert signal.code == "ELA_INCONCLUSIVE"
    assert signal.confidence == rules.section("ela")["low_confidence"]


def test_too_few_reference_boxes_is_inconclusive(rules):
    jpeg, words = make_image(DATA)
    image = Image.open(io.BytesIO(jpeg))
    target = amount_words(words, format_money(DATA.amount_cents))
    result = analyse_ela(rules, image, target["amount"] + words[:3], target)
    assert codes(result) == ["ELA_INCONCLUSIVE"]
    assert result.signals[0].weight == 0


def test_region_pasted_from_another_image_is_detected(rules):
    jpeg, words = make_image(DATA)
    image = Image.open(io.BytesIO(jpeg)).convert("RGB")
    # Zona vinda de outra imagem, com textura e histórico de compressão diferentes.
    noise = np.random.default_rng(1).normal(238, 8, (160, 160, 3))
    image.paste(Image.fromarray(np.clip(noise, 0, 255).astype(np.uint8)), (700, 1150))
    first = Image.open(io.BytesIO(_jpeg(image, 95)))
    result = analyse_ela(rules, first, words, {})
    assert "ELA_RECT_REGION" in codes(result)


def test_heatmap_is_written(rules, tmp_path):
    jpeg, words = make_image(DATA, tamper="amount")
    target = tmp_path / "mapa.png"
    analyse_ela(
        rules,
        Image.open(io.BytesIO(jpeg)),
        words,
        amount_words(words, format_money(DATA.amount_cents * 10)),
        heatmap_path=target,
    )
    heatmap = Image.open(target)
    assert heatmap.size == (1080, 1500)
