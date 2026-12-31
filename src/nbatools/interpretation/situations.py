"""Schedule and team-quality filters, with explicit side and standings basis."""

import re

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


def extract_situations(text, context, notes):
    text = _schedule(text, context, notes)
    return _quality(text, context, notes)
