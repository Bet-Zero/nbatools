"""Read-only, deployment-scoped candidate pin and cold-load evidence.

No HTTP parameter selects data. The nonsecret pin is set only in a reviewed,
protected preview deployment; a production deployment carrying it fails closed.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from contextvars import ContextVar
from itertools import count

MANIFEST_ENV = "NBATOOLS_PREVIEW_CANDIDATE_MANIFEST"
QUALIFICATION_HEADER = "X-NBATools-Candidate-Qualification"
_worker = uuid.uuid4().hex
_requests = count(1)
_current = ContextVar("candidate_cold_qualification", default=None)


def verify_pin(source, generation):
    expected = os.environ.get(MANIFEST_ENV, "")
    if MANIFEST_ENV not in os.environ:
        return
    from nbatools.data.data_source import (
        LEGACY_GENERATION,
        DataSourceConfigError,
        DataSourceError,
        _Generation,
        _R2DataSource,
        validate_data_generation_id,
    )

    if (
        os.environ.get("VERCEL_ENV") != "preview"
        or not isinstance(source, _R2DataSource)
        or os.environ.get("NBATOOLS_DATA_GENERATION") != generation
        or generation == LEGACY_GENERATION
        or not re.fullmatch(r"[0-9a-f]{64}", expected)
    ):
        raise DataSourceConfigError("Candidate pin requires an explicit R2 preview deployment")
    try:
        selection = _Generation(validate_data_generation_id(generation), expected)
        evidence = _current.get()
        capture = evidence is not None and "generation" not in evidence
        empty = capture and not (source.cache_root / generation).exists()
        source.verified_manifest(selection)
    except (DataSourceError, FileNotFoundError) as exc:
        raise DataSourceConfigError(
            "Preview candidate manifest checksum or inventory differs"
        ) from exc
    if capture:
        evidence.update(generation=generation, manifest_sha256=expected, disk_cache_empty=empty)
    return expected


class ColdQualification:
    """Observe the admitted native search without preloading or re-reading its manifest."""

    def __enter__(self):
        self.headers = {}
        self.token = None
        if os.environ.get("VERCEL_ENV") != "preview" or MANIFEST_ENV not in os.environ:
            return self
        from nbatools.data.dataframe_cache import FRAME_CACHE

        self.start = time.monotonic()
        self.evidence = dict(
            worker=_worker,
            invocation=next(_requests),
            frame_entries_before=FRAME_CACHE.info().current_entries,
        )
        self.token = _current.set(self.evidence)
        return self

    def __exit__(self, kind, value, traceback):
        if self.token is not None:
            _current.reset(self.token)
            if kind is not None or "generation" not in self.evidence:
                return
            self.evidence["elapsed_ms"] = round((time.monotonic() - self.start) * 1000)
            if sys.platform == "linux":
                import resource

                self.evidence["worker_peak_kib"] = resource.getrusage(
                    resource.RUSAGE_SELF
                ).ru_maxrss
            self.headers[QUALIFICATION_HEADER] = json.dumps(self.evidence, separators=(",", ":"))
