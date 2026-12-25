"""Interpret score conditions independently of the requested result or grouping."""

import re

from nbatools.data.identity.aliases import TEAM_ALIASES
from nbatools.engine.models import Threshold
from nbatools.interpretation.language import Clarification, Unsupported, _clean, _matching_step
from nbatools.interpretation.subjects import _club_mentions

# "Leading in assists" and "comeback series wins" belong to other grammars.
_TRIGGER = re.compile(
    r"\b(?:comebacks?|come back|came back|blew|blows?|blown|squandered|deficits?|"
    r"(?:largest|biggest|maximum|double digit|point|halftime) leads?|leads? (?:blown|squandered)|"
    r"(?:ahead|behind|tied|led|leading|leads?|trailed|trailing|trails?|down|up) "
    r"(?=by |with \d+ (?:minutes?|seconds?) |\d{1,2}\b|double digit|at |after |through |"
    r"entering |going into |"
    r"heading into |more than |over |under |exactly |as many as |going to ))\b"
)
_QUARTER = r"(?:q[1-4]|(?:first|second|third|fourth|[1-4](?:st|nd|rd|th)?)(?: quarters?)?)"
_POINT = re.compile(
    rf"\b(?:(?P<start>entering|going into|heading into|going to|at the start of|to start)"
    rf"|after|through|(?:at|from) the end of|at|end of|following) (?:the )?"
    rf"(?P<when>half ?time|half|first half|second half|{_QUARTER})\b"
)
_TRAILING = r"(?:trailing|trailed|trails?|down|behind)"
_LEADING = r"(?:leading|led|up|ahead)"
_NUMBER = (
    r"(?:(at least|at most|more than|over|less than|under|exactly|as many as) )?"
    r"(\d{1,2}|double digit)(\+| or more| or less| or fewer)?(?: points?| pts?)?"
)
_STATE = re.compile(
    rf"\b(?:(?:when|after|while|despite|from|once|if|where) )?"
    r"(?:(?:they|the team|his team|(?P<opponent>(?:(?:their|its|the) )?opponents?)) )?"
    r"(?:(?:is|are|was|were|being|fell|went) )?"
    rf"({_TRAILING}|{_LEADING}|tied)(?: (?:by )?{_NUMBER})?(?= |$)"
)
_AMOUNT = re.compile(
    rf"\b(?=(?:[a-z]+ )*(?:\d{{1,2}}\+? (?:points?|pts?)|double digit)\b){_NUMBER} "
    r"(?=(?:blown )?(?:leads?|deficits?|comebacks?)\b)"
)
_COMEBACK = r"(?:comebacks?|come back|came back|overcame|overcoming|overcome)"
_BLOWN = r"(?:(?:blown|blows?|blew|blowing|squandered|squandering) (?:an? |the )?leads?)"


def _checkpoint(text):
    matches = list(_POINT.finditer(text))
    if len(matches) > 1:
        raise Clarification("Choose one checkpoint for the lead or deficit.")
    if matches:
        m = matches[0]
        phrase = m["when"]
        if "half" in phrase:
            if bool(m["start"]) != (phrase == "second half"):
                raise Clarification(
                    "Choose halftime, after the first quarter or entering the fourth."
                )
            number = 2
        else:
            number = next(
                n
                for n, word in enumerate(("first", "second", "third", "fourth"), 1)
                if word in phrase or str(n) in phrase
            )
            if m["start"]:
                number -= 1
        if number not in (1, 2, 3):
            raise Clarification("Choose a checkpoint after one, two or three quarters.")
        return _clean(text[: m.start()] + " " + text[m.end() :]), ("q1", "halftime", "q3")[
            number - 1
        ]
    if re.search(r"\bhalf ?time (?=(?:comeback|deficit|lead|blown))", text):
        return re.sub(r"\bhalf ?time\b", "", text, count=1), "halftime"
    return text, "max"


def checkpoint_metric(text):
    """A signed scoring margin includes both teams' deficits and ties."""
    measure = r"(?:point differential|scoring margin|margin)"
    text = re.sub(r"\bteam differential\b", "team point differential", text)
    if re.search(rf"\bhalf ?time {measure}\b", text):
        return re.sub(rf"\bhalf ?time ({measure})\b", r"\1", text), "halftime_margin"
    if not (m := _POINT.search(text)) or not re.search(rf"\b{measure} $", text[: m.start()]):
        return None
    words, point = _checkpoint(text)
    return words, f"{point}_margin"


def _threshold(stat, number, notes):
    prefix, amount, suffix = number or (None, None, None)
    if amount is None:
        return Threshold(stat=stat, min_value=1)
    maximum = stat.startswith("max_")
    if prefix and suffix:
        raise Clarification("Give a single bound for the lead or deficit.")
    value = 10 if amount == "double digit" else int(amount)
    if not value:
        raise Clarification("Use tied for an even score, or specify a positive lead or deficit.")
    if prefix in ("at most", "less than", "under") or suffix in (" or less", " or fewer"):
        if maximum:
            raise Clarification("Do you mean the maximum margin or a specific score checkpoint?")
        return Threshold(
            stat=stat, min_value=1, max_value=value, strict_max=prefix in ("less than", "under")
        )
    if prefix == "exactly" and maximum:
        raise Clarification("Do you mean the maximum margin or a specific score checkpoint?")
    if prefix in ("as many as", "exactly") or (
        not maximum and not prefix and not suffix and amount != "double digit"
    ):
        notes.append(f"Using exactly {value} points at this checkpoint.")
        return Threshold(stat=stat, min_value=value, max_value=value)
    if maximum and not prefix and not suffix and amount != "double digit":
        notes.append(f"Using an in-game margin of at least {value} points.")
    return Threshold(stat=stat, min_value=value, strict_min=prefix in ("more than", "over"))


def _state_actor(prefix):
    """Bind a repeated team as the actor of the score clause before removing it."""
    clubs = list(_club_mentions(prefix))
    if not clubs or prefix[clubs[-1].end() :].strip():
        return prefix, False
    actor = clubs.pop()
    intro = re.search(
        r"\b(?:when|if|after|while|where|despite) (?:the )?$", prefix[: actor.start()]
    )
    if actor["vs"] or not intro:
        return prefix, False
    name = actor["name"]
    code = TEAM_ALIASES.get(name, name)
    subjects, opponents = set(), set()
    for team in clubs:
        (opponents if team["vs"] else subjects).add(TEAM_ALIASES.get(team["name"], team["name"]))
    scope = prefix[: intro.start()]
    if (
        not subjects
        and not opponents
        and re.fullmatch(
            r"(?:(?:which|what|list|show|the|all|games?|how|many|nba|times?|did|in|\d{4}-\d\d) *)+",
            scope.strip(),
        )
    ):
        return scope + name, False
    if code in subjects and code not in opponents:
        return scope, False
    if code in opponents and code not in subjects:
        return scope, True
    if not opponents and len(subjects) == 1:
        return scope + " against " + name, True
    raise Clarification(
        "Whose lead is this? Use 'his team' or 'the opponent' and name the matchup separately."
    )


_WHOLE = re.compile(
    r"\b(?:(?:when|where|that|in which|if|while|saw|after) )?"
    r"(?:(?P<both>both teams|neither team|neither side|both sides) "
    r"|(?:(?:they|his team|their team) )?(?:never|without|did not|didn't) (?:ever )?)"
    r"(?P<verb>led|lead|leading|trailed|trail|trailing|(?:fell|fall|falling) behind|ahead|behind)"
    r"(?! (?:players?|scorers?|scoring|rebounders?|in (?:points|assists|rebounds))\b)"
    rf"(?: (?:by )?{_NUMBER})?(?=$| )"
)


def _whole_game(text, match, notes):
    """Peak margins can establish independent existence, including its complement."""
    _matching_step(text, *match.span())
    remainder = _clean(text[: match.start()] + " " + text[match.end() :])
    both = match["both"]
    prefix, n, suffix = match.groups()[-3:]
    remainder, point = _checkpoint(remainder)
    if point != "max":
        if (
            not both
            or not both.startswith("neither")
            or n
            and not (prefix or suffix or n == "double digit")
        ):
            raise Clarification(
                "Choose a single team's checkpoint margin or a bound for both sides."
            )
    remainder = _clean(re.sub(r"\bat (?:any|some|1) point\b", "", remainder))
    if _TRIGGER.search(remainder) or re.search(
        r"\b(?:quarters?|halves|half|q[1-4]|minutes?|seconds?|overtime|before|then|until|while)\b",
        remainder,
    ):
        raise Unsupported("A period-specific or ordered sequence requires a scoring timeline.")
    if re.search(r"\b(?:opponents?|opposing team) $", text[: match.start()]):
        raise Clarification("Which team should meet this score condition?")
    opposite = not both or both.startswith("neither")
    if not both and re.search(r"\b(?:which|what) teams? (?:never|did not)", text):
        raise Clarification(
            "List teams with one such game or teams that never reached the margin all season?"
        )
    if prefix == "as many as":
        raise Clarification("Specify a minimum lead for either team.")
    fields = (
        (f"{point}_lead", f"{point}_deficit")
        if both
        else (
            ("max_deficit",)
            if "trail" in match["verb"] or "behind" in match["verb"]
            else ("max_lead",)
        )
    )
    if prefix in {"at most", "less than", "under", "exactly"} or suffix in {
        " or less",
        " or fewer",
    }:
        raise Clarification("Give a single threshold the lead must reach or never reach.")
    base = _threshold(fields[0], (prefix, n, suffix), notes)
    if opposite:
        # The complement of exceeding 10 is <=10. The complement of
        # reaching 10 is <10. No lead at all is a maximum of zero.
        limit = {
            "max_value": base.min_value if n else 0,
            "strict_max": bool(n and not base.strict_min),
        }
    else:
        limit = {"min_value": base.min_value, "strict_min": base.strict_min}
    if both and point == "max":
        notes.append("Checking each team's game high independently, in either order.")
    return remainder, [Threshold(stat=field, **limit) for field in fields], None


def _checkpoint_pair(text, notes):
    """Accept conjunctions of stated checkpoints without inferring a path between them."""
    states = list(_STATE.finditer(text))
    points = list(_POINT.finditer(text))
    if len(points) != 2 or not 1 <= len(states) <= 2:
        return None
    start = states[0].start()
    end = points[-1].end()
    second = states[-1] if len(states) == 2 else None
    if (
        states[0].end() + 1 != points[0].start()
        or (second and second.end() + 1 != points[1].start())
        or text[points[0].end() : second.start() if second else points[1].start()]
        not in (" and ", " but ")
        or any(m["opponent"] for m in states)
        or (not second and states[0][4])
    ):
        return None
    _matching_step(text, start, end)
    before, opponent = _state_actor(text[:start])
    if opponent:
        raise Clarification("State both checkpoint scores from the selected team's perspective.")
    left = _clean(before + " " + text[end:])
    if _TRIGGER.search(left):
        return None
    tests = []
    labels = set()
    for m, at in zip([states[0], states[-1]], points, strict=True):
        _, period = _checkpoint(at[0])
        if period in labels:
            raise Clarification("Choose different checkpoints for these two conditions.")
        labels.add(period)
        tests.extend(_score_tests(period, _direction(m[2]), m.groups()[2:], notes))
    return left, tests, None


def _direction(phrase):
    if phrase == "tied":
        return "tied"
    return "deficit" if re.fullmatch(_TRAILING, phrase) else "lead"


def _score_tests(point, side, number, notes):
    if side == "tied":
        if point == "max" or (number and number[1]):
            raise Clarification("At which quarter end should the scores be level?")
        return [Threshold(stat=f"{point}_{s}", max_value=0) for s in ("lead", "deficit")]
    return [_threshold(f"{point}_{side}", number, notes)]


def extract_state(text, notes):
    """Return residual words, state predicates, and any inherent final result."""
    if re.search(r"\bwire to wire\b", text):
        raise Clarification(
            "Do you mean never trailing? An uninterrupted lead also requires checking every tie."
        )
    text = re.sub(r"\bdouble digits\b", "double digit", text)
    text = re.sub(r"\b(?:falling|fall|fell) behind\b", "trailing", text)
    text = re.sub(r"\bbeen (?=down |behind |up |ahead |trailing |leading )", "", text)
    text = re.sub(r"\bbut (?:still )?(?=came back|come back|blew|lost|won)", " ", text)
    text = re.sub(
        r"\b(?:how many|number of) leads? of ((?:(?:at least|more than|over) )?\d{1,2}\+?)"
        r"(?: points?)? (did|does|do|has|have) (.+?) (?:lose|lost|blow|blown|squander)\b",
        r"how many \1 point blown leads \2 \3",
        text,
    )
    text = re.sub(
        r"\b(\d{1,2}) (?:points?|pts?) (or more|or fewer|or less)\b", r"\1 \2 points", text
    )
    if match := _WHOLE.search(text):
        return _whole_game(text, match, notes)
    text = re.sub(
        rf"\b(winning|losing) (?=(?:(?:by )?{_NUMBER} )?(?:at (?:the )?(?:half|end)|"
        r"entering |going into |after (?:the )?"
        r"(?:first|second|third|[1-3](?:st|nd|rd)?|q[1-3])\b))",
        lambda m: "leading " if m[1] == "winning" else "trailing ",
        text,
    )
    if not _TRIGGER.search(text) or re.search(r"\b(?:comeback series|series comeback)\b", text):
        return None
    text = re.sub(
        r"\bleads? (?:(?:were|was|have been|has been) )?(blown|squandered)\b",
        "blown leads",
        text,
    )
    text = re.sub(
        r"\b(?<!blown )(?<!squandered )(?<!blew )leads? "
        r"(?=by (?:\d|at least|over|more than|double digit)"
        r"|at (?:the )?half|after q[1-3])",
        "leading ",
        text,
    )
    text = re.sub(r"\bfewer than\b", "less than", text)
    text = re.sub(
        r"\b(trailed|led) by (?:the )?most points (?:and|but) (?:still )?(won|lost)\b",
        lambda m: ("largest deficit" if m[1] == "trailed" else "largest lead") + " " + m[2],
        text,
    )
    # "Put up 20 points" and "gave up 20" are production, not an advantage.
    text = re.sub(r"\b(?:put|puts|putting) up\b", "scored", text)
    text = re.sub(r"\b(?:give|gives|gave|giving) up\b", "allowed", text)
    if not _TRIGGER.search(text):
        return None
    if re.search(r"\b(?:series|3 1|3 0|2 0|[123]-[012])\b", text):
        raise Clarification("Choose a lead within one game or a playoff series result.")
    text = re.sub(r"\b(?:in )?(?:the )?(nba finals|playoff) history\b", r"in the \1 all time", text)
    text = re.sub(r"\b(?:and|but) (?:still )?(won|lost|win|lose)\b", r"\1", text)
    text = re.sub(
        r"\b(?:from )?((?:(?:at least|over|more than) )?\d{1,2}\+?)(?: points?)? "
        r"(down|behind|ahead|up)\b",
        r"\2 by \1",
        text,
    )
    text = re.sub(
        r"\b(came back|come back|comebacks?) from "
        r"((?:(?:at least|more than|over) )?\d{1,2}\+?(?: or more)?)(?: points?)?(?= |$)"
        r"(?! (?:point )?deficits?\b)",
        r"\1 from down by \2",
        text,
    )
    text = re.sub(
        r"\bleads? (did|does|do|has|have) (.+?) (?:blow|blown|squander|squandered)\b",
        r"blown leads \1 \2",
        text,
    )
    text = re.sub(
        r"\b(blew|blown|squandered) (?:the )?(most|fewest) "
        r"(?=(?:(?:\d+|double|halftime) |leads?\b))",
        r"\2 \1 ",
        text,
    )
    text = re.sub(
        r"\b(blew|squandered) (?:the )?(biggest|largest|greatest) lead\b",
        r"\2 blown lead",
        text,
    )
    if re.search(r"\bafter half ?time\b", text):
        raise Clarification("Choose the score at halftime or a margin during the second half.")
    if re.search(r"\b(?:first|second|[12](?:st|nd)?) half (?:comebacks?|leads?|deficits?)\b", text):
        raise Clarification(
            "Do you mean the halftime score or the largest margin during that half?"
        )
    if re.search(r"\b(?:fourth|4th|q4) (?:quarter )?comebacks?\b", text):
        raise Clarification(
            "Do you mean a deficit entering the fourth, or the largest deficit during it?"
        )
    if re.search(
        r"\b(?:\d+ (?:seconds?|minutes?) (?:left|remaining|to go)|(?:final|last) \d+ minutes?)\b",
        text,
    ):
        raise Unsupported("Scores at an exact time require a complete scoring timeline.")
    if pair := _checkpoint_pair(text, notes):
        return pair
    text, each = re.subn(
        r"\b(?:at the end of|after) (?:each of |all (?:of )?)(?:the )?first 3 quarters\b", " ", text
    )
    text, point = _checkpoint(text)
    if each:
        if point != "max" or each > 1:
            raise Clarification("Do you mean the score at all three quarter breaks?")
        point = "each"
    if re.search(
        r"\b(?:in|during) (?:the )?(?:q[1-4]|\w+ quarter|\w+ half|overtime|ot)\b", text
    ) and not (
        re.search(r"\b(?:records?|wins?|won|lost|losses) in (?:overtime|ot)\b", text)
        and not re.search(r"\b(?:in|during) (?:the )?(?:q[1-4]|\w+ quarter|\w+ half)\b", text)
    ):
        raise Unsupported("A maximum within a particular period requires a full scoring timeline.")
    text, any_time = re.subn(
        r"\b(?:at (?:any|some|1) point|at some stage|during (?:the )?game|"
        r"in (?:the )?game at any point)\b",
        " ",
        text,
    )
    if point != "max" and any_time:
        raise Clarification("Choose either the checkpoint score or the maximum during the game.")
    text = _clean(text)
    after = re.search(rf"\b(leads?|deficits?|comebacks?) of {_NUMBER}(?= |$)", text)
    number = None
    if after:
        number = after.groups()[1:]
        text = text[: after.start()] + after[1] + text[after.end() :]
    amount = _AMOUNT.search(text)
    if amount:
        if number:
            raise Clarification("Which score margin should apply?")
        number = amount.groups()
        text = _clean(text[: amount.start()] + " " + text[amount.end() :])
    comeback = bool(re.search(rf"\b{_COMEBACK}\b", text))
    blown = bool(re.search(rf"\b{_BLOWN}\b", text))
    if comeback and blown:
        raise Clarification("Which team's perspective should define the result?")
    inherent = "W" if comeback else "L" if blown else None
    side = "deficit" if comeback else "lead" if blown else None
    states = list(_STATE.finditer(text))
    if len(states) > 1:
        if " or " in text:
            raise Clarification("Which single score condition should qualify the games?")
        raise Unsupported(
            "Sequences of multiple leads and deficits require ordered scoring histories."
        )
    if states:
        match = states[0]
        _matching_step(text, *match.span())
        opponent, phrase, prefix, n, suffix = match.groups()
        before, named_opponent = _state_actor(text[: match.start()])
        if n and number:
            raise Clarification("Which score margin should apply?")
        if n:
            number = (prefix, n, suffix)
        implied = _direction(phrase)
        if (opponent or named_opponent) and implied != "tied":
            implied = "lead" if implied == "deficit" else "deficit"
            notes.append("An opponent's lead is the selected team's deficit, and vice versa.")
        if side and implied != side:
            raise Clarification("Is this a win from behind or a loss after leading?")
        side = implied
        text = _clean(before + " " + text[match.end() :])
    noun = re.search(r"\b(?:after |from |despite )?(?:an? |the )?(leads?|deficits?)\b", text)
    if noun:
        implied = noun[1].rstrip("s")
        if side and side != implied:
            raise Clarification("Specify one lead or deficit condition.")
        side = implied
        text = _clean(text[: noun.start()] + " " + text[noun.end() :])
    if side is None:
        return None
    if point == "max" and not (number or inherent or noun or any_time):
        raise Clarification("Choose a specific checkpoint or an in-game lead or deficit threshold.")
    if point == "each":
        tests = [
            t
            for label in ("q1", "halftime", "q3")
            for t in _score_tests(label, side, number, notes)
        ]
    else:
        tests = _score_tests(point, side, number, notes)
    if inherent:
        text = re.sub(
            rf"\b(?:after )?(?:{_COMEBACK}|blown|blows?|blew|blowing|squandered|squandering)\b",
            " ",
            text,
        )
        notes.append(
            "A comeback means a final win after trailing."
            if inherent == "W"
            else "A blown lead means a final loss after leading."
        )
    return _clean(text), tests, inherent
