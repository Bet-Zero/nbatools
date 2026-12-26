"""Requalify the approved current-season inputs as one part of the daily switch."""

from __future__ import annotations

import json
import re

import pandas as pd

from nbatools.operations.daily_evidence import (
    CURRENT_INPUTS,
    GIT,
    MAX_CURRENT_FILES,
    MAX_SEASON_BOXES,
    PLAYER_EVIDENCE,
    PLAYER_GAMES,
    PLAYER_TOTALS,
    RECEIPT,
    SHA,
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
    daily_directory,
    git_blob,
    mirror_delta,
    stage_mirror,
    traditional_blobs,
)

# Ordered column hashes of the approved NBA responses. Turnover qualification
# separately checks both team logs, the season totals and the reconciliation box.
HEADERS = {
    "LeagueGameLog": "f573176b00b10ec73aaa277dc90c6a9ed1439eed58cbe54fde905c26bca38f05",
    "LeagueDashPlayerStats": "91750ad31a038af547aca2ca286df9653b0bc0e062421d70004831b12134cfb8",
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
    if path in PLAYER_EVIDENCE:
        return {}  # Authenticated GitHub contents read only on a disputed field.
    family = path.split("/")[0] + "/"
    if replay and not any(name.startswith(family) for name in index):
        return {}
    raise ValueError(f"Missing pinned current source: {path}")


def missing_boxes(index, prior):
    """Permit a missing archive member only for a previously certified game.

    A changed body always goes through the current tree. Never claim an old
    body was obtained at the current revision, even after successive renewals.
    """
    sources = prior.get("current_inputs", {})
    result = {}
    for gid, case in prior.get("recovery", {}).get("games", {}).items():
        name = f"boxscoretraditionalv3/2027/{gid}.json"
        if name in index or name in CURRENT_INPUTS:
            continue
        pin = case["traditional"]
        revision = case.get("traditional_revision", sources.get("revision"))
        if not (
            TRADITIONAL.fullmatch(name) and SHA.fullmatch(pin) and GIT.fullmatch(revision or "")
        ):
            raise ValueError("Missing Traditional source identity")
        result[name] = (revision, pin)
    return result


def _check(path, raw, index):
    if not (path in CURRENT_INPUTS | PLAYER_EVIDENCE or TRADITIONAL.fullmatch(path)):
        raise ValueError("Unapproved current source path")
    limit = _limit(path)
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


def _limit(name):
    if name == PLAYER_GAMES:
        return 8_000_000
    return 100_000 if TRADITIONAL.fullmatch(name) else 2_000_000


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


def _carried_boxes(index, cache, revision):
    """An earlier successful download is reusable only under the same verified Git blob."""
    if cache is None:
        return {}
    selected = {}
    for name, item in index.items():
        match = TRADITIONAL.fullmatch(name)
        if not match or name in CURRENT_INPUTS:
            continue
        path, blob = item["path"], item["sha"]
        attempt = cache.data["attempts"].get(path + ":" + blob, {})
        run = attempt.get("daily_run", "")
        if (
            attempt.get("state") != "completed"
            or not re.fullmatch("[a-f0-9]{32}", run)
            or (cache.daily and cache.daily.run_id == run)
        ):
            continue
        record = cache.mirror_record(path=path, blob=blob, revision=revision)
        if (
            record
            and record["bytes"] == item["size"] == attempt["bytes"]
            and (attempt["path"], attempt["blob"]) == (path, blob)
        ):
            selected[name] = (run, record["sha256"])
    return selected


def retained_inputs(folder, inventory, *, replay, cache=None, prior=None, carried=None):
    """Recompute the evidence from private originals, independent of the reported hashes."""
    index = _index(inventory)
    missing = missing_boxes(index, prior or {})
    reused = _cached_boxes(index, cache, prior, replay)
    if carried:
        earlier = _carried_boxes(index, cache, inventory["revision"])
        if replay or len(carried) > MAX_SEASON_BOXES:
            raise ValueError("Unexpected extended acquisition")
        for gid, run in carried.items():
            name = f"boxscoretraditionalv3/2027/{gid}.json"
            if name not in earlier or earlier[name][0] != run:
                raise ValueError("Unverified prior download")
            reused[name] = earlier[name][1]
    files = {}
    size = 0
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Invalid supplemental source link")
        if path.is_file():
            name = path.relative_to(folder).as_posix()
            count = path.stat().st_size
            if name not in reused:
                size += count
            _admit(files, reused, name)
            if count > _limit(name) or size > MAX_BYTES:
                raise ValueError("Oversize current capture")
            if name not in CURRENT_INPUTS | PLAYER_EVIDENCE and not TRADITIONAL.fullmatch(name):
                raise ValueError("Unapproved current source path")
            files[name] = _check(
                name, path.read_bytes(), {} if name in missing else _pins(index, name, replay)
            )
            if name in missing and files[name] != missing[name][1]:
                raise ValueError("Changed historical Traditional evidence")
            if name == PLAYER_GAMES and not replay:
                raw = path.read_bytes()
                saved = cache.mirror_record(
                    path="nba_stats/json/" + name,
                    revision=inventory["revision"],
                    blob=git_blob(raw),
                )
                if not saved or saved["sha256"] != files[name]:
                    raise ValueError("Alternate player log has no retained revision")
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
        self.carried = {}
        self.recovery = self.review = None
        self.original = None
        self.size = 0
        self.changed_boxes = set()
        self.missing = {}

    def _historical_box(self, name):
        from tools.recovery_sources import _blob

        revision, pin = self.missing[name]
        if self.previous_folder is not None:
            held = self.previous_folder.parent / "supplements" / name
            if held.resolve() != held:
                raise ValueError("Untrusted Traditional source")
            if held.exists():
                if not held.is_file() or not 0 < held.stat().st_size <= _limit(name):
                    raise ValueError("Invalid retained Traditional source")
                raw = held.read_bytes()
                if sha(raw) != pin:
                    raise ValueError("Changed historical Traditional evidence")
                return raw
        raw = _blob(MIRROR, revision, "nba_stats/json/" + name, _limit(name), self.cache.daily)
        if sha(raw) != pin:
            raise ValueError("Restored Traditional source differs")
        return raw

    def _mirror(self, name):
        if name == PLAYER_TOTALS:
            from tools.recovery_sources import _blob

            return _blob(MIRROR, self.revision, "nba_stats/json/" + name, 500_000, self.cache.daily)
        if name == PLAYER_GAMES and name not in self.index:
            # The contents endpoint cannot return these multi-megabyte logs.
            # Authenticate the raw body against an immutable, recomputed tree.
            tree = daily_directory(self.revision, "leaguegamelog", self.cache.daily)
            path = "nba_stats/json/" + name
            row = tree["regular-season_p.json"]
            if row["type"] != "blob" or not 0 < row["size"] <= _limit(name):
                raise ValueError("Invalid alternate game log")
            self.index[name] = dict(row, path=path)
            if existing := self.cache.data["mirror"].get(path + ":" + row["sha"]):
                self.cache.import_mirror(
                    self.cache.read(existing),
                    path=path,
                    blob=row["sha"],
                    revision=self.revision,
                    provenance=dict(basis="github_git_tree", **self.index[name]),
                )
        item = self.index.get(name)
        limit = _limit(name)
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
        if name not in CURRENT_INPUTS | PLAYER_EVIDENCE and not TRADITIONAL.fullmatch(name):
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
            if source.is_symlink() or not source.is_file() or source.stat().st_size > _limit(name):
                raise ValueError(f"Missing or invalid retained daily source: {name}")
            raw = source.read_bytes()
        else:
            raw = self._historical_box(name) if name in self.missing else self._mirror(name)
        self.files[name] = _check(
            name, raw, {} if name in self.missing else _pins(self.index, name, self.replay)
        )
        if name in self.missing and self.files[name] != self.missing[name][1]:
            raise ValueError("Changed historical Traditional evidence")
        if name in self.reused and self.files[name] != self.reused[name]:
            raise ValueError("Changed cached Traditional evidence")
        if name not in self.reused:
            self.size += len(raw)
        if self.size > MAX_BYTES:
            raise ValueError("Current source byte budget exceeded")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(raw)
        return raw

    def compare_boxes(self, prior):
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
        self.missing = missing_boxes(self.index, prior)
        same = original["revision"] == self.revision
        before = None
        if (
            self.previous_inventory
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
                name = f"boxscoretraditionalv3/2027/{game}.json"
                current = self.index.get(name)
                if name in self.missing:
                    if same and game in before:
                        raise ValueError(
                            "Changed Traditional source under an unchanged immutable revision"
                        )
                    continue
                if not current and game in before:
                    if self.replay:
                        raise ValueError(f"Prior Traditional source disappeared: {game}")
                    from tools.daily_data_trial import GameRecoveryError

                    raise GameRecoveryError(game, "source")
                if current and current["sha"] != before.get(game):
                    self.changed_boxes.add(game)
        self.original = original
        self.reused = _cached_boxes(self.index, self.cache, prior, self.replay)
        if not self.replay:
            self.carried = _carried_boxes(self.index, self.cache, self.revision)
            self.reused.update({key: pin for key, (_, pin) in self.carried.items()})

    def required(self, prior, *, core_changed):
        if self.original is None:
            self.compare_boxes(prior)
        original = self.original
        same = original["revision"] == self.revision
        # A reviewed input can change without changing a single normalized
        # statistic (e.g. an official repair). Conversely, merely reopening
        # a retained Traditional box is not a new statistical observation.
        previous = prior.get("recovery", {}).get("games", {})
        recovery_changed = self.recovery is not None and any(
            case["investigated"]
            or case.get("traditional_revision") != previous[gid].get("traditional_revision")
            or case.get("original_revisions") != previous[gid].get("original_revisions")
            or any(
                previous[gid]["sources"].get(key) != pin
                for key, pin in case["sources"].items()
                if key != "identity"
            )
            or any(
                case[key] != previous[gid].get(key) for key in ("inputs", "traditional", "solution")
            )
            for gid, case in self.recovery.binding["games"].items()
        )
        if same and (core_changed or recovery_changed):
            raise ValueError("Changed core or evidence under an unchanged immutable revision")
        if same:
            if self.changed_boxes:
                raise ValueError("Changed Traditional source under an unchanged immutable revision")
            return False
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
        from tools.daily_service import previous_service

        players = context.read_table(stage / SLICE, "player_game_stats")
        prior = previous_service(self, players, pd.read_csv(self.parent / roster.SERVICE), report)
        summary = context.qualify_context(
            stage,
            self.read,
            renew=True,
            previous_service=prior,
            current_inputs=binding,
            recovery=self.recovery,
            player_check=report.get("player_check"),
        )
        counts = turnovers.renew_daily(
            stage, self.parent, self.read, self.revision, report=report, recovery=self.recovery
        )
        people = roster.renew_daily(
            stage,
            self.parent,
            self.read,
            self.revision,
            changed_boxes=self.changed_boxes,
            review=self.review,
            previous_service=prior,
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
