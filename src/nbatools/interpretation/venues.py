"""Resolve buildings and sets of buildings before interpreting names or team roles."""

import re

from nbatools.data.arenas import NAMES
from nbatools.engine.models import Context, Logic
from nbatools.interpretation.calendar import _DATE, _SEASON, _SPAN
from nbatools.interpretation.language import (
    Clarification,
    Unsupported,
    _clean,
    _matching_step,
    normalize,
)

_ARENAS = {normalize(alias): names[0] for names in NAMES for alias in names}
# A city can qualify a named building. A city by itself is never evidence of a site.
_CITIES = {
    "The O2 Arena": "london",
    "Accor Arena": "paris",
    "Uber Arena": "berlin",
    "Mexico City Arena": "mexico city",
    "Palacio de los Deportes": "mexico city",
    "Amalie Arena": "tampa",
    "T-Mobile Arena": "las vegas",
    "Tokyo Dome": "tokyo",
    "Saitama Super Arena": "saitama",
}
for _alias, _name in tuple(_ARENAS.items()):
    if _city := _CITIES.get(_name):
        _ARENAS[f"{_alias} in {_city}"] = _name
        _ARENAS[f"{_city} at {_alias}"] = _name
        _ARENAS[f"{_city} at the {_alias}"] = _name
_SITE = "|".join(map(re.escape, sorted(_ARENAS, key=len, reverse=True)))
_AT = r"(?:\b(?:at|in|inside) |@ *)"
_BUILDING = re.compile(
    rf"(?:(?P<exclude>\b(?:away from|outside(?: of)?|not (?:at|in))) |{_AT})"
    rf"(?:the )?(?P<site>{_SITE})\b"
    rf"(?: (?:and|vs|versus) (?:{_AT})?(?:the )?(?P<second>{_SITE})\b)?"
)


# Only cities outside normal franchise scope. "In Denver" keeps its existing
# team relationship. Multi-building searches remain ordinary structured ORs.
_EUROPE = ("The O2 Arena", "Accor Arena", "Uber Arena")
_MEXICO = ("Mexico City Arena", "Palacio de los Deportes")
_JAPAN = ("Tokyo Dome", "Saitama Super Arena")
_CANADA = ("Scotiabank Arena", "SkyDome", "Maple Leaf Gardens", "Rogers Arena")
_BUBBLE = ("HP Field House", "VISA Athletic Center", "AdventHealth Arena")
_PLACES = {
    **{city: (name,) for name, city in _CITIES.items()},
    "mexico city": _MEXICO,
    "mexico": _MEXICO,
    "japan": _JAPAN,
    "canada": _CANADA,
    "europe": _EUROPE,
    "england": ("The O2 Arena",),
    "france": ("Accor Arena",),
    "germany": ("Uber Arena",),
}
_PLACE = "|".join(sorted(_PLACES, key=len, reverse=True))
_GROUP = re.compile(
    rf"\b(?:in (?:the )?(?P<place>{_PLACE})(?: games?)?"
    rf"|(?:the )?(?P<label>{_PLACE})(?= games?\b)"
    r"|outside (?:of )?(?:the )?(?:usa?|united states)(?P<except_ca> (?:and|or) canada)?"
    r"|(?:in |during )?(?:the )?(?:2020 )?(?:nba |orlando |disney )?(?P<bubble>bubble))\b"
)
_NEUTRAL = re.compile(r"\b(?:(?:in|at|on) (?:a |the )?)?neutral (?:site|arena|venue|court)s?\b")


def _geography(text, steps):
    def region(m):
        _matching_step(text, *m.span())
        place = m["place"] or m["label"]
        names = (
            _BUBBLE
            if m["bubble"]
            else _PLACES[place]
            if place
            else (*_EUROPE, *_MEXICO, *_JAPAN, *(() if m["except_ca"] else _CANADA))
        )
        sites = [Context(field="arena", value=v) for v in names]
        steps.append(sites[0] if len(sites) == 1 else Logic(op="or", conditions=sites))
        return " "

    if re.search(r"\b(?:international|overseas) games?\b", text):
        raise Clarification("Choose outside the US, outside the US and Canada, or name a building.")
    return _clean(_GROUP.sub(region, text))


def site_games(text):
    """List league games once, while preserving subject-specific game logs."""
    match = re.fullmatch(
        r"(?:(how many|count|which|list|show|when were) )?(?:all |the )?(?:nba )?"
        r"(neutral )?games(?: (?:have been|were|are|took place))?(?: played| held)?"
        r"(?: (neutral))?(?P<scope>(?: (?:in |during |since |from |through |to |the )?"
        rf"(?:{_SEASON}|regular season|playoffs|all time|by arena))*)",
        text,
    )
    if not match:
        return text
    listing = match[1] not in ("how many", "count")
    return _clean(
        "how many nba games "
        + ("neutral " if match[2] or match[3] else "")
        + ("by game " if listing else "")
        + match["scope"]
    )


def venue_filters(text, steps):
    """Extract site conditions without changing designated home/away relationships."""
    text = _NEUTRAL.sub("neutral", text)

    def building(match):
        _matching_step(text, *match.span())
        site = Context(field="arena", value=_ARENAS[match["site"]])
        if match["second"]:
            other = Context(field="arena", value=_ARENAS[match["second"]])
            if match["exclude"] or other == site:
                raise Clarification("Choose two different physical buildings for a comparison.")
            steps.append(Logic(op="or", conditions=[site, other]))
            return " by arena "
        steps.append(Logic(op="not", conditions=[site]) if match["exclude"] else site)
        return " "

    if re.search(r"\b(?:at|in) spectrum\b(?! center\b)", text):
        raise Clarification(
            "Do you mean The Spectrum in Philadelphia or Spectrum Center in Charlotte?"
        )
    if re.search(r"\b(?:at|in) (?:the )?garden\b", text):
        raise Clarification("Which building do you mean, Madison Square Garden or TD Garden?")
    if re.search(r"\b(?:at|in) (?:an?|a particular|which|what) (?:arena|stadium|venue)\b", text):
        raise Clarification(
            "Name one physical building or say 'at each arena' to split the results."
        )
    text = _BUILDING.sub(building, text)
    text = _geography(text, steps)
    if len(steps) > 1:
        raise Clarification("Name one building or compare two arenas side by side.")
    if "by arena" in text and steps and isinstance(steps[0], Logic) and steps[0].op == "or":
        text = re.sub(r"^compare ", "", text)
    if re.search(
        r"\b(?:at|in|inside) (?:the )?(?:[\w&]+ ){1,5}"
        r"(?:arena|garden|coliseum|stadium|fieldhouse|dome)\b",
        text,
    ):
        raise Unsupported(
            "No verified game locations for that building. Specify a supported arena."
        )

    return _clean(text)


def venue_words(text, notes, *, history):
    text = re.sub(r"\bvisiting (players?|teams?|scorers?)\b", r"away \1", text)
    text = re.sub(r"\b(single game) scorers?\b", r"\1 points", text)
    if re.search(r"\b(?:opposing player|(?:by|as|from) (?:an|the) opponent)\b", text):
        raise Clarification(
            "Do you mean a designated visiting player or an opponent of a specific team?"
        )
    if re.search(r"\b(?:top \d+|best|worst) shooters?\b", text):
        raise Clarification("Which shooting measure should rank the players at this arena?")
    text = re.sub(r"\bby (?:a |the )?visitor\b", "by an away player", text)
    text = re.sub(r"\b(?:as )?(?:a |the )?visitor\b", "away", text)
    text = re.sub(r"\bhighest scoring games\b", "top scoring games", text)
    text, extreme = re.subn(
        r"\b(?:who (?:scored|made|had|recorded) (?:the )?)?"
        r"(most|fewest) (points|assists|rebounds|steals|blocks|threes|3s) "
        r"(?:(?:scored|made|recorded) )?(?:by|from|as) (?:(?:an?|1) )?(away )?player\b"
        r"(?! (?:per game|on average|in total|overall|combined)\b)",
        lambda m: f"{'top' if m[1] == 'most' else 'bottom'} 1 single game {m[2]} {m[3] or ''}",
        text,
    )
    if extreme:
        notes.append("Ranking single-game performances at the arena.")
    if re.match(r"^how (?:did|does|do) .+? shoot\b", text):
        from nbatools.interpretation.breaks import shooting_words

        text = shooting_words(text)
    if re.search(r"\bshooting percentages?\b", text) and not re.search(
        r"\b(?:league|nba)(?: ?wide)?\b", text
    ):
        text = re.sub(r"\bshooting percentages?\b", "fg%", text)
        notes.append(
            "Shooting percentage means field goal percentage, using makes divided by attempts."
        )

    if history and not (
        _SPAN.search(text)
        or _DATE.search(text)
        or re.search(
            r"\b(?:season (?:high|low)|today|yesterday|tonight|last night|last \d+ games?)\b", text
        )
    ):
        text += " all time"
        notes.append("No season specified. Using available arena history.")
    return _clean(text)
