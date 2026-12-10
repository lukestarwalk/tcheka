"""Gera comprovativos sintéticos do banco fictício (tests/fixtures/templates) e versões adulteradas.

Uso: python -m scripts.make_samples <pasta>   (escreve os ficheiros e labels.json)
Os dados são todos inventados; nenhum ficheiro corresponde a uma transacção real.
"""

import io
import json
import random
import re
import sys
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.pdf_writer import SimplePdf
from app.pipeline.extract.document import Word

BANK_CODE = "9999"
LUANDA = ZoneInfo("Africa/Luanda")
CHAR_WIDTH = 0.6  # Courier: todos os caracteres têm 600/1000 da altura da fonte


def make_iban(bank: str, branch: str, account: str, control: str = "00") -> str:
    bban = f"{bank}{branch}{account}{control}"
    digits = "".join(str(int(c, 36)) for c in bban + "AO00")
    return f"AO{98 - int(digits) % 97:02d}{bban}"


def format_iban(iban: str) -> str:
    return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))


def format_money(cents: int) -> str:
    return f"{cents // 100:,}".replace(",", ".") + f",{cents % 100:02d}"


@dataclass
class ReceiptData:
    reference: str = "TST0000012345"
    when: datetime = field(default_factory=lambda: datetime.now(LUANDA) - timedelta(hours=1))
    source_name: str = "Cliente Ficticio Um"
    source_iban: str = field(default_factory=lambda: make_iban(BANK_CODE, "0001", "00000012345"))
    dest_name: str = "Loja Exemplo Ficticia"
    dest_iban: str = field(default_factory=lambda: make_iban(BANK_CODE, "0002", "00000067890"))
    amount_cents: int = 12_500_000
    fee_cents: int = 50_000
    total_cents: int | None = None

    @property
    def total(self) -> int:
        return (
            self.total_cents if self.total_cents is not None else self.amount_cents + self.fee_cents
        )


def receipt_lines(data: ReceiptData) -> list[str]:
    return [
        "BANCO FICTICIO DE TESTES",
        "COMPROVATIVO DE TRANSFERENCIA",
        f"Referencia: {data.reference}",
        f"Data: {data.when.astimezone(LUANDA):%d/%m/%Y %H:%M}",
        f"Ordenante: {data.source_name}",
        f"IBAN ordenante: {format_iban(data.source_iban)}",
        f"Beneficiario: {data.dest_name}",
        f"IBAN beneficiario: {format_iban(data.dest_iban)}",
        f"Valor: {format_money(data.amount_cents)} Kz",
        f"Comissao: {format_money(data.fee_cents)} Kz",
        f"Total: {format_money(data.total)} Kz",
        "Operacao efectuada com sucesso",
        "Obrigado por usar o servico",
    ]


def make_pdf(data: ReceiptData, tamper: str | None = None, producer: str = "BFT Sistema") -> bytes:
    """tamper: None, "font" (um dígito do valor noutra fonte) ou "rect" (valor tapado e refeito)."""
    pdf = SimplePdf()
    size, left, top = 11.0, 50.0, 60.0
    for line in receipt_lines(data):
        if tamper == "font" and line.startswith("Valor:"):
            # O dígito trocado usa Courier-Bold: mesma largura, outra fonte.
            position = line.index(":") + 2
            pdf.text(left, top, line[:position], size, "F3")
            pdf.text(left + position * size * CHAR_WIDTH, top, line[position], size, "F4")
            pdf.text(
                left + (position + 1) * size * CHAR_WIDTH, top, line[position + 1 :], size, "F3"
            )
        else:
            pdf.text(left, top, line, size, "F3")
        if tamper == "rect" and line.startswith("Valor:"):
            start = left + 7 * size * CHAR_WIDTH
            pdf.rect(start, top - 1, 20 * size * CHAR_WIDTH, size + 3, gray=1.0)
            new_value = format_money(data.amount_cents * 10) + " Kz"
            pdf.text(start, top, new_value, size, "F3")
        top += size * 2
    created = data.when.astimezone(UTC) + timedelta(seconds=5)
    return pdf.build(producer=producer, created_at=created)


def add_incremental_update(pdf: bytes, producer: str = "BFT Sistema") -> bytes:
    """Acrescenta uma revisão (novo dicionário Info) como faz um editor que grava por cima."""
    previous = int(re.findall(rb"startxref\s+(\d+)", pdf)[-1])
    size = int(re.findall(rb"/Size (\d+)", pdf)[-1])
    out = bytearray(pdf)
    offset = len(out)
    now = datetime.now(UTC).strftime("D:%Y%m%d%H%M%SZ")
    out += b"%d 0 obj\n<< /Producer (%s) /ModDate (%s) >>\nendobj\n" % (
        size,
        producer.encode(),
        now.encode(),
    )
    xref = len(out)
    out += b"xref\n0 1\n0000000000 65535 f \n%d 1\n%010d 00000 n \n" % (size, offset)
    out += (
        b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n"
        % (
            size + 1,
            size,
            previous,
            xref,
        )
    )
    return bytes(out)


def make_qr_image(text: str, size: int = 260) -> Image.Image:
    encoded = cv2.QRCodeEncoder.create().encode(text)
    image = Image.fromarray(encoded).convert("RGB")
    return image.resize((size, size), Image.NEAREST)


def _background(width: int, height: int, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    gradient = np.linspace(244, 232, height)[:, None, None]
    noise = rng.normal(0, 2.5, (height, width, 1))
    pixels = np.clip(gradient + noise, 0, 255).repeat(3, axis=2).astype(np.uint8)
    return Image.fromarray(pixels)


def _jpeg(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def render_image(data: ReceiptData, qr_text: str | None = None, seed: int = 7):
    """Desenha o comprovativo; devolve a imagem e as caixas de cada palavra."""
    width, height = 1080, 1500
    image = _background(width, height, seed)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=38)
    words: list[Word] = []
    top = 70
    for line in receipt_lines(data):
        x = 60
        for token in line.split(" "):
            box = draw.textbbox((x, top), token, font=font)
            draw.text((x, top), token, fill=(20, 20, 20), font=font)
            words.append(Word(token, box[0], box[1], box[2], box[3]))
            x = box[2] + int(font.getlength(" "))
        top += 70
    if qr_text:
        image.paste(make_qr_image(qr_text), (width - 330, height - 330))
    return image, words


def make_image(
    data: ReceiptData,
    tamper: str | None = None,
    qr_text: str | None = None,
    first_quality: int = 70,
):
    """JPEG "genuíno" (recebido a first_quality, gravado depois a 95) ou com o valor colado
    entre as duas gravações, como quem edita um comprovativo recebido pelo WhatsApp."""
    image, words = render_image(data, qr_text)
    first = Image.open(io.BytesIO(_jpeg(image, first_quality))).convert("RGB")
    if tamper == "amount":
        amount_word = next(w for w in words if w.text == format_money(data.amount_cents))
        draw = ImageDraw.Draw(first)
        font = ImageFont.load_default(size=38)
        x0, top, x1, bottom = amount_word.box
        line_top = top - draw.textbbox((0, 0), amount_word.text, font=font)[1]
        draw.rectangle((x0 - 4, top - 4, x1 + 60, bottom + 6), fill=(238, 238, 238))
        new_value = format_money(data.amount_cents * 10)
        draw.text((x0, line_top), new_value, fill=(20, 20, 20), font=font)
        box = draw.textbbox((x0, line_top), new_value, font=font)
        words[words.index(amount_word)] = Word(new_value, *box)
    return _jpeg(first, 95), words


def whatsapp_copy(jpeg: bytes) -> bytes:
    image = Image.open(io.BytesIO(jpeg)).convert("RGB")
    image = image.resize((int(image.width * 0.8), int(image.height * 0.8)), Image.LANCZOS)
    return _jpeg(image, 75)


def write_samples(folder: Path) -> dict[str, str]:
    """Escreve o conjunto sintético e devolve {ficheiro: "genuine" | "tampered"}."""
    folder.mkdir(parents=True, exist_ok=True)
    random.seed(11)
    labels: dict[str, str] = {}

    def save(name: str, content: bytes, label: str) -> None:
        (folder / name).write_bytes(content)
        labels[name] = label

    for i in range(5):
        data = ReceiptData(
            reference=f"TST{random.randint(10**9, 10**10 - 1)}",
            amount_cents=random.randint(1_000, 900_000) * 100,
        )
        save(f"genuino-{i}.pdf", make_pdf(data), "genuine")
        save(f"adulterado-fonte-{i}.pdf", make_pdf(data, tamper="font"), "tampered")
        save(f"adulterado-rect-{i}.pdf", make_pdf(data, tamper="rect"), "tampered")
        save(
            f"adulterado-total-{i}.pdf",
            make_pdf(replace(data, total_cents=data.total + 100_000)),
            "tampered",
        )
        save(f"adulterado-incremental-{i}.pdf", add_incremental_update(make_pdf(data)), "tampered")
        save(f"adulterado-editor-{i}.pdf", make_pdf(data, producer="iLovePDF"), "tampered")
        # Várias qualidades de origem, incluindo 75, em que a ELA não separa bem (ver rules.yaml).
        quality = (70, 75, 80, 85, 70)[i]
        genuine_jpeg, _ = make_image(data, first_quality=quality)
        save(f"genuino-{i}.jpg", genuine_jpeg, "genuine")
        save(f"genuino-whatsapp-{i}.jpg", whatsapp_copy(genuine_jpeg), "genuine")
        tampered_jpeg, _ = make_image(data, tamper="amount", first_quality=quality)
        save(f"adulterado-valor-{i}.jpg", tampered_jpeg, "tampered")

    (folder / "labels.json").write_text(json.dumps(labels, indent=2), encoding="utf-8")
    return labels


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    written = write_samples(Path(sys.argv[1]))
    print(f"{len(written)} ficheiros escritos em {sys.argv[1]}")
