"""Order-sensitive phrases consume the number and its clock before date parsing."""

import re

from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.measures import METRICS, STAT
from nbatools.interpretation.studies import STATISTIC, _identity, _metric, _sample, _scope
from nbatools.statistics.studies import GAME_MEASURES


def _total(stat):
    key = "total_" + METRICS[stat]
    if key not in GAME_MEASURES:
        raise Unsupported("Choose a count for a running total or milestone.")
    return key


def _period(tail, notes):
    rest, calendar, minimum = _scope(tail, notes)
    if rest or minimum != 1:
        raise Unsupported("Choose the game span and any further tests in the window editor.")
    return calendar


def _milestone(name, number, stat, tail, notes, resolver, measure=None, side="after"):
    calendar = _period(tail, notes)
    subject = [_identity(name, resolver)]
    key = _total(stat)
    running = _sample(
        "milestone",
        calendar,
        [key],
        by=["player"],
        player_ids=subject,
        window=dict(mode="running"),
        having=[dict(column=key, op="ge", value=int(number))],
        rank=dict(column="last_date", order="asc", top=1, within=["player"]),
    )
    if not measure:
        return [running]
    marker = dict(
        name="dates",
        kind="summary",
        source="milestone",
        by=["player"],
        metrics=[dict(id="reached", op="min", column="last_date")],
    )
    sample = _sample(
        "following" if side == "after" else side + "_milestone",
        calendar,
        [_metric(measure)],
        by=["player"],
        player_ids=subject,
        boundary=dict(
            stage="dates",
            on=dict(player="player"),
            column="reached",
            op={"before": "lt", "through": "le", "after": "gt", "from": "ge"}[side],
        ),
    )
    return [running, marker, sample]


def history_line(text, notes, resolver):
    text = re.sub(r"^what (?:was|is|were|are) ", "", text)
    text = re.sub(
        r"\b(before|through|after|from) (?:he |they )?(?:reached|hit)\b", r"\1 reaching", text
    )
    text = re.sub(r"\b(?:before turning|younger than) (\d+)\b", r"before age \1", text)
    text = re.sub(
        r"\b(?:his|the|their) team (first|last) (\d+) games?\b", r"\1 \2 team games", text
    )
    text = re.sub(
        r"\bteam games? (?:including|counting) (?:missed games|absences|dnps)\b", "team games", text
    )
    # Read the clock before stripping conversational words. "His team's
    # last N games" includes dates on which the player never appeared.
    if m := re.fullmatch(
        rf"(.+?) ({STATISTIC}) (?:in|over|during|across) (?:(?:his|their|the) )?"
        r"((?:first|last) \d+ (?:career (?:games?|appearances?)|team games?|calendar days?)\b.*)",
        text,
    ):
        text = f"{m[2]} in {m[1]} {m[3]}"
    if m := re.fullmatch(
        rf"how many ({STAT}) did (.+?) (?:score|record|tally|have|get)( before age \d+)? "
        r"(?:in|over|during) (?:(?:his|their|the) )?((?:first|last) \d+ (?:career )?"
        r"(?:appearances?|games?|team games?|calendar days?))( .+)?",
        text,
    ):
        text = f"{m[1]} in {m[2]} {m[4]}{m[3] or ''}{m[5] or ''}"
    # Use the same ordered milestone chain for both subject-first and
    # measure-first versions. Require a count and metric at the boundary.
    if m := re.fullmatch(
        rf"how many ({STAT}) (?:per game )?did (.+?) average (before|through|after|from) "
        rf"(?:reaching )?(\d+) ({STAT})( .+)?",
        text,
    ):
        return _milestone(m[2], m[4], m[5], m[6] or "", notes, resolver, m[1], m[3])
    if m := re.fullmatch(
        rf"(.+?) ({STATISTIC}) (before|through|after|from) (?:reaching )?(\d+) ({STAT})( .+)?",
        text,
    ):
        return _milestone(m[1], m[4], m[5], m[6] or "", notes, resolver, m[2], m[3])
    if m := re.fullmatch(rf"when did (.+?) (?:first )?reach (\d+) ({STAT})( .+)?", text):
        return _milestone(m[1], m[2], m[3], m[4] or "", notes, resolver)
    if m := re.fullmatch(
        rf"({STATISTIC}) for (.+?) (before|through|after|from) (?:reaching )?(\d+) ({STAT})( .+)?",
        text,
    ):
        return _milestone(m[2], m[4], m[5], m[6] or "", notes, resolver, m[1], m[3])
    if m := re.fullmatch(
        rf"running (?:total (?:of )?)?({STAT}) for (.+?) ((?:in|from|through|since|during) .+)",
        text,
    ):
        return [
            _sample(
                "running",
                _period(m[3], notes),
                [_total(m[1])],
                by=["player"],
                player_ids=[_identity(m[2], resolver)],
                window=dict(mode="running"),
            )
        ]
    if m := re.fullmatch(
        rf"(?:each player |every player )?(?:best|highest) (\d+) (game|day|team game) "
        rf"({STATISTIC}) stretch(?: for each player)?(?: with (?:a )?maximum gap (?:of "
        rf")?(\d+) days?)?( .+)?",
        text,
    ):
        col = _metric(m[3])
        by = ["player", "team"] if m[2] == "team game" else ["player"]
        clock = {"day": "calendar", "game": "appearance", "team game": "team"}[m[2]]
        return [
            _sample(
                "stretches",
                _period(m[5] or "", notes),
                [col],
                by=by,
                window=dict(
                    mode="rolling", size=int(m[1]), clock=clock, max_gap=int(m[4]) if m[4] else None
                ),
                rank=dict(column=col, order="desc", within=by, top=1),
            )
        ]
    if m := re.fullmatch(
        rf"({STATISTIC}) (?:in|over) (.+?) (first|last) (\d+) (career )?(appearances?|team "
        rf"games?|calendar days?|games?)(?: (?:before age|under age) (\d+))?( .+)?",
        text,
    ):
        stat, player, mode, size, career, unit, age, tail = m.groups()
        if unit.startswith("game") and not career:
            return None  # retain the original last-N syntax
        clock = (
            "team"
            if unit.startswith("team")
            else "calendar"
            if unit.startswith("calendar")
            else "appearance"
        )
        by = ["player", "team"] if clock == "team" else ["player"]
        if career and not tail:
            raise Clarification("Include the seasons covering the player's debut.")
        col = _metric(stat)
        metrics = (
            [col]
            if not col.startswith("avg_") or " per game" in stat or stat in {"ppg", "apg", "rpg"}
            else [_total(stat), col]
        )
        return [
            _sample(
                "window",
                _period(tail or "", notes),
                metrics,
                by=by,
                player_ids=[_identity(player, resolver)],
                window=dict(
                    mode=mode,
                    size=int(size),
                    clock=clock,
                    reset="career" if career else "sample",
                    max_age=(int(age) - 1) if age else None,
                ),
            )
        ]
    if m := re.fullmatch(
        rf"(?:compare )?({STATISTIC}) (?:in |over )?(?:the )?last (\d+) "
        rf"(?:appearances|games) before (?:each |a )?team change (?:with|and|vs) (?:the "
        rf")?first (\d+) (?:(?:appearances|games) )?after( .+)?",
        text,
    ):
        tail = re.sub(r"\b(games?|appearances?) (?:per|for each) team\b", r"\1", m[4] or "")
        rest, calendar, minimum = _scope(tail, notes)
        if rest:
            raise Unsupported("Choose a game minimum for each side of a team change.")
        col = _metric(m[1])
        sides = [
            _sample(
                side,
                calendar,
                [col],
                by=["player"],
                minimums=[dict(stat="games", minimum=minimum, by=["player", "team"])]
                if minimum > 1
                else [],
                window=dict(mode=side + "_move", size=int(size)),
            )
            for side, size in (("before", m[2]), ("after", m[3]))
        ]
        return [
            *sides,
            dict(
                name="changes",
                kind="match",
                left="before",
                right="after",
                on=["player", "move"],
                compute=[
                    dict(id="difference", op="difference", args=["after." + col, "before." + col])
                ],
                rank=dict(column="difference", order="desc"),
            ),
        ]
    return None
