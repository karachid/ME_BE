"""Attach, replace and remove an item's hosted photo.

Order matters, so a failure never leaves an item without its photo:
  1. process + save the NEW files           (can fail: nothing changed yet)
  2. update the database row and commit     (the caller does this)
  3. delete the OLD files                   (failure here only leaves harmless junk)
"""

import uuid

from flask import current_app

from utils.fetch import fetch_image_bytes
from utils.images import SIZES, process_image


def _storage():
    return current_app.extensions["storage"]


def file_key(base: str, width: int) -> str:
    return f"{base}-{width}.webp"


def save_new_image(restaurant_id: int, data: bytes) -> str:
    """Process the upload, store every size, return the new base key.

    Raises ImageError for an unusable picture (nothing is stored in that case).
    """
    variants = process_image(data)
    base = f"restaurants/{restaurant_id}/items/{uuid.uuid4().hex}"
    storage = _storage()
    saved = []
    try:
        for width, blob in variants.items():
            storage.save(file_key(base, width), blob)
            saved.append(width)
    except Exception:
        delete_image_files(base)  # do not leave half an image behind
        raise
    return base


def import_image_from_url(restaurant_id: int, url: str) -> str:
    """Download a picture from a link and host our own copy. Raises FetchError/ImageError."""
    allow_private = current_app.config.get("IMAGE_FETCH_ALLOW_PRIVATE", False)
    data = fetch_image_bytes(url, allow_private=allow_private)
    return save_new_image(restaurant_id, data)


def delete_image_files(base: str | None) -> None:
    if not base:
        return
    storage = _storage()
    for width in SIZES:
        storage.delete(file_key(base, width))
