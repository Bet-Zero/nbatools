"""Bounded public reads and private retention for exceptional daily game evidence."""

import base64
import csv
import io
import json
import re
from datetime import datetime
from time import monotonic

from nbatools.operations.daily_evidence import GIT, sha
from nbatools.pipeline.player_game_availability_espn import _abbr
from tools.cloud_nba_archive import MIRROR, _DirectArchiveSession
from tools.period_event_evidence import require
from tools.readiness_refresh import _metadata_auth, git_blob
from tools.recovery_events import SIDES

ESPN = "sportsdataverse/hoopR-nba-raw"
NBA = ("boxscoresummaryv3", "playbyplayv3", "gamerotation", "boxscoreadvancedv3")
LIMITS = dict.fromkeys(NBA, 100_000)
LIMITS.update(playbyplayv3=900_000, espn=990_000, identity=2048)
MAX_CASES = 2
GAME = re.compile(r"00226[0-9]{5}")


def _get(url, limit, daily, *, metadata=False, locator=False):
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
    require(GIT.fullmatch(revision), "Missing recovery revision")
    entry = _get(
        f"https://api.github.com/repos/{repo}/contents/{path}?ref={revision}",
        limit * 3 // 2 + 8192,
        daily,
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


def acquire(folder, game, day, box, revision, daily, previous):
    """The scoreboard is a locator only. Require a pinned, self-identifying final summary."""
    require(GAME.fullmatch(game) and GIT.fullmatch(revision), "Invalid game source identity")
    if previous:
        event = previous["event"]
    else:
        url = (
            "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/"
            "main/nba/schedules/nba_games_in_data_repo.csv"
        )
        event = locate(_get(url, 524288, daily, locator=True), day, box)
    require(re.fullmatch("[0-9]{8,12}", event), "Invalid alternate event")
    (commit,) = _get(
        f"https://api.github.com/repos/{ESPN}/commits?per_page=1", 100_000, daily, metadata=True
    )
    ref = commit["sha"]
    identity = dict(
        revision=revision,
        espn_revision=ref,
        event=event,
        committed=commit["commit"]["committer"]["date"],
    )
    folder.mkdir(parents=True)
    (folder / "identity.json").write_text(json.dumps(identity, sort_keys=True))
    for endpoint in NBA:
        path = f"nba_stats/json/{endpoint}/2027/{game}.json"
        (folder / f"{endpoint}.json").write_bytes(
            _blob(MIRROR, revision, path, LIMITS[endpoint], daily)
        )
    raw = _blob(ESPN, ref, f"nba/json/raw/{event}.json", LIMITS["espn"], daily)
    (folder / "espn.json").write_bytes(raw)


def load(folder, revision, checked):
    require(
        not folder.is_symlink()
        and folder.is_dir()
        and {f.name for f in folder.iterdir()} == {k + ".json" for k in LIMITS},
        "Missing or unrecognized game evidence",
    )
    documents, hashes = {}, {}
    for name, limit in LIMITS.items():
        path = folder / (name + ".json")
        require(
            not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit,
            "Invalid retained game evidence",
        )
        raw = path.read_bytes()
        hashes[name] = sha(raw)
        documents[name] = json.loads(raw)
    stamp = documents["identity"]
    require(
        stamp["revision"] == revision
        and GIT.fullmatch(stamp["espn_revision"])
        and stamp["espn_revision"] != revision
        and re.fullmatch("[0-9]{8,12}", stamp["event"])
        and stamp["event"] == documents["espn"]["header"]["id"]
        and datetime.fromisoformat(stamp["committed"]) <= checked,
        "Inconsistent recovery source or revision",
    )
    return documents, hashes
