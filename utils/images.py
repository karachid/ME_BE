"""Turn an uploaded picture into safe, small WebP files.

Never trust the upload: the bytes are actually decoded (not judged by file name or
declared type), size and pixel count are capped, orientation is applied and ALL
metadata (GPS position, camera, ...) is dropped by re-encoding.
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

# Widths we keep. 400 = list thumbnails, 800 = detail / retina cards.
SIZES = (400, 800)
MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000  # guards against "decompression bombs"
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
WEBP_QUALITY = 80


class ImageError(ValueError):
    """The upload is not an acceptable picture. The message is safe to show to users."""


def process_image(data: bytes) -> dict[int, bytes]:
    """Return {width: webp_bytes} for each width in SIZES (never upscaled)."""
    if not data:
        raise ImageError("The file is empty")
    if len(data) > MAX_BYTES:
        raise ImageError("The photo is too large (10 MB maximum)")

    try:
        image = Image.open(io.BytesIO(data))
        if image.format not in ALLOWED_FORMATS:
            raise ImageError("Use a JPEG, PNG or WebP photo")
        width, height = image.size
        if width * height > MAX_PIXELS:
            raise ImageError("The photo has too many pixels")
        image.load()  # really decode: raises for truncated / corrupt files
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise ImageError("This file is not a valid photo") from None

    image = ImageOps.exif_transpose(image)  # respect the phone's rotation

    # WebP keeps transparency, but a menu photo is simpler on a plain background.
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        image = background
    else:
        image = image.convert("RGB")

    out = {}
    for size in SIZES:
        copy = image.copy()
        copy.thumbnail((size, size), Image.LANCZOS)  # shrinks only, keeps the ratio
        buffer = io.BytesIO()
        copy.save(buffer, format="WEBP", quality=WEBP_QUALITY, method=4)  # no EXIF written
        out[size] = buffer.getvalue()
    return out
