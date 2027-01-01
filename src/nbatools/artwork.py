"""Private artwork delivery. Independent of the statistics reader and its credentials."""

import json
import os
import re
import threading
import time

import boto3
from botocore.config import Config

BUCKET = "nbatools-artwork"
MANIFEST = "v1/manifest.json"
MAX_MANIFEST = 4_000_000
SIZES = ("thumb", "card", "master")
SHA = re.compile(r"[a-f0-9]{64}")
SEASON = re.compile(r"(?:19|20)\d{2}-\d{2}")


def client(*, writer=False):
    account = os.environ["ARTWORK_ACCOUNT_ID"]
    prefix = "ARTWORK_WRITE_" if writer else "ARTWORK_READ_"
    key = os.environ[prefix + "ACCESS_KEY_ID"]
    secret = os.environ[prefix + "SECRET_ACCESS_KEY"]
    if not re.fullmatch("[a-f0-9]{32}", account) or not key or not secret:
        raise ValueError("Missing dedicated artwork configuration")
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        region_name="auto",
        aws_access_key_id=key,
        aws_secret_access_key=secret,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"total_max_attempts": 2 if writer else 1},
            connect_timeout=2,
            read_timeout=10 if writer else 2,
            request_checksum_calculation="when_required",
        ),
    )


def image_key(digest):
    if not SHA.fullmatch(digest):
        raise ValueError("Invalid artwork digest")
    return f"v1/images/{digest}.webp"


def identity(row):
    player, team, club, season = (row[k] for k in ("player", "team", "club", "season"))
    if (
        any(type(n) is not int or not 0 <= n < 2**53 for n in (player, team))
        or not (player or team)
        or (not re.fullmatch("[A-Z]{2,4}", club) if team else club != "")
        or (season != "*" and not SEASON.fullmatch(season))
    ):
        raise ValueError("Invalid artwork identity")
    return f"{player}/{team}/{club}/{season}"


def decode(raw):
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Artwork manifest too large")
    manifest = json.loads(raw)
    if manifest["version"] != 1 or len(manifest["assets"]) > 3000:
        raise ValueError("Unsupported artwork manifest")
    aliases = {}
    versions = set()
    for key, row in manifest["assets"].items():
        if identity(row) != key:
            raise ValueError("Artwork identity mismatch")
        club = (row["club"], row["season"])
        version = (row["player"], row["team"], row["season"])
        if aliases.setdefault(club, row["team"]) != row["team"] or version in versions:
            raise ValueError("Ambiguous artwork identity")
        versions.add(version)
        for size in SIZES:
            image_key(row["files"][size])
    return manifest


def public_index(manifest, sign):
    # No private provenance, source URLs, historical backups or arbitrary object keys.
    rows = []
    for row in manifest["assets"].values():
        if row["display"] is not True:
            continue
        # A card is already sized for 2x PNG exports. Originals stay private.
        rows.append(
            {
                **{k: row[k] for k in ("player", "team", "club", "season")},
                "export": row["export"] is True,
                **{k: sign(image_key(row["files"][k])) for k in ("thumb", "card")},
            }
        )
    return {"version": 1, "assets": rows}


_lock = threading.Lock()
_payload = b""
_until = 0.0


def delivery():
    """One bounded read per warm instance per five minutes, including failure backoff."""
    global _payload, _until
    with _lock:
        now = time.monotonic()
        if now >= _until:
            _until = now + 30
            _payload = b""
            storage = client()
            response = storage.get_object(Bucket=BUCKET, Key=MANIFEST)
            with response["Body"] as body:
                manifest = decode(body.read(MAX_MANIFEST + 1))

            def sign(key):
                return storage.generate_presigned_url(
                    "get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=3600
                )

            data = json.dumps(public_index(manifest, sign), separators=(",", ":")).encode()
            if len(data) > 4_000_000:
                raise ValueError("Delivery index too large")
            _payload = data
            _until = now + 300
        return _payload
