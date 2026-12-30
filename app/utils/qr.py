"""High-resolution QR Code PNG generation suitable for print."""
from __future__ import annotations

import io

import qrcode
from PIL import Image, ImageDraw


def make_qr_png(url: str, *, box_size: int = 12, border: int = 3) -> bytes:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=box_size,
        border=border,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    # Add quiet padding so printing/cropping never damages finder patterns.
    pad = 40
    canvas = Image.new("RGB", (img.width + pad * 2, img.height + pad * 2), "white")
    canvas.paste(img, (pad, pad))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, canvas.width - 1, canvas.height - 1), outline="#E5E7EB", width=2)
    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
