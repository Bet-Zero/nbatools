"""Recover missing service years from verified, same-season NBA roster observations."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime

import pandas as pd
import requests

from nbatools.operations.daily_evidence import GIT, SEASON, sha
from nbatools.pipeline.structured_participation import _table
from tools.cloud_nba_archive import MIRROR
from tools.daily_data_trial import GameRecoveryError
from tools.period_event_evidence import require
from tools.readiness_refresh import MIRROR_API, daily_directory, git_blob
from tools.recovery_sources import _blob, _get
from tools.season_rollover_source_stats import _scoped

DIRECTORY = "nba_stats/json/commonteamroster/2027"
TEAM = re.compile(r"16106127(?:3[7-9]|[45]\d|6[0-6])")
# Each search advances its immutable cursor. Even a long absence must fit the
# shared per-slot budget. Cached current and previous rosters are checked first.
MAX_LOOKBACK_REQUESTS = 12


def _entries(team, raw):
    document = json.loads(raw)
    _scoped(document, dict(TeamID=team, LeagueID="00", Season=SEASON[:4]))
    rows = _table(document, "CommonTeamRoster")
    require(
        not rows.empty
        and rows.TeamID.eq(team).all()
        and rows.SEASON.astype(str).eq(SEASON[:4]).all()
        and rows.LeagueID.eq("00").all()
        and rows.PLAYER_ID.gt(0).all()
        and rows.PLAYER_ID.mod(1).eq(0).all(),
        "Roster identity differs",
    )
    exp = pd.to_numeric(rows.EXP.replace("R", "0"), errors="raise")
    require(
        exp.notna().all()
        and exp.ge(0).all()
        and exp.mod(1).eq(0).all()
        and exp.groupby(rows.PLAYER_ID).nunique().eq(1).all(),
        "Invalid or conflicting service years",
    )
    return dict(zip(rows.PLAYER_ID, exp.astype(int), strict=True))


def _record(catalog, team, raw, revision, committed):
    require(GIT.fullmatch(revision) and TEAM.fullmatch(str(team)), "Invalid service source")
    source = dict(
        team=team, revision=revision, committed=committed, blob=git_blob(raw), sha256=sha(raw)
    )
    entries = _entries(team, raw)
    # Validate the complete observation before advancing a private retry cursor.
    require(
        all(
            str(pid) not in catalog or catalog[str(pid)]["years"] == exp
            for pid, exp in entries.items()
        ),
        "Conflicting historical service evidence",
    )
    for pid, exp in entries.items():
        catalog.setdefault(str(pid), dict(source, years=exp))
    return entries.keys()


def _path(team):
    require(TEAM.fullmatch(str(team)), "Invalid source team")
    return f"{DIRECTORY}/{team}.json"


def history_keys(data):
    return {
        _path(row["team"]) + ":" + row["blob"] for row in data.get("roster_catalog", {}).values()
    }


def verify(cache, sources, checked):
    """Reopen each original, never a roster projection or an inferred draft year."""
    rows = []
    for pid, item in sorted(sources.items()):
        team = item["team"]
        require(
            re.fullmatch("[1-9][0-9]{0,9}", pid)
            and GIT.fullmatch(item["revision"])
            and datetime.fromisoformat(item["committed"]) <= checked,
            "Invalid retained service identity",
        )
        record = cache.mirror_record(path=_path(team), blob=item["blob"], revision=item["revision"])
        require(record and record["sha256"] == item["sha256"], "Missing service original")
        raw = cache.read(record)
        require(
            git_blob(raw) == item["blob"] and _entries(team, raw)[int(pid)] == item["years"],
            "Changed service record",
        )
        rows.append(
            dict(
                season=SEASON,
                player_id=int(pid),
                source_team_id=team,
                experience_years=item["years"],
                revision=item["revision"],
            )
        )
    return pd.DataFrame(rows)


def _at_appearance(renewal, player, catalog, checked):
    """Try the player's actual team at an independently verified appearance."""
    cache, daily = renewal.cache, renewal.cache.daily
    team = int(player.team_id)
    path = _path(team)
    day = date.fromisoformat(player.game_date)
    observed = checked.astimezone(UTC)
    require(day <= observed.date(), "Invalid game date for earlier service evidence")
    until = min(datetime.combine(day, datetime.max.time(), tzinfo=UTC), observed).replace(
        microsecond=0
    )
    commits = _get(
        f"{MIRROR_API}/commits?sha={renewal.revision}&path={path}"
        f"&until={until.strftime('%Y-%m-%dT%H:%M:%SZ')}&per_page=1",
        100_000,
        daily,
        metadata=True,
    )
    require(isinstance(commits, list) and len(commits) <= 1, "Invalid roster history")
    if not commits:
        return
    (commit,) = commits
    revision = commit["sha"]
    stamp = commit["commit"]["committer"]["date"]
    require(
        GIT.fullmatch(revision) and datetime.fromisoformat(stamp) <= until,
        "Invalid earlier appearance revision",
    )
    try:
        raw = _blob(MIRROR, revision, path, 100_000, daily)
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            return  # File deletion. Continue with the directory history.
        raise
    _record(catalog, team, raw, revision, stamp)
    cache.import_mirror(
        raw,
        path=path,
        blob=git_blob(raw),
        revision=revision,
        provenance=dict(basis="historical_team_roster", committed=stamp),
    )


def _look_back(renewal, players, missing, catalog):
    """Search earlier directory changes, including other clubs before a trade."""
    cache, daily = renewal.cache, renewal.cache.daily
    start = daily.requests
    cursors = cache.data.setdefault("roster_search", {})
    # Keep a cursor for each missing player. First handle the oldest outstanding
    # group, even when another player has since joined or left the group.
    for key in list(cursors):
        if key in catalog:
            del cursors[key]
    checked = datetime.fromisoformat(renewal.inventory["revision_committed_at"])
    appearances = players.loc[players.player_id.isin(missing)].sort_values(["game_date", "game_id"])
    for person, rows in appearances.groupby("player_id"):
        pid = str(person)
        if pid in catalog:
            continue
        # A call-up may not be listed until after the debut. A player who
        # just left might already be absent on the day of their last game.
        targets = [rows.iloc[-1]]
        if len(rows) > 1:
            targets.append(rows.iloc[0])
        cursor = cursors.setdefault(pid, dict(head=renewal.revision, page=1, offset=0, tried=0))
        for player in targets[cursor["tried"] :]:
            if daily.requests - start + 4 > MAX_LOOKBACK_REQUESTS:
                return
            _at_appearance(renewal, player, catalog, checked)
            cursor["tried"] += 1
            cache.save()
            if pid in catalog:
                break
    missing = {pid for pid in missing if str(pid) not in catalog}
    if not missing or daily.requests - start + 2 > MAX_LOOKBACK_REQUESTS:
        return
    cursor = max(
        (cursors[str(pid)] for pid in missing),
        key=lambda c: (c["page"], c["offset"]),
    ).copy()
    group = {str(pid) for pid in missing if cursors[str(pid)] == cursor}
    require(
        GIT.fullmatch(cursor["head"])
        and 1 <= cursor["page"] <= 1000
        and 0 <= cursor["offset"] < 30,
        "Invalid history cursor",
    )
    url = (
        f"{MIRROR_API}/commits?sha={cursor['head']}&path={DIRECTORY}"
        f"&per_page=30&page={cursor['page']}"
    )
    commits = _get(url, 500_000, daily, metadata=True)
    require(isinstance(commits, list) and len(commits) <= 30, "Invalid roster history")
    preferred = set(players.loc[players.player_id.isin(missing), "team_id"].astype(str))
    for index, commit in enumerate(commits):
        if index < cursor["offset"]:
            continue
        revision = commit["sha"]
        stamp = commit["commit"]["committer"]["date"]
        require(
            GIT.fullmatch(revision) and datetime.fromisoformat(stamp) <= checked,
            "Invalid historical roster date",
        )
        if daily.requests - start + 2 > MAX_LOOKBACK_REQUESTS:
            return
        tree = daily_directory(revision, "commonteamroster", daily)
        for name, entry in sorted(
            tree.items(), key=lambda item: (item[0][:-5] not in preferred, item[0])
        ):
            if not name.endswith(".json") or not TEAM.fullmatch(name[:-5]):
                continue
            team, blob = int(name[:-5]), entry["sha"]
            path = _path(team)
            existing = cache.data["mirror"].get(path + ":" + blob)
            require(
                entry["type"] == "blob" and 0 < entry["size"] <= 100_000,
                "Invalid historical roster",
            )
            if existing:
                raw = cache.read(existing)
            elif daily.requests - start + 2 > MAX_LOOKBACK_REQUESTS:
                return
            else:
                raw = _blob(MIRROR, revision, path, 100_000, daily)
            require(len(raw) == entry["size"] and git_blob(raw) == blob, "Roster changed")
            ids = _record(catalog, team, raw, revision, stamp)
            if not existing or any(catalog[str(pid)]["revision"] == revision for pid in ids):
                cache.import_mirror(
                    raw,
                    path=path,
                    blob=blob,
                    revision=revision,
                    provenance=dict(basis="historical_team_roster", committed=stamp),
                )
            if all(str(pid) in catalog for pid in missing):
                cursors.clear()
                cache.save()
                return
        cursor["offset"] = index + 1
        if cursor["offset"] == 30:
            cursor.update(page=cursor["page"] + 1, offset=0)
        for key in group:
            cursors[key] = cursor.copy()
        cache.save()
    if len(commits) < 30:
        for key in group:
            del cursors[key]
        cache.save()


def previous_service(renewal, players, prior, report):
    """Keep the first official EXP even for players who had yet to appear."""
    inventory, cache = renewal.inventory, renewal.cache
    catalog = cache.data.setdefault("roster_catalog", {})
    stamp = inventory["revision_committed_at"]
    current = set()
    for team, sides in players.groupby("team_id"):
        try:
            raw = renewal.read(_path(team).removeprefix("nba_stats/json/"))
            current.update(_record(catalog, int(team), raw, renewal.revision, stamp))
        except Exception:
            raise GameRecoveryError(sides.game_id, "service") from None
    if not renewal.replay:
        cache.save()
    departed = set(players.player_id) - current - set(prior.player_id)
    if not departed:
        if not renewal.replay and cache.data.pop("roster_search", None):
            cache.save()
        return prior
    missing = {pid for pid in departed if str(pid) not in catalog}
    games = players.loc[players.player_id.isin(departed), "game_id"]
    try:
        if missing and not renewal.replay:
            _look_back(renewal, players, missing, catalog)
        if unresolved := {pid for pid in missing if str(pid) not in catalog}:
            raise GameRecoveryError(
                players.loc[players.player_id.isin(unresolved), "game_id"], "service"
            )
        sources = {str(pid): catalog[str(pid)] for pid in departed}
        earlier = verify(cache, sources, datetime.fromisoformat(stamp))
    except GameRecoveryError:
        raise
    except Exception as exc:
        from tools.daily_data_trial import diagnostic

        raise GameRecoveryError(games, diagnostic(exc, "service")) from None
    report["historical_rosters"] = sources
    (renewal.folder.parent / "service-history.json").write_text(json.dumps(sources, sort_keys=True))
    return pd.concat([prior, earlier], ignore_index=True)
