"""Official NBA Final Box scorer report: game-day played, DNP and inactive.

The NBA's historical one-page PDF is different from a current injury feed.
Validate date, home/visitor identity, and BOTH final scores against the local
NBA game log before recording anything. Map every named player unambiguously to
an NBA player ID. Do not infer nonparticipation from a missing game-log row.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

from nbatools.commands.pipeline.player_game_availability_espn import (
    _name,
    _nba_players,
    _nba_teams,
    _surname,
)

SOURCE_ROOT = "https://statsdmz.nba.com/pdfs"
IDENTITY_ROOT = "https://cdn.nba.com/static/json/liveData/boxscore"


def live_identity_rows(payload, *, game_id, game_date, home_team_id, away_team_id, by_id):
    """Validate official game identity; never consume its participation fields."""
    game = payload["game"]
    when = datetime.fromisoformat(game["gameTimeUTC"].replace("Z", "+00:00"))
    if (
        str(game["gameId"]) != f"{game_id:010d}"
        or game["gameStatus"] != 3
        or when.tzinfo is None
        or when.astimezone(ZoneInfo("America/New_York")).date().isoformat() != game_date
    ):
        raise ValueError("Official identity box score has wrong game/date/finality")
    rows = []
    for side, ident in (("homeTeam", home_team_id), ("awayTeam", away_team_id)):
        team = game[side]
        abbr, score = by_id[ident]
        if team["teamId"] != ident or team["teamTricode"] != abbr or team["score"] != score:
            raise ValueError("Official identity box score has wrong team/side/score")
        if not team["players"]:
            raise ValueError("Official identity box score has no player identities")
        for player in team["players"]:
            player_id = player["personId"]
            first, last = player["firstName"], player["familyName"]
            if (
                type(player_id) is not int
                or player_id <= 0
                or not first.strip()
                or not last.strip()
            ):
                raise ValueError("Invalid official player identity")
            name = f"{first.strip()} {last.strip()}"
            rows.append(
                dict(team_id=ident, player_id=player_id, player_name=name, normalized=_name(name))
            )
    frame = pd.DataFrame(rows)
    if frame.player_id.duplicated().any() or frame.duplicated(["team_id", "normalized"]).any():
        raise ValueError("Ambiguous official player identities")
    return frame


def retained_identity_rows(directory: Path, identity_hash: str, **scope):
    """Replay the exact official identity supplement bound to a Final Box import."""
    if re.fullmatch(r"[a-f0-9]{64}", identity_hash) is None:
        raise ValueError("Invalid availability identity source digest")
    receipt_path = directory / f"{identity_hash}.receipt.json"
    raw_path = directory / f"{identity_hash}.identity.json"
    receipt_raw = receipt_path.read_bytes()
    receipt = json.loads(receipt_raw)
    raw = raw_path.read_bytes()
    retrieved = datetime.fromisoformat(receipt["retrieved_at"])
    payload = json.loads(raw)
    profiles = payload.get("source_kind") == "official_player_profiles"
    archive_endpoint = {
        "structured_summary_inactives": "boxscoresummaryv3",
        "structured_rotation_clock": "gamerotation",
    }.get(receipt.get("source_kind"))
    expected_url = (
        "derived:official_profile_identities_v1"
        if profiles
        else f"{IDENTITY_ROOT}/boxscore_{scope['game_id']:010d}.json"
    )
    if archive_endpoint:
        from nbatools.commands.pipeline.structured_participation import ARCHIVE

        revision = receipt["archive_revision"]
        year = receipt["archive_year"]
        game = f"{scope['game_id']:010d}"
        game_year = int(scope["game_date"][:4])
        if (
            not re.fullmatch(r"[a-f0-9]{40}", revision)
            or type(year) is not int
            or year not in {game_year, game_year + 1}
            or year % 100 != (int(game[3:5]) + 1) % 100
            or len(raw) > 2_000_000
            or hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
            != receipt["git_blob_sha"]
        ):
            raise ValueError("Retained identity archive source differs")
        expected_url = f"{ARCHIVE}/{revision}/nba_stats/json/{archive_endpoint}/{year}/{game}.json"
    if (
        receipt.get("source_url") != expected_url
        or receipt.get("sha256") != identity_hash
        or receipt.get("raw_file") != raw_path.name
        or receipt.get("size_bytes") != len(raw)
        or retrieved.tzinfo is None
        or hashlib.sha256(raw).hexdigest() != identity_hash
    ):
        raise ValueError("Availability identity source receipt/bytes mismatch")
    files = {
        receipt_path.name: hashlib.sha256(receipt_raw).hexdigest(),
        raw_path.name: identity_hash,
    }
    if archive_endpoint == "boxscoresummaryv3":
        return _retained_summary_inactives(payload, receipt["team_ids"], scope), True, files
    if archive_endpoint == "gamerotation":
        return _retained_rotation_clocks(payload, receipt["player_ids"], scope), True, files
    if not profiles:
        return live_identity_rows(payload, **scope), profiles, files

    from nbatools.commands.pipeline.player_game_availability_profiles import validate_profile_index

    identities = validate_profile_index(payload, directory)
    for item in payload["identities"]:
        digest = item["profile_sha256"]
        receipt = f"{digest}.receipt.json"
        files[receipt] = hashlib.sha256((directory / receipt).read_bytes()).hexdigest()
        files[f"{digest}.profile.html"] = digest
    return identities, profiles, files


def _retained_summary_inactives(payload, team_ids, scope):
    from nbatools.commands.pipeline.structured_participation import _summary

    if (
        not isinstance(team_ids, list)
        or not team_ids
        or any(type(team_id) is not int for team_id in team_ids)
        or len(set(team_ids)) != len(team_ids)
        or not set(team_ids) <= set(scope["by_id"])
    ):
        raise ValueError("Invalid retained Summary team scope")
    game = SimpleNamespace(
        **{name: scope[name] for name in ("game_id", "game_date", "home_team_id", "away_team_id")}
    )
    teams = pd.DataFrame.from_dict(scope["by_id"], orient="index", columns=["team_abbr", "pts"])
    inactive = [row for row in _summary(payload, 3, game, teams) if row["teamId"] in team_ids]
    if any(
        not isinstance(row[name], str) or not row[name].strip()
        for row in inactive
        for name in ("firstName", "familyName")
    ):
        raise ValueError("Retained Summary has a blank or invalid inactive name")
    rows = [
        {
            "team_id": row["teamId"],
            "player_id": row["personId"],
            "player_name": f"{row['firstName']} {row['familyName']}",
        }
        for row in inactive
    ]
    identities = pd.DataFrame(rows)
    if identities.empty or identities.player_id.duplicated().any():
        raise ValueError("Missing or duplicate retained Summary inactive identities")
    identities["normalized"] = identities.player_name.map(_name)
    identities.attrs["same_game_inactives"] = True
    return identities


def _rotation_side(frame, game, team_id):
    if not (not frame.empty and frame.GAME_ID.eq(game).all() and frame.TEAM_ID.eq(team_id).all()):
        raise ValueError("Retained rotation game or team differs")
    ticks = frame[["IN_TIME_REAL", "OUT_TIME_REAL"]].apply(pd.to_numeric, errors="raise")
    start, end = ticks.IN_TIME_REAL, ticks.OUT_TIME_REAL
    if not (
        start.ge(0) & end.le(58_800) & start.le(end) & start.mod(1).eq(0) & end.mod(1).eq(0)
    ).all():
        raise ValueError("Invalid retained rotation interval")
    actors = pd.to_numeric(frame.PERSON_ID, errors="raise")
    if not (actors.gt(0) & actors.mod(1).eq(0)).all():
        raise ValueError("Invalid retained rotation player identity")
    frame = frame.assign(PERSON_ID=actors.astype("int64"), start=start, end=end)
    positive = frame.loc[start.lt(end)].sort_values(["PERSON_ID", "start"])
    if positive.start.lt(positive.groupby("PERSON_ID").end.shift()).any():
        raise ValueError("Overlapping retained rotation intervals for one player")
    timeline = Counter(start)
    timeline.subtract(end)
    last = max(timeline)
    if min(timeline) != 0 or last < 28_800 or (last - 28_800) % 3_000:
        raise ValueError("Retained rotation lacks the regulation or overtime clock")
    on_court = 0
    for tick in sorted(timeline):
        on_court += timeline[tick]
        if on_court != (0 if tick == last else 5):
            raise ValueError("Retained rotation does not track five players per team")
    return frame, last


def _retained_rotation_clocks(payload, player_ids, scope):
    from nbatools.commands.pipeline.structured_participation import _table

    game = f"{scope['game_id']:010d}"
    if (
        payload.get("resource") != "gamerotation"
        or payload.get("parameters") != {"GameID": game, "LeagueID": "00"}
        or not isinstance(player_ids, list)
        or not player_ids
        or any(type(player_id) is not int or player_id <= 0 for player_id in player_ids)
        or len(set(player_ids)) != len(player_ids)
    ):
        raise ValueError("Invalid retained rotation request or player scope")
    away, away_end = _rotation_side(_table(payload, "AwayTeam"), game, scope["away_team_id"])
    home, home_end = _rotation_side(_table(payload, "HomeTeam"), game, scope["home_team_id"])
    if away_end != home_end:
        raise ValueError("Retained rotation sides disagree on game duration")
    rotations = pd.concat([away, home], ignore_index=True)
    rows, minutes = [], {}
    for ident, person in rotations[rotations.PERSON_ID.isin(player_ids)].groupby("PERSON_ID"):
        keys = person[["TEAM_ID", "PLAYER_FIRST", "PLAYER_LAST"]].drop_duplicates()
        ((team_id, first, last),) = keys.itertuples(index=False, name=None)
        if any(not isinstance(name, str) or not name.strip() for name in (first, last)):
            raise ValueError("Invalid retained rotation player name")
        # The source reports deciseconds. The Final Box rounds its clock to seconds.
        duration = float((person.end - person.start).sum())
        if not 0 < duration < 10:
            raise ValueError("Retained rotation is outside the sub-second Final Box clock scope")
        minutes[int(ident)] = duration / 600
        name = f"{first} {last}"
        rows.append(
            dict(team_id=team_id, player_id=int(ident), player_name=name, normalized=_name(name))
        )
    if set(minutes) != set(player_ids):
        raise ValueError("Retained rotation omitted a requested player")
    identities = pd.DataFrame(rows)
    identities.attrs["precise_minutes"] = minutes
    return identities


def _fetch_live_identities(directory: Path, **scope):
    url = f"{IDENTITY_ROOT}/boxscore_{scope['game_id']:010d}.json"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("Oversized official identity box score")
    digest = hashlib.sha256(raw).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{digest}.identity.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_bytes(raw)
    temporary.replace(target)
    receipt = dict(
        source_url=url,
        retrieved_at=datetime.now(UTC).isoformat(),
        sha256=digest,
        size_bytes=len(raw),
        raw_file=target.name,
    )
    temporary = directory / f"{digest}.receipt.tmp"
    temporary.write_text(json.dumps(receipt, sort_keys=True) + "\n")
    temporary.replace(directory / f"{digest}.receipt.json")
    return live_identity_rows(json.loads(raw), **scope), digest


STATUS = re.compile(
    r"^\s*\d{1,3}\s+(.+?)\s+(DNP|DND|NWT|DID NOT PLAY|DID NOT DRESS)"
    r"\s*(?:-\s*)?(.*?)\s*$",
    re.I,
)
TOTAL = re.compile(r"^\s*\d{3}:00\b.*\s(\d+)\s*$")
PLAYED = re.compile(r"^\s*\d{1,3}\s+(.+?)\s+(?:[CFG](?:-[CFG])?\s+)?(\d{1,3}:\d{2})\s+")
HEADING = re.compile(r"^\s*(VISITOR|HOME):\s*(.+?)\s+\(\d+-\d+\)", re.I)
DATE = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
    r"([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})\b"
)


def _archive_report(content: bytes, url: str, directory: Path) -> None:
    """Retain the original scorer report and a reproducible checksum receipt."""
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()
    raw = directory / f"{digest}.pdf"
    if not raw.exists():
        temporary = raw.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.replace(raw)
    elif hashlib.sha256(raw.read_bytes()).hexdigest() != digest:
        raise ValueError("Archived NBA report checksum mismatch")
    receipt = directory / f"{Path(url).stem}.json"
    payload = {
        "source_url": url,
        "retrieved_at": datetime.now(UTC).isoformat(),
        "sha256": digest,
        "size_bytes": len(content),
        "raw_file": raw.name,
    }
    temporary = receipt.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, sort_keys=True) + "\n")
    temporary.replace(receipt)


def _fetch_report_text(url: str, *, archive: Path | None = None) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (NBATools official box-score ingest)"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        if "application/pdf" not in response.headers.get("Content-Type", ""):
            raise ValueError("Official NBA final box returned a non-PDF response")
        content = response.read(1_500_001)
    text = _report_text(content)
    if archive is not None:
        _archive_report(content, url, archive)
    return text


def _report_text(content: bytes) -> str:
    from pypdf import PdfReader

    if not content.startswith(b"%PDF") or len(content) > 1_500_000:
        raise ValueError("Invalid NBA official scorer PDF")
    reader = PdfReader(io.BytesIO(content), strict=True)
    if len(reader.pages) != 1:
        raise ValueError("Official NBA Final Box must be one PDF page")
    text = reader.pages[0].extract_text(extraction_mode="layout")
    if "NATIONAL BASKETBALL ASSOCIATION" not in text or "FINAL BOX" not in text:
        raise ValueError("Source is not an NBA Final Box scorer report")
    return text


def _cached_report_text(url: str, cache: Path, archive: Path) -> str:
    """Replay a retained original with its capture receipt; never fall back online."""
    receipt_path = cache / f"{Path(url).stem}.json"
    receipt_bytes = receipt_path.read_bytes()
    receipt = json.loads(receipt_bytes)
    digest = receipt.get("sha256", "")
    captured = datetime.fromisoformat(receipt["retrieved_at"])
    if (
        not isinstance(digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        or receipt.get("source_url") != url
        or receipt.get("raw_file") != f"{digest}.pdf"
        or captured.tzinfo is None
    ):
        raise ValueError("Cached NBA report receipt does not match requested source")
    with (cache / receipt["raw_file"]).open("rb") as stream:
        content = stream.read(1_500_001)
    if len(content) != receipt.get("size_bytes") or hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("Cached NBA report bytes differ from receipt")
    text = _report_text(content)
    archive.mkdir(parents=True, exist_ok=True)
    # Keep the original capture time rather than labeling replay a fresh fetch.
    (archive / receipt["raw_file"]).write_bytes(content)
    (archive / receipt_path.name).write_bytes(receipt_bytes)
    return text


def _parse_sections(text: str, game_date: str) -> tuple[list[str], list[list[str]], list[str]]:
    match = DATE.search(text)
    if match is None:
        raise ValueError("Final Box lacks a report game date")
    month, day, year = match.groups()
    date = datetime.strptime(f"{month} {day} {year}", "%B %d %Y")
    if date.strftime("%Y-%m-%d") != game_date:
        raise ValueError("Official report date differs from NBA game catalog")
    lines = text.splitlines()
    positions = []
    for index, line in enumerate(lines):
        match = HEADING.match(line)
        if match:
            positions.append((index, match.group(1).upper(), match.group(2).strip()))
    if len(positions) != 2 or [v[1] for v in positions] != ["VISITOR", "HOME"]:
        raise ValueError("Final Box missing distinct VISITOR and HOME team headings")
    finish = next(
        (
            i
            for i in range(positions[1][0] + 1, len(lines))
            if re.match(r"\s*SCORE\s*BY\s*PERIOD", lines[i])
        ),
        None,
    )
    if finish is None:
        raise ValueError("Final Box missing scoreboard section")
    sections = [lines[positions[0][0] + 1 : positions[1][0]], lines[positions[1][0] + 1 : finish]]
    return [p[2] for p in positions], sections, lines


def _score(lines: list[str]) -> int:
    scores = [int(m.group(1)) for line in lines if (m := TOTAL.match(line))]
    if len(scores) != 1:
        raise ValueError("Final Box missing an unambiguous team point total")
    return scores[0]


def _split_inactives(
    record: str,
    *,
    reason_target_names: set[str] | None = None,
    allow_unreasoned_names: bool = False,
) -> list[tuple[str, str]]:
    if record.strip().upper() in {"NONE", "N/A"}:
        return []
    tokens, current, depth = [], "", 0
    for char in record:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("Corrupt inactive status parentheses")
        if char == "," and depth == 0:
            tokens.append(current.strip())
            current = ""
        else:
            current += char
    if depth:
        raise ValueError("Unclosed inactive status parentheses")
    tokens.append(current.strip())
    result = []
    for entry in tokens:
        match = re.fullmatch(r"(.+?)\s+\((.*)\)", entry)
        if match is None:
            bare_name = re.fullmatch(r"[^\W\d_][^\d(),;]*", entry)
            if bare_name and allow_unreasoned_names and reason_target_names is None:
                # The team footer supplies the disposition. It supplies no reason.
                result.append((entry, "INACTIVE"))
                continue
            # A reason companion qualifies one already identified nonparticipant.
            # Bare unrelated inactive names do not supply any reason evidence.
            if (
                reason_target_names is not None
                and bare_name
                and _name(entry) not in reason_target_names
            ):
                continue
            raise ValueError(f"Unrecognized official inactive row: {entry}")
        result.append((match.group(1).strip(), "INACTIVE - " + match.group(2).strip()))
    return result


def _inactives(
    lines: list[str],
    *,
    team_name: str | None = None,
    reason_target_names: set[str] | None = None,
    allow_unreasoned_names: bool = False,
) -> list[tuple[str, list[tuple[str, str]]]]:
    groups = []
    for index, line in enumerate(lines):
        match = re.match(r"^\s*Inactive:\s*(.+?)\s+-\s+(.*)$", line, re.I)
        if match is None:
            continue
        team, first = match.groups()
        if team_name is not None:
            expected, label = _name(team_name), _name(team)
            if expected != label and not expected.endswith(" " + label):
                continue
        joined = [first]
        for value in lines[index + 1 : index + 5]:
            part = value.strip()
            if not part or re.match(
                r"^(Inactive:|Points in the Paint|2nd Chance Points|"
                r"Fast Break Points|Biggest Lead|Technical fouls|Lead Changes)",
                part,
                re.I,
            ):
                break
            joined.append(part)
        entries = _split_inactives(
            " ".join(joined),
            reason_target_names=reason_target_names,
            allow_unreasoned_names=allow_unreasoned_names,
        )
        groups.append((team, entries))
    if len(groups) != (1 if team_name is not None else 2):
        raise ValueError(
            "Final Box must contain unique selected inactive lists"
            if team_name is not None
            else "Final Box must contain both teams' inactive lists"
        )
    return groups


def _nba_team_names(root: Path, season: str, safe: str, game_id: int) -> dict[int, str]:
    path = root / "raw/team_game_stats" / f"{season}_{safe}.csv"
    df = pd.read_csv(path, dtype={"game_id": str})
    if not {"game_id", "team_id", "team_name"}.issubset(df.columns):
        raise ValueError("NBA names required to validate official PDF teams")
    df = df[df.game_id.map(int).eq(game_id)]
    if len(df) != 2 or df.team_id.nunique() != 2:
        raise ValueError("NBA PDF team names are not game-specific")
    return dict(zip(df.team_id.astype(int), df.team_name.astype(str)))


class UnresolvedIdentity(ValueError):
    """No known candidate; ambiguity and duplicate rows are separate errors."""


def _identify(
    people: pd.DataFrame, team_id: int, name: str, used: set[int], *, surname: bool
) -> tuple[int, str]:
    normalized = _name(name)
    subset = people[people.team_id.eq(team_id) & people.normalized.eq(normalized)]
    if subset.player_id.nunique() != 1 and surname:
        subset = people[
            people.team_id.eq(team_id)
            & people.player_name.map(_surname).eq(normalized)
            & ~people.player_id.isin(used)
        ]
    ids = subset.player_id.unique()
    if len(ids) != 1:
        error = UnresolvedIdentity if len(ids) == 0 else ValueError
        raise error(
            f"Official scorer identity unresolved: {name!r} team={team_id}, "
            f"candidate IDs={len(ids)}"
        )
    ident = int(ids[0])
    if ident in used:
        raise ValueError("Contradictory played/DNP/inactive NBA player records")
    return ident, str(subset[subset.player_id.eq(ident)].iloc[0].player_name)


def _record(
    game_id: int, team_id: int, abbr: str, ident: int, name: str, minutes: object, reason: str
) -> dict:
    first, _, rest = str(name).partition(" ")
    return {
        "gameId": game_id,
        "teamId": team_id,
        "teamTricode": abbr,
        "personId": ident,
        "firstName": first,
        "familyName": rest or first,
        "minutes": minutes,
        "comment": reason,
    }


def official_report_as_v3(
    *,
    game_id: int,
    game_date: str,
    season: str,
    season_type: str,
    home_team_id: int,
    away_team_id: int,
    data_root: Path,
    cached_reports: Path | None = None,
    imported_team_ids: list[int] | None = None,
    cached_identity_sha256: str = "",
) -> tuple[pd.DataFrame, str]:
    """Build source-listed played/DNP/inactive rows for one verified NBA report."""
    safe = season_type.lower().replace(" ", "_")
    teams = _nba_teams(data_root, season, safe, game_id)
    by_id = {team_id: (abbr, pts) for abbr, (team_id, pts) in teams.items()}
    if set(by_id) != {home_team_id, away_team_id}:
        raise ValueError("Game roster/source team IDs disagree")
    selected = set(by_id) if imported_team_ids is None else set(imported_team_ids)
    if (
        not selected
        or not selected.issubset(by_id)
        or any(type(team) is not int for team in selected)
        or (imported_team_ids is not None and len(selected) != len(imported_team_ids))
    ):
        raise ValueError("Report team scope must be a nonempty subset of the canonical teams")
    if imported_team_ids is not None and cached_reports is None:
        raise ValueError("Explicit report team scope requires a retained source")
    if cached_identity_sha256 and cached_reports is None:
        raise ValueError("Explicit report identity requires a retained source")
    away, home = by_id[away_team_id][0], by_id[home_team_id][0]
    ref = f"{game_date.replace('-', '')}_{away}{home}"
    url = f"{SOURCE_ROOT}/{game_date.replace('-', '')}/{ref}.pdf"
    archive = data_root / "raw/player_game_availability_sources"
    text = (
        _fetch_report_text(url, archive=archive)
        if cached_reports is None
        else _cached_report_text(url, cached_reports, archive)
    )
    headings, sections, all_lines = _parse_sections(text, game_date)
    expected_names = _nba_team_names(data_root, season, safe, game_id)
    team_ids = (away_team_id, home_team_id)
    for name, section, ident in zip(headings, sections, team_ids):
        if not _name(expected_names[ident]).endswith(_name(name)):
            raise ValueError(f"Final Box team heading mismatch: {name}")
        if _score(section) != by_id[ident][1]:
            raise ValueError("Final Box score differs from canonical NBA game points")
    inactives = _inactives(all_lines, allow_unreasoned_names=True)
    for ident, (label, _) in zip(team_ids, inactives):
        if not _name(expected_names[ident]).endswith(_name(label)):
            raise ValueError("Final Box inactive list assigned to wrong team")
    people = _nba_players(data_root, season, safe)
    source = data_root / "raw/player_game_stats" / f"{season}_{safe}.csv"
    played = pd.read_csv(source, dtype={"game_id": str})
    played = played[played.game_id.map(int).eq(game_id)]
    identity_digest = ""
    cdn_unavailable = False
    profile_records = []
    identity_files = {}
    same_game_inactives = None
    exact_minutes = {}

    def merge_identities(extra):
        for row in extra.itertuples(index=False):
            same = people[people.team_id.eq(row.team_id)]
            if (same.normalized.eq(row.normalized) & ~same.player_id.eq(row.player_id)).any() or (
                people.player_id.eq(row.player_id) & ~people.normalized.eq(row.normalized)
            ).any():
                raise ValueError("Official identity conflicts with canonical NBA identity")
        return pd.concat([people, extra], ignore_index=True).drop_duplicates()

    if cached_identity_sha256:
        extra, _, identity_files = retained_identity_rows(
            cached_reports,
            cached_identity_sha256,
            game_id=game_id,
            game_date=game_date,
            home_team_id=home_team_id,
            away_team_id=away_team_id,
            by_id=by_id,
        )
        if extra.attrs.get("same_game_inactives"):
            same_game_inactives = extra
        exact_minutes = extra.attrs.get("precise_minutes", {}).copy()
        people = merge_identities(extra)
        identity_digest = cached_identity_sha256

    def identify(ident, name, used, *, surname):
        nonlocal people, identity_digest, cdn_unavailable
        try:
            return _identify(people, ident, name, used, surname=surname)
        except UnresolvedIdentity:
            if cached_reports is not None:
                raise
            if identity_digest:
                raise
            if not cdn_unavailable:
                try:
                    extra, identity_digest = _fetch_live_identities(
                        data_root / "raw/player_game_availability_sources",
                        game_id=game_id,
                        game_date=game_date,
                        home_team_id=home_team_id,
                        away_team_id=away_team_id,
                        by_id=by_id,
                    )
                except urllib.error.HTTPError as exc:
                    if exc.code != 403:
                        raise
                    cdn_unavailable = True
            if cdn_unavailable:
                from nbatools.commands.pipeline.player_game_availability_profiles import (
                    fetch_profile_for_name,
                )

                extra, record = fetch_profile_for_name(
                    name, ident, surname, data_root / "raw/player_game_availability_sources"
                )
                profile_records.append(record)
            people = merge_identities(extra)
            return _identify(people, ident, name, used, surname=surname)

    used: set[int] = set()
    rows = []
    for ident, section in zip(team_ids, sections):
        if ident not in selected:
            continue
        abbr = by_id[ident][0]
        report_ids = set()
        for line in section:
            match = PLAYED.match(line)
            if match is None:
                continue
            name, minutes = match.groups()
            nba_id, full_name = identify(ident, name, used, surname=False)
            used.add(nba_id)
            report_ids.add(nba_id)
            comment = ""
            if nba_id in exact_minutes:
                if any(int(part) for part in minutes.split(":")):
                    raise ValueError("Retained rotation cannot replace a positive Final Box clock")
                minutes = exact_minutes.pop(nba_id)
                comment = "PLAYED - NBA GameRotation precise clock"
            rows.append(_record(game_id, ident, abbr, nba_id, full_name, minutes, comment))
        expected = played[played.team_id.eq(ident)].player_id.astype(int)
        if expected.duplicated().any() or not report_ids or report_ids != set(expected):
            raise ValueError("Final Box played identities differ from canonical NBA game rows")
    for ident, section in zip(team_ids, sections):
        if ident not in selected:
            continue
        for line in section:
            match = STATUS.match(line)
            if match is None:
                continue
            name, status, reason = match.groups()
            nba_id, full_name = identify(ident, name, used, surname=False)
            used.add(nba_id)
            rows.append(
                _record(
                    game_id,
                    ident,
                    by_id[ident][0],
                    nba_id,
                    full_name,
                    None,
                    status.upper() + " - " + reason,
                )
            )
    for ident, (label, absent) in zip(team_ids, inactives):
        if ident not in selected:
            continue
        handled = set()
        repeated = Counter(_name(name) for name, _ in absent)
        for name, reason in absent:
            normalized = _name(name)
            if normalized in handled:
                continue
            if repeated[normalized] > 1 and same_game_inactives is not None:
                matches = same_game_inactives.loc[
                    same_game_inactives.team_id.eq(ident)
                    & same_game_inactives.player_name.map(_surname).eq(normalized)
                ]
                if len(matches) != repeated[normalized] or set(matches.player_id) & used:
                    raise ValueError("Repeated report surname lacks distinct same-game identities")
                # Both sources establish who was inactive. The report does not map the reasons.
                for item in matches.itertuples():
                    rows.append(
                        _record(
                            game_id,
                            ident,
                            by_id[ident][0],
                            item.player_id,
                            item.player_name,
                            None,
                            "INACTIVE",
                        )
                    )
                    used.add(item.player_id)
                handled.add(normalized)
                continue
            nba_id, full_name = identify(ident, name, used, surname=True)
            used.add(nba_id)
            rows.append(_record(game_id, ident, by_id[ident][0], nba_id, full_name, None, reason))
    if exact_minutes:
        raise ValueError(
            "Retained rotation player is absent from the selected Final Box clock rows"
        )
    if not rows or {row["teamId"] for row in rows} != selected:
        raise ValueError("No trustworthy game-day NBA report rows for requested teams")
    frame = pd.DataFrame(rows)
    if profile_records:
        from nbatools.commands.pipeline.player_game_availability_profiles import (
            archive_profile_index,
        )

        identity_digest = archive_profile_index(
            profile_records, data_root / "raw/player_game_availability_sources"
        )
    frame.attrs["identity_source_sha256"] = identity_digest
    if identity_files:
        frame.attrs["identity_source_files"] = identity_files
    receipt = data_root / "raw/player_game_availability_sources" / f"{ref}.json"
    if receipt.exists():
        frame.attrs["source_sha256"] = json.loads(receipt.read_text())["sha256"]
    return frame, ref
