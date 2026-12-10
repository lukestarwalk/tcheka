from datetime import UTC, datetime

# Fontes base do PDF: não precisam de ser embutidas e todos os leitores as têm.
FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Courier", "F4": "Courier-Bold"}


def _escape(text: str) -> bytes:
    raw = text.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _pdf_date(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("D:%Y%m%d%H%M%SZ")


class SimplePdf:
    """PDF de uma página com texto e rectângulos; as coordenadas contam a partir do topo."""

    def __init__(self, width: float = 595, height: float = 842):
        self.width = width
        self.height = height
        self.ops: list[bytes] = []

    def text(self, x: float, top: float, text: str, size: float = 11, font: str = "F1") -> None:
        y = self.height - top - size
        self.ops.append(
            b"BT /%s %.2f Tf %.2f %.2f Td (%s) Tj ET" % (font.encode(), size, x, y, _escape(text))
        )

    def rect(self, x: float, top: float, width: float, height: float, gray: float = 1.0) -> None:
        y = self.height - top - height
        self.ops.append(b"%.3f g %.2f %.2f %.2f %.2f re f 0 g" % (gray, x, y, width, height))

    def build(self, producer: str = "Tcheka", created_at: datetime | None = None) -> bytes:
        created_at = created_at or datetime.now(UTC)
        content = b"\n".join(self.ops)
        fonts = b" ".join(b"/%s %d 0 R" % (name.encode(), 5 + i) for i, name in enumerate(FONTS))
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] "
            b"/Resources << /Font << %s >> >> /Contents 4 0 R >>"
            % (self.width, self.height, fonts),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
            *(
                b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
                % base.encode()
                for base in FONTS.values()
            ),
            b"<< /Producer (%s) /CreationDate (%s) >>"
            % (_escape(producer), _pdf_date(created_at).encode()),
        ]
        out = bytearray(b"%PDF-1.4\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        out += b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(objects) + 1,
            len(objects),
            xref,
        )
        return bytes(out)
