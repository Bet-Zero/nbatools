"""Schedule and team-quality filters, with explicit side and standings basis."""

import re

from nbatools.engine.models import Context, Logic, Outcome, PlayerGameRequest, Threshold
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.logic import owned
from nbatools.interpretation.measures import COMPARISON, STAT, threshold

_OTHER = (
    r"(?:(?P<against>against|vs|versus|facing) (?:the )?)?"
    r"(?:(?P<group>teams?|opponents?) (?:(?:(?:that|who) )?(?:were|are|is) )?)?"
)
_REST = re.compile(
    rf"\b{_OTHER}(?:(?:on|with) )?(?:the |a )?(?:"
    r"(?:second (?:game|night|leg) of a )?(?P<b2b>back to backs?|b2bs?)|"
    r"(?:rest|schedule) (?P<edge>advantage|disadvantage)|"
    rf"(?:(?P<op>{COMPARISON}) )?(?P<days>\d+|no)(?P<plus>\+)? days? (?:of )?rest"
    r")\b"
)
_STANDING = re.compile(
    rf"\b{_OTHER}(?:(?P<finished>(?:(?:that|who) )?finished(?: the season)?) )?"
    r"(?:(?:with|(?:that |who )?(?:had|have)) (?:a )?)?(?:(?P<early>pregame|pre game|final) )?"
    r"(?:(?P<quality>winning|losing) (?:teams?|opponents?|records?)|"
    rf"(?:win_pct (?:of )?)?(?:(?P<op>{COMPARISON}|at or above|at or below|at) *)?"
    r"(?P<value>0?\.\d+|\d+%)(?P<suffix>\+| (?:or|and) (?:better|worse|below|above|higher|lower))?"
    r"(?: teams?| opponents?)?)"
    r"(?: (?P<before>(?:entering|before|going into) (?:the |each )?game|at the time|"
    r"when they (?:played|met)|pregame|at (?:tipoff|game time)))?"
    r"(?![\w.%])"
)
_SEED = re.compile(
    rf"\b{_OTHER}(?:ranked )?top (?P<limit>\d+) (?:in (?:the |their )?)?"
    r"(?P<level>conference|division)(?: teams?| seeds?)?\b"
)
_MARGIN = re.compile(
    r"\b(?:(non) )?(?:(?:decided )?within )?"
    r"(close|1 possession|blowout)(?= (?:(?:away|road|neutral|home) )?"
    r"(?:games?|wins?|losses|record)\b)"
)


_RESULT_SIZE = r"double digit|blowout|close|\d{1,2}\+? (?:points?|pts)"
_RESULT_SITE = r"home|road|away|neutral"
_RESULT_NOUN = r"wins?|loss(?:es)?|victor(?:y|ies)|defeats?"
_PREVIOUS = re.compile(
    r"\b(?:(?P<opponent>(?:against|vs|versus|facing) (?:teams?|opponents?)|opponents?) "
    r"(?:who |that )?(?:are |were )?)?"
    r"(?:after|following|coming off|off of|off) (?:(?:his|their|a|an|the) )?"
    rf"(?:(?P<location>{_RESULT_SITE}) )?"
    rf"(?:(?:(?P<size>{_RESULT_SIZE}) )?(?:(?P<late_site>{_RESULT_SITE}) )?"
    rf"(?P<outcome>{_RESULT_NOUN})"
    r"|(?P<verb>winning|losing) by (?:(?P<op>at least|more than|over|exactly|at most|under) )?"
    r"(?P<margin>\d{1,2})(?P<plus>\+| or more| or less)?(?: points?| pts)?)"
    r"(?: (?P<where>home|away|road))?(?=$| )"
)


def prior_groups(text):
    text = re.sub(
        r"\b(?:after|following|coming off) (?:a )?"
        r"(?:wins? (?:and|vs|versus) (?:(?:after|following|coming off) )?(?:a )?loss(?:es)?|"
        r"loss(?:es)? (?:and|vs|versus) (?:(?:after|following|coming off) )?(?:a )?wins?)\b",
        "by previous result",
        text,
    )
    return re.sub(
        r"\bby (?:previous|prior) (?:game )?(outcome|result|venue)\b",
        lambda m: "by previous_venue" if m[1] == "venue" else "by previous_result",
        text,
    )


def previous_game(text):
    filters = []
    text = prior_groups(text)
    text = re.sub(
        r"\b(after|following|coming off) (?:a )?(win|loss) by (?=\w)",
        lambda m: m[1] + (" winning by " if m[2] == "win" else " losing by "),
        text,
    )
    text = re.sub(
        r"\b((?:winning|losing) by \d{1,2}) (?:points?|pts) or (more|less|fewer)\b",
        lambda m: f"{m[1]} or {'more' if m[2] == 'more' else 'less'} points",
        text,
    )
    if "by previous_result" in text or "by previous_venue" in text:
        filters.append(
            Logic(op="not", conditions=[Context(field="previous_result", value="opener")])
        )
    seen = set()

    def condition(m):
        # "After losing by ten at halftime" describes a score during this game.
        if m["verb"] and re.match(
            r" (?:at (?:the )?(?:half|end)|entering |going into |after (?:the )?"
            r"(?:first|second|third|[1-3](?:st|nd|rd)?|q[1-3])\b)",
            text[m.end() :],
        ):
            return m[0]
        if re.search(r"\b(?:not|except|without|or) $", text[: m.start()]) or re.match(
            r" (?:against|to|by|at|in a row|or|streak|over|on|vs|versus)\b", text[m.end() :]
        ):
            raise Clarification(
                "Which restrictions describe the previous game and which describe the next?"
            )
        if m[0].startswith("after his "):
            raise Clarification(
                "Do you mean the team's previous game or the player's last appearance?"
            )
        side = "opponent" if m["opponent"] else "team"
        venues = [m[key] for key in ("location", "late_site", "where") if m[key]]
        if side in seen or len(venues) > 1:
            raise Clarification("Which single previous result should apply to this team?")
        seen.add(side)
        win = (m["outcome"] or m["verb"]).startswith(("w", "v"))
        steps = [dict(field="previous_result", value="W" if win else "L", side=side)]
        if venues:
            location = venues[0]
            steps.append(
                dict(
                    field="previous_venue",
                    value="away" if location == "road" else location,
                    side=side,
                )
            )
        if m["size"] or m["margin"]:
            size = m["size"]
            if size in {"blowout", "double digit", "close"}:
                value = {"double digit": 10, "blowout": 15, "close": 5}[size]
                op = "at most" if size == "close" else "at least"
            else:
                amount = m["margin"] or size.split()[0]
                value = int(amount.rstrip("+"))
                op = m["op"] or (
                    "at most"
                    if m["plus"] == " or less"
                    else "at least"
                    if m["plus"] or "+" in amount
                    else "exactly"
                )
                if not value or m["op"] and m["plus"]:
                    raise Clarification("Choose one positive margin for the previous game.")
            bound = dict(stat="previous_margin", owner=side)
            if op in {"at least", "more than", "over", "exactly"}:
                bound["min_value" if win else "max_value"] = value if win else -value
                if op in {"more than", "over"}:
                    bound["strict_min" if win else "strict_max"] = True
            if op in {"at most", "under", "exactly"}:
                bound["max_value" if win else "min_value"] = value if win else -value
                if op == "under":
                    bound["strict_max" if win else "strict_min"] = True
            steps.append(bound)
        filters.extend(Context(**s) if "field" in s else Threshold(**s) for s in steps)
        return " "

    return " ".join(_PREVIOUS.sub(condition, text).split()), filters


def _owner(m):
    return "opponent" if m["against"] or (m["group"] or "").startswith("opponent") else "team"


def _schedule(text, context, notes):
    def rest(m):
        if m["b2b"]:
            step = dict(stat="rest", max_value=0)
        elif m["edge"]:
            op = ">" if m["edge"] == "advantage" else "<"
            step = threshold("rest_advantage", "0", op)
        else:
            op = m["op"] or (None if m["plus"] or m["days"] == "no" else "=")
            step = threshold("rest", m["days"], op, m["plus"])
        if _owner(m) == "opponent":
            step = owned(step, "opponent")
        return context.mark(**step)

    text = _REST.sub(rest, text)

    def margin(m):
        value, op = {"close": (5, "<="), "1 possession": (3, "<="), "blowout": (15, ">=")}[m[2]]
        if m[1]:
            op = ">" if op == "<=" else "<"
        label = "one-possession" if m[2] == "1 possession" else m[2]
        label = "non-" + label if m[1] else label
        notes.append(
            f"{label.capitalize()} games use a final scoring margin of {op} {value} points."
        )
        stat = "final_abs_margin" if context.period else "abs_margin"
        return context.mark(**threshold(stat, str(value), op))

    text = _MARGIN.sub(margin, text)
    return re.sub(
        r"\b(?:on )?(?:national tv|national television|nationally televised)\b",
        lambda _: context.mark(field="national_tv", value="yes"),
        text,
    )


def _quality(text, context, notes):
    text = re.sub(
        r"\b(sub|above|below|over|under)[ -](?=0?\.\d+\b)",
        lambda m: ("below" if m[1] == "sub" else m[1]) + " ",
        text,
    )

    def standing(m):
        if m["value"] and re.match(rf" {STAT}\b", text[m.end() :]):
            return m[0]
        if not (m["against"] or m["group"] or "team" in m[0] or "opponent" in m[0]):
            return m[0]
        pregame = m["early"] in {"pregame", "pre game"} or m["before"]
        if pregame and (m["early"] == "final" or m["finished"]):
            raise Clarification("Choose standings or the opponent’s record entering each game.")
        stat = "pregame_pct" if pregame else "standing_pct"
        if m["quality"]:
            op = ">" if m["quality"] == "winning" else "<"
            value = ".500"
            notes.append(f"Using winning percentage {op} .500.")
        else:
            if m["op"] and m["suffix"]:
                raise Clarification("Choose a single winning percentage comparison.")
            op = {"at or above": ">=", "at or below": "<=", "at": "="}.get(m["op"], m["op"])
            if m["suffix"]:
                op = "<=" if m["suffix"].endswith(("worse", "below", "lower")) else ">="
            # A .500 team has an even record. Only explicit inclusive
            # comparisons also select teams on either side of the boundary.
            op = op or "="
            value = m["value"]
        owner = "opponent" if "opponent" in m[0] else _owner(m)
        if owner == "team":
            context.teams = True
        return context.mark(**owned(threshold(stat, value, op), owner))

    text = _STANDING.sub(standing, text)

    def rank(m):
        if _owner(m) == "team":
            context.teams = True
        return context.mark(stat=m["level"] + "_rank", max_value=int(m["limit"]), owner=_owner(m))

    text = _SEED.sub(rank, text)
    if re.search(r"\b(?:against|vs|versus) (?:the )?top \d+ teams?\b", text):
        raise Clarification("Choose a conference or division rank for the opposing teams.")
    return text


_RESULT_MARGIN = re.compile(
    r"\b(?:margin of (victory|defeat)|"
    r"(winning|losing) margin|"
    r"((?:average|avg|mean) (?:scoring )?margin) in (wins|losses))\b"
)


def outcome_margin(text, measure):
    """Winning and losing margins have one eligible side per final."""
    phrase = _RESULT_MARGIN.search(text)
    if not phrase:
        return None
    if len(_RESULT_MARGIN.findall(text)) > 1:
        raise Clarification(
            "Choose a winning margin, a losing margin or signed point differential."
        )
    win = (phrase[1] or phrase[2] or phrase[4]) in {"victory", "winning", "wins"}
    magnitude = not win and not phrase[3]
    metric = "absolute margin" if magnitude else "margin"
    result = "wins" if win else "losses"
    value = f"team {metric} in {result}"
    if phrase[3]:
        value = "average " + value
    words = _RESULT_MARGIN.sub(value, text)
    words = re.sub(r"\b(?:nba|league)(?: wide)? (?:average|mean|avg)\b", "average", words)
    words = re.sub(
        r"\b(?:largest|biggest|greatest) (?:average|mean|avg)\b", "highest average", words
    )
    words = re.sub(
        r"\b(?:largest|biggest) team (absolute )?margin\b",
        r"highest team \1margin in a game",
        words,
    )
    if not re.search(r"\b(?:avg|average|mean|total|highest|lowest|single|game|games)\b", words):
        words = "average " + words
    source, notes = measure(words)
    if (
        type(source) is not PlayerGameRequest
        or source.metric != ("abs_margin" if magnitude else "margin")
        or source.period
        or {step.wl for step in source.steps if isinstance(step, Outcome)} != {"W" if win else "L"}
    ):
        raise Clarification(
            "Specify the final result for the margin, or ask for point differential."
        )
    # A league average has one winner per game. A team or player
    # leaderboard must retain one independent sample per subject.
    if (
        source.subject == "team"
        and not source.team_ids
        and not re.search(
            r"\b(?:teams?|who|leaders?|rank|top|bottom|highest|lowest|best|worst|largest|biggest|greatest|smallest)\b",
            text,
        )
        and source.calculation == "average"
        and not source.limit
    ):
        groups = tuple(k for k in source.groups if k != "team")
        source = PlayerGameRequest.model_validate(
            source.model_dump() | {"group_by": groups or "all", "rank": None}
        )
    method = "Absolute final margin" if magnitude else "Signed final margin"
    return source, (*notes, f"{method} in {result} only. Point differential includes all games.")


def extract_situations(text, context, notes):
    text = _schedule(text, context, notes)
    return _quality(text, context, notes)
