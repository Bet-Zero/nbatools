"""Only an explicit court clock changes the meaning of 'with' or 'without'."""

import re

from nbatools.engine import PlayerGameRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.language import Clarification, Unresolved, Unsupported, player_id
from nbatools.interpretation.subjects import direct_ids

_COURT = r"(?:the )?(?:court|floor)"
_PAIR = re.compile(
    rf"\b(?:shar(?:e|ed|es|ing) (?:{_COURT}|minutes)|"
    rf"on {_COURT} (?:together|(?:minutes )?with(?:out)?)|"
    r"minutes (?:played )?together|together on (?:the )?(?:court|floor))\b"
)
_MISSING = (
    "Shared minutes require verified overlapping rotations. "
    "Appearing in the same game does not establish time together. "
    "Give two teammates and a covered game ID to check minutes."
)


def rotation_question(text, resolver):
    if not _PAIR.search(text):
        return None
    text, games = direct_ids(text)
    if not games or not re.search(r"\b(?:minutes|how long)\b", text):
        raise Unsupported(_MISSING)
    notes = []
    text, calendar = extract_calendar(text, notes, games)
    text = re.sub(r"(?: (?:in|for|during))+$", "", text)
    if calendar["end_season"] or len(games) > 64 or len(set(games)) != len(games):
        raise Clarification("Give distinct game IDs from one season, up to 64 games.")
    text = re.sub(r"^(?:show |give me )?(?:the )?(?:total )?", "", text)
    match = re.fullmatch(
        r"(?:how (?:many minutes|long) did |(?:shared )?minutes (?:for |by )?)?"
        rf"(.+?) and (.+?) (?:share(?:d)? {_COURT}|(?:play(?:ed)? )?"
        rf"(?:minutes )?together(?: on {_COURT})?|(?:on {_COURT} )?minutes together)",
        text,
    )
    relation = "together"
    if match:
        left, right = match.groups()
    else:
        match = re.fullmatch(
            r"(?:(?:how (?:many minutes|long) did |minutes (?:for )?))?"
            rf"(.+?) (?:play |spend |minutes )?(?:on {_COURT}(?: minutes)? |"
            rf"shar(?:e|ed|ing) (?:{_COURT}|minutes) )(with(?:out)?) (.+)",
            text,
        )
        if not match:
            raise Unsupported(_MISSING)
        left, connector, right = match.groups()
        if connector == "without":
            relation = "without"
    ids = []
    for phrase in (left, right):
        if re.fullmatch(r"@p\d+", phrase):
            pid = int(phrase[2:])
        else:
            pid = (
                resolver(phrase, season=calendar["season"])
                if resolver is player_id
                else resolver(phrase)
            )
        if not pid:
            raise Unresolved(phrase)
        ids.append(pid)
    if ids[0] == ids[1]:
        raise Clarification("Which two different teammates?")
    return PlayerGameRequest(
        **calendar,
        basis="on_off",
        metric="minutes",
        calculation="total",
        court_minutes=relation,
        game_ids=games,
        player_ids=ids,
    ), tuple(notes)
