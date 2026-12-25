"""Requalify the approved current-season inputs as one part of the daily switch."""

from __future__ import annotations

import json

import pandas as pd

from nbatools.operations.daily_evidence import (
    CURRENT_INPUTS,
    MAX_CURRENT_FILES,
    RECEIPT,
    SLICE,
    TRADITIONAL,
    TURNOVER_FILES,
    initial_cached_boxes,
    sha,
)
from nbatools.pipeline.local_snapshot import digest
from tools import qualify_current_context as context
from tools import qualify_current_roster as roster
from tools import qualify_team_turnovers as turnovers
from tools.cloud_nba_archive import MIRROR
from tools.cloud_refresh import _read_retained_original
from tools.readiness_refresh import (
    MAX_BYTES,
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
    index = {}
    for entries in inventory.get("entries", {}).values():
        for row in entries:
            key = row["path"].removeprefix("nba_stats/json/")
            if key in index:
                raise ValueError("Duplicate current source identity")
            index[key] = row
    return index


def _pins(index, path, replay):
    # Older isolated fixtures have only the three core identities. When an
    # inventory names a supplemental family, it must authenticate each body.
    if path in index:
        return index
    family = path.split("/")[0] + "/"
    if replay and not any(name.startswith(family) for name in index):
        return {}
    raise ValueError(f"Missing pinned current source: {path}")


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


# Public archive revision of the verified 414-game checkpoint. Its observations
# cannot qualify a release. Only bytes matching today's live Git tree can be reused.
PRIOR_BOX_REVISION = "7f342b77cca796d5fa4c015cce4ceb1dd0e5c4de"


def _cached_boxes(index, cache, prior, replay):
    limit = initial_cached_boxes(prior, live=not replay)
    if not limit or cache is None:
        return {}
    reused = {}
    for name, item in sorted(index.items()):
        if name in CURRENT_INPUTS or not TRADITIONAL.fullmatch(name):
            continue
        record = cache.mirror_record(
            path=item["path"], blob=item["sha"], revision=PRIOR_BOX_REVISION
        )
        if record is not None:
            raw, _ = _read_retained_original(cache, PRIOR_BOX_REVISION, item["sha"], item["path"])
            reused[name] = _check(name, raw, index)
            if len(reused) == limit:
                break
    return reused


def _admit(files, reused, name):
    if name not in reused and len(files.keys() - reused.keys()) >= MAX_CURRENT_FILES:
        raise ValueError("Current evidence file budget exceeded")


def retained_inputs(folder, inventory, *, replay, cache=None, prior=None):
    """Recompute the evidence from private originals, independent of the reported hashes."""
    index = _index(inventory)
    reused = _cached_boxes(index, cache, prior, replay)
    files = {}
    size = 0
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Invalid supplemental source link")
        if path.is_file():
            name = path.relative_to(folder).as_posix()
            count = path.stat().st_size
            size += count
            _admit(files, reused, name)
            if count > 2_000_000 or size > MAX_BYTES:
                raise ValueError("Oversize current capture")
            if name not in CURRENT_INPUTS and not TRADITIONAL.fullmatch(name):
                raise ValueError("Unapproved current source path")
            files[name] = _check(name, path.read_bytes(), _pins(index, name, replay))
            if name in reused and files[name] != reused[name]:
                raise ValueError("Changed cached Traditional evidence")
    if not CURRENT_INPUTS <= files.keys():
        raise ValueError("Incomplete or excessive supplemental source set")
    return files


def reuse_qualified_inputs(parent, inputs, cache):
    """Prime the first worker from the existing, hash-bound product rebuild."""
    original = json.loads((parent / "metadata/context-sources.json").read_bytes())
    archive = {key: parent / path for path, key in TURNOVER_FILES.items()}
    retained = {}
    for name in sorted(CURRENT_INPUTS):
        path = archive.get(name, inputs / "context" / name.replace("/", "-"))
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
            raise ValueError(f"Missing qualified input: {name}")
        raw = path.read_bytes()
        pin = _check(name, raw, {})
        if (name not in archive or name in original["files"]) and pin != original["files"].get(
            name
        ):
            raise ValueError(f"Qualified input changed: {name}")
        retained[name] = raw
    for name, raw in retained.items():
        cache.import_mirror(
            raw,
            path="nba_stats/json/" + name,
            blob=git_blob(raw),
            revision=original["revision"],
            provenance=dict(basis="verified_product_rebuild", sha256=sha(raw)),
        )


class Renewal:
    """Only the private stage can change. Every capture has the same core revision."""

    def __init__(
        self,
        parent,
        work,
        inventory,
        cache,
        *,
        replay,
        exact,
        previous_inventory=None,
        previous_folder=None,
    ):
        self.parent = parent
        self.folder = work / "supplements"
        self.inventory = inventory
        self.revision = inventory["revision"]
        self.cache = cache
        self.replay = replay
        self.exact = exact
        self.index = _index(inventory)
        self.previous_inventory = previous_inventory
        self.previous_folder = previous_folder
        self.files = {}
        self.reused = {}
        self.recovery = None
        self.size = 0
        self.changed_boxes = set()

    def _mirror(self, name):
        item = self.index.get(name)
        limit = 100_000 if TRADITIONAL.fullmatch(name) else 2_000_000
        if not item or item["size"] > limit or self.size + item["size"] > MAX_BYTES:
            raise ValueError(f"Missing or oversized current source: {name}")
        subset = {"revision": self.revision, "entries": {"selected": [item]}}
        match = TRADITIONAL.fullmatch(name)
        plan = mirror_delta(self.cache, subset, [match[1]] if match else [])
        if plan["jobs"]:
            stage_mirror(self.cache, plan)
        raw, _ = _read_retained_original(self.cache, self.revision, item["sha"], item["path"])
        return raw

    def capture_exact(self, path, destination, revision, **options):
        """Reconciliation and starter validation share one pinned Traditional read."""
        name = path.removeprefix("nba_stats/json/")
        if (
            self.replay
            or revision != self.revision
            or path != "nba_stats/json/" + name
            or not TRADITIONAL.fullmatch(name)
            or options != {"direct_200": True, "max_body_bytes": 100_000}
        ):
            raise ValueError("Unexpected daily reconciliation request")
        raw = self._mirror(name)
        with destination.open("xb") as stream:
            stream.write(raw)
        return dict(
            sha256=sha(raw),
            bytes=len(raw),
            url=f"https://raw.githubusercontent.com/{MIRROR}/{revision}/{path}",
        )

    def read(self, name):
        if name not in CURRENT_INPUTS and not TRADITIONAL.fullmatch(name):
            raise ValueError("Unexpected daily source")
        path = self.folder / name
        if name in self.files:
            raw = path.read_bytes()
            if sha(raw) != self.files[name]:
                raise ValueError("Source changed while qualifying the daily slate")
            return raw
        _admit(self.files, self.reused, name)
        if self.replay:
            if not self.exact:
                raise ValueError("A replay requires retained supplemental inputs")
            source = self.exact / name.replace("/", "-")
            if source.is_symlink() or not source.is_file() or source.stat().st_size > 2_000_000:
                raise ValueError(f"Missing or invalid retained daily source: {name}")
            raw = source.read_bytes()
        else:
            raw = self._mirror(name)
        self.files[name] = _check(name, raw, _pins(self.index, name, self.replay))
        if name in self.reused and self.files[name] != self.reused[name]:
            raise ValueError("Changed cached Traditional evidence")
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
        same = original["revision"] == self.revision
        # A reviewed input can change without changing a single normalized
        # statistic (e.g. an official repair). Conversely, merely reopening
        # a retained Traditional box is not a new statistical observation.
        previous = prior.get("recovery", {}).get("games", {})
        recovery_changed = self.recovery is not None and any(
            case["investigated"]
            or any(
                case[key] != previous[gid].get(key) for key in ("inputs", "traditional", "solution")
            )
            for gid, case in self.recovery.binding["games"].items()
        )
        if same and (core_changed or recovery_changed):
            raise ValueError("Changed core or evidence under an unchanged immutable revision")
        before = None
        if (
            self.replay
            and self.previous_inventory
            and "boxscoretraditionalv3" in self.previous_inventory["entries"]
        ):
            if self.previous_inventory["revision"] != original["revision"]:
                raise ValueError("Prior Traditional inventory revision differs")
            before = {
                match[1]: row["sha"]
                for key, row in _index(self.previous_inventory).items()
                if (match := TRADITIONAL.fullmatch(key))
            }
        elif not self.replay and not same:
            before = traditional_blobs(original["revision"], daily=self.cache.daily)
        if before is not None:
            games = context.read_table(self.parent / SLICE, "games").game_id
            for game in games:
                current = self.index.get(f"boxscoretraditionalv3/2027/{game}.json")
                if not current and game in before:
                    raise ValueError(f"Prior Traditional source disappeared: {game}")
                if current and current["sha"] != before.get(game):
                    self.changed_boxes.add(game)
        if same:
            if self.changed_boxes:
                raise ValueError("Changed Traditional source under an unchanged immutable revision")
            return False
        self.reused = _cached_boxes(self.index, self.cache, prior, self.replay)
        for name in sorted(CURRENT_INPUTS):
            self.read(name)
        changed = any(self.files[name] != original["files"][name] for name in CURRENT_INPUTS)
        for game in sorted(self.changed_boxes):
            self.read(f"boxscoretraditionalv3/2027/{game}.json")
        return core_changed or bool(self.changed_boxes) or changed or recovery_changed

    def apply(self, stage, report):
        binding = dict(
            revision=self.revision, files={name: self.files[name] for name in CURRENT_INPUTS}
        )
        summary = context.qualify_context(
            stage,
            self.read,
            renew=True,
            previous_service=pd.read_csv(self.parent / roster.SERVICE),
            current_inputs=binding,
            recovery=self.recovery,
        )
        counts = turnovers.renew_daily(
            stage, self.parent, self.read, self.revision, report=report, recovery=self.recovery
        )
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
