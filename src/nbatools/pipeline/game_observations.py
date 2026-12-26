"""Qualify optional NBA game evidence. No acquisition, storage or Search requests here."""

import hashlib
import json
import re
from collections import Counter
from datetime import date
from itertools import accumulate

from nbatools.data.arenas import BY_SOURCE_NAME
from nbatools.data.game_evidence import Observation, check_leads

SIDES = ("homeTeam", "awayTeam")
INVALID = (
    KeyError,
    TypeError,
    ValueError,
    AttributeError,
    IndexError,
    OverflowError,
    RecursionError,
)


# Known contemporary building, city and (where matched to an NBA V3
# summary) arena ID. A rights change or a city alone is not an identity.
# Pinned sources and the review procedure are in docs/data.md.
RECENT_SITES = {
    "Accor Arena": ("Paris", None),
    "American Airlines Center": ("Dallas", 193),
    "Ball Arena": ("Denver", 1000046),
    "Barclays Center": ("Brooklyn", 461),
    "Capital One Arena": ("Washington", 77),
    "Chase Center": ("San Francisco", 1000011),
    "Crypto.com Arena": ("Los Angeles", 1000069),
    "Delta Center": ("Salt Lake City", 1000106),
    "FedExForum": ("Memphis", 242),
    "Fiserv Forum": ("Milwaukee", 642),
    "Frost Bank Center": ("San Antonio", 1000118),
    "Gainbridge Fieldhouse": ("Indianapolis", 1000063),
    "Golden 1 Center": ("Sacramento", 609),
    "Intuit Dome": ("Inglewood", 1000137),
    "Kaseya Center": ("Miami", 1000100),
    "Kia Center": ("Orlando", 1000125),
    "Little Caesars Arena": ("Detroit", 624),
    "Madison Square Garden": ("New York", 30),
    "Mexico City Arena": ("Mexico City", 1000121),
    "Moda Center": ("Portland", 51),
    "Moody Center": ("Austin", 1000080),
    "Mortgage Matchup Center": ("Phoenix", 1000159),
    "Paycom Center": ("Oklahoma City", 1000052),
    "Rocket Arena": ("Cleveland", 1000144),
    "Scotiabank Arena": ("Toronto", 643),
    "Smoothie King Center": ("New Orleans", 160),
    "Spectrum Center": ("Charlotte", 9),
    "State Farm Arena": ("Atlanta", 650),
    "T-Mobile Arena": ("Las Vegas", None),
    "TD Garden": ("Boston", 17),
    "Target Center": ("Minneapolis", 61),
    "The O2 Arena": ("London", None),
    "Toyota Center": ("Houston", 215),
    "Uber Arena": ("Berlin", None),
    "United Center": ("Chicago", 66),
    "Xfinity Mobile Arena": ("Philadelphia", 1000152),
}


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Ambiguous source field")
    return result


def document(raw):
    return json.loads(raw, object_pairs_hook=_unique)


def _integer(value):
    if type(value) not in (int, float) or int(value) != value or value < 0:
        raise ValueError("Invalid count")
    return int(value)


def break_dates(games, finals, season):
    """A completed showcase *and* regular finals on both sides, never a gap alone."""
    try:
        (event,) = [
            date.fromisoformat(g["gameDateEst"][:10])
            for g in games
            if re.fullmatch("003" + season[2:4] + r"\d{5}", g["gameId"])
            and (
                g["gameLabel"] == "All-Star Championship"
                or (g["gameLabel"] == "All-Star Game" and g["gameId"].endswith("00001"))
            )
            and g["gameStatus"] == 3
            and g.get("postponedStatus") == "N"
            and re.fullmatch(r"Final(?:/OT[0-9]*)?", g["gameStatusText"])
            and min(_integer(g[side]["score"]) for side in SIDES) > 0
            and g["homeTeam"]["score"] != g["awayTeam"]["score"]
        ]
        days = {g.day for g in finals.values()}
        if event in days:
            return None
        return max(d for d in days if d < event), event, min(d for d in days if d > event)
    except INVALID:
        return None


def _stage(game):
    label = game.get("gameLabel")
    sub = game.get("gameSubLabel")
    if not isinstance(label, str) or not isinstance(sub, str):
        return None
    if not re.search(r"\b(?:cup|in.season tournament)\b", label, re.I):
        return "non_cup" if not sub else None
    if not label.endswith("NBA Cup"):
        return None
    if re.fullmatch(r"(East|West) Group [ABC]", sub):
        return "group"
    if re.fullmatch(r"(?:(East|West) )?(Quarterfinal|Semifinal)", sub):
        return sub.split()[-1].lower()
    return None


def cup_stages(games, finals):
    """Do not infer non-Cup games from missing labels or an unknown tournament format."""
    active = [g for g in games if g["gameId"].startswith("002")]
    tagged = {g["gameId"]: _stage(g) for g in active}
    if len(tagged) != len(active) or None in tagged.values():
        return {}
    counts = Counter(g["gameSubLabel"] for g in active if tagged[g["gameId"]] != "non_cup")
    for side in ("East", "West"):
        if any(counts[f"{side} Group {letter}"] != 10 for letter in "ABC"):
            return {}
        if counts[f"{side} Quarterfinal"] > 2 or counts[f"{side} Semifinal"] > 1:
            return {}
    # Early schedules use unassigned knockout slots without a conference.
    if (
        list(tagged.values()).count("quarterfinal") != 4
        or list(tagged.values()).count("semifinal") != 2
    ):
        return {}
    return {gid: tagged[gid] for gid in finals}


def site_key(name, city):
    if not isinstance(name, str) or not isinstance(city, str) or not name or not city:
        return None
    # Aliases can change between feed versions without a change of building.
    building = BY_SOURCE_NAME.get(name.casefold(), name)
    return hashlib.sha256(f"{building.casefold()}\0{city.casefold()}".encode()).hexdigest()


def _identity(box, gid, final):
    if (
        box["gameId"] != gid
        or box["gameStatus"] != 3
        or box["gameClock"] != "PT00M00.00S"
        or date.fromisoformat(box["gameEt"][:10]) != final.day
        or box["gameCode"]
        != f"{final.day:%Y%m%d}/{box['awayTeam']['teamTricode']}{box['homeTeam']['teamTricode']}"
        or box["isNeutral"] is not final.neutral
    ):
        raise ValueError("Not the qualified final")
    for side, team, points in zip(SIDES, (final.home, final.away), final.points, strict=True):
        if (
            box[side + "Id"] != team
            or box[side]["teamId"] != team
            or _integer(box[side]["score"]) != points
        ):
            raise ValueError("Different teams or scores")


def _periods(box, final, sides):
    n = _integer(box["period"])
    suffix = "" if n == 4 else "/OT" if n == 5 else f"/OT{n - 4}"
    if n != final.periods or box["gameStatusText"] != "Final" + suffix:
        raise ValueError("Game duration conflict")
    lines = []
    for side in sides:
        line = box[side]["periods"]
        if len(line) != n or any(
            _integer(p["period"]) != i or p["periodType"] != ("REGULAR" if i <= 4 else "OVERTIME")
            for i, p in enumerate(line, 1)
        ):
            raise ValueError("Missing or unordered periods")
        scores = list(accumulate(_integer(p["score"]) for p in line))
        if scores[-1] != box[side]["score"]:
            raise ValueError("Period scoring does not match final")
        lines.append(scores)
    margins = [a - b for a, b in zip(*lines, strict=True)]
    if any(margins[3:-1]):
        raise ValueError("Overtime did not follow a tie")
    return tuple(margins[:3]), lines


def _check_windows(leads, lines):
    # A side could score all of its points first in a period. This is a
    # feasibility bound only, never a substitute for a reported maximum.
    windows = [
        {i for i, (a, b) in enumerate(zip(own, [0, *other[:-1]], strict=True)) if a - b >= high}
        for (own, other), high in zip((lines, reversed(lines)), leads, strict=True)
    ]
    if not all(windows):
        raise ValueError("Reported high exceeds every possible period score")
    if len(windows[0] | windows[1]) == 1:
        # Both highs would have to occur in the same period. To go from
        # one to the other, one side must score at least their sum there.
        (i,) = windows[0]
        if max(line[i] - (line[i - 1] if i else 0) for line in lines) < sum(leads):
            raise ValueError("No period can contain both reported highs")


def _lead(box, side):
    chart = box["postgameCharts"][side]
    if (
        chart["teamId"] != box[side]["teamId"]
        or chart["statistics"]["points"] != box[side]["score"]
    ):
        raise ValueError("Unmatched postgame chart")
    return _integer(chart["statistics"]["biggestLead"])


def observe(raw, gid, final, blob):
    """Reject broken finals, but a missing or impossible high does not erase good lines."""
    source = dict(blob=blob, sha256=hashlib.sha256(raw).hexdigest())
    try:
        box = document(raw)["boxScoreSummary"]
        _identity(box, gid, final)
        arena = box.get("arena") or {}
        source["site"] = site_key(arena.get("arenaName"), arena.get("arenaCity"))
        if source["site"] and type(arena.get("arenaId")) is int and arena["arenaId"] > 0:
            source["arena_id"] = arena["arenaId"]
        source["stage"] = _stage(box)
        sides = sorted(SIDES, key=lambda s: box[s]["teamId"])
        quarters, lines = _periods(box, final, sides)
    except INVALID:
        return Observation(status="rejected", **source)
    try:
        leads = tuple(_lead(box, s) for s in sides)
        _, _, _, x, _, y = final.key(gid)
        check_leads(leads, x, y, quarters)
        _check_windows(leads, lines)
    except INVALID:
        return Observation(status="partial", quarters=quarters, **source)
    return Observation(status="matched", leads=leads, quarters=quarters, **source)
