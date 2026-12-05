"""Recheck the two NBA scorer books against the unresolved whole-game revisions."""

import argparse
import gzip
import json
import re
from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from pypdf import PdfReader

from nbatools.commands.pipeline.player_game_availability_report import DATE, _parse_sections, _score

ARTIFACT_SHA = "831e31a2538b84218c58e06e867af9b4c562324864c735f83e76e6fa544544b2"
REQUEST_SHA = "98cbb7c7a210f9778d33236ab00c14a409952819"
CROSS_ARTIFACT_SHA = "854e927fbe6d715af9b74c50824027acb560da7894fa5a893579056692e2ed4e"
CROSS_REQUEST_SHA = "44194b960ecbd42acf3534ec9a2765a2983e0416"
COLUMNS = "FGM FGA FG3M FG3A FTM FTA OREB DREB REB AST PF STL TOV BLK PLUS_MINUS PTS".split()
WINDOWS = {"q1": 1, "q2": 2, "h1": 3, "q3": 4, "q4": 6, "h2": 7}
ROW = re.compile(r"^\s*(.*?)\s+(\d+:\d{2})\s+((?:-?\d+\s+){15}-?\d+)\s*$")
POSITION = re.compile(r"\s+[FCG]$")
JERSEY = re.compile(r"^\d+\s+")


def require(test, message):
    if not test:
        raise ValueError(message)


def parse_claims(text, date, source_team, source_side, *, final=False):
    if final:
        labels, sections, _ = _parse_sections(text, date)
    else:
        # Period reports omit the records in Final Box's team headings.
        lines = text.splitlines()
        stamp = DATE.search(text)
        require(
            stamp is not None
            and datetime.strptime(" ".join(stamp.groups()), "%B %d %Y").date().isoformat() == date,
            "Period report game date differs",
        )
        headings = [
            (index, re.fullmatch(r"(VISITOR|HOME): (.+)", line.strip()))
            for index, line in enumerate(lines)
        ]
        headings = [(index, match) for index, match in headings if match]
        require(
            [m.group(1) for _, m in headings] == ["VISITOR", "HOME"],
            "Period report omits an exact side",
        )
        ((away, first), (home, second)) = headings
        finish = next(i for i, line in enumerate(lines) if line.startswith("SCORE BY PERIOD"))
        labels = [first.group(2), second.group(2)]
        sections = [lines[away + 1 : home], lines[home + 1 : finish]]
    content = labels[source_side]
    require(source_team["teamName"].casefold() in content.casefold(), "Book team name differs")
    team, players = None, {}
    for line in sections[source_side]:
        match = ROW.fullmatch(line)
        if match is None:
            continue
        player, clock, stats = match.groups()
        minute, second = map(int, clock.split(":"))
        require(0 <= second < 60, "Invalid report clock")
        row = {
            **dict(zip(COLUMNS, map(int, stats.split()), strict=True)),
            "seconds": minute * 60 + second,
        }
        if player:
            name = POSITION.sub("", JERSEY.sub("", player))
            require(name not in players, "Duplicate named player")
            players[name] = row
        else:
            require(team is None, "Duplicate team total")
            team = row
    require(team is not None, "Report omits its team total")
    if final:
        require(team["PTS"] == _score(sections[source_side]), "Team point totals disagree")
    require(
        players and sum(p["PTS"] for p in players.values()) == team["PTS"], "Player points disagree"
    )
    return team, players


def matching_source_text(pages, pattern):
    return [
        {"page_index": number, "text": " ".join(line.split())}
        for number, page in enumerate(pages[8:], 8)
        for line in page.splitlines()
        if re.search(pattern, line)
    ]


def verify_game(
    artifact, gid, alternative, game, unresolved_fields, *, directory="w9-revised-gamebooks"
):
    prefix = f"acquired_data/{directory}/{gid}/"
    receipt = json.loads(artifact.read(prefix + "capture.json"))
    raw = artifact.read(prefix + receipt["raw_file"])
    require(
        sha256(raw).hexdigest() == receipt["sha256"]
        and len(raw) == receipt["size_bytes"]
        and receipt["game_id"] == gid
        and receipt["http_status"] == 200
        and receipt["attempts"] == 1
        and receipt["redirects_followed"] == 0,
        "Gamebook source receipt differs",
    )
    reader = PdfReader(BytesIO(raw), strict=True)
    require(len(reader.pages) == receipt["page_count"], "Gamebook page count differs")
    pages = [page.extract_text(extraction_mode="layout") for page in reader.pages]
    require(
        all(
            page == artifact.read(prefix + f"page-{i:02d}.txt").decode()
            for i, page in enumerate(pages)
        ),
        "Retained derivative differs from original PDF",
    )
    box = alternative["boxscore"]["boxScoreTraditional"]
    date = game["gameDateEst"][:10]
    targets = {}
    windows = {}
    whole = {}
    for side_index, side in enumerate(("awayTeam", "homeTeam")):
        source_team = box[side]
        tid = game[side]["teamId"]
        require(tid == source_team["teamId"], "Gamebook proof joined to the wrong side")
        team, players = parse_claims(pages[0], date, source_team, side_index, final=True)
        require(team["PTS"] == game[side]["score"], "Gamebook final score differs")
        require(
            abs(sum(p["seconds"] for p in players.values()) - team["seconds"]) <= 2,
            "Final clocks disagree",
        )
        whole[str(tid)] = {"total": team, "listed_scored_rows": len(players)}
        targets[(tid, None)] = team
        for player in source_team["players"]:
            name = f"{player['firstName']} {player['familyName']}"
            if name in players:
                targets[(tid, player["personId"])] = players[name]
        team_windows = {}
        for window, page_index in WINDOWS.items():
            total, named = parse_claims(pages[page_index], date, source_team, side_index)
            require(
                total["seconds"] == (7200 if window.startswith("h") else 3600),
                "Wrong window minutes",
            )
            require(set(named) <= players.keys(), "Period book lists an unknown player")
            summed_seconds = sum(p["seconds"] for p in named.values())
            require(abs(summed_seconds - total["seconds"]) <= 2, "Window clocks disagree")
            team_windows[window] = {
                "page_index": page_index,
                "points": total["PTS"],
                "team_seconds": total["seconds"],
                "listed_player_rows": len(named),
                "sum_player_seconds": summed_seconds,
            }
        for child, parent in ((("q1", "q2"), "h1"), (("q3", "q4"), "h2")):
            require(
                sum(team_windows[q]["points"] for q in child) == team_windows[parent]["points"],
                "Quarter points do not reconcile to half",
            )
        require(
            team["PTS"] == team_windows["h1"]["points"] + team_windows["h2"]["points"],
            "Half points do not reconcile to final",
        )
        windows[str(tid)] = team_windows
    if gid == "0022600102":
        events = matching_source_text(pages, r"K\.Dunn REBOUND")
        require(
            len(events) == 4 and sum(e["text"].startswith("07:03 ") for e in events) == 1,
            "Dunn event award count differs",
        )
    elif gid == "0022600306":
        events = matching_source_text(
            pages, r"D\.Bane.*TURNOVER|J\.Green STEAL|Magic Shot Clock TURNOVER"
        )
        require(
            sum("D.Bane" in e["text"] for e in events) == 2
            and sum("J.Green STEAL" in e["text"] for e in events) == 2
            and sum("Magic Shot Clock TURNOVER" in e["text"] for e in events) == 1,
            "Orlando–Detroit award counts differ",
        )
    elif gid == "0022600114":
        events = matching_source_text(pages, r"J\.Suggs (?:Bad Pass|Lost Ball) TURNOVER")
        require(
            len(events) == targets[(1610612753, 1630591)]["TOV"], "Suggs event award count differs"
        )
    else:
        events = []
    reconciled = []
    for field in unresolved_fields:
        tid, pid, name = (field[key] for key in ("team_id", "player_id", "field"))
        value = targets[(tid, pid)][name]
        require(
            value == field["expected_scorer_value"],
            "Official scorer count differs from retained log",
        )
        reconciled.append(
            {
                **field,
                "official_scorer_box": value,
                "final_box_page": 0,
                "status": "corroborated_by_official_scorer",
            }
        )
    return {
        "original_sha256": receipt["sha256"],
        "source_url": receipt["source_url"],
        "whole_game_totals": whole,
        "official_event_witnesses": events,
        "official_base_period_observations": windows,
        "reconciled_fields": reconciled,
        "native_player_advanced_windows": 0,
        "canonical_period_rows_admitted": 0,
    }


def qualify(artifact_path, alternate_dir, alternate_observation):
    artifact_bytes = artifact_path.read_bytes()
    require(sha256(artifact_bytes).hexdigest() == ARTIFACT_SHA, "Hosted artifact digest differs")
    incumbent = json.loads((alternate_dir / "incumbent-schedule.json").read_bytes())
    games = {
        game["gameId"]: game
        for day in incumbent["leagueSchedule"]["gameDates"]
        for game in day["games"]
        if game["gameStatus"] == 3
    }
    evidence = {}
    with ZipFile(BytesIO(artifact_bytes)) as artifact:
        summary = json.loads(artifact.read("summary.json"))
        require(
            summary["candidate_sha"] == REQUEST_SHA
            and [summary[k] for k in ("selected", "executed", "passed", "failed", "skipped")]
            == [2, 2, 2, 0, 0],
            "Hosted run did not execute and pass both selected controls",
        )
        for gid, previous in alternate_observation["game_wrappers"].items():
            missing = [
                {**field, "expected_scorer_value": field["incumbent_current"]}
                for field in previous["revision_fields"]
                if field["status"] == "unresolved"
            ]
            if not missing:
                continue
            alt = json.loads(gzip.decompress((alternate_dir / f"{gid}.json.gz").read_bytes()))
            evidence[gid] = verify_game(artifact, gid, alt, games[gid], missing)
        storage = json.loads(artifact.read("acquired_data/w8-bucket-base.json"))
    reconciled = sum(len(record["reconciled_fields"]) for record in evidence.values())
    require(
        reconciled == alternate_observation["revised_fields_unresolved"] == 8,
        "Scorer books did not cover every unresolved field",
    )
    return {
        "hosted_request_sha": REQUEST_SHA,
        "hosted_artifact_sha256": ARTIFACT_SHA,
        "whole_game_fields_corroborated_by_alternate": alternate_observation[
            "revised_fields_corroborated"
        ],
        "whole_game_fields_corroborated_by_gamebooks": reconciled,
        "unresolved_from_original_22": 0,
        "qualified_games": evidence,
        "w8_storage_observation": storage,
        "production_writes": 0,
    }


def qualify_cross(artifact_path, alternate_dir, observation):
    raw = artifact_path.read_bytes()
    require(sha256(raw).hexdigest() == CROSS_ARTIFACT_SHA, "Cross-archive artifact digest differs")
    incumbent = json.loads((alternate_dir / "incumbent-schedule.json").read_bytes())
    games = {
        game["gameId"]: game
        for day in incumbent["leagueSchedule"]["gameDates"]
        for game in day["games"]
        if game["gameStatus"] == 3
    }
    fields = observation["whole_game_log_comparison"]
    evidence = {}
    with ZipFile(BytesIO(raw)) as artifact:
        summary = json.loads(artifact.read("summary.json"))
        require(
            summary["candidate_sha"] == CROSS_REQUEST_SHA
            and [summary[k] for k in ("selected", "executed", "passed", "failed", "skipped")]
            == [1, 1, 1, 0, 0],
            "Cross-archive selector did not run and pass",
        )
        for gid, family, accepted in (
            ("0022600114", "player", "alternate"),
            ("0022600299", "team", "incumbent"),
        ):
            selected = [
                {**row, "expected_scorer_value": row[accepted]}
                for row in fields[family]["field_differences_except_separate_statistical_bases"]
                if row["game_id"] == gid
            ]
            require(len(selected) == (1 if family == "player" else 2), "Wrong comparison scope")
            alt = json.loads(gzip.decompress((alternate_dir / f"{gid}.json.gz").read_bytes()))
            evidence[gid] = verify_game(
                artifact, gid, alt, games[gid], selected, directory="w9-cross-archive-gamebooks"
            )
    orlando = evidence["0022600114"]["whole_game_totals"]["1610612753"]["total"]
    require(orlando["TOV"] == 16, "Linked Orlando team turnover total differs")
    return {
        "hosted_request_sha": CROSS_REQUEST_SHA,
        "hosted_artifact_sha256": CROSS_ARTIFACT_SHA,
        "qualified_games": evidence,
        "linked_orlando_player_attributed_tov": orlando["TOV"],
        "production_writes": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosted_artifact", type=Path)
    parser.add_argument("originals", type=Path)
    parser.add_argument("alternate_observation", type=Path)
    parser.add_argument("--cross-archive", action="store_true")
    args = parser.parse_args()
    observation = json.loads(args.alternate_observation.read_bytes())
    operation = qualify_cross if args.cross_archive else qualify
    print(
        json.dumps(
            operation(args.hosted_artifact, args.originals, observation), indent=2, sort_keys=True
        )
    )
