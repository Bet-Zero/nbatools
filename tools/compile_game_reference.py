"""Build the small Search index offline from pinned CC BY hoopR captures.

See docs/data.md for input paths and source attribution. This tool never
downloads, publishes or changes a generation. DuckDB is only an offline
Parquet reader, not a Search dependency.
"""

import argparse
import base64
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from nbatools.data.arenas import BUILDINGS, BY_SOURCE_NAME
from nbatools.data.research import CUP_STAGES, fingerprint
from nbatools.data.schemas import normalize_season_type
from nbatools.data.seasons import int_to_season
from nbatools.data.verified import read_csv

NBA = "2e44b7c039f104bc6b41a1de494411e83a03714e"
HOOPR = "720282b44ea94704be836cceda4826dd858276a3"
ESPN_RAW = "ec7c5826cadb81b0201a8c716cd9e8705a166d63"
# Independent game reports for known special events at a different building.
# Match the report to the final by date, both teams and both scores below.
REPORTS = {2009: {"290313020": "The Spectrum"}}
# SHA-256 of the sorted filename/hash manifest, including every conflict
# investigation. A missing optional-looking audit must invalidate a rebuild.
INPUT_SHA256 = "1d2544a83215e8ed29654d368511e9467ef94a9bc4a5d6b01058eeb662d56ded"
# ESPN numeric franchise IDs 1–30 in order. The original Charlotte Hornets'
# records belong to Charlotte through 2001–02 in the NBA historical boxes.
TEAMS = (
    737,
    738,
    740,
    741,
    739,
    742,
    743,
    765,
    744,
    745,
    754,
    746,
    747,
    748,
    749,
    750,
    751,
    752,
    753,
    755,
    756,
    757,
    758,
    759,
    760,
    762,
    764,
    761,
    763,
    766,
)
BUILDING_INDEX = [None, *sorted(BUILDINGS)]
# The schedule omits line scores for all games in these ending years.
SUMMARY_YEARS = range(2002, 2020)


def team(team_id, year):
    if not 1 <= team_id <= 30:
        raise ValueError("Unknown franchise")
    return 1610612000 + (766 if team_id == 3 and year <= 2002 else TEAMS[team_id - 1])


def key(gid, day, scores):
    if len(scores) != 2:
        raise ValueError("Need both teams")
    (a, x), (b, y) = sorted(scores.items())
    return gid, str(day)[:10], a, x, b, y


def finals(season, kind):
    path = f"raw/team_game_stats/{season}_{normalize_season_type(kind)}.csv"
    boxes = read_csv(path, dtype={"game_id": str})
    scores = defaultdict(dict)
    for row in boxes.itertuples(index=False):
        gid = row.game_id.zfill(10)
        if gid.startswith("005"):
            continue
        pair = scores[gid, row.game_date]
        if row.team_id in pair or row.season != season or row.season_type != kind:
            raise ValueError("Duplicate side or wrong scope")
        pair[row.team_id] = int(row.pts)
    result = sorted(key(gid, day, pair) for (gid, day), pair in scores.items())
    if len({g[0] for g in result}) != len(result) or not result:
        raise ValueError("Incomplete game list")
    return result


def season_schedule(document, season):
    schedule = document["leagueSchedule"]
    if schedule["seasonYear"] not in (season, season[:4]) or schedule["leagueId"] != "00":
        raise ValueError("Wrong season or league")
    games = [g for d in schedule["gameDates"] for g in d["games"] if g["gameStatus"] == 3]
    regular = [g["gameDateEst"][:10] for g in games if g["gameId"].startswith("002")]
    # Traditional main game is 00001. Other 003 exhibitions can also
    # carry the All-Star Game label. Multi-game weekends have a final.
    events = [
        g["gameDateEst"][:10]
        for g in games
        if g["gameId"].startswith("003")
        and (
            g["gameLabel"] == "All-Star Championship"
            or (g["gameLabel"] == "All-Star Game" and g["gameId"].endswith("00001"))
        )
        and g["gameStatusText"].startswith("Final")
        and min(g[side]["score"] for side in ("homeTeam", "awayTeam")) > 0
    ]
    boundary = None
    if events or season != "1998-99":
        (event,) = events
        if event in regular:
            raise ValueError("All-Star date overlaps league play")
        boundary = [
            max(x for x in regular if x < event),
            event,
            min(x for x in regular if x > event),
        ]
    finals = [g for g in games if g["gameId"].startswith(("002", "004"))]
    lookup = {g["gameId"]: g for g in finals}
    if len(lookup) != len(finals):
        raise ValueError("Conflicting schedule entries")
    return lookup, boundary


def building(year, game, alternate):
    """Use the NBA site except demonstrably stale or contradictory venue labels."""
    name = game["arenaName"]
    if name == "Core States Spectrum Arena":
        # A conflated Philadelphia label. Require an independently matched
        # venue for these games rather than treating it as a rights change.
        return alternate if alternate == "Xfinity Mobile Arena" else None
    if name == "tbd" or (name == "ORACLE Arena" and year == 1997):
        # The Oakland building was closed for renovation.
        return None
    stale = (
        (name == "Spectrum Center" and year <= 2005)
        or (name == "Reunion Arena" and year >= 2002)
        or (name == "Market Square Arena" and year >= 2000)
        or name == "Palacio de Deportes de Sevilla"
    )
    if stale:
        if not alternate:
            return None
        if alternate not in {
            "Charlotte Coliseum",
            "Smoothie King Center",
            "American Airlines Center",
            "Gainbridge Fieldhouse",
            "Xfinity Mobile Arena",
        }:
            raise ValueError("Review conflicting venue evidence")
        name = alternate
    if name == "Sports Arena" and alternate == "Honda Center":
        return None
    return BY_SOURCE_NAME[name.casefold()]


def reported_site(report, event, name, year, games):
    """Bind a reviewed venue report to exactly one NBA final."""
    header = report["header"]
    article = report["article"]
    (game,) = header["competitions"]
    if (
        header["id"] != event
        or game["id"] != event
        or str(article["gameId"]) != event
        or not game["status"]["type"]["completed"]
        or header["season"]["year"] != year
        or name not in BUILDINGS
        or name.casefold() not in article["description"].casefold()
    ):
        raise ValueError("Unmatched venue report")
    date = datetime.fromisoformat(game["date"]).astimezone(ZoneInfo("America/Detroit")).date()
    scores = {team(int(r["team"]["id"]), year): int(r["score"]) for r in game["competitors"]}
    (gid,) = [row[0] for row in games if row[1:] == key(None, date, scores)[1:]]
    return gid


def lines(values, final):
    if not values:
        return None
    counts = [int(x) for x in re.findall(r"'value': (\d+)(?=\.0\b|[,}])", values)]
    periods = [int(x) for x in re.findall(r"'period': (\d+)", values)]
    if periods and periods != list(range(1, len(counts) + 1)):
        return None
    if not 4 <= len(counts) <= 14 or sum(counts) != final:
        return None
    return counts


def checkpoints(pair):
    left, right = [pair[t] for t in sorted(pair)]
    if not left or not right or len(left) != len(right):
        return None
    # Some legacy regulation lines include an empty, zero-filled OT slot.
    while len(left) > 4 and left[-1] == right[-1] == 0:
        left, right = left[:-1], right[:-1]
    if any(sum(left[:i]) != sum(right[:i]) for i in range(4, len(left))):
        return None
    return tuple(sum(left[:i]) - sum(right[:i]) for i in (1, 2, 3))


def summaries(year, folder, games):
    import duckdb

    # Match by official date and the *two* team/score pairs. Provider
    # game IDs, arena names and designated home sides are not join keys.
    ids = {g[1:]: g[0] for g in games}
    if len(ids) != len(games):
        raise ValueError("Ambiguous schedule match")
    sites, quarters, leads, stages = {}, {}, defaultdict(dict), {}
    schedule = duckdb.read_parquet(str(folder / f"nba_schedule_{year}.parquet"))
    terms = (
        "home_linescores,away_linescores" if "home_linescores" in schedule.columns else "NULL,NULL"
    )
    table = schedule.filter("home_id BETWEEN 1 AND 30 AND away_id BETWEEN 1 AND 30")
    label = "notes_headline" if year >= 2024 else "NULL"
    for day, h, x, a, y, arena, headline, home, away in table.project(
        f"game_date,home_id,home_score,away_id,away_score,venue_full_name,{label}," + terms
    ).fetchall():
        h, a = team(h, year), team(a, year)
        gid = ids.get(key(None, day, {h: x, a: y})[1:])
        if gid is None:
            continue
        if gid in sites:
            raise ValueError("Multiple schedules match a final")
        sites[gid] = arena.strip() if arena else None
        if headline and re.fullmatch(r"NBA (?:Cup|In-Season Tournament) - .+", headline):
            stage = headline.split(" - ")[1]
            stages[gid] = {
                "Group Play": "group",
                "Quarterfinals": "quarterfinal",
                "Semifinals": "semifinal",
            }[stage]
        margins = checkpoints({h: lines(home, x), a: lines(away, y)})
        if margins:
            quarters[gid] = margins

    boxes = duckdb.read_parquet(str(folder / f"team_box_{year}.parquet"))
    table = boxes.filter("team_id BETWEEN 1 AND 30 AND opponent_team_id BETWEEN 1 AND 30")
    for day, t, x, o, y, lead in table.project(
        "game_date,team_id,team_score,opponent_team_id,opponent_team_score,largest_lead"
    ).fetchall():
        t, o = team(t, year), team(o, year)
        gid = ids.get(key(None, day, {t: x, o: y})[1:])
        if gid is None or lead is None:
            continue
        if t in leads[gid] or not str(lead).isdigit():
            raise ValueError("Conflicting lead values")
        leads[gid][t] = int(lead)
    return sites, quarters, leads, stages


def cup_stages(schedule, stages, games):
    """Require the NBA stage tags and separately matched finals to agree.

    The schedule can contain placeholder sites and teams for knockout games.
    Use only its ID and stage. Actual opponents and scores come from finals.
    """
    official = {}
    for day in schedule["leagueSchedule"]["gameDates"]:
        for game in day["games"]:
            gid = game["gameId"]
            if not gid.startswith("002") or game["gameLabel"] != "Emirates NBA Cup":
                continue
            if gid in official:
                raise ValueError("Repeated Cup stage")
            label = game["gameSubLabel"]
            official[gid] = "group" if "Group " in label else label.split()[-1].lower()
    counts = Counter(stages.values())
    if official != stages or counts != {"group": 60, "quarterfinal": 4, "semifinal": 2}:
        raise ValueError("Incomplete or conflicting Cup schedules")
    teams = Counter(t for g in games if stages.get(g[0]) == "group" for t in (g[2], g[4]))
    if len(teams) != 30 or set(teams.values()) != {4}:
        raise ValueError("Invalid Cup group play")
    return stages


def supplement(document, game):
    def table(name):
        (t,) = [t for t in document["resultSets"] if t["name"] == name]
        return [dict(zip(t["headers"], v, strict=True)) for v in t["rowSet"]]

    gid, day, a, x, b, y = game
    # National broadcasts can duplicate the header. The game facts
    # must still agree, including both teams and final status.
    facts = {
        (
            r["GAME_ID"],
            r["GAME_DATE_EST"][:10],
            r["GAME_STATUS_ID"],
            frozenset((r["HOME_TEAM_ID"], r["VISITOR_TEAM_ID"])),
        )
        for r in table("GameSummary")
    }
    (info,) = facts
    if info[:2] != (gid, day) or info[3] != {a, b}:
        raise ValueError("Wrong summary")
    if info[2] != 3:
        return None, {}
    rows = table("LineScore")
    if len(rows) != 2 or {r["TEAM_ID"]: r["PTS"] for r in rows} != {a: x, b: y}:
        return None, {}
    pair = {}
    for r in rows:
        values = [r[f"PTS_QTR{i}"] for i in range(1, 5)]
        values.extend(r.get(f"PTS_OT{i}") or 0 for i in range(1, 11))
        if None in values or min(values) < 0 or sum(values) != r["PTS"]:
            return None, {}
        pair[r["TEAM_ID"]] = values
    while len(pair[a]) > 4 and pair[a][-1] == pair[b][-1] == 0:
        pair[a].pop()
        pair[b].pop()
    leads = {r["TEAM_ID"]: r["LARGEST_LEAD"] for r in table("OtherStats")}
    return pair, leads


def scored_leads(document, game, home, periods, *, credits=None):
    """Resolve conflicting highs from credited scoring actions in source order.

    Rescored plays can leave stale intermediate score strings. Require a full
    timeline with every team's scoring credits tied to each official period.
    If a game summary is absent, every reported running score must agree too.
    """
    gid, _, a, x, b, y = game
    rows = document["actions"]
    if document["gameId"] != gid or home not in {a, b}:
        raise ValueError("Wrong log or home team")
    if not rows or rows[-1]["period"] < 4:
        raise ValueError("Incomplete scoring history")
    count = rows[-1]["period"]
    if periods and any(len(periods[team_id]) != count for team_id in (a, b)):
        raise ValueError("Unmatched periods")
    scores = {a: 0, b: 0}
    highs = scores.copy()
    made = Counter()
    last_score = 0
    away = a if home == b else b
    current = 0
    clock = None
    for n, row in enumerate(rows, 1):
        if row["actionId"] != n:
            raise ValueError("Missing action")
        action = row["actionType"]
        time = row["clock"]
        if not re.fullmatch(r"PT\d{2}M[0-5]\d\.\d{2}S", time):
            raise ValueError("Invalid action clock")
        if action == "period" and row["subType"] == "start":
            current += 1
            if clock is not None or time != ("PT12M00.00S" if current <= 4 else "PT05M00.00S"):
                raise ValueError("Missing period boundary")
            clock = time
        # Non-scoring administrative entries can follow the horn.
        if (
            clock is None
            and current
            and row["period"] == current
            and time == "PT00M00.00S"
            and (
                action == "Substitution"
                or action == "Instant Replay"
                and row["subType"] == "Support Ruling"
            )
        ):
            continue
        if clock is None or row["period"] != current or time > clock:
            raise ValueError("Action outside its period or out of order")
        clock = time
        points = 0
        if action == "Made Shot":
            points = row["shotValue"]
            if points not in (2, 3):
                raise ValueError("Unknown shot value")
        elif action == "Free Throw":
            # Some legacy misses have no description or MISS prefix. A
            # credited make has a positive player total and a nonzero score.
            credited = int(row["pointsTotal"] or 0) > 0
            if credited != bool(int(row["scoreHome"] or 0) + int(row["scoreAway"] or 0)):
                raise ValueError("Ambiguous free throw")
            points = int(credited)
        if points:
            side = row["teamId"]
            if side not in scores:
                raise ValueError("Unidentified scoring team")
            if credits is not None:
                if row["actionNumber"] <= last_score:
                    raise ValueError("Ambiguous scoring order")
                last_score = row["actionNumber"]
                made[side, row["personId"], points] += 1
            scores[side] += points
            highs[side] = max(highs[side], scores[side] - min(scores.values()))
        if not periods and (points or action == "period" or row["scoreHome"] or row["scoreAway"]):
            if (row["scoreHome"], row["scoreAway"]) != (str(scores[home]), str(scores[away])):
                raise ValueError("Unreconciled scoring change")
        if action == "period" and row["subType"] == "end":
            # Some end markers retain the last action's clock. Accept that
            # only with an independent line score for every period.
            if not periods and clock != "PT00M00.00S":
                raise ValueError("Truncated period")
            if periods and any(scores[t] != sum(periods[t][:current]) for t in scores):
                raise ValueError("Scoring actions disagree with official period totals")
            if 4 <= current < count and scores[a] != scores[b]:
                raise ValueError("Invalid overtime")
            clock = None
    if clock is not None or scores != {a: x, b: y}:
        raise ValueError("Scoring record disagrees with final")
    if credits is not None and made != credits:
        raise ValueError("Scoring credits disagree with the player boxes")
    return highs


def player_credits(game, season):
    """One independent count for every player's made free throws, twos and threes."""
    from nbatools.data.data_source import data_generation_context

    gid = game[0]
    kind = "playoffs" if gid.startswith("004") else "regular_season"
    with data_generation_context():
        rows = read_csv(f"raw/player_game_stats/{season}_{kind}.csv", dtype={"game_id": str})
    made = Counter()
    for r in rows[rows.game_id.str.zfill(10) == gid].itertuples(index=False):
        if r.pts != r.ftm + 2 * r.fgm + r.fg3m:
            raise ValueError("Invalid player scoring total")
        for points, count in enumerate((r.ftm, r.fgm - r.fg3m, r.fg3m), 1):
            made[r.team_id, r.player_id, points] += count
    return made


def reconcile(game, schedule, quarters, leads, document, season):
    gid = game[0]
    periods, nba = supplement(document(f"boxscoresummaryv2{gid}.json"), game)
    margins = checkpoints(periods) if periods else None
    reported = leads.get(gid, {}) if leads is not None else {}
    conflict = (margins and quarters.get(gid, margins) != margins) or (
        reported and nba and any(nba[t] != v for t, v in reported.items())
    )
    suspect = False
    if nba and leads is not None:
        try:
            verified_leads(nba, game, margins)
        except ValueError:
            suspect = True
    if conflict or suspect or (leads is not None and len(reported) < 2 and not nba):
        log = document(f"playbyplayv3{gid}.json")["game"]
        home = schedule[gid]["homeTeam"]["teamId"]
        # An internally impossible high cannot corroborate a reconstruction.
        # Require independently matched period scores AND every individual
        # scoring credit in this case, including their shot values and order.
        if suspect and not margins:
            raise ValueError("Cannot replace a high without verified quarter totals")
        credits = player_credits(game, season) if suspect else None
        observed = scored_leads(log, game, home, periods, credits=credits)
        if conflict and not suspect and observed not in (nba, reported):
            raise ValueError("Neither summary matches the scoring history")
        nba = observed
    if margins:
        quarters[gid] = margins
    if leads is not None and nba:
        verified_leads(nba, game, margins)
        leads[gid] = nba


def verified_leads(pair, game, margins):
    _, _, a, x, b, y = game
    if set(pair) != {a, b}:
        raise ValueError("Missing largest leads")
    for side, score, other, sign in ((a, x, y, 1), (b, y, x, -1)):
        if not max(0, score - other, *(v * sign for v in (margins or ()))) <= pair[side] <= score:
            raise ValueError("Reported lead contradicts a verified score")
    return pair[a], pair[b]


def pack(games, locations, leads, quarters, cup=None):
    columns = {}

    def save(name, values):
        columns[name] = base64.b64encode(bytes(values)).decode("ascii")

    if cup:
        save("cup_stage", (CUP_STAGES.index(cup.get(g[0], "non_cup")) for g in games))
    if locations:
        save("arena", (BUILDING_INDEX.index(locations[g[0]]) for g in games))
    if leads:
        save(
            "leads", (v for g in games for v in verified_leads(leads[g[0]], g, quarters.get(g[0])))
        )
    if quarters and all(g[0] in quarters for g in games):
        save("quarters", (128 + m for g in games for m in quarters[g[0]]))
    return {"sha256": fingerprint(games, columns), "columns": columns}


def compile_reference(folder):
    from nbatools.data.data_source import data_generation_context

    result = {
        "sources": {"hoopR-nba-stats-raw": NBA, "hoopR-nba-data": HOOPR, "hoopR-nba-raw": ESPN_RAW},
        "buildings": BUILDING_INDEX,
        "breaks": {},
        "games": {},
    }
    inputs = {}

    def document(name):
        raw = (folder / name).read_bytes()
        inputs[name] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw)

    for year in range(1997, 2028):
        season = int_to_season(year - 1)
        live = year == 2027
        with data_generation_context():
            sections = {
                k: finals(season, k)
                for k in (["Regular Season"] if live else ["Regular Season", "Playoffs"])
            }
        games = sum(sections.values(), [])
        for name in (f"nba_schedule_{year}.parquet", f"team_box_{year}.parquet"):
            inputs[name] = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        sites, quarters, leads, labels = summaries(year, folder, games)
        official = document(f"{year}.json")
        cup = cup_stages(official, labels, games) if year >= 2024 else None
        locations = {}
        schedule = {}
        if not live:
            schedule, boundary = season_schedule(official, season)
            if boundary:
                result["breaks"][season] = boundary
            if set(schedule) != {g[0] for g in games}:
                raise ValueError("Incomplete schedule")
            for gid, day, a, _, b, _ in games:
                row = schedule[gid]
                if day != row["gameDateEst"][:10] or {a, b} != {
                    row[x]["teamId"] for x in ("homeTeam", "awayTeam")
                }:
                    raise ValueError("Schedule and final identify different games")
                locations[gid] = building(year, row, sites.get(gid))
            for event, name in REPORTS.get(year, {}).items():
                report = document(f"espnraw{event}.json")
                gid = reported_site(report, event, name, year, games)
                locations[gid] = name

        # Earlier NBA lead summaries repeatedly contradict quarter or final
        # scores. Never substitute a checkpoint for an in-game maximum.
        if year < 2003:
            leads = None
        for game in games:
            gid = game[0]
            extra = folder / f"boxscoresummaryv2{gid}.json"
            if (
                year in SUMMARY_YEARS
                or gid not in quarters
                or (leads is not None and len(leads[gid]) < 2)
                or (not live and extra.is_file())
            ):
                reconcile(game, schedule, quarters, leads, document, season)

        target = result["games"][season] = {}
        for kind, group in sections.items():
            if live:
                days = defaultdict(list)
                for row in group:
                    days[row[1]].append(row)
                target[kind] = {
                    "cup_complete": bool(cup),
                    "days": {
                        day: pack(rows, {}, leads, quarters, cup)
                        for day, rows in sorted(days.items())
                    },
                }
            else:
                target[kind] = pack(
                    group, locations, leads, quarters, cup if kind == "Regular Season" else None
                )
    # Include the capture inventory so another build can repeat every audit.
    result["summary_seasons"] = [int_to_season(y - 1) for y in SUMMARY_YEARS]
    full = {s[2:4] for s in result["summary_seasons"]}
    result["supplements"] = {
        endpoint: sorted(
            name[-15:-5]
            for name in inputs
            if name.startswith(endpoint)
            and not (endpoint == "boxscoresummaryv2" and name[-12:-10] in full)
        )
        for endpoint in ("boxscoresummaryv2", "playbyplayv3")
    }
    result["input_sha256"] = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    if result["input_sha256"] != INPUT_SHA256:
        raise ValueError("Incomplete or changed schedule, team summary or audit captures")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compiled = compile_reference(args.captures)
    with args.output.open("x") as file:
        json.dump(compiled, file, indent=2)
        file.write("\n")
