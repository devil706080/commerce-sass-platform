from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps

FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


def encode_image(raw: bytes, content_type: str, max_pixels: int) -> tuple[int, int, bytes]:
    expected = FORMATS.get(content_type)
    if not expected:
        raise HTTPException(415, "Only JPEG, PNG, and WebP images are accepted")
    try:
        with Image.open(BytesIO(raw), formats=[expected]) as source:
            if source.width * source.height > max_pixels:
                raise HTTPException(413, "Image dimensions are too large")
            if getattr(source, "is_animated", False):
                raise HTTPException(422, "Choose a single still image")
            source.verify()
        with Image.open(BytesIO(raw), formats=[expected]) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.info.clear()
            output = BytesIO()
            image.save(output, format="WEBP", quality=88, method=6)
            return image.width, image.height, output.getvalue()
    except Image.DecompressionBombError:
        raise HTTPException(413, "Image dimensions are too large") from None
    except (OSError, SyntaxError, ValueError):
        raise HTTPException(422, "Invalid image content") from None
