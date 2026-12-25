"""Identify grouping dimensions and count units separately from game filters."""

import re
from dataclasses import dataclass

from nbatools.data.basketball import CALENDAR, QUALITY
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.measures import STAT

_DIMENSION = (
    r"(?:venue|location|player|team|opponent|outcome|month|season|decade|game|"
    r"round|series|conference|division|role|position|arena|day_of_week|day_type|calendar_month|calendar_day|"
    r"cup_stage|all_star|previous_result|previous_venue)"
)
_SPLIT = re.compile(rf"\b(?:(?:splits?|grouped) )?by ({_DIMENSION}(?: and {_DIMENSION})*)\b")
_PERIOD_RANK = re.compile(
    r"\b(?:in|for) (?:a|1) (?:single )?(season|month)\b|"
    r"\b((?:(?:top|bottom)(?: \d+)?|highest|lowest|best|worst|most|fewest)"
    rf"(?: (?:(?:total|average) )?{STAT}(?: per game)?)?) (season|month)s?\b"
)
_UNITS = {
    "players": "distinct_players",
    "nba games": "distinct_games",
    "team games": "team_games",
    "performances": "count",
}


@dataclass
class View:
    dimensions: list[str]
    rank_period: str | None
    count: str | None = None

    @property
    def historical(self):
        return bool({"season", "decade"}.intersection(self.dimensions))

    def grouping(self, primary: str, overall: bool):
        dimensions = self.dimensions
        if not overall:
            dimensions = [primary, *(v for v in dimensions if v != primary)]
        if not dimensions:
            return "all"
        if dimensions == ["player", "venue"]:
            return "player_venue"
        return dimensions[0] if len(dimensions) == 1 and not overall else tuple(dimensions)


_GAME_STATS = {
    *CALENDAR,
    *QUALITY,
    "margin",
    "abs_margin",
    "final_margin",
    "final_abs_margin",
    "combined_pts",
    "opp_pts",
    "series_game",
}


def _game_only(condition):
    if "op" in condition:
        return all(_game_only(child) for child in condition["conditions"])
    return (
        "stat" not in condition
        or condition.get("owner") in {"team", "opponent"}
        or condition["stat"] in _GAME_STATS
    )


def count_games(text, unit, scope, conditions, *, player_population: bool):
    """Count NBA games once without inventing a dependence on player appearances."""
    players = player_population or scope.players or re.search(r"\bplayers?\b", text)
    game_level = all(_game_only(condition) for condition in conditions)
    question = re.search(r"\bhow many (?:nba )?games\b", text)
    if question and not (scope.players or scope.teams or scope.overall):
        if re.search(r"\b(?:he|his)\b", text):
            raise Clarification("Whose games should be counted?")
        if not (players or game_level or scope.team):
            raise Clarification("Count NBA games, team games or player performances?")
        text = text[: question.start()] + " " + text[question.end() :]
        unit = "distinct_games"
    if unit in {"distinct_games", "team_games"} and game_level and not players:
        scope.team = True
    return text, unit


def extract_view(text: str):
    periods = {m[1] or m[3] for m in _PERIOD_RANK.finditer(text)}
    if len(periods) > 1:
        raise Clarification("Rank individual months or whole seasons?")
    view = View(list(periods), next(iter(periods), None))
    text = _PERIOD_RANK.sub(lambda m: m[2] or " ", text)
    text = re.sub(
        r"\b(?:home (?:and |vs |versus |/ )?(?:away|road)|(?:away|road) (?:and|vs|versus|/) home)"
        r"(?: splits?)?\b",
        "by venue",
        text,
    )
    text = re.sub(r"\b(?:wins (?:vs|versus)|in wins and) losses(?: splits?)?\b", "by outcome", text)

    def by(match):
        view.dimensions.extend(
            match[1].replace("location", "venue").replace("day_of_week", "weekday").split(" and ")
        )
        return " "

    text = _SPLIT.sub(by, text)
    if len(set(view.dimensions)) != len(view.dimensions):
        raise Clarification("Give each grouping dimension once.")

    def count(match):
        if view.count:
            raise Clarification("Choose one counting unit.")
        view.count = _UNITS[match[1]]
        return " players " if match[1] == "players" else " "

    text = re.sub(
        r"\b(how many|count) (?:distinct|different|unique) games\b", r"\1 nba games", text
    )
    if re.search(r"\b(?:how many|count) (?:nba )?games\b", text):
        text = re.sub(r"\bat least 1 player\b", "a player", text)
    text = re.sub(
        r"\b(?:how many|count) (?:distinct |different |unique )?(" + "|".join(_UNITS) + r")\b",
        count,
        text,
    )
    return " ".join(text.split()), view
