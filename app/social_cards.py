"""
Social card images that every network actually shows.

A shared link only gets a picture if the image is one the network will use:
WhatsApp often drops anything over about 300 KB, Facebook may show nothing on
a link's first share unless the size is declared, and every large card is
cut to roughly 1.91:1. Uploaded images are whatever an editor had to hand
(square posts, 2400 px exports, 1 MB screenshots), so pages don't hand them
out as they are.

social_card(url) looks at a page's image:

- already a wide card under the size limit: used as it is, with its size
  declared;
- anything else of ours: a 1200x630 JPEG copy is made once, under the
  uploads folder, and used instead. Shapes far from 1.91:1 are not cropped;
  the picture sits whole on a blurred copy of itself;
- not one of our files (an external URL): passed through untouched.

The original image is never changed, and a problem here never breaks a page:
the worst case is the page's own URL with no size tags, as before.
"""
from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from flask import current_app
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app.seo import absolute_url, site_base_url

CARD_SIZE = (1200, 630)
MAX_BYTES = 300 * 1024
CARD_DIR = "og"        # under UPLOAD_FOLDER; served by the uploads nginx rule
VERSION = "1"          # bump to regenerate every card after changing the look

_RATIO = CARD_SIZE[0] / CARD_SIZE[1]
_USE_AS_IS = {"JPEG": "image/jpeg", "PNG": "image/png"}
_STATIC_PREFIX = "/static/"
_UPLOADS_PREFIX = "/static/images/uploads/"


@dataclass(frozen=True)
class SocialCard:
    url: str
    width: int | None = None
    height: int | None = None
    type: str | None = None


# (file, mtime, size) -> card, so a page view costs one os.stat once warm.
_cache: dict[tuple, SocialCard] = {}


def social_card(url: str | None) -> SocialCard:
    """The image a page should hand to social networks, with its size if known."""
    absolute = absolute_url(url) or ""
    try:
        return _card(absolute)
    except Exception:  # never let a card break the page
        current_app.logger.exception("Couldn't prepare the social card for %s", absolute)
        return SocialCard(absolute)


def _card(absolute: str) -> SocialCard:
    found = _local_file(absolute)
    if not found:
        return SocialCard(absolute)
    path, full = found
    stat = os.stat(full)
    key = (full, stat.st_mtime_ns, stat.st_size, VERSION)
    if key in _cache:
        return _cache[key]

    with Image.open(full) as image:
        width, height = image.size
        fmt = image.format
        if (
            fmt in _USE_AS_IS
            and abs(width / height - _RATIO) <= 0.03
            and width >= 600
            and stat.st_size <= MAX_BYTES
        ):
            card = SocialCard(absolute, width, height, _USE_AS_IS[fmt])
        else:
            stamp = f"{VERSION}:{path}:{stat.st_mtime_ns}:{stat.st_size}"
            name = hashlib.sha256(stamp.encode()).hexdigest()[:32]
            out = os.path.join(current_app.config["UPLOAD_FOLDER"], CARD_DIR, f"{name}.jpg")
            if not os.path.isfile(out):
                _write(out, _render(image))
            card_url = f"{site_base_url()}{_UPLOADS_PREFIX}{CARD_DIR}/{name}.jpg"
            card = SocialCard(card_url, *CARD_SIZE, "image/jpeg")

    _cache[key] = card
    return card


def _local_file(absolute: str) -> tuple[str, str] | None:
    """(site path, file on disk) for one of our own static images, else None."""
    base = site_base_url()
    if not absolute.startswith(base + "/"):
        return None
    path = urlsplit(absolute[len(base):]).path
    if not path.startswith("/static/images/") or path.startswith(f"{_UPLOADS_PREFIX}{CARD_DIR}/"):
        return None
    if path.startswith(_UPLOADS_PREFIX):
        root, rel = current_app.config["UPLOAD_FOLDER"], path[len(_UPLOADS_PREFIX):]
    else:
        root, rel = current_app.static_folder, path[len(_STATIC_PREFIX):]
    root = os.path.realpath(root)
    full = os.path.realpath(os.path.join(root, *rel.split("/")))
    if not full.startswith(root + os.sep) or not os.path.isfile(full):
        return None
    return path, full


def _render(image: Image.Image) -> bytes:
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (5, 11, 25))  # the site's navy
        flat.paste(rgba, mask=rgba.getchannel("A"))
        image = flat
    else:
        image = image.convert("RGB")

    if abs(image.width / image.height - _RATIO) / _RATIO <= 0.08:
        # Close to the card's shape: fill it, trimming a sliver at the edges.
        card = ImageOps.fit(image, CARD_SIZE, Image.Resampling.LANCZOS)
    else:
        # Far from it: keep the whole picture, on a soft, darkened copy of itself.
        card = ImageOps.fit(image, CARD_SIZE, Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(36))
        card = ImageEnhance.Brightness(card).enhance(0.55)
        front = ImageOps.contain(image, CARD_SIZE, Image.Resampling.LANCZOS)
        card.paste(front, ((CARD_SIZE[0] - front.width) // 2, (CARD_SIZE[1] - front.height) // 2))

    for quality in (86, 80, 72, 64, 56):
        buf = io.BytesIO()
        card.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        if buf.tell() <= MAX_BYTES:
            break
    return buf.getvalue()


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.{os.getpid()}.part"
    with open(temp, "wb") as handle:
        handle.write(data)
    os.replace(temp, path)  # atomic: two workers making the same card is harmless
