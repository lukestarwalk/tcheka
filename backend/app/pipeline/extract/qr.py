import cv2
import numpy as np
from PIL import Image


def read_qr(images: list[Image.Image]) -> tuple[str, list[str]]:
    """Devolve ("none" | "unreadable" | "ok", conteúdos). Um QR legível não prova nada."""
    detector = cv2.QRCodeDetector()
    payloads: list[str] = []
    detected = False
    for image in images:
        array = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
        found, decoded, points, _ = detector.detectAndDecodeMulti(array)
        if not found or points is None:
            continue
        detected = True
        payloads.extend(text for text in decoded if text)
    if payloads:
        return "ok", payloads
    return ("unreadable" if detected else "none"), []
