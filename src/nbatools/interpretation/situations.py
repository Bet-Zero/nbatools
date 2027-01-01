"""Schedule and team-quality filters, with explicit side and standings basis."""

import re

from nbatools.interpretation.calendar import has_calendar_dates
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.logic import owned
from nbatools.interpretation.measures import COMPARISON, STAT, has_separate_measure, threshold
from nbatools.interpretation.stat_lines import column_cutoff

_OTHER = (
    r"(?:(?P<against>against|vs|versus|facing) (?:the )?)?"
    r"(?:(?P<group>teams?|opponents?) (?:(?:(?:that|who) )?(?:were|are|is|went) )?)?"
)
_REST = re.compile(
    rf"\b{_OTHER}(?:(?:on|with) )?(?:the |a )?(?:"
    r"(?:second (?:game|night|leg)s? of (?:(?:a|the) )?)?(?P<b2b>back to backs?|b2bs?)|"
    r"(?:rest|schedule) (?P<edge>advantage|disadvantage)|"
    rf"(?:(?P<op>{COMPARISON}) )?(?P<days>\d+|no)(?P<plus>\+)? days? (?:of )?rest"
    r")\b"
)
_COMPARATOR = rf"(?:{COMPARISON}|at or above|at or below|at)"
_STANDING = re.compile(
    rf"\b{_OTHER}(?:(?P<finished>(?:(?:that|who) )?finished(?: the season)?) )?"
    r"(?:(?:with|(?:that |who )?(?:had|have|went)) (?:an? )?)?"
    r"(?:(?P<early>pregame|pre game|final) )?"
    r"(?:(?P<quality>winning|losing) (?:teams?|opponents?|records?)|"
    rf"(?:(?:win_pct|records?) (?:of )?)?(?:(?P<op>{_COMPARATOR}) *)?"
    r"(?P<value>0?\.\d+|\d+%)(?P<suffix>\+| (?:or|and) (?:better|worse|below|above|higher|lower))?"
    r"(?: teams?| opponents?| records?)?)"
    r"(?: (?P<before>(?:entering|before|going into) (?:the |each )?game|at the time|"
    r"when they (?:played|met)|pregame|at (?:tipoff|game time)))?"
    r"(?: that(?= (?:played|averaged|had|have|has)\b))?(?![\w.%])"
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


_GAME_COUNT = re.compile(
    r"\b(?:(?<!at )most|fewest|how many|number of|count|total|by) "
    r"(?:(?:home|road|away|neutral|playoff|regular season|teams?|nba) )*"
    r"(?:games|game count|wins|losses|victories|defeats|@(?:c|result)\d+)\b"
)


def _describes_teams(match, local, period, count):
    """A separate measure or game count can have a season-qualified population."""
    outside = " ".join((match.string[: match.start()] + " " + match.string[match.end() :]).split())
    if not (count or has_separate_measure(outside)):
        return False
    if (
        local
        or has_calendar_dates(outside)
        or (period and not (period == "OT" and count))
        or re.match(
            r"\s+(?:against|vs|versus|when|(?:in|on) (?:the )?@c\d+)\b",
            match.string[match.end() :],
        )
        or re.search(r"\b(?:first|last|past|recent) (?:\d+ )?games?\b", outside)
    ):
        raise Clarification("Should the record cover the season or just the selected games?")
    return True


def _quality(text, context, notes):
    text = re.sub(
        r"\b(sub|above|below|over|under)[ -](?=0?\.\d+\b)",
        lambda m: ("below" if m[1] == "sub" else m[1]) + " ",
        text,
    )

    venue = r"(?:home|road|away|neutral)"
    text = re.sub(rf"\b({venue}) (winning|losing) (records?)\b", r"\2 \3 \1", text)
    text = re.sub(
        r"\b(better|worse) than (?:a )?(?=0?\.\d+\b)",
        lambda m: "above " if m[1] == "better" else "below ",
        text,
    )
    text = re.sub(rf"\b(winning|losing) ({venue}) (records?)\b", r"\1 \3 \2", text)
    text = re.sub(
        rf"\b({venue}) (?:records?|win_pct) (?:of )?({_COMPARATOR} (?:0?\.\d+|\d+%))(?![\w.%])",
        r"win_pct \2 \1",
        text,
    )
    text = re.sub(
        r"^who (?=(?:had|has|have) (?:a )?(?:winning|losing) records?\b)", "which teams ", text
    )
    text = re.sub(rf"^who (?:was|is|went) (?={_COMPARATOR} 0?\.\d+\b)", "which teams were ", text)
    text = re.sub(r"\bteams whose records? (?:was|were|is|are)\b", "teams with a record", text)

    # Rest and overtime can already be a single marker, as in "most
    # back-to-backs" or "most games that went to overtime".
    game_count = _GAME_COUNT.search(" ".join(text.split()))

    def standing(m):
        if (
            m["value"]
            and "record" not in m[0]
            and "win_pct" not in m[0]
            and re.match(rf" {STAT}\b", text[m.end() :])
        ):
            return m[0]
        # A sample may intervene between the subject and its predicate,
        # e.g. "which teams in March had a winning record?".
        head = text[: m.start()].rstrip()
        detached = not m["group"] and re.search(
            r"\bteams?\b(?!.*\b(?:opponents?|players?)\b)", head
        )
        if not (m["against"] or m["group"] or "team" in m[0] or "opponent" in m[0] or detached):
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
        local = re.match(
            rf" (?:records? )?(?:(?:(?:in|during|for) )?(?:the )?"
            rf"(?:\d{{4}}-\d\d|this season|last season|playoffs) )?"
            rf"(?:(?:in|on|playing) )?(?:the )?{venue}\b",
            text[m.end() :],
        )
        if (
            owner == "opponent"
            and local
            and ("record" in m[0] or "win_pct" in m[0])
            and not pregame
        ):
            raise Clarification("Whose home or road games should determine the record?")
        if owner == "team":
            context.teams = True
            # Test a group's own record after *all* game selection. A standing
            # or an opponent's record, by contrast, can select individual games.
            standing = pregame or m["early"] == "final" or "the season" in (m["finished"] or "")
            if not standing and ("record" in m[0] or m["value"] or local):
                if context.record_test:
                    raise Clarification("Which record should qualify the teams?")
                if _describes_teams(m, local, context.period, game_count):
                    notes.append(
                        "Using season standings to select teams before measuring their games."
                    )
                    return context.mark(**owned(threshold(stat, value, op), owner))
                context.record_test, _ = column_cutoff(op, value, None, "win_pct", "rate")
                notes.append("Testing each team's win percentage in the selected games only.")
                return "count" if detached else "teams count"
        return context.mark(**owned(threshold(stat, value, op), owner))

    text = _STANDING.sub(standing, text)
    if (context.record_test or (game_count and context.teams)) and context.period == "OT":
        # A team's record in overtime uses final outcomes, not partial boxes.
        context.period = None
        text += context.mark(stat="overtimes", min_value=1)

    def rank(m):
        if _owner(m) == "team":
            context.teams = True
        return context.mark(stat=m["level"] + "_rank", max_value=int(m["limit"]), owner=_owner(m))

    text = _SEED.sub(rank, text)
    if re.search(r"\b(?:against|vs|versus) (?:the )?top \d+ teams?\b", text):
        raise Clarification("Choose a conference or division rank for the opposing teams.")
    return text


def extract_situations(text, context, notes):
    text = _schedule(text, context, notes)
    return _quality(text, context, notes)
