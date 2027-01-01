"""Complete clauses for named studies, without assigning defaults or reading data."""

import re

from nbatools.interpretation.context import _PERIODS
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.measures import METRICS, STAT

STATISTIC = rf"(?:{STAT})(?: per game)?"
SPLIT = r"home|away|road|wins|losses"
PERIOD_WORDS = "|".join(_PERIODS.values())
_LEAD = r"^(?:who|(?:which|what) (?:(\d+) )?players?) "
_VS = r"(?:vs|versus|compared (?:with|to)|relative to|over)"


def consistency(words):
    """Bind the qualifying average separately from the distribution of game values."""
    if "most consistent" not in words:
        return None
    if "standard deviation" not in words:
        raise Clarification(
            "How should consistency be measured? Specify standard deviation or another measure."
        )
    if m := re.fullmatch(
        rf"(?:which|what) (?:players averaging )?(?:at least )?(\d+(?:\.\d+)?)\+? "
        rf"({STATISTIC})(?: (pts|players))? (?:are|were) (?:the )?most consistent (.+)",
        words,
    ):
        floor, stat, noun, extras = m.groups()
        # "Scorers" is canonicalized to pts. Do not reinterpret a
        # different cutoff, such as assists, as a scoring threshold.
        if noun == "pts" and METRICS[stat.split()[0]] != "pts":
            raise Clarification("Which statistic should be tested for consistency?")
    elif m := re.fullmatch(rf"most consistent (?:(\d+(?:\.\d+)?)\+? )?({STATISTIC}) (.+)", words):
        floor, stat, extras = m.groups()
    else:
        return None
    m = re.fullmatch(
        rf"(?:(?:in|during) )?(?:(?:by|show|include|including|with) )?"
        rf"(?:population )?standard deviation(?: (?:and )?median(?: ({STATISTIC}))?)?"
        r"( (?:and |with )?percentiles?)?",
        extras,
    )
    if not m:
        return None
    metric = METRICS[stat.split()[0]]
    if m[1] and METRICS[m[1].split()[0]] != metric:
        raise Clarification("Choose the same measure for the median and standard deviation.")
    return metric, float(floor) if floor else None, "median" in extras, bool(m[2])


def _ranked(count, question):
    """A superlative can specify a cutoff either before or after the comparison."""
    if trailing := re.search(r" (?:show (?:the )?)?(top|bottom) (\d+)(?=$| with | min)", question):
        if count or trailing[1] == "bottom":
            raise Clarification("Give one highest rank cutoff for the comparison.")
        count = trailing[2]
        question = question[: trailing.start()] + question[trailing.end() :]
    return f"top {count or '1'} {question}"


def _improvement(text):
    m = re.match(
        _LEAD + rf"(?:improved|increased|raised) (?:their )?({STATISTIC}) (?:the )?most ",
        text,
    )
    if not m:
        return text
    count, stat = m.groups()
    rest = text[m.end() :]
    if rest.startswith("from "):
        return _ranked(count, f"gains in {stat} {rest}")
    if pair := re.fullmatch(
        rf"(?:in|at) (?:the )?(playoffs?|postseason|{SPLIT}) {_VS} (?:in )?(?:the )?"
        rf"(regular season|{SPLIT}|(?:their )?(?:own )?(?:season|personal) average)\b(.*)",
        rest,
    ):
        after, before, tail = pair.groups()
        if before.endswith("average"):
            return _ranked(count, f"{stat} above personal baseline in {after}{tail}")
        return _ranked(count, f"gains in {stat} from {before} to {after}{tail}")
    return text


def _comparison_words(text):
    """Reorder complete comparison clauses, keeping both samples and their floors intact."""
    post = r"(?:playoffs?|postseason)"
    regular = r"(?:the )?regular season"
    against = r"(?:vs|versus|compared (?:with|to)|and)"
    text = re.sub(r"\b(improvement|improvements) in\b", r"increase in", text)
    text = _improvement(text)
    # Retain a shared quarter or half unit on the second ordinal.
    text = re.sub(
        r"\b((?:first|second|third|fourth) (quarter|half) to (?:the )?"
        r"(?:first|second|third|fourth))\b(?! (?:half|quarter)\b)",
        r"\1 \2",
        text,
    )
    if m := re.fullmatch(
        _LEAD + r"(?:finished|was|were|ranked) (?:the )?(?:furthest|farthest|most) "
        rf"above (?:the )?league average ({STATISTIC})\b(.*)",
        text,
    ):
        text = _ranked(m[1], f"{m[2]} above league average{m[3]}")
    text = re.sub(
        rf"^(?:who|which players?) averaged more ({STATISTIC}) in (?:the )?({post}|{SPLIT}) "
        rf"than (?:in )?(?:the )?(regular season|{SPLIT})\b",
        r"gains in \1 from \3 to \2",
        text,
    )
    text = re.sub(
        rf"^(?:which )?(\d+) players (?:made|had) (?:the )?(?:largest|biggest) "
        rf"(?:gains|increases) in ({STATISTIC}) in (?:the )?{post} {against} {regular}\b",
        r"top \1 gains in \2 from regular season to playoffs",
        text,
    )
    text = re.sub(
        rf"^(?:what (?:was|is) (?:the )?)?change in (.+?) ({STATISTIC}) from ",
        r"\1 difference in \2 from ",
        text,
    )
    text = re.sub(
        rf"^(.+?) {regular} {against} (?:the )?{post} ({STATISTIC})\b",
        r"\1 difference in \2 from regular season to playoffs",
        text,
    )
    text = re.sub(
        rf"^(.+?) ({STATISTIC}) (?:in )?{regular} {against} (?:the )?{post}\b",
        r"\1 difference in \2 from regular season to playoffs",
        text,
    )
    text = re.sub(
        rf"^(.+?) ({STATISTIC}) (?:in )?(?:the )?{post} "
        rf"(?:vs|versus|compared (?:with|to)) {regular}\b",
        r"\1 difference in \2 from playoffs to regular season",
        text,
    )
    if "regular season to playoffs" in text:
        text = re.sub(r"(\d+\+? regular season) and (?=\d+\+? playoff)", r"\1 games and ", text)
    return text


def analysis_words(canonical):
    """Parse equivalent subject, ranking and comparison orders before reading the slots."""
    text = _comparison_words(canonical)
    text = re.sub(r"\b(as measured by|measured by|using)\b(?= standard deviation)", "by", text)
    if "personal baseline" in text or "personal average" in text:
        # A minimum expressed in outcomes applies to that filtered sample
        # only. The unfiltered season is the personal benchmark.
        for result in ("wins", "losses"):
            if f"in {result}" in text:
                text = re.sub(
                    rf"\b(?:at least|min(?:imum)?(?: of)?) (\d+) {result}\b",
                    r"minimum \1 games",
                    text,
                )
    text = re.sub(r"^(?:who (?:are|were)|which players (?:are|were)) (?:the )?", "", text)
    text = re.sub(r"^(?:rank )?(?:the )?players by ", "", text)
    text = re.sub(r"^(?:how many|average(?: number of)?) (?=\w+ per (?:\d+ )?minutes?\b)", "", text)
    text = re.sub(
        rf"^(?:who|which player) (?:had|has|recorded|averaged|scored(?= (?:the )?"
        rf"(?:most|highest) pts )) (?:the )?"
        rf"(?:most|highest) (?={STAT} per (?:\d+ )?minutes?\b)",
        "top 1 ",
        text,
    )
    text = re.sub(r"^break down ", "", text)
    text = re.sub(r"\b(?:include|including) subtotals\b", "with subtotals", text)
    text = re.sub(
        r"\b(?:wins or losses|wins and losses)\b(?= (?:with subtotals|in \d{4}))", "outcome", text
    )
    text = re.sub(r"\b(and|or) result\b", r"\1 outcome", text)
    text = re.sub(
        r"\b(?:put up|had|posted) (?:a )?(double_double|triple_double) averages?\b",
        r"averaged a \1",
        text,
    )
    text = re.sub(
        r"^(?:who|which player) (?:accounted for|had|posted|scored) (?:the )?"
        r"(?:largest|highest|greatest) share\b",
        "top 1 by share",
        text,
    )
    text = re.sub(
        rf"^(?:who|which players) (?:beat|exceeded|topped) (?:the )?league average ({STATISTIC})\b",
        r"\1 above league average",
        text,
    )
    text = re.sub(
        rf"^(?:who|which player) averaged (?:the )?most ({STATISTIC}) (?:above|over) "
        r"(?:his|their) (?:own )?(?:season|personal) average\b",
        r"top 1 \1 above personal baseline",
        text,
    )
    text = re.sub(
        rf"^whose ({STATISTIC}) (?:rose|improved|went up) (?:the )?most (?:in|at) "
        rf"({SPLIT}) (?:compared (?:with|to)|vs|versus) ({SPLIT})\b",
        r"top 1 gains in \1 from \3 to \2",
        text,
    )
    text = re.sub(
        rf"^((?:(?:top|bottom) \d+ )?)(?:in )?(?:playoff|postseason) ({STATISTIC}) "
        r"(?:improvement|gain|increase)s? (?:over|from|compared to) (?:the )?regular season\b",
        r"\1gains in \2 from regular season to playoffs",
        text,
    )
    text = (
        re.sub(r"\b(\d+) (?:games? )?in (?:the )?(postseason|playoffs)\b", r"\1 \2 games", text)
        if "regular season to playoffs" in text
        else text
    )
    text = re.sub(
        rf"^how much did (playoff|postseason|regular season) ({STATISTIC}) change from "
        rf"({PERIOD_WORDS}) to ({PERIOD_WORDS})\b",
        lambda m: (
            f"difference in {m[2]} from {m[3]} to {m[4]} in "
            + ("regular season" if m[1] == "regular season" else "playoffs")
        ),
        text,
    )
    return text
