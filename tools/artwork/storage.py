"""Content-addressed objects and one conditional manifest commit, locally or on R2."""

import os
import tempfile
from hashlib import sha256
from pathlib import Path

from botocore.exceptions import ClientError

from nbatools.artwork import BUCKET, MANIFEST, MAX_MANIFEST, client

MAX_BYTES = 1_000_000_000
MAX_OBJECTS = 12_000


def digest(data):
    return sha256(data).hexdigest()


class Local:
    def __init__(self, root):
        self.root = Path(root)

    def read(self):
        try:
            raw = (self.root / MANIFEST).read_bytes()
        except FileNotFoundError:
            return None, None
        return raw, digest(raw)

    def inventory(self):
        return {
            p.relative_to(self.root).as_posix(): p.stat().st_size
            for p in self.root.rglob("*")
            if p.is_file()
        }

    def write(self, key, data, previous=None):
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        # Lock only the atomic replace. Concurrent planners cannot drop a newer index.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            f.write(data)
        try:
            lock = self.root / ".publish"
            with lock.open("x"):
                try:
                    if key == MANIFEST and self.read()[1] != previous:
                        raise ValueError("Concurrent manifest update")
                    os.replace(f.name, path)
                finally:
                    lock.unlink()
        finally:
            Path(f.name).unlink(missing_ok=True)


class R2:
    def __init__(self, *, apply=False):
        self.apply = apply
        self.s3 = client(writer=apply)

    def read(self):
        try:
            obj = self.s3.get_object(Bucket=BUCKET, Key=MANIFEST)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "NoSuchKey":
                return None, None
            raise
        with obj["Body"] as body:
            return body.read(MAX_MANIFEST + 1), obj["ETag"]

    def inventory(self):
        result = {}
        paginator = self.s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(
            Bucket=BUCKET, PaginationConfig={"MaxItems": MAX_OBJECTS + 1}
        ):
            for obj in page.get("Contents", []):
                result[obj["Key"]] = obj["Size"]
        if len(result) > MAX_OBJECTS:
            raise ValueError("Artwork object limit exceeded")
        return result

    def write(self, key, data, previous=None):
        if not self.apply:
            raise ValueError("Read-only inventory")
        index = key == MANIFEST
        self.s3.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=data,
            ContentType="application/json" if index else "image/webp",
            CacheControl="no-store" if index else "private, max-age=3600, immutable",
            **({"IfMatch": previous} if previous else {"IfNoneMatch": "*"}),
        )
