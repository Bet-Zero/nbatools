"""Explicit, bounded setup operations. Only the existing read-only R2 runner.

Source failures are recorded as diagnostics, never relabeled source acceptance.
The full backup test is independently gated before durable release preservation.
This file deliberately requires an explicit selector; ordinary full test discovery
must not launch setup acquisitions or full exports.
"""

import json
import os
from pathlib import Path

import pytest

from tools.cloud_backup import export_backup

pytestmark = pytest.mark.needs_data


def test_full_generation_backup(capfd):
    root = Path(os.environ["NBATOOLS_ACQUISITION_OUTPUT"]) / "cloud-backup"
    receipt = export_backup(root, os.environ["NBATOOLS_DATA_GENERATION"])
    assert receipt["files"] > 600 and receipt["data_bytes"] > 300_000_000
    assert receipt["r2_writes"] == 0 and receipt["production_pointer_unchanged"] is True
    with capfd.disabled():
        print("CLOUD_BACKUP_JSON " + json.dumps(receipt, sort_keys=True), flush=True)
