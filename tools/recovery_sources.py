"""Bounded public reads and private retention for exceptional daily game evidence."""

import base64
import csv
import io
import json
import re
from datetime import datetime
from time import monotonic

from nbatools.operations.daily_evidence import (
    GIT,
    MAX_INVESTIGATIONS,
    PLAYER_TOTALS,
    RECOVERY_COUNTS,
    RECOVERY_INPUTS,
    RECOVERY_NBA,
    SHA,
    attempt_proof,
    sha,
)
from nbatools.pipeline.player_game_availability_espn import _abbr
from tools.cloud_nba_archive import MIRROR, _DirectArchiveSession
from tools.period_event_evidence import require
from tools.readiness_refresh import _metadata_auth, daily_directory, git_blob, retry_daily
from tools.recovery_box import duplicate_exits
from tools.recovery_events import SIDES

ESPN = "sportsdataverse/hoopR-nba-raw"
COUNTS, NBA, EVIDENCE = RECOVERY_COUNTS, RECOVERY_NBA, RECOVERY_INPUTS
LIMITS = dict.fromkeys(NBA, 100_000)
LIMITS.update(playbyplayv3=900_000, espn=990_000, identity=2048)
MAX_CASES = MAX_INVESTIGATIONS
GAME = re.compile(r"00226[0-9]{5}")


def _get(url, limit, daily, *, metadata=False, locator=False):
    # Only the two fixed public GitHub repositories can receive job-token auth.
    if metadata:
        require(
            any(
                url.startswith("https://api.github.com/repos/" + repo + "/")
                for repo in (MIRROR, ESPN)
            ),
            "Invalid authenticated archive host",
        )
    return retry_daily(lambda: _request(url, limit, daily, metadata, locator), daily)


def _request(url, limit, daily, metadata, locator):
    headers = {"Accept-Encoding": "identity"}
    if locator:
        headers["Range"] = f"bytes=0-{limit - 1}"
    daily.reserve(1, limit)
    deadline = monotonic() + 20
    with (
        _DirectArchiveSession() as session,
        session.get(
            url,
            stream=True,
            allow_redirects=False,
            timeout=(5, 15),
            headers=headers,
            auth=_metadata_auth if metadata else None,
        ) as response,
    ):
        response.raise_for_status()
        require(
            response.status_code == (206 if locator else 200)
            and response.headers.get("Content-Encoding", "identity").lower() == "identity",
            "Recovery requires direct identity response",
        )
        buf = bytearray()
        for chunk in response.iter_content(65536):
            daily.check_time()
            require(monotonic() <= deadline, "Recovery request exceeded time limit")
            buf.extend(chunk)
            require(len(buf) <= limit, "Oversized recovery source")
    require(buf, "Empty recovery source")
    daily.check_time()
    daily.bytes -= limit - len(buf)
    if locator:
        require(
            len(buf) == limit
            and re.fullmatch(
                f"bytes 0-{limit - 1}/[0-9]+", response.headers.get("Content-Range", "")
            ),
            "Invalid event index range",
        )
        return buf
    return json.loads(buf)


def locate(buf, day, box):
    # Newest games first. Never use the index as evidence or follow URLs from it.
    complete = buf[: buf.rfind(b"\n") + 1]
    rows = csv.DictReader(io.StringIO(complete.decode("utf8")))
    matches = [
        r["id"]
        for r in rows
        if r.get("game_date") == day
        and r.get("status_type_completed") == "true"
        and None not in r.values()
        and all(
            (_abbr(r[s + "_abbreviation"]), int(r[s + "_score"]))
            == (box[k]["teamTricode"], box[k]["statistics"]["points"])
            for s, k in zip(("home", "away"), SIDES, strict=True)
        )
    ]
    require(len(matches) == 1, "No unique alternate event for game")
    return matches[0]


def _blob(repo, revision, path, limit, daily):
    require(
        GIT.fullmatch(revision)
        and (
            repo == MIRROR
            and re.fullmatch(
                r"nba_stats/json/("
                + "|".join((*NBA, "boxscoretraditionalv3"))
                + r")/2027/00226[0-9]{5}\.json",
                path,
            )
            or repo == MIRROR
            and (
                path == "nba_stats/json/" + PLAYER_TOTALS
                or re.fullmatch(
                    r"nba_stats/json/commonteamroster/2027/16106127[0-9]{2}\.json", path
                )
            )
            or repo == ESPN
            and re.fullmatch(r"nba/json/raw/[0-9]{8,12}\.json", path)
        ),
        "Invalid recovery source",
    )
    entry = _get(
        f"https://api.github.com/repos/{repo}/contents/{path}?ref={revision}",
        limit * 3 // 2 + 8192,
        daily,
        metadata=True,
    )
    require(
        entry["type"] == "file"
        and entry["path"] == path
        and entry["encoding"] == "base64"
        and 0 < entry["size"] <= limit,
        "Missing or oversized recovery blob",
    )
    raw = base64.b64decode(entry["content"].replace("\n", ""), validate=True)
    require(len(raw) == entry["size"] and git_blob(raw) == entry["sha"], "Recovery blob differs")
    return raw


def alternate_receipt(commit, event, raw):
    """Keep the authenticated commit and pinned contents response bound to this body."""
    return dict(
        repository=ESPN,
        revision=commit["sha"],
        tree=commit["commit"]["tree"]["sha"],
        committed=commit["commit"]["committer"]["date"],
        path=f"nba/json/raw/{event}.json",
        blob=git_blob(raw),
        sha256=sha(raw),
        bytes=len(raw),
    )


def _validate_alternate(identity, raw):
    receipt = identity["espn_source"]
    header = json.loads(raw)["header"]
    (competition,) = header["competitions"]
    committed = datetime.fromisoformat(identity["committed"])
    require(
        GIT.fullmatch(receipt["tree"])
        and GIT.fullmatch(identity["espn_revision"])
        and header["id"] == identity["event"]
        and re.fullmatch("[0-9]{8,12}", identity["event"])
        and committed.utcoffset() is not None
        and datetime.fromisoformat(competition["date"]) <= committed
        and receipt
        == alternate_receipt(
            dict(
                sha=identity["espn_revision"],
                commit=dict(
                    tree=dict(sha=receipt["tree"]),
                    committer=dict(date=identity["committed"]),
                ),
            ),
            identity["event"],
            raw,
        ),
        "Retained ESPN revision or content differs from its capture",
    )


def summary_facts(summary):
    """Only presentation and attendance can vary without a new investigation."""
    fields = summary["boxScoreSummary"].copy()
    fields.pop("attendance", None)
    return sha(
        json.dumps(dict(summary, boxScoreSummary=fields), sort_keys=True, allow_nan=False).encode()
    )


def progress_objects(cache, active):
    """Only bounded, hash-checked transport results can survive in the private retry."""
    pending = cache.data.get("investigations", {})
    require(len(pending) <= 64, "Excessive pending evidence")
    for game, parts in pending.items():
        require(GAME.fullmatch(game) and parts.keys() <= {*NBA, "espn"}, "Unknown pending source")
        committed = active.get(game, {}).get("sources", {})
        for source, item in list(parts.items()):
            require(
                GIT.fullmatch(item["revision"])
                and re.fullmatch("[a-f0-9]{32}", item["run"])
                and 0 < item["bytes"] <= LIMITS[source],
                "Invalid pending evidence",
            )
            # Completed proofs already travel in the verified capture.
            if committed.get(source) == item["sha256"]:
                del parts[source]
                continue
            try:
                raw = cache.read(item)
            except FileNotFoundError:
                del parts[source]  # Unfinished evidence must be downloaded again.
                continue
            require(git_blob(raw) == item["blob"], "Pending object differs")
            if source == "espn":
                require(
                    item["revision"] == item["alternate"]["espn_revision"],
                    "Alternate revision changed",
                )
                _validate_alternate(item["alternate"], raw)
            yield item["sha256"]


class Acquisition:
    """Bound new investigations per run, even when one slate spans several attempts."""

    def __init__(self, revision, daily, previous_folder=None, *, cache=None, prior_revision=None):
        require(GIT.fullmatch(revision), "Invalid game source revision")
        self.revision = revision
        self.prior_revision = prior_revision
        self.daily = daily
        self.previous_folder = previous_folder
        self.cache = cache
        self.directories = {}
        self.investigations = set()
        self.index = self.commit = None

    def _charge(self, game):
        require(
            game in self.investigations or len(self.investigations) < MAX_CASES,
            "Recovery game budget exceeded",
        )
        self.investigations.add(game)
        return self.daily.run_id

    def _remember(self, game, source, raw, *, alternate=None):
        require(game in self.investigations, "Uncharged investigation")
        run = self.daily.run_id
        self.runs[source] = run
        if self.cache is None:
            return
        item = dict(self.cache._body(raw), revision=self.revision, blob=git_blob(raw), run=run)
        if alternate:
            item["alternate"] = alternate
            item["revision"] = alternate["espn_revision"]
        pending = self.cache.data.setdefault("investigations", {})
        require(game in pending or len(pending) < 64, "Private investigation retention limit")
        pending[game] = self.pending
        self.pending[source] = item
        self.cache.save()

    def _pending(self, source):
        item = self.pending.get(source)
        if item is None:
            return None
        require(
            re.fullmatch("[a-f0-9]{32}", item["run"])
            and GIT.fullmatch(item["revision"])
            and 0 < item["bytes"] <= LIMITS[source],
            "Invalid pending investigation",
        )
        try:
            raw = self.cache.read(item)
        except FileNotFoundError:
            # A partial download has never qualified a game. Fetch again under today's limits.
            del self.pending[source]
            self.cache.save()
            return None
        require(git_blob(raw) == item["blob"], "Pending content changed")
        return raw

    def retain_verified(self, cases):
        """Keep a proof after reconstruction, even if a later slate gate holds."""
        if self.cache is None:
            return
        pending = self.cache.data.get("investigations", {})
        for gid, case in cases.items():
            if case["state"] != "recovered":
                continue
            for source, item in pending.get(gid, {}).items():
                if source == "espn" and item["sha256"] == case["sources"].get(source):
                    item.pop("disputed", None)
                if (
                    source in NBA
                    and item["sha256"] == case["sources"].get(source)
                    and item["run"] == case["investigation_runs"].get(source)
                ):
                    item["verified"] = attempt_proof(gid, case, source, item["revision"])
        self.cache.save()

    def dispute_alternate(self, game):
        """Revisit an unaccepted secondary observation when its provider changes."""
        if self.cache is not None:
            item = self.cache.data.get("investigations", {}).get(game, {}).get("espn")
            if item:
                item["disputed"] = True
                self.cache.save()

    def _directory(self, endpoint):
        if endpoint not in self.directories:
            self.directories[endpoint] = daily_directory(self.revision, endpoint, self.daily)
        return self.directories[endpoint]

    def _official(self, endpoint, game, previous):
        key = f"{game}.json"
        path = f"nba_stats/json/{endpoint}/2027/{key}"
        expected = None
        old = previous and endpoint in previous["sources"]
        partial = self._pending(endpoint)
        if old or partial:
            expected = self._directory(endpoint).get(key)
            if expected is not None:
                require(
                    expected["type"] == "blob" and 0 < expected["size"] <= LIMITS[endpoint],
                    "Invalid revised evidence",
                )
        if old:
            retained = self._retained(game, endpoint, previous)
            pin = previous.get("original_revisions", {}).get(endpoint, self.prior_revision)
            if retained is None and partial and sha(partial) == previous["sources"][endpoint]:
                retained = partial
            if retained is None:
                # Missing is recoverable. Changed bytes, including a different current
                # observation, can never pass for the missing earlier original.
                retained = _blob(MIRROR, pin or self.revision, path, LIMITS[endpoint], self.daily)
                require(sha(retained) == previous["sources"][endpoint], "Retained source differs")
            if expected is None:
                require(pin and GIT.fullmatch(pin), "Missing retained revision")
                self.originals[endpoint] = pin
                return retained
            if len(retained) == expected["size"] and git_blob(retained) == expected["sha"]:
                return retained
        if partial and expected is None and not previous:
            # A game can already have passed event and aggregate checks when
            # another part of the slate holds. A partial download alone has
            # no standing. Recompute the entire proof again before use.
            item = self.pending[endpoint]
            require(
                SHA.fullmatch(item.get("verified", ""))
                and item["revision"] != self.revision
                and item["run"] != self.daily.run_id,
                "Missing verified earlier investigation",
            )
            self.prior_proofs[endpoint] = item["verified"]
            self.originals[endpoint] = item["revision"]
            self.runs[endpoint] = item["run"]
            return partial
        if partial and expected:
            if len(partial) == expected["size"] and git_blob(partial) == expected["sha"]:
                self.runs[endpoint] = self.pending[endpoint]["run"]
                return partial
        summary = old and endpoint == "boxscoresummaryv3" and previous.get("summary_facts")
        if not summary:
            self._charge(game)
        raw = _blob(MIRROR, self.revision, path, LIMITS[endpoint], self.daily)
        if expected is not None:
            require(
                len(raw) == expected["size"] and git_blob(raw) == expected["sha"],
                "Revised source differs from pinned tree",
            )
        if summary:
            if summary_facts(json.loads(raw)) == summary:
                return raw
            self._charge(game)
        self._remember(game, endpoint, raw)
        return raw

    def _retained(self, game, source, previous):
        if self.previous_folder is None:
            return None
        folder = self.previous_folder / game
        path = folder / (source + ".json")
        require(
            not self.previous_folder.is_symlink()
            and not folder.is_symlink()
            and not path.is_symlink(),
            "Invalid retained link",
        )
        if not path.exists():
            return None
        raw = _read(folder, source)
        require(sha(raw) == previous["sources"][source], "Retained evidence hash differs")
        return raw

    def _alternate(self, game, day, box, previous):
        if previous and "espn" in previous["sources"]:
            raw = self._retained(game, "espn", previous)
            identity = self._retained(game, "identity", previous)
            ref, event = previous["espn_revision"], previous["event"]
            if raw is None and (partial := self._pending("espn")):
                if sha(partial) == previous["sources"]["espn"]:
                    raw = partial
            if raw is None:
                raw = _blob(ESPN, ref, f"nba/json/raw/{event}.json", LIMITS["espn"], self.daily)
                require(sha(raw) == previous["sources"]["espn"], "Retained ESPN evidence differs")
            if identity is not None:
                stamp = json.loads(identity)
            else:
                stamp = dict(
                    event=event,
                    espn_revision=ref,
                    espn_source=previous["espn_source"],
                    committed=previous["espn_source"]["committed"],
                )
            _validate_alternate(stamp, raw)
            require(
                stamp["event"] == event
                and stamp["espn_revision"] == ref
                and previous["espn_source"] == stamp["espn_source"],
                "Retained ESPN revision differs",
            )
            return raw, {
                k: stamp[k] for k in ("event", "espn_revision", "committed", "espn_source")
            }
        prior_raw = self._pending("espn")
        if prior_raw is not None:
            item = self.pending["espn"]
            prior_stamp = item["alternate"]
            _validate_alternate(prior_stamp, prior_raw)
            require(item["revision"] == prior_stamp["espn_revision"], "Alternate revision changed")
            self.runs["espn"] = item["run"]
            if not item.get("disputed"):
                return prior_raw, prior_stamp
            event = prior_stamp["event"]
        else:
            self._charge(game)
            if self.index is None:
                self.index = _get(
                    "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/"
                    "main/nba/schedules/nba_games_in_data_repo.csv",
                    524288,
                    self.daily,
                    locator=True,
                )
            event = locate(self.index, day, box)
            require(re.fullmatch("[0-9]{8,12}", event), "Invalid alternate event")
        if self.commit is None:
            (self.commit,) = _get(
                f"https://api.github.com/repos/{ESPN}/commits?per_page=1",
                100_000,
                self.daily,
                metadata=True,
            )
        ref = self.commit["sha"]
        if prior_raw is not None and ref == prior_stamp["espn_revision"]:
            return prior_raw, prior_stamp
        raw = _blob(ESPN, ref, f"nba/json/raw/{event}.json", LIMITS["espn"], self.daily)
        if prior_raw is not None:
            if prior_raw == raw:
                return prior_raw, prior_stamp
            self._charge(game)
        stamp = dict(
            event=event,
            espn_revision=ref,
            committed=self.commit["commit"]["committer"]["date"],
            espn_source=alternate_receipt(self.commit, event, raw),
        )
        _validate_alternate(stamp, raw)
        self._remember(game, "espn", raw, alternate=stamp)
        return raw, stamp

    def acquire(self, folder, game, day, box, previous, kind):
        require(GAME.fullmatch(game) and kind in EVIDENCE, "Invalid recovery selection")
        self.runs, self.originals, self.pending, self.prior_proofs = {}, {}, {}, {}
        if self.cache is not None:
            self.pending = self.cache.data.get("investigations", {}).get(game, {})
        data = {name: self._official(name, game, previous) for name in COUNTS}
        if kind not in {"counts", "credit", "event_lineup"}:
            # A complete official timeline can certify an official revision on
            # its own. Never fall back to an older alternate to defeat a conflict.
            actions = json.loads(data["playbyplayv3"])["game"]["actions"]
            starts = [
                a["period"]
                for a in actions
                if a["actionType"] == "period" and a["subType"] == "start"
            ]
            periods = json.loads(data["boxscoresummaryv3"])["boxScoreSummary"]["period"]
            require(type(periods) is int and 4 <= periods <= 14, "Invalid period count")
            if starts != list(range(1, periods + 1)):
                kind = "clock"
            elif kind in {"clock", "official"}:
                kind = "official"
            else:
                kind = "substitution" if duplicate_exits(actions, box) else "lineup"
            for name in EVIDENCE[kind][len(COUNTS) :]:
                if name != "espn":
                    data[name] = self._official(name, game, previous)
        identity = dict(revision=self.revision, kind=kind)
        if "espn" in EVIDENCE[kind]:
            data["espn"], alternate = self._alternate(game, day, box, previous)
            identity.update(alternate)
        identity["runs"] = self.runs
        if self.originals:
            identity["original_revisions"] = self.originals
        if self.prior_proofs:
            identity["attempt_proofs"] = self.prior_proofs
        data["identity"] = json.dumps(identity, sort_keys=True).encode()
        folder.mkdir(parents=True)
        for name, raw in data.items():
            (folder / f"{name}.json").write_bytes(raw)


def _read(folder, name):
    path = folder / (name + ".json")
    require(
        not folder.is_symlink()
        and not path.is_symlink()
        and path.is_file()
        and 0 < path.stat().st_size <= LIMITS[name],
        "Invalid retained game evidence",
    )
    return path.read_bytes()


def restore_missing(bundle, report, daily):
    """Repair absence only. The caller already matched the immutable receipt to the pointer.

    A local capture can lose a member before a new acquisition begins. Restore
    exact originals first, then run the normal complete offline verification.
    An invalid ZIP, changed body or different provider revision is never repaired.
    """
    from tools.daily_data_trial import GameRecoveryError
    from tools.daily_store import _write_once

    revision = report["source_revision"]
    for game, case in report.get("recovery", {}).get("games", {}).items():
        require(GAME.fullmatch(game), "Unexpected recovery game")
        try:
            name = f"boxscoretraditionalv3/2027/{game}.json"
            if name in report.get("supplements", {}):
                path = bundle / "supplements" / name
                require(
                    path.resolve() == path and case["traditional"] == report["supplements"][name],
                    "Untrusted retained Traditional source",
                )
                if not path.exists():
                    raw = _blob(
                        MIRROR,
                        case.get("traditional_revision", revision),
                        "nba_stats/json/" + name,
                        100_000,
                        daily,
                    )
                    require(
                        sha(raw) == case["traditional"], "Restored Traditional evidence differs"
                    )
                    _write_once(path, raw)
                else:
                    require(
                        path.is_file()
                        and 0 < path.stat().st_size <= 100_000
                        and sha(path.read_bytes()) == case["traditional"],
                        "Retained Traditional evidence changed",
                    )
            folder = bundle / "recovery" / game
            require(folder.resolve() == folder, "Untrusted recovery directory")
            for name, pin in case["sources"].items():
                require(name in LIMITS, "Unexpected retained member")
                path = folder / (name + ".json")
                require(not path.is_symlink(), "Untrusted recovery member")
                if path.exists():
                    require(sha(_read(folder, name)) == pin, "Retained evidence changed")
                    continue
                if name == "identity":
                    # This file is a deterministic binding, never an upstream observation.
                    stamp = dict(
                        revision=revision, kind=case["kind"], runs=case["investigation_runs"]
                    )
                    if "original_revisions" in case:
                        stamp["original_revisions"] = case["original_revisions"]
                    if "attempt_proofs" in case:
                        stamp["attempt_proofs"] = case["attempt_proofs"]
                    if case.get("espn_source"):
                        stamp.update(
                            event=case["event"],
                            espn_revision=case["espn_revision"],
                            espn_source=case["espn_source"],
                            committed=case["espn_source"]["committed"],
                        )
                    raw = json.dumps(stamp, sort_keys=True).encode()
                elif name == "espn":
                    raw = _blob(
                        ESPN,
                        case["espn_revision"],
                        f"nba/json/raw/{case['event']}.json",
                        LIMITS[name],
                        daily,
                    )
                else:
                    raw = _blob(
                        MIRROR,
                        case.get("original_revisions", {}).get(name, revision),
                        f"nba_stats/json/{name}/2027/{game}.json",
                        LIMITS[name],
                        daily,
                    )
                require(sha(raw) == pin, "Restored evidence differs")
                _write_once(path, raw)
        except Exception as exc:
            from tools.daily_data_trial import diagnostic

            raise GameRecoveryError(game, diagnostic(exc, "source")) from None


def load(folder, revision, checked):
    identity = _read(folder, "identity")
    stamp = json.loads(identity)
    kind = stamp.get("kind", "clock")
    require(
        stamp["revision"] == revision
        and GIT.fullmatch(revision)
        and kind in EVIDENCE
        and {f.name for f in folder.iterdir()}
        == {"identity.json", *(k + ".json" for k in EVIDENCE[kind])},
        "Missing or unrecognized game evidence",
    )
    documents = {"identity": stamp}
    hashes = {"identity": sha(identity)}
    for name in EVIDENCE[kind]:
        raw = _read(folder, name)
        hashes[name] = sha(raw)
        documents[name] = json.loads(raw)
    fields = {"revision", "kind"} if "kind" in stamp else {"revision"}
    if "espn" in documents:
        fields.update({"espn_revision", "event", "committed", "espn_source"})
        require("espn_source" in stamp, "Missing retained ESPN revision proof")
        _validate_alternate(stamp, _read(folder, "espn"))
        require(
            GIT.fullmatch(stamp["espn_revision"])
            and stamp["espn_revision"] != revision
            and re.fullmatch("[0-9]{8,12}", stamp["event"])
            and stamp["event"] == documents["espn"]["header"]["id"]
            and datetime.fromisoformat(stamp["committed"]) <= checked,
            "Inconsistent recovery source or revision",
        )
    for name, names, pattern in (
        ("runs", EVIDENCE[kind], re.compile("[0-9a-f]{32}")),
        ("original_revisions", NBA, GIT),
        ("attempt_proofs", NBA, SHA),
    ):
        if name in stamp:
            fields.add(name)
            require(
                isinstance(stamp[name], dict)
                and stamp[name].keys() <= set(names) & hashes.keys()
                and all(pattern.fullmatch(value) for value in stamp[name].values()),
                "Unexpected retained revision identity",
            )
    require(stamp.keys() == fields, "Unexpected game evidence metadata")
    return documents, hashes
