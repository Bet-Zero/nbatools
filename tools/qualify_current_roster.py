"""Qualify season EXP and starter roles, then renew them on a staged daily successor.

python -m tools.qualify_current_roster --base GENERATION_DIR --manifest-sha256 SHA
--work NEW_DIR --captures DIR. Offline replay requires the full Git history,
restored reference inputs and 53 original Traditional boxes named GAME_ID.json.
Only an omitted --captures fetches these pinned boxes, at most 40 kB apiece.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import subprocess
import time
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from pypdf import PdfReader

from nbatools.data.participation.rosters import (
    BOXES,
    KIND,
    RECEIPT,
    ROLE_SOURCES,
    ROLES,
    ROSTER,
    SEASON,
    SERVICE,
    SLICE,
    SOURCES,
)
from nbatools.data.qualified_slices import _validate_receipt
from nbatools.pipeline.local_snapshot import digest
from nbatools.pipeline.player_game_availability_report import PLAYED, _name, _parse_sections, _score
from nbatools.pipeline.pull_player_game_starter_roles import ROLE_SOURCE, add_trust_validation
from nbatools.pipeline.structured_participation import _table
from tools.cloud_nba_archive import MIRROR, fetch_capture
from tools.qualify_optional import REVISION, qualify_layer, write
from tools.qualify_team_turnovers import BOOKS, CORRECTIONS, RECEIPT_SHA256

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA256 = "c19221acde298a288dafb180387c36ddd4942a6fbc63c3bcdcd4947975361db0"
SNAPSHOT = "d5a0301093596b9e35ca50770f5a6a861948a6aa"
EARLY = (
    "working/nba-tools-completion-program/source-evidence/"
    "rollover-2026-27/readiness-reassessment/sources"
)
ARCHIVES = {
    "early_roster": (
        "b750ba0a4b35c08ef2149bd50ae274409f1370b2",
        "dd8c9ce6bf94781034742a6e9822547503eff35c81bc4c1e0c24ea915b1e8dd0",
    ),
    "required123": (
        "298e19a0420e454f7ed943c9751d446792fe25e2",
        "8391bc2a139315f25605461f8bb6adaaaad65be76160af7db06c4758878a641f",
    ),
    "current281": (
        "e409be12eee227741a2224727e2702d3e6c75213",
        "0ef43a75c63f17d0f36c753873da44bd39dc04f335efea990915aa88cf295a61",
    ),
    "roles286": (
        "6bca30ba94bad6986b65000d46a1a8b973d07db5",
        "1813f35f40a28eb4ea230706ce47dbd1d552d21c51cf1c8d5ece737aa447d3c6",
    ),
    "role_qualification": (
        "bcf4463f4a56b98f5003e0a7b943e32ec507d14d",
        "92c59edfb15681b12a4e7aa729f94bc56be2cde6326b73e3b20efebed5c3dfdc",
    ),
    "alternate": (
        "a853f1b66f4a43505d3b87442adae66aee91e92b",
        "612c66bbad49fd4f2c57a31f118f2d521aafcf80b1da34f98d01856c9e2e28e1",
    ),
}
HELD_BOX = "ea3f0889de223bf5e105e7c142557fb1f18f7bd1a4265ef3ccd23190fd4a9387"
CAPTURE_PIN = "a21828b57dc4e41a1b4aa315910c384c92dc171cd980880cc75e93e4b80a2d4f"
SCORER = "nba_official_finalbox.POS"
KEYS = ["game_id", "team_id", "player_id"]
DEPENDENCIES = (RECEIPT, BOXES, ROSTER, SERVICE, ROLES, ROLE_SOURCES)


def _require(ok, error):
    if not ok:
        raise ValueError(error)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _blob(key, pin):
    result = subprocess.run(
        ["git", "--no-lazy-fetch", "cat-file", "blob", key], cwd=ROOT, capture_output=True
    )
    _require(
        result.returncode == 0 and _sha(result.stdout) == pin, f"Missing or changed original {key}"
    )
    return result.stdout


def _retained(key):
    return _blob(*ARCHIVES[key])


def _snapshot(sources):
    """Authenticate the team, player and season on every original roster row."""
    result = {}
    for team, raw, pin in sources:
        _require(_sha(raw) == pin and team not in result, "Changed or duplicate roster source")
        doc = json.loads(raw)
        _require(
            doc["parameters"] == dict(TeamID=team, LeagueID="00", Season=SEASON[:4]),
            "Mismatched NBA roster parameters",
        )
        rows = _table(doc, "CommonTeamRoster")
        _require(
            not rows.empty
            and rows.TeamID.eq(team).all()
            and rows.SEASON.astype(str).eq(SEASON[:4]).all()
            and rows.LeagueID.eq("00").all(),
            "Mismatched NBA roster row",
        )
        result[team] = rows[["PLAYER_ID", "TeamID", "EXP"]]
    _require(len(result) == 30, "Incomplete league roster")
    return pd.concat(result.values(), ignore_index=True).rename(
        columns={"PLAYER_ID": "player_id", "TeamID": "team_id", "EXP": "experience_years"}
    )


def _rosters(current):
    early = json.loads(_retained("early_roster"))
    original = []
    for item in early["per_team"]:
        team, pin = item["team_id"], item["source_sha256"]
        raw = _blob(f"{SNAPSHOT}:{EARLY}/commonteamroster_{team}.json", pin)
        original.append((team, raw, pin))
    yield early["source_revision"], _snapshot(original)
    with ZipFile(io.BytesIO(_retained("required123"))) as archive:
        doc = json.loads(archive.read("sources.json"))
        yield (
            doc["revision"],
            _snapshot(
                (int(Path(r["file"]).stem.split("-")[-1]), archive.read(r["file"]), r["sha256"])
                for r in doc["files"]
                if r["endpoint"] == "commonteamroster"
            ),
        )
    with ZipFile(io.BytesIO(_retained("current281"))) as archive:
        doc = json.loads(archive.read("receipts/auxiliary/roster-qualification.json"))
        yield (
            doc["revision"],
            _snapshot(
                (r["team_id"], archive.read(f"objects/{r['sha256']}.json"), r["sha256"])
                for r in doc["individual_teams"]
            ),
        )
    # Existing current-season context verified these 30 originals. Omit rows
    # projected from the player directory, which has no service-year field.
    yield REVISION, current.loc[current.evidence.eq("season_roster")]


def service_years(snapshots, players, current, *, previous=None):
    """Require exact agreement across snapshots, ignoring team changes for EXP only."""
    rows = []
    teams = set(players.team_id)
    for revision, frame in snapshots:
        _require(
            set(frame.team_id) == teams
            and not frame.duplicated(["team_id", "player_id"]).any()
            and frame.player_id.gt(0).all()
            and frame.player_id.mod(1).eq(0).all(),
            "Missing team or duplicate roster identity",
        )
        rows.append(frame[["team_id", "player_id", "experience_years"]].assign(revision=revision))
    if previous is not None:
        _require(
            previous.season.eq(SEASON).all()
            and previous.player_id.is_unique
            and previous.player_id.isin(players.player_id).all()
            and previous.source_team_id.isin(teams).all()
            and previous.revision.str.fullmatch("[a-f0-9]{40}", na=False).all(),
            "Invalid earlier service evidence",
        )
        # Keep the first verified source for each returning player, even after
        # a trade. The conflict check still includes the latest official EXP.
        source = previous.rename(columns={"source_team_id": "team_id"})
        rows.append(source[["team_id", "player_id", "experience_years", "revision"]])
    ledger = pd.concat(rows, ignore_index=True)
    exp = pd.to_numeric(ledger.experience_years.replace("R", "0"), errors="raise")
    _require((exp.notna() & exp.ge(0) & exp.mod(1).eq(0)).all(), "Invalid service years")
    ledger["experience_years"] = exp.astype(int)
    _require(
        ledger.groupby("player_id").experience_years.nunique().eq(1).all(),
        "Conflicting service years",
    )
    result = ledger.drop_duplicates("player_id", keep="last").set_index("player_id")
    result = result.reindex(sorted(players.player_id.unique()))
    _require(result.experience_years.notna().all(), "Player lacks official service years")
    rookie = current.groupby("player_id").is_rookie
    _require(
        rookie.nunique().eq(1).all()
        and rookie.first().reindex(result.index).eq(result.experience_years.eq(0)).all(),
        "Rookie and official service evidence disagree",
    )
    result = result.rename(columns={"team_id": "source_team_id"}).reset_index()
    return result.assign(season=SEASON)


def _baseline():
    proof = json.loads(_retained("role_qualification"))
    with ZipFile(io.BytesIO(_retained("roles286"))) as archive:
        raw = archive.read("qualified-current-starter-roles.csv")
        _require(
            _sha(raw) == proof["starter_roles_sha256"]
            and _sha(archive.read("inventory.json")) == proof["mirror_inventory_sha256"]
            and proof["qualification"] == "verified_player_starter_roles",
            "Unqualified earlier roles",
        )
    frame = pd.read_csv(io.BytesIO(raw), dtype={"game_id": str}, keep_default_na=False)
    frame["game_id"] = frame.game_id.str.zfill(10)
    _require(
        frame.season.eq(SEASON).all()
        and frame.season_type.eq(KIND).all()
        and set(frame.game_id) == set(proof["verified_game_ids"])
        and frame.role_source.isin([ROLE_SOURCE, SCORER]).all()
        and frame.role_source_trusted.eq(1).all()
        and frame.starter_flag.eq(frame.starter_position_raw.ne("")).all()
        and frame.starter_count_for_team_game.eq(5).all()
        and not frame.duplicated(KEYS).any(),
        "Invalid earlier starter identities",
    )
    return {
        (r.game_id, r.team_id, r.player_id): (r.starter_position_raw, r.role_source)
        for r in frame.itertuples()
    }


def _alternative():
    """Only the whole-game Traditional field. No inferred period roles or source clocks."""
    with ZipFile(io.BytesIO(_retained("alternate"))) as archive:
        for name in archive.namelist():
            if re.fullmatch(r"00226[0-9]{5}\.json\.gz", name):
                yield name[:10], json.loads(gzip.decompress(archive.read(name)))["boxscore"]


def _traditional(doc, rows):
    return _verified_roles(doc, rows, None)


def _verified_roles(doc, rows, review):
    box = doc["boxScoreTraditional"]
    gid = rows.game_id.iat[0]
    _require(box["gameId"] == gid, "Wrong Traditional game")
    neutral = review.neutral.get(gid) if review else None
    if neutral:
        _require(
            neutral == [box["homeTeamId"], box["awayTeamId"]]
            and rows.is_home.eq(0).all()
            and rows.is_away.eq(0).all(),
            "Wrong neutral designation",
        )
    same_game = rows.set_index("player_id")
    roles = {}
    for side, is_home in (("homeTeam", 1), ("awayTeam", 0)):
        team = box[side]
        expected = rows.loc[
            rows.team_id.eq(team["teamId"]) if neutral else rows.is_home.eq(is_home)
        ]
        _require(
            not expected.empty
            and team["teamId"] == box[side + "Id"]
            and expected.team_id.eq(team["teamId"]).all()
            and expected.team_abbr.eq(team["teamTricode"]).all()
            and team["statistics"]["points"] == expected.pts.sum(),
            "Wrong Traditional side or score",
        )
        for person in team["players"]:
            stats, position, pid = person["statistics"], person["position"], person["personId"]
            if not stats["minutes"]:
                _require(not position and pid not in same_game.index, "Missing played clock")
                continue
            revised = review.revisions.get((gid, team["teamId"], pid, "PTS")) if review else None
            _require(
                pid not in roles
                and pid in same_game.index
                and same_game.at[pid, "team_id"] == team["teamId"]
                and (
                    same_game.at[pid, "pts"] == stats["points"]
                    or (
                        revised
                        and revised["box"] == stats["points"]
                        and revised["log"] == same_game.at[pid, "pts"]
                    )
                )
                and position in ("", "C", "F", "G"),
                "Contradictory Traditional player or position",
            )
            roles[pid] = (position, ROLE_SOURCE)
    _require(set(roles) == set(same_game.index), "Incomplete Traditional game")
    return roles


def _scorer(rows):
    """Use explicit scorer POS where the approved turnover book is already retained."""
    path = BOOKS / "player-turnover-corrections.json"
    _require(digest(path) == CORRECTIONS, "Unrecognized scorer ledger")
    ledger = json.loads(path.read_bytes())
    (entry,) = [r for r in ledger["player_turnovers"] if r["game_id"] == rows.game_id.iat[0]]
    path = BOOKS / ledger["original_zip"]
    _require(digest(path) == ledger["original_sha256"], "Changed scorer books")
    with ZipFile(path) as archive:
        pdf = archive.read(entry["pdf_member"])
    _require(_sha(pdf) == entry["pdf_sha256"], "Changed scorer PDF")
    page = PdfReader(io.BytesIO(pdf)).pages[0].extract_text(extraction_mode="layout")
    labels, sections, _ = _parse_sections(page, rows.game_date.iat[0])
    result = {}
    for home, (label, lines) in enumerate(zip(labels, sections, strict=True)):
        side = rows[rows.is_home.eq(home)]
        _require(
            side.team_name.str.casefold().eq(label.casefold()).all()
            and side.pts.sum() == _score(lines),
            "Scorer side or score mismatch",
        )
        for line in lines:
            if match := PLAYED.match(line):
                (player,) = side[side.player_name.map(_name).eq(_name(match[1]))].itertuples()
                minutes, seconds = map(int, match[2].split(":"))
                _require(
                    player.player_id not in result
                    and int(line.split()[-1]) == player.pts
                    and abs(minutes * 60 + seconds - player.minutes * 60) <= 1,
                    "Scorer player mismatch",
                )
                result[player.player_id] = (line[match.end(1) : match.start(2)].strip(), SCORER)
    _require(set(result) == set(rows.player_id), "Incomplete scorer player list")
    return result


def _captures(ids, destination, *, collect):
    _require(len(ids) == 53, "Unexpected scope for the traditional box supplement")
    if collect:
        destination.mkdir()
    originals = {}
    for gid in sorted(ids):
        _require(re.fullmatch("00226[0-9]{5}", gid), "Invalid NBA game ID")
        path = destination / f"{gid}.json"
        if collect:
            if originals:
                time.sleep(0.7)
            fetch_capture(
                f"nba_stats/json/boxscoretraditionalv3/2027/{gid}.json",
                path,
                REVISION,
                direct_200=True,
                max_body_bytes=40_000,
            )
        _require(not path.is_symlink() and 0 < path.stat().st_size <= 40_000, "Bad role capture")
        originals[gid] = path.read_bytes()
    pins = {gid: _sha(raw) for gid, raw in originals.items()}
    _require(
        _sha(json.dumps(pins, sort_keys=True).encode()) == CAPTURE_PIN,
        "Traditional role sources differ from checked captures",
    )
    return originals


def _validate_roles(players, roles):
    _require(not players.duplicated(["game_id", "player_id"]).any(), "Duplicate appearance")
    keys = list(players[KEYS].itertuples(index=False, name=None))
    _require(set(keys) == set(roles), "Incomplete or extra starter identities")
    result = players[[*KEYS, "season", "season_type", "team_abbr", "player_name"]].copy()
    result["starter_position_raw"], result["role_source"] = zip(*(roles[key] for key in keys))
    _require(
        result.starter_position_raw.isin(["", "F", "G", "C"]).all()
        and result.role_source.isin([ROLE_SOURCE, SCORER]).all(),
        "Invalid POS or untrusted source",
    )
    result["starter_flag"] = result.starter_position_raw.ne("").astype(int)
    validated = add_trust_validation(result)
    _require(
        validated.role_source_trusted.eq(1).all()
        and validated.groupby("game_id").team_id.nunique().eq(2).all(),
        "Each team must have exactly five starters",
    )
    return validated.sort_values(KEYS)


def _renew_roles(parent, players, read, revision, *, changed_boxes=frozenset(), review=None):
    """Reconcile complete appearances and fetch only new or corrected game boxes."""
    from tools.daily_data_trial import ADDITIVE

    prior = pd.read_csv(parent / BOXES, dtype={"game_id": str})
    original = pd.read_csv(parent / ROLES, dtype={"game_id": str}, keep_default_na=False)
    roles = {
        (r.game_id, r.team_id, r.player_id): (r.starter_position_raw, r.role_source)
        for r in original.itertuples()
    }
    _require(
        _validate_roles(prior, roles).reset_index(drop=True).equals(original),
        "Prior starter rows differ from verified appearances",
    )
    old = prior.set_index(KEYS).sort_index()
    current = players.loc[players.game_id.isin(prior.game_id)].set_index(KEYS).sort_index()
    side = ["game_date", "team_abbr", "is_home", "opponent_team_id"]
    _require(
        old[side].equals(current[side])
        and players.season.eq(SEASON).all()
        and players.season_type.eq(KIND).all()
        and players.game_id.str.fullmatch("00226[0-9]{5}", na=False).all()
        and not players.duplicated(["game_id", "player_id"]).any(),
        "Changed or invalid game, side or player identity",
    )
    fields = [field.lower() for field in ADDITIVE]
    changed = old[fields].compare(current[fields]).index.get_level_values("game_id")
    # Traditional POS can be corrected independently of the scoring lines.
    recheck = set(changed_boxes)
    _require(
        recheck <= set(prior.game_id) and len(recheck) == len(changed_boxes),
        "Changed Traditional source outside the prior game population",
    )
    required = (set(players.game_id) - set(prior.game_id)) | set(changed) | recheck
    sources = {}
    for gid in sorted(required):
        game = players[players.game_id.eq(gid)]
        raw = read(f"boxscoretraditionalv3/2027/{gid}.json")
        _require(0 < len(raw) <= 100_000, "Invalid daily Traditional source size")
        try:
            confirmed = _verified_roles(json.loads(raw), game, review)
        except ValueError:
            if review is None:
                raise
            from tools.daily_data_trial import GameRecoveryError

            raise GameRecoveryError(gid, "identity") from None
        for key in game[KEYS].itertuples(index=False, name=None):
            role = confirmed[key[2]]
            _require(roles.setdefault(key, role)[0] == role[0], "Conflicting starting positions")
        origin = review.historical_boxes.get(gid, revision) if review else revision
        sources[gid] = dict(revision=origin, sha256=_sha(raw))
    return _validate_roles(players, roles), sources


def renew_daily(
    stage: Path,
    parent: Path,
    read,
    revision: str,
    *,
    changed_boxes=frozenset(),
    review=None,
    previous_service=None,
) -> dict:
    """Rebind the existing proof only after renewing the full staged season context.

    The caller authenticates the predecessor manifest and retains the day's
    originals independently. changed_boxes names previously played games with
    changed Traditional blobs. Keep each reassessed game's revision and digest.
    """
    proof = json.loads((parent / SOURCES).read_bytes())
    _require(
        re.fullmatch("[a-f0-9]{40}", revision)
        and proof["schema_version"] == 1
        and proof["season"] == SEASON
        and proof["season_type"] == KIND
        and proof["repository"] == MIRROR
        and proof["dependencies"] == {p: digest(parent / p) for p in DEPENDENCIES}
        and all(
            not (stage / p).is_symlink()
            and (stage / p).stat().st_nlink == 1
            and not (stage / p).samefile(parent / p)
            and digest(stage / p) == digest(parent / p)
            for p in (SERVICE, ROLES, ROLE_SOURCES, SOURCES)
        ),
        "Expected a separate copy of the verified roster predecessor",
    )
    receipt = json.loads((stage / RECEIPT).read_bytes())
    bound = _validate_receipt(receipt, SEASON, KIND)
    _require(
        receipt["through"] >= proof["through"]
        and all(
            bound.get(p.removeprefix(SLICE + "/")) == digest(stage / p) for p in (BOXES, ROSTER)
        ),
        "Daily roles require current qualified player boxes and rosters",
    )
    players = pd.read_csv(stage / BOXES, dtype={"game_id": str})
    current = pd.read_csv(stage / ROSTER)
    listed = current.loc[current.evidence.eq("season_roster")]
    service = service_years(
        [(revision, listed)],
        players,
        current,
        previous=pd.read_csv(parent / SERVICE) if previous_service is None else previous_service,
    )
    roles, sources = _renew_roles(
        parent, players, read, revision, changed_boxes=changed_boxes, review=review
    )
    counts = dict(
        players=len(service),
        roles=len(roles),
        starts=int(roles.starter_flag.sum()),
        games=players.game_id.nunique(),
        rookies=int(service.experience_years.eq(0).sum()),
    )
    if digest(stage / RECEIPT) != proof["dependencies"][RECEIPT]:
        (stage / SERVICE).write_bytes(service.to_csv(index=False).encode())
        (stage / ROLES).write_bytes(roles.to_csv(index=False).encode())
        proof.update(
            **counts,
            through=receipt["through"],
            dependencies={p: digest(stage / p) for p in DEPENDENCIES},
            revision=revision,
            original_capture_revision=proof.get("original_capture_revision", proof["revision"]),
            roster_rows={**proof["roster_rows"], revision: len(listed)},
            daily_boxes={**proof.get("daily_boxes", {}), **sources},
            previous_proof_sha256=digest(parent / SOURCES),
        )
        (stage / SOURCES).write_bytes(json.dumps(proof, sort_keys=True, indent=2).encode())
    return dict(**counts, traditional_boxes=len(sources))


def stage_inputs(stage, captures, *, collect=False):
    _require(digest(stage / RECEIPT) == RECEIPT_SHA256, "The exact qualified receipt is required")
    players = pd.read_csv(stage / BOXES, dtype={"game_id": str})
    current = pd.read_csv(stage / ROSTER)
    snapshots = list(_rosters(current))
    service = service_years(snapshots, players, current)
    _require(
        len(service) == 492 and service.experience_years.eq(0).sum() == 63,
        "Unexpected season population",
    )
    games = dict(tuple(players.groupby("game_id")))
    roles = _baseline()

    def add(gid, observations):
        for row in games[gid].itertuples():
            role = observations[row.player_id]
            key = (gid, row.team_id, row.player_id)
            _require(roles.setdefault(key, role)[0] == role[0], "Contradictory starting positions")

    for gid, doc in _alternative():
        add(gid, _traditional(doc, games[gid]))
    held = stage / SLICE / "raw/player_game_availability_sources" / (HELD_BOX + ".json")
    _require(digest(held) == HELD_BOX, "Unrecognized held box")
    add("0022600328", _traditional(json.loads(held.read_bytes()), games["0022600328"]))
    add("0022600330", _scorer(games["0022600330"]))
    extra = _captures(set(games) - {key[0] for key in roles}, captures, collect=collect)
    for gid, raw in extra.items():
        add(gid, _traditional(json.loads(raw), games[gid]))
    validated = _validate_roles(players, roles)
    _require(
        len(validated) == 7844 and validated.starter_flag.sum() == 3550, "Unexpected role coverage"
    )
    write(stage, SERVICE, service.to_csv(index=False).encode())
    write(stage, ROLES, validated.to_csv(index=False).encode())
    write(stage, ROLE_SOURCES, b"[" + b",\n".join(extra.values()) + b"]")
    proof = dict(
        schema_version=1,
        season=SEASON,
        season_type=KIND,
        through=json.loads((stage / RECEIPT).read_bytes())["through"],
        dependencies={p: digest(stage / p) for p in DEPENDENCIES},
        players=len(service),
        roles=len(validated),
        starts=int(validated.starter_flag.sum()),
        games=len(games),
        rookies=int(service.experience_years.eq(0).sum()),
        roster_rows={rev: len(frame) for rev, frame in snapshots},
        repository=MIRROR,
        revision=REVISION,
        original_capture_pin=CAPTURE_PIN,
        attribution=(
            "NBA Stats via SportsDataverse (CC BY 4.0), basketball-data.billmill.org "
            "and NBA scorer reports"
        ),
        retained_git=ARCHIVES,
        early_revision=SNAPSHOT,
        held_box=HELD_BOX,
        scope="CommonTeamRoster EXP by season and person. Starting position from whole-game boxes.",
        conflicts=[
            "0022601218 Traditional predates the assist correction. Preserve the player logs.",
            "0022601219 Traditional differs from player logs by five minutes for NOP players "
            "1630530, 1642274, 1630570 and 1630224. Preserve the player logs.",
        ],
    )
    write(stage, SOURCES, json.dumps(proof, sort_keys=True, indent=2).encode())
    return proof


def qualify(base: Path, manifest_sha256: str, work: Path, captures: Path | None = None) -> dict:
    _require(manifest_sha256 == BASE_SHA256, "Pinned turnover predecessor required")
    return qualify_layer(
        base,
        manifest_sha256,
        work,
        "roster",
        lambda stage: stage_inputs(stage, captures or work / "captures", collect=captures is None),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "work", "captures"):
        parser.add_argument("--" + option, type=Path, required=option != "captures")
    parser.add_argument("--manifest-sha256", required=True)
    print(json.dumps(qualify(**vars(parser.parse_args()))["candidate"], indent=2))
