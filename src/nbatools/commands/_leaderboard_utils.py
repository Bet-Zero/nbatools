"""Leaderboard stat alias tables and phrase-detection helpers."""

from __future__ import annotations

import re

from nbatools.commands._constants import STAT_ALIASES

# Player leaderboard aliases: extends STAT_ALIASES with leaderboard-only entries.
_LEADERBOARD_ONLY: dict[str, str] = {
    # Named shooting rates, independent of attempt-count eligibility.
    "three point shooting percentage": "fg3_pct",
    "three-point shooting percentage": "fg3_pct",
    "three-point accuracy": "fg3_pct",
    "three point accuracy": "fg3_pct",
    "free throw accuracy": "ft_pct",
    "free-throw accuracy": "ft_pct",
    "free throw percentages": "ft_pct",
    "free-throw percentages": "ft_pct",
    "three point percentages": "fg3_pct",
    "three-point percentages": "fg3_pct",
    # Per-game forms
    "assists per game": "ast",
    "rebounds per game": "reb",
    "points per game": "pts",
    "steals per game": "stl",
    "blocks per game": "blk",
    "turnovers per game": "tov",
    # Milestone-game counts
    "30-point games": "games_30p",
    "30 point games": "games_30p",
    "40-point games": "games_40p",
    "40 point games": "games_40p",
    "20-point games": "games_20p",
    "20 point games": "games_20p",
    "10-assist games": "games_10a",
    "10 assist games": "games_10a",
    "10-rebound games": "games_10r",
    "10 rebound games": "games_10r",
    # Appearance counts
    "games played": "games_played",
    "played the most games": "games_played",
    "played in the most games": "games_played",
    "played the fewest games": "games_played",
    # Noun-agent forms
    "scorer": "pts",
    "scorers": "pts",
    "rebounder": "reb",
    "rebounders": "reb",
    "playmaker": "ast",
    "playmakers": "ast",
    "rim protector": "blk",
    "rim protectors": "blk",
    "shot blockers": "blk",
    "shot blocker": "blk",
    "shot-blockers": "blk",
    "shot-blocker": "blk",
    "offensive rebounder": "oreb",
    "offensive rebounders": "oreb",
    # "best three point shooters": the shooting percentage, not points. A bare
    # "best shooters" stays unread (3P%, FG% or TS% are all fair readings).
    "three point shooters": "fg3_pct",
    "three-point shooters": "fg3_pct",
    "3 point shooters": "fg3_pct",
    "3-point shooters": "fg3_pct",
    "3pt shooters": "fg3_pct",
    "3 pt shooters": "fg3_pct",
    "three point shooter": "fg3_pct",
    "3 point shooter": "fg3_pct",
    "3pt shooter": "fg3_pct",
    "shooters from three": "fg3_pct",
    "shooters from 3": "fg3_pct",
    "free throw shooters": "ft_pct",
    "free-throw shooters": "ft_pct",
    "free throw shooter": "ft_pct",
    "ft shooters": "ft_pct",
    "foul shooters": "ft_pct",
    # Skill-description forms
    "hottest from three": "fg3_pct",
    "hottest from 3": "fg3_pct",
    "hot from three": "fg3_pct",
    "hot from 3": "fg3_pct",
    "best from three": "fg3_pct",
    "best from 3": "fg3_pct",
    "best shooting": "fg_pct",
    "shoot the best": "fg_pct",
    "shooting best from three": "fg3_pct",
    "shooting the best from three": "fg3_pct",
    "most efficient": "ts_pct",
    "efficient": "ts_pct",
    # Per-game abbreviations
    "apg": "ast",
    "rpg": "reb",
    "ppg": "pts",
    "spg": "stl",
    "bpg": "blk",
    # Space-separated pct forms not in base dict
    "ts pct": "ts_pct",
    "efg pct": "efg_pct",
    "usg pct": "usg_pct",
    "ast pct": "ast_pct",
    "reb pct": "reb_pct",
    "tov pct": "tov_pct",
}

LEADERBOARD_STAT_ALIASES: dict[str, str] = {**STAT_ALIASES, **_LEADERBOARD_ONLY}

TEAM_LEADERBOARD_STAT_ALIASES: dict[str, str] = {
    # Team three-point shooting phrasing must rank by 3P%, not points.
    # Generic "3 point percentage" stays player-flavored (season_leaders).
    "3pt shooting": "fg3_pct",
    "3 point shooting": "fg3_pct",
    "three point shooting": "fg3_pct",
    "three-point shooting": "fg3_pct",
    "best offensive teams": "off_rating",
    "offensive teams": "off_rating",
    "best offense": "off_rating",
    "offensive rating": "off_rating",
    "off rating": "off_rating",
    "off_rating": "off_rating",
    "worst offensive teams": "off_rating",
    # "best defensive team this year": one team, the same board.
    "best offensive team": "off_rating",
    "worst offensive team": "off_rating",
    "worst offense": "off_rating",
    "best defensive teams": "def_rating",
    "defensive teams": "def_rating",
    "best defense": "def_rating",
    "defensive rating": "def_rating",
    "def rating": "def_rating",
    "def_rating": "def_rating",
    "worst defensive teams": "def_rating",
    "best defensive team": "def_rating",
    "worst defensive team": "def_rating",
    "worst defense": "def_rating",
    "fewest points allowed per game": "opponent_pts_per_game",
    "fewest points allowed": "opponent_pts_per_game",
    "least points allowed per game": "opponent_pts_per_game",
    "least points allowed": "opponent_pts_per_game",
    "allow the fewest points per game": "opponent_pts_per_game",
    "allow the fewest points": "opponent_pts_per_game",
    "allow the most points per game": "opponent_pts_per_game",
    "allow the most points": "opponent_pts_per_game",
    "allows the fewest points per game": "opponent_pts_per_game",
    "allows the fewest points": "opponent_pts_per_game",
    "allows the most points per game": "opponent_pts_per_game",
    "allows the most points": "opponent_pts_per_game",
    "allowing the fewest points per game": "opponent_pts_per_game",
    "allowing the fewest points": "opponent_pts_per_game",
    "allowing the most points per game": "opponent_pts_per_game",
    "allowing the most points": "opponent_pts_per_game",
    "allowed the most points per game": "opponent_pts_per_game",
    "allowed the most points": "opponent_pts_per_game",
    "allowed the fewest points per game": "opponent_pts_per_game",
    "allowed the fewest points": "opponent_pts_per_game",
    "gave up the fewest points per game": "opponent_pts_per_game",
    "gave up the fewest points": "opponent_pts_per_game",
    "gave up fewest points per game": "opponent_pts_per_game",
    "gave up fewest points": "opponent_pts_per_game",
    "gave up the most points per game": "opponent_pts_per_game",
    "gave up the most points": "opponent_pts_per_game",
    "gave up most points per game": "opponent_pts_per_game",
    "gave up most points": "opponent_pts_per_game",
    "giving up the fewest points per game": "opponent_pts_per_game",
    "giving up the fewest points": "opponent_pts_per_game",
    "giving up fewest points per game": "opponent_pts_per_game",
    "giving up fewest points": "opponent_pts_per_game",
    "giving up the most points per game": "opponent_pts_per_game",
    "giving up the most points": "opponent_pts_per_game",
    "giving up most points per game": "opponent_pts_per_game",
    "giving up most points": "opponent_pts_per_game",
    "most points allowed per game": "opponent_pts_per_game",
    "most points allowed": "opponent_pts_per_game",
    "points allowed per game": "opponent_pts_per_game",
    "points allowed": "opponent_pts_per_game",
    "opponent ppg": "opponent_pts_per_game",
    "opponent points per game": "opponent_pts_per_game",
    "opponent points allowed per game": "opponent_pts_per_game",
    "opponent points allowed": "opponent_pts_per_game",
    "opponent points": "opponent_pts_per_game",
    "opp ppg": "opponent_pts_per_game",
    "opp pts per game": "opponent_pts_per_game",
    "opp pts": "opponent_pts_per_game",
    "teams with most threes": "fg3m",
    "most threes per game teams": "fg3m",
    "most threes per game": "fg3m",
    "best team 3 point percentage": "fg3_pct",
    "best team 3-point percentage": "fg3_pct",
    "best team three point percentage": "fg3_pct",
    "best team three-point percentage": "fg3_pct",
    "team 3 point percentage": "fg3_pct",
    "team 3-point percentage": "fg3_pct",
    "team 3pt%": "fg3_pct",
    "team fg%": "fg_pct",
    "best team fg%": "fg_pct",
    "team field goal percentage": "fg_pct",
    "best team field goal percentage": "fg_pct",
    "team ft%": "ft_pct",
    "best team ft%": "ft_pct",
    "team free throw percentage": "ft_pct",
    "best team free throw percentage": "ft_pct",
    "teams with best efg%": "efg_pct",
    "teams with best efg pct": "efg_pct",
    "best team efg%": "efg_pct",
    "best efg% teams": "efg_pct",
    "teams with best ts%": "ts_pct",
    "teams with best ts pct": "ts_pct",
    "best team ts%": "ts_pct",
    "best ts% teams": "ts_pct",
    "best net rating teams": "net_rating",
    "best net rating": "net_rating",
    "net rating": "net_rating",
    "net_rating": "net_rating",
    "worst net rating teams": "net_rating",
    "fastest teams": "pace",
    "fastest pace teams": "pace",
    "highest pace teams": "pace",
    "slowest teams": "pace",
    "slowest pace teams": "pace",
    "lowest pace teams": "pace",
    "pace": "pace",
    "most steals teams": "stl",
    "team steals": "stl",
    "most blocks teams": "blk",
    "team blocks": "blk",
    "most turnovers teams": "tov",
    "team turnovers": "tov",
    "lowest turnover teams": "tov",
    "fewest turnovers teams": "tov",
    "fewest turnover teams": "tov",
    "best plus minus teams": "plus_minus",
    "best plus/minus teams": "plus_minus",
    "team plus minus": "plus_minus",
    "most wins": "wins",
    "most wins teams": "wins",
    "teams with most wins": "wins",
    "best record teams": "win_pct",
    "best record": "win_pct",
    "best records": "win_pct",
    "best records teams": "win_pct",
    "best winning percentage": "win_pct",
    "best win pct": "win_pct",
    "highest winning percentage": "win_pct",
    "most losses": "losses",
    "most losses teams": "losses",
    "teams with most losses": "losses",
    "fewest losses": "losses",
    "fewest losses teams": "losses",
    "best scoring teams": "pts",
    "highest scoring teams": "pts",
    "most points per game teams": "pts",
    "most rebounds teams": "reb",
    "most assists teams": "ast",
    "best road record": "win_pct",
    "road record": "win_pct",
    "best home record": "win_pct",
    "home record": "win_pct",
}


def _matches_loose_phrase(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


def _detect_leaderboard_stat(text: str, aliases: dict[str, str]) -> str | None:
    # The season-type qualifier ("playoff(s)"/"postseason") is captured
    # separately upstream; strip it as a fallback so it does not break
    # contiguous stat-phrase matching ("best playoff offense" -> "best
    # offense").
    variants = [text]
    stripped = re.sub(r"\b(?:playoffs?|postseason)\b", " ", text)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    if stripped and stripped != text:
        variants.append(stripped)

    for variant in variants:
        for key in sorted(aliases.keys(), key=len, reverse=True):
            if _matches_loose_phrase(variant, key):
                return aliases[key]
    return None


# A games-played minimum ("minimum 50 games played") qualifies the ranking;
# it must not read as a request to rank by games played.
MIN_GAMES_PATTERNS = (
    r"\b(?:at\s+least|min(?:imum)?\.?(?:\s+of)?|requiring|with)\s+(\d+)\+?\s+(?:games?(?:\s+played)?|appearances?)\b",
    r"\b(\d+)(?:\s+or\s+more|\+)\s*(?:games?(?:\s+played)?|appearances?)\b",
)
_MIN_GAMES_QUALIFIER = re.compile("|".join(MIN_GAMES_PATTERNS))


def text_without_min_games(text: str) -> str:
    """Exclude eligibility spans from metric detection, preserving offsets."""
    return _MIN_GAMES_QUALIFIER.sub(lambda match: " " * len(match.group()), text)


def detect_player_leaderboard_stat(text: str) -> str | None:
    return _detect_leaderboard_stat(_MIN_GAMES_QUALIFIER.sub(" ", text), LEADERBOARD_STAT_ALIASES)


def detect_team_leaderboard_stat(text: str) -> str | None:
    return _detect_leaderboard_stat(
        _MIN_GAMES_QUALIFIER.sub(" ", text), TEAM_LEADERBOARD_STAT_ALIASES
    )


def wants_ascending_leaderboard(text: str) -> bool:
    """Detect if the leaderboard should sort ascending (lowest/fewest/least/bottom).

    The ``(?<!at )`` guard keeps the "least" inside a qualifier like "at least
    50 games" from flipping the sort: that phrase sets a minimum, it does not
    ask for the bottom of the board.
    """
    return bool(re.search(r"\blowest\b|\bfewest\b|(?<!at )\bleast\b|\bworst\b|\bbottom\b", text))
