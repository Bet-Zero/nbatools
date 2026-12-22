"""Losslessly share the unchanged compressed NBA history between private checkpoints.

Keep every original byte, including ZIP headers, timestamps and directory offsets.
An index refers directly to immutable objects. No restoration needs a chain of deltas.
"""

from __future__ import annotations

import json
import struct
import zipfile
from io import BytesIO

from nbatools.data.generation_manifest import MANIFEST_PATH
from nbatools.operations.daily_evidence import CURRENT_FILES
from tools import daily_handoff
from tools import daily_store as store

# Archive members outside the current season cannot change in a daily publication.
# Group them for a small, predictable number of reads. Store each older receipt
# separately so a longer proof chain does not get copied into every later backup.
MAX_SPANS = daily_handoff.MAX_MEMBERS
MAX_BYTES = daily_handoff.MAX_PACKAGE


def _payload(raw, entry):
    offset = entry.header_offset
    if raw[offset : offset + 4] != b"PK\x03\x04":
        raise ValueError("Invalid ZIP local header")
    name, extra = struct.unpack_from("<HH", raw, offset + 26)
    start = offset + 30 + name + extra
    end = start + entry.compress_size
    if end > len(raw) or entry.flag_bits & 1:
        raise ValueError("Invalid ZIP member")
    return start, end


def _spans(raw):
    with zipfile.ZipFile(BytesIO(raw)) as outer:
        daily_handoff._check_zip(outer)
        for item in outer.infolist():
            start, end = _payload(raw, item)
            if item.filename.startswith("receipts/"):
                yield start, end, "receipt"
            if not item.filename.endswith("/generation.zip"):
                continue
            if item.compress_type != zipfile.ZIP_STORED:
                raise ValueError("Expected the original stored generation archive")
            nested = raw[start:end]
            with zipfile.ZipFile(BytesIO(nested)) as db:
                for member in db.infolist():
                    if member.filename in CURRENT_FILES or member.filename == str(MANIFEST_PATH):
                        continue
                    left, right = _payload(nested, member)
                    if right > left:
                        yield start + left, start + right, "history"


def save(raw, pin, preserve):
    """Store a checkpoint as a verified frame, history and compressed receipt bodies."""
    if not 0 < len(raw) <= MAX_BYTES or store.sha(raw) != pin:
        raise ValueError("Unexpected private archive")
    frame, history, spans = bytearray(), bytearray(), []
    cursor = 0
    for start, end, kind in sorted(_spans(raw)):
        if not cursor <= start < end <= len(raw) or len(spans) >= MAX_SPANS:
            raise ValueError("Invalid archive member bounds")
        frame.extend(raw[cursor:start])
        payload = raw[start:end]
        if kind == "history":
            history.extend(payload)
            source = None
        else:
            source = preserve(payload, store.sha(payload), MAX_BYTES)
        spans.append([start, end, source])
        cursor = end
    frame.extend(raw[cursor:])
    layout = dict(
        format=1,
        archive=pin,
        size=len(raw),
        frame=preserve(bytes(frame), store.sha(frame), MAX_BYTES),
        history=preserve(bytes(history), store.sha(history), MAX_BYTES) if history else None,
        spans=spans,
    )
    index = store.encode(layout)
    return preserve(index, store.sha(index))


def restore(layout, pin, limit, fetch):
    """Authenticate all pieces and the exact full archive before returning any bytes."""
    plan = json.loads(fetch(layout))
    size = plan["size"]
    spans = plan["spans"]
    if (
        plan["format"] != 1
        or plan["archive"] != pin
        or type(size) is not int
        or not 0 < size <= min(limit, MAX_BYTES)
        or not isinstance(spans, list)
        or len(spans) > MAX_SPANS
    ):
        raise ValueError("Invalid private layout")
    frame = BytesIO(fetch(plan["frame"], size))
    left = size - frame.getbuffer().nbytes
    history = BytesIO(fetch(plan["history"], left)) if plan["history"] else BytesIO()
    remaining = left - history.getbuffer().nbytes
    raw = bytearray()
    for start, end, source in spans:
        if type(start) is not int or type(end) is not int or not len(raw) <= start < end <= size:
            raise ValueError("Invalid private spans")
        raw.extend(frame.read(start - len(raw)))
        if source is None:
            raw.extend(history.read(end - start))
        else:
            if end - start > remaining:
                raise ValueError("Excess private archive components")
            raw.extend(fetch(source, end - start))
            remaining -= end - start
        if len(raw) != end:
            raise ValueError("Incomplete private archive component")
    raw.extend(frame.read())
    if remaining or history.read(1) or len(raw) != size or store.sha(raw) != pin:
        raise ValueError("Private archive checksum differs")
    return bytes(raw)
