"""Bounded acquisition from an operator's local folder or the fixed NBA photo endpoint."""

import time
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image, ImageOps, UnidentifiedImageError

from tools.artwork.storage import digest

MAX_SOURCE = 6_000_000
SILHOUETTE = "e366885fc4212e3a4100f49ed48ad866fd05b32e2d25898c2c24205e789e2632"


def acquire(row, folder: Path, etag=None):
    if row.source != "nba-latest":
        path = (folder / row.source).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise ValueError("Source outside local collection or missing")
        with path.open("rb") as f:
            return f.read(MAX_SOURCE + 1), None
    url = f"https://cdn.nba.com/headshots/nba/latest/1040x760/{row.player}.png"
    for attempt in range(3):
        try:
            with requests.get(
                url,
                stream=True,
                allow_redirects=False,
                timeout=(3, 6),
                headers={"If-None-Match": etag} if etag else {},
            ) as response:
                if response.status_code == 304 and etag:
                    return None, etag
                if response.status_code == 200:
                    if response.headers.get("Content-Type", "").split(";")[0] != "image/png":
                        raise ValueError("Unexpected provider format")
                    data = bytearray()
                    start = time.monotonic()
                    for chunk in response.iter_content(65536):
                        data.extend(chunk)
                        if len(data) > MAX_SOURCE or time.monotonic() - start > 15:
                            raise ValueError("Download limit exceeded")
                    return bytes(data), response.headers.get("ETag")
                if (
                    response.status_code not in (500, 502, 503, 504)
                    or "Retry-After" in response.headers
                ):
                    raise ValueError(f"Provider HTTP {response.status_code}")
        except requests.RequestException:
            pass
        if attempt < 2:
            time.sleep(2**attempt)
    raise ValueError("Provider unavailable")


def validate(data, player):
    if not data or len(data) > MAX_SOURCE or digest(data) == SILHOUETTE:
        raise ValueError("Missing, oversized or placeholder artwork")
    try:
        with Image.open(BytesIO(data), formats=["PNG", "WEBP"]) as im:
            w, h = im.size
            if (
                max(w, h) > 2400
                or min(w, h) < (240 if player else 128)
                or not 0.55 <= w / h <= 1.8
                or getattr(im, "is_animated", False)
            ):
                raise ValueError("Invalid dimensions or animation")
            im.verify()
        with Image.open(BytesIO(data), formats=["PNG", "WEBP"]) as im:
            image = ImageOps.exif_transpose(im).convert("RGBA")
            image.info.clear()
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, OSError) as exc:
        raise ValueError("Image failed decoding") from exc
    alpha = image.getchannel("A").histogram()
    if sum(alpha[:8]) < w * h * 0.02 or sum(alpha[224:]) < w * h * 0.05:
        raise ValueError("Missing transparent background or visible subject")
    # Low-detail monochrome avatars are not photos, even after PNG re-encoding.
    pixels = image.resize((96, 96), Image.Resampling.LANCZOS)
    colors = {(r // 8, g // 8, b // 8) for r, g, b, a in pixels.get_flattened_data() if a >= 224}
    if len(colors) < (64 if player else 1):
        raise ValueError("Insufficient visible detail or provider placeholder")
    return image


def optimize(image, player):
    result = {}
    for size, limit in (("thumb", 112), ("card", 640), ("master", 1040)):
        variant = image.copy()
        variant.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        buffer = BytesIO()
        variant.save(
            buffer,
            format="WEBP",
            method=5,
            quality=92 if player else 100,
            lossless=not player or size == "master",
        )
        result[size] = buffer.getvalue()
    return result
