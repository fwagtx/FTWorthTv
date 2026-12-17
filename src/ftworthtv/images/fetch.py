"""Download an image and normalize it to an RGB JPEG we can draw on."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

import re

from .. import http

# Dec 5, render 560: the Fort Worth Report's feed gives each story's photo as WordPress's 300-pixel copy
# ("mayors_BW-300x196.jpg") and the card blew it up to 875 pixels, soft as a fax; 42 of its past posts went out that way. The
# upload without the "-WxH" tail is the original (here 2300x1500), which WordPress always keeps.
_WP_SIZE_RE = re.compile(r"(/wp-content/uploads/[^?#]+?)-\d{2,4}x\d{2,4}(\.(?:jpe?g|png|webp|gif))(?=$|[?#])", re.I)


def wp_original(url: str) -> str | None:
    """The original upload behind a WordPress size copy ("photo-300x196.jpg" -> "photo.jpg"), or None when `url` is not one."""
    m = _WP_SIZE_RE.search(url or "")
    return url[:m.start()] + m.group(1) + m.group(2) if m else None


def wp_scaled(url: str) -> str | None:
    """WordPress's 2560-pixel copy of a large upload behind a size copy ("photo-300x196.jpg" -> "photo-scaled.jpg"), or None
    when `url` is not a size copy. WordPress makes it for any upload over 2560 pixels and serves it as the full size."""
    m = _WP_SIZE_RE.search(url or "")
    return url[:m.start()] + m.group(1) + "-scaled" + m.group(2) if m else None


def download_image(url: str, dest: Path, *, headers: dict | None = None, max_side: int = 3000) -> Path:
    if url.startswith("data:image"):  # agencies such as Texas DPS embed the photo in the page
        import base64
        dest.parent.mkdir(parents=True, exist_ok=True)
        raw = dest.with_suffix(".download")
        raw.write_bytes(base64.b64decode(url.partition(",")[2]))
    else:
        raw = http.download(url, dest.with_suffix(".download"), headers=headers)
    with Image.open(raw) as im:
        im.load()
        if getattr(im, "is_animated", False):
            im.seek(0)
        # Dec 3, render 473: a phone photo of Globe Life Field is stored on its side with an EXIF "rotate 90" tag; saving the
        # pixels as they lie dropped the tag and the card showed the ballpark sideways: turn it the way the camera says first
        upright = ImageOps.exif_transpose(im) or im
        rgb = upright.convert("RGB")
        if max(rgb.size) > max_side:
            rgb.thumbnail((max_side, max_side))
        out = dest.with_suffix(".jpg")
        rgb.save(out, "JPEG", quality=92, optimize=True)
    raw.unlink(missing_ok=True)
    return out
