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
    RECOVERY_COUNTS,
    RECOVERY_INPUTS,
    RECOVERY_NBA,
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
                r"nba_stats/json/(" + "|".join(NBA) + r")/2027/00226[0-9]{5}\.json", path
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


class Acquisition:
    """One slate. Share the locator, immutable revisions and previous-game tree checks."""

    def __init__(self, revision, daily, previous_folder=None):
        require(GIT.fullmatch(revision), "Invalid game source revision")
        self.revision = revision
        self.daily = daily
        self.previous_folder = previous_folder
        self.directories = {}
        self.investigations = set()
        self.index = self.commit = None

    def _charge(self, game):
        self.investigations.add(game)
        require(len(self.investigations) <= MAX_CASES, "Recovery game budget exceeded")

    def _official(self, endpoint, game, previous):
        key = f"{game}.json"
        path = f"nba_stats/json/{endpoint}/2027/{key}"
        expected = None
        if previous and endpoint in previous["sources"]:
            if endpoint not in self.directories:
                self.directories[endpoint] = daily_directory(self.revision, endpoint, self.daily)
            expected = self.directories[endpoint][key]
            require(
                expected["type"] == "blob" and 0 < expected["size"] <= LIMITS[endpoint],
                "Invalid revised evidence",
            )
            old = self._retained(game, endpoint, previous)
            if len(old) == expected["size"] and git_blob(old) == expected["sha"]:
                return old
        self._charge(game)
        raw = _blob(MIRROR, self.revision, path, LIMITS[endpoint], self.daily)
        if expected is not None:
            require(
                len(raw) == expected["size"] and git_blob(raw) == expected["sha"],
                "Revised source differs from pinned tree",
            )
        return raw

    def _retained(self, game, source, previous):
        require(self.previous_folder is not None, "Missing preceding proof")
        raw = _read(self.previous_folder / game, source)
        require(sha(raw) == previous["sources"][source], "Retained evidence hash differs")
        return raw

    def _alternate(self, game, day, box, previous):
        if previous and "espn" in previous["sources"]:
            raw = self._retained(game, "espn", previous)
            identity = json.loads(self._retained(game, "identity", previous))
            return raw, {k: identity[k] for k in ("event", "espn_revision", "committed")}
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
        raw = _blob(ESPN, ref, f"nba/json/raw/{event}.json", LIMITS["espn"], self.daily)
        return raw, dict(
            event=event, espn_revision=ref, committed=self.commit["commit"]["committer"]["date"]
        )

    def acquire(self, folder, game, day, box, previous, kind):
        require(GAME.fullmatch(game) and kind in EVIDENCE, "Invalid recovery selection")
        data = {name: self._official(name, game, previous) for name in COUNTS}
        if kind not in {"counts", "credit"}:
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
        fields.update({"espn_revision", "event", "committed"})
        require(
            GIT.fullmatch(stamp["espn_revision"])
            and stamp["espn_revision"] != revision
            and re.fullmatch("[0-9]{8,12}", stamp["event"])
            and stamp["event"] == documents["espn"]["header"]["id"]
            and datetime.fromisoformat(stamp["committed"]) <= checked,
            "Inconsistent recovery source or revision",
        )
    require(stamp.keys() == fields, "Unexpected game evidence metadata")
    return documents, hashes
