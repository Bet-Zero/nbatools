"""Requalify the approved current-season inputs as one part of the daily switch."""

from __future__ import annotations

import json

import pandas as pd

from nbatools.operations.daily_evidence import (
    CURRENT_INPUTS,
    RECEIPT,
    SLICE,
    TRADITIONAL,
    TURNOVER_FILES,
    sha,
)
from nbatools.pipeline.local_snapshot import digest
from tools import qualify_current_context as context
from tools import qualify_current_roster as roster
from tools import qualify_team_turnovers as turnovers
from tools.cloud_refresh import _read_retained_original
from tools.readiness_refresh import (
    MAX_BYTES,
    MAX_REQUESTS,
    git_blob,
    mirror_delta,
    stage_mirror,
    traditional_blobs,
)

# Ordered column hashes of the approved NBA responses. Turnover qualification
# separately checks both team logs, the season totals and the reconciliation box.
HEADERS = {
    "Standings": "112fe1961ba5c285e8291ffe28d986a0ccf4ae5b835853ff53f06dbf8c7b7c9f",
    "CommonTeamRoster": "ff39d59ddc3f6997dd1bad536ccf78b9b17b7ae016259e2f3c3ce3dc8eee7e2d",
    "PlayerIndex": "9bb5b5042271d9c95b2e13746f4c5292519cb99eaa224f11ee776e370f4637d6",
    "LeagueDashPlayerBioStats": "5a73f52b387f84c1abffe79b067d74ccc1efa41e089b849213ddeec298ed0040",
}


def _index(inventory):
    return {
        row["path"].removeprefix("nba_stats/json/"): row
        for entries in inventory["entries"].values()
        for row in entries
    }


def _check(path, raw, index):
    if not (path in CURRENT_INPUTS or TRADITIONAL.fullmatch(path)):
        raise ValueError("Unapproved current source path")
    limit = 100_000 if TRADITIONAL.fullmatch(path) else 2_000_000
    if not 0 < len(raw) <= limit:
        raise ValueError("Invalid current source size")
    if index:
        item = index.get(path)
        if not item or item["size"] != len(raw) or item["sha"] != git_blob(raw):
            raise ValueError(f"Current source differs from the pinned Git tree: {path}")
    for table in json.loads(raw).get("resultSets", []):
        pin = HEADERS.get(table["name"])
        if pin and sha(json.dumps(table["headers"]).encode()) != pin:
            raise ValueError(f"Current source schema changed: {path}")
    return sha(raw)


def retained_inputs(folder, inventory, *, replay):
    """Recompute the evidence from private originals, independent of the reported hashes."""
    index = {} if replay else _index(inventory)
    files = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Invalid supplemental source link")
        if path.is_file():
            name = path.relative_to(folder).as_posix()
            if path.stat().st_size > 2_000_000:
                raise ValueError("Oversize current capture")
            files[name] = _check(name, path.read_bytes(), index)
    if not CURRENT_INPUTS <= files.keys() or len(files) > MAX_REQUESTS:
        raise ValueError("Incomplete or excessive supplemental source set")
    return files


class Renewal:
    """Only the private stage can change. Every capture has the same core revision."""

    def __init__(self, parent, work, inventory, cache, *, replay, exact):
        self.parent = parent
        self.folder = work / "supplements"
        self.inventory = inventory
        self.revision = inventory["revision"]
        self.cache = cache
        self.replay = replay
        self.exact = exact
        self.index = {} if replay else _index(inventory)
        self.files = {}
        self.size = 0
        self.changed_boxes = set()

    def read(self, name):
        if name not in CURRENT_INPUTS and not TRADITIONAL.fullmatch(name):
            raise ValueError("Unexpected daily source")
        path = self.folder / name
        if name in self.files:
            raw = path.read_bytes()
            if sha(raw) != self.files[name]:
                raise ValueError("Source changed while qualifying the daily slate")
            return raw
        if len(self.files) >= MAX_REQUESTS:
            raise ValueError("Current source request budget exceeded")
        if self.replay:
            if not self.exact:
                raise ValueError("A replay requires retained supplemental inputs")
            source = self.exact / name.replace("/", "-")
            if source.is_symlink() or not source.is_file() or source.stat().st_size > 2_000_000:
                raise ValueError(f"Missing or invalid retained daily source: {name}")
            raw = source.read_bytes()
        else:
            item = self.index.get(name)
            if not item or item["size"] > 2_000_000 or self.size + item["size"] > MAX_BYTES:
                raise ValueError(f"Missing or oversized current source: {name}")
            subset = {"revision": self.revision, "entries": {"selected": [item]}}
            match = TRADITIONAL.fullmatch(name)
            plan = mirror_delta(self.cache, subset, [match[1]] if match else [])
            if plan["jobs"]:
                stage_mirror(self.cache, plan)
            raw, _ = _read_retained_original(self.cache, self.revision, item["sha"], item["path"])
        self.files[name] = _check(name, raw, self.index)
        self.size += len(raw)
        if self.size > MAX_BYTES:
            raise ValueError("Current source byte budget exceeded")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(raw)
        return raw

    def required(self, prior, *, core_changed):
        """Also notice roster-only changes and revised starting positions on quiet days."""
        original = prior.get("current_inputs")
        if not original:
            binding = json.loads((self.parent / "metadata/context-sources.json").read_bytes())
            original = {
                "revision": binding["revision"],
                "files": {
                    **{p: v for p, v in binding["files"].items() if p in CURRENT_INPUTS},
                    **{key: digest(self.parent / p) for p, key in TURNOVER_FILES.items()},
                },
            }
        if original["revision"] == self.revision:
            if core_changed:
                raise ValueError("Changed core under an unchanged immutable revision")
            return False
        if not self.replay:
            before = traditional_blobs(original["revision"])
            games = context.read_table(self.parent / SLICE, "games").game_id
            for game in games:
                current = self.index.get(f"boxscoretraditionalv3/2027/{game}.json")
                if not current and game in before:
                    raise ValueError(f"Prior Traditional source disappeared: {game}")
                if current and current["sha"] != before.get(game):
                    self.changed_boxes.add(game)
        for name in sorted(CURRENT_INPUTS):
            self.read(name)
        return core_changed or bool(self.changed_boxes) or self.files != original["files"]

    def apply(self, stage, report):
        binding = dict(revision=self.revision, files=dict(self.files))
        summary = context.qualify_context(
            stage,
            self.read,
            renew=True,
            previous_service=pd.read_csv(self.parent / roster.SERVICE),
            current_inputs=binding,
        )
        counts = turnovers.renew_daily(stage, self.parent, self.read, self.revision)
        people = roster.renew_daily(
            stage, self.parent, self.read, self.revision, changed_boxes=self.changed_boxes
        )
        if (
            summary["advanced_rows"] != counts["rows"]
            or summary["players"] != people["players"]
            or summary["rookies"] != people["rookies"]
            or people["games"] != report["finals"]
            or people["roles"] != report["player_rows"]
            or people["starts"] != 10 * report["finals"]
        ):
            raise ValueError("Supplements cover different game or player populations")
        report.update(
            supplements=self.files, renewal=dict(context=summary, roster=people, turnovers=counts)
        )
        return json.loads((stage / SLICE / RECEIPT).read_bytes())
