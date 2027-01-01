"""Shared lexical rules. Only known vocabulary and resolved identities may be consumed."""

import re
import unicodedata
from collections.abc import Callable

from nbatools.data.identity import entity_resolution
from nbatools.data.identity.aliases import NEVER_AUTO_RESOLVE_LAST_NAMES

Resolver = Callable[[str], int | None]


class Clarification(ValueError):
    """Several readings could produce different answers."""


class PlayerChoice(Clarification):
    """Point to one ambiguous mention, even in a question with other names."""

    def __init__(self, phrase: str, message: str, *, needs_id=False):
        # A normalized mention is a hint, never a replacement span.
        self.clause = phrase if len(phrase) <= 120 else None
        self.resolve_as = "player_id" if needs_id else "player"
        super().__init__(message)


class Unsupported(ValueError):
    """An expressed condition cannot be represented safely."""


class Unresolved(Unsupported):
    """An unrecognized word group, distinct from an unsupported operation."""

    def __init__(self, clause: str):
        self.clause = clause[:120]
        super().__init__(
            f"Could not resolve “{self.clause}”. Check the name or edit that condition."
        )


def player_id(phrase: str, *, season: str | None = None) -> int | None:
    """Resolve a complete mention without choosing among people with the same name."""
    name = entity_resolution.resolve_player(phrase)
    candidates = name.candidates
    surname = entity_resolution.player_last_name_candidates(phrase) if " " not in phrase else []
    if surname and (len(surname) > 1 or phrase in NEVER_AUTO_RESOLVE_LAST_NAMES):
        candidates = surname
    if len(candidates) > 1 and season:
        # Some active slices predate the ledger. Absence there cannot resolve a collision.
        covered = [n for n in candidates if entity_resolution.player_seasons_for_name(n, [season])]
        candidates = covered or candidates
    if len(candidates) > 1 or phrase in NEVER_AUTO_RESOLVE_LAST_NAMES:
        # An arbitrary prefix of the league directory may omit every match on
        # the requested team. Only show examples when the whole list fits.
        message = "Which player? Please give the full name."
        if 1 < len(candidates) <= 3:
            message += f" Possible matches include {', '.join(candidates)}."
        raise PlayerChoice(phrase, message)
    if not candidates and phrase.count(" ") == 1:
        # A retained first-name alias can be paired with its full surname.
        first, last = phrase.split()
        alias = entity_resolution.resolve_player(first)
        if alias.is_confident and alias.source in {"nickname", "alias"}:
            if alias.resolved in entity_resolution.player_last_name_candidates(last):
                candidates = [alias.resolved]
    if not candidates:
        return None
    ids = entity_resolution.player_ids_for_name(candidates[0])
    if len(ids) > 1:
        raise PlayerChoice(
            phrase, "Several players share that name. Choose a player ID.", needs_id=True
        )
    return int(next(iter(ids))) if ids else None


_NUMBERS = dict(
    enumerate(
        (
            "zero one two three four five six seven eight nine ten eleven twelve thirteen "
            "fourteen fifteen sixteen seventeen eighteen nineteen"
        ).split()
    )
)
_NUMBERS.update(
    {
        i * 10: word
        for i, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)
    }
)
_BY_NAME = {word: str(n) for n, word in _NUMBERS.items()}


def normalize(query: str) -> str:
    # NFKD decomposes ≠ into "=" and a combining slash, which accent removal erases.
    text = unicodedata.normalize("NFKD", query.casefold().replace("≠", "!="))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub("[‐‑‒–—−]", "-", text).replace("’", "'").replace("≥", ">=").replace("≤", "<=")
    text = re.sub(r"\bw/o(?=\s|$)", "without", text)
    text = re.sub(r"\bw/(?=\s)", "with", text)
    text = text.replace("!=", "≠")
    text = re.sub(r"(?<=[a-z])\.", "", text)
    # A grouped count is one number. Commas between separate quantities
    # or ten-digit game IDs still delimit the list.
    text = re.sub(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?!\d|,\d)", lambda m: m[0].replace(",", ""), text)
    text = re.sub(r"'s\b|(?<=s)'(?!\w)|[!?,:;]|\.(?!\d)", " ", text)
    text = text.replace("(", " ( ").replace(")", " ) ")
    # Preserve the subtraction sign before normalizing compound words.
    text = re.sub(
        r"\b(with|without)((?: [a-z']+){1,5} +)? *- *(?=with(?:out)?\b)", r"\1\2 minus ", text
    )
    text = re.sub(r"(?<=\w)\s*-\s*(?=[a-z])", " ", text)
    text = re.sub(r"\b((?:19|20)\d\d) *[-/] *(\d{2}|\d{4})\b", r"\1-\2", text)
    # A hyphen inside a rating cutoff joins the adjective to its count.
    # Keep spaced negatives, date ranges and arithmetic signs intact.
    text = re.sub(r"\b(top|bottom)-(?=\d+\s+(?:defenses|offenses)\b)", r"\1 ", text)
    # Hyphenated and written compound numerals are one value.
    text = re.sub(
        r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety) "
        r"(one|two|three|four|five|six|seven|eight|nine)\b",
        lambda m: str(int(_BY_NAME[m[1]]) + int(_BY_NAME[m[2]])),
        text,
    )
    text = re.sub(r"\b(?:" + "|".join(_BY_NAME) + r")\b", lambda m: _BY_NAME[m[0]], text)

    def multiple(m):
        factor = int(m[1]) if m[1] not in (None, "a") else 1
        return str(factor * (100 if m[2] == "hundred" else 1000))

    text = re.sub(r"\b(?:([1-9]\d?|a) )?(hundred|thousand)\b", multiple, text)
    return " ".join(text.split())


def unique(options, message: str, default=None):
    values = set(options)
    if len(values) > 1:
        raise Clarification(message)
    return next(iter(values), default)


GAME_DATES = re.compile(r"^(?:when|(?:on )?(?:what|which) (?:dates?|days?)) (?:did|have|has) ")


def _outcome_words(text: str, notes: list[str] | None) -> str:
    """Direct result counts and individual margin rankings have different actors."""
    from nbatools.interpretation.measures import COMPARISON
    from nbatools.interpretation.subjects import rank_club_games

    if not re.search(r"\b(?:win|won|los|victor|defeat|games? (?:were |are )?(?:by|decided))", text):
        return text
    text = re.sub(r"\blose by\b", "losses by", text)
    text = re.sub(
        r"\b(teams?) (?:winning|losing) (?=(?:the )?(?:most|fewest) games by )",
        lambda m: m[1] + " " + ("won " if "winning" in m[0] else "lost "),
        text,
    )
    text = re.sub(r"\b(won|lost) a game by\b", r"\1 by", text)
    if re.search(r"\bhow many teams (?:(?:had|have|won|lost) )?(?:the )?(?:most|fewest)\b", text):
        raise Clarification("Rank teams by their results or count teams meeting a threshold?")
    text = re.sub(
        r"\b(teams|players) that (?=(?:won|lost) (?:the )?(?:most|fewest) "
        r"(?:(?:home|road|away) )?games by )",
        r"\1 ",
        text,
    )
    text = re.sub(r"\bgames (?:were|are) decided by\b", "games decided by", text)
    text = re.sub(r"\bby (?:a )?margin of (?=\d)", "by ", text)
    text = re.sub(
        r"\b(wins?|won|losses|lost|games?) by double digits\b", r"\1 by at least 10 points", text
    )
    # An unqualified count of wins/losses by a margin ranks teams. Keep
    # named subjects and explicit player counts on the ordinary path.
    text = re.sub(
        r"^(?:who (?:has|had|have) (?:the )?)?((?:most|fewest) (?:(?:home|road|away) )?"
        rf"(?:wins|losses|games (?:won|lost|decided)) by )(?=(?:(?:{COMPARISON}) *)?\d)",
        r"teams \1",
        text,
    )
    if re.match(r"^(?:most|fewest) games by \d+\+?(?: points?)?(?:$| in | \d{4})", text):
        raise Clarification("Count wins, losses or all games by that margin?")
    text = rank_club_games(text)

    def margin_rank(match):
        before, degree, after, competition, venue, outcome = match.groups()
        losing = outcome.startswith(("loss", "defeat"))
        if before and after:
            raise Clarification("How many games should I rank by margin?")
        if degree in {"worst", "bottom"} and not losing:
            raise Clarification("Do you want the smallest winning margins or the largest losses?")
        if degree in {"best", "top"} and losing:
            raise Clarification("Rank losses by the largest or smallest losing margin?")
        if degree in {"best", "top"} and notes is not None:
            notes.append("Ranking individual wins by the largest final scoring margin.")
        number = before or after
        order = "lowest" if losing else "highest"
        if not number and outcome in {"win", "victory", "defeat", "loss"}:
            number = "1"
        limit = (("bottom " if losing else "top ") + number + " ") if number else ""
        result = "losses" if losing else "wins"
        games = f"{limit}{order} team margin games in {venue or ''}{result}"
        return f"{games} {competition}".strip() if competition else games

    return re.sub(
        r"\b(?:(?<!-)(?:(?:top|bottom) )?(\d{1,3}) )?"
        r"(biggest|largest|worst|best|top|bottom) (?:(\d{1,3}) )?(?:team )?"
        r"((?:regular season|playoff|postseason) )?((?:home|road|away|neutral) )?"
        r"(loss(?:es)?|wins?|victor(?:y|ies)|defeats?)\b"
        r"(?! (?:loss|percent(?:age)?|rate|pct|records?|streak|"
        r"totals?|leaders?|leaderboard|ratio)\b|%)"
        r"(?: by (?:scoring )?margin\b)?",
        margin_rank,
        text,
    )


def question_words(text: str, notes: list[str] | None = None) -> str:
    """Normalize the wording of complete clauses, leaving their order and limits intact."""
    # Resolve courtesy words before any full-clause specialist sees the text.
    text = re.sub(r"^(?:please |(?:can|could|would) you )+|(?: please)+$", "", text).strip()
    text = re.sub(r"^(?:give|tell) me ", "", text)
    if re.search(r"\bduring(?: the| his| their| a)?$", text):
        raise Clarification("What date, period or games should the question cover?")
    text = re.sub(r"\bat home\b", "home", text)
    text = re.sub(r"\bits (?=(?:first|last|past) \d+ games?\b)", "their ", text)
    text = re.sub(r"^what the (?=(?:nba )?league average\b)", "what is the ", text)
    text = re.sub(r"\bgame by game (?:stats|statistics|numbers|results)\b", "game log", text)
    text = re.sub(
        r"\b(?:ast|assists?)(?:\s*/\s*(?:to|tov|turnovers?)\b(?: ratio)?|"
        r" (?:to )?(?:to|tov|turnovers?) ratio\b)",
        "assists to turnovers ratio",
        text,
    )
    text = re.sub(r"\b(?:recorded|posted|logged) (?=(?:the )?(?:most|fewest) )", "had ", text)
    text = re.sub(r"\bppg allowed\b", "points allowed per game", text)
    text = re.sub(
        r"\b(?:allow(?:ed|ing|s)?|conceded|gave up|gives? up|giving up) "
        r"(?:the )?(fewest|most|lowest|highest) ppg\b",
        r"\1 points allowed per game",
        text,
    )
    text = re.sub(r"^(?:(?:rank|show|list) )?(?:the )?((?:top|bottom) \d+ )", r"\1", text)
    # Move a leading season only when it scopes the whole question.
    text = re.sub(
        r"^(?:in|during|for) (?:the )?((?:19|20)\d\d-\d\d(?: (?:regular season|playoffs))?) "
        r"((?:what|who|which|how|when|show|compare|rank|top|bottom)\b.+)$",
        r"\2 in \1",
        text,
    )
    text = re.sub(
        r"^(?:when was )?(?:the )?(first|last|most recent) time ", r"when did \1 game ", text
    )
    text = re.sub(r"\b(?:on |with )?no rest\b", "on 0 days rest", text)
    text = re.sub(r"\bor less\b", "or fewer", text)
    text = re.sub(r"^least\b", "fewest", text)
    text = re.sub(r"\blead (?=scorer|rebounder|shot blocker)", "leading ", text)
    text = re.sub(r"\branks (?=among|in |by )", "rank ", text)
    text = re.sub(
        r"\b(3 point|3pt|3p|free throw|field goal) shooters?\b",
        lambda m: "player " + {"free throw": "ft%", "field goal": "fg%"}.get(m[1], "3p%"),
        text,
    )
    if re.search(r"\b(?:3 point|3pt|3p) (?:leaders?|leaderboard)\b", text):
        raise Clarification("Rank by three-pointers made or three-point percentage?")
    text = re.sub(r"\b(best|worst) shooting game\b", r"\1 fg% game", text)
    text = re.sub(r"^how (?:does|did) (.+?) play (with|without|against) ", r"\1 stats \2 ", text)
    text = re.sub(
        r"\bwhen neither (.+?) nor (.+?) (?:played|plays?|play)\b", r"without \1 and \2", text
    )
    text = re.sub(
        r"\b(?:biggest|largest) (?:blowout|margin of victory|winning margin)\b",
        "highest team margin in a game in wins",
        text,
    )
    text = re.sub(r"\b(most|fewest) games played\b", r"\1 game count", text)
    text = re.sub(
        r"^(when did .+?) (play|meet|face) (.+?) (first|last)(?=$| (?:in )?(?:19|20)\d\d\b)",
        r"\1 \4 \2 \3",
        text,
    )
    text = re.sub(r"\b(?:didn't|didnt) play\b", "did not play", text)
    text = re.sub(r"\b(?:doesn't|doesnt) play\b", "not playing", text)
    text = re.sub(r"\bnumbers(?= (?:when|with|without|in|against)|$)", "stats", text)
    text = re.sub(r"\b(?:3s|3's|treys)\b", "threes", text)
    text = re.sub(r"\b(\d+) plus (?!minus\b)(?=[a-z])", r"\1+ ", text)
    text = re.sub(
        r"\b(?:dished|handed) out (?=(?:at least )?\d+[+]? (?:or more )?(?:assists|ast|dimes)\b)",
        "",
        text,
    )
    text = re.sub(
        r"\b(?:hit|made|makes|hits|sank|drained) (?:the )?"
        r"(?=(?:most|fewest) (?:threes|3 pointers|3pm|field goals|free throws)\b)",
        "",
        text,
    )
    text = re.sub(
        r"\b(?:just |only )?(?:in )?games (?:against|facing) (?:each other|1 another)\b",
        "head to head",
        text,
    )
    text = re.sub(r"\bwhen they (?:faced|played) (?:each other|1 another)\b", "head to head", text)
    text = re.sub(r"\b(this|last|previous) year\b", r"\1 season", text)
    text = re.sub(r"\brookie year\b", "rookie season", text)
    text = re.sub(r"\b(\d+) attempts? min(?:imum)?\b(?! (?:of )?\d)", r"minimum \1 attempts", text)
    text = re.sub(r"\b((?:19|20)\d\d-\d\d) season\b(?! (?:high|low)s?\b)", r"\1", text)

    def scoring_on(match):
        from nbatools.interpretation.calendar import CALENDAR_SCOPE

        target = text[match.end() :].lstrip()
        link = "on" if CALENDAR_SCOPE.match(target) or re.match(r"\d{1,2}/", target) else "against"
        return f"scored the {match[1]} points {link}"

    text = re.sub(r"\b(?:scores|scored|score) (?:the )?(most|fewest) on\b", scoring_on, text)
    text = re.sub(
        r"\b(?:scores|scored|score) (the )?(most|fewest)(?= (?:on|against|in|per|vs|last)\b|$)",
        r"scored \1\2 points",
        text,
    )
    text = re.sub(
        r"^(?:how many|how much|what) (did|does|do|has|have) (.+?) (score|scored)\b(?! \d)",
        r"how many points \1 \2 \3",
        text,
    )
    text = re.sub(
        r"\b(?:who|which team) (?:has |have )?(won|lost|wins|loses) the (most|fewest) games\b",
        lambda m: f"teams {'wins' if m[1] in {'wins', 'won'} else 'losses'} {m[2]} games",
        text,
    )
    text = re.sub(r"\bas (?:the )?(home|road|away) team\b", r"\1", text)
    text = re.sub(
        r"\b(?:held|holds?|holding) (?:their |the )?opponents? (?:to )?"
        r"(?=under |below |less than |fewer than |at most )",
        "allowed ",
        text,
    )
    text = re.sub(
        r"\b(when|while|record) (?:they )?(?:allow(?:ed|s|ing)?|gave up|gives? up|giving up) ",
        lambda m: ("record " if m[1] == "record" else "") + "when opponents scored ",
        text,
    )
    text = re.sub(
        r"^(?:which team|team that|teams that) (wins?|won|lost|loses?) (?:the )?"
        r"((?:1st|2nd|3rd|4th|first|second|third|fourth) (?:quarter|half)) "
        r"(?:the )?(most|fewest)\b",
        lambda m: (
            f"teams with the {m[3]} " + ("won" if m[1].startswith("w") else "lost") + f" {m[2]}s"
        ),
        text,
    )
    text = re.sub(r"\bdoes not play\b", "did not play", text)
    text = re.sub(
        r"^who (did|have|has) (.+?) (?:play(?:ed)?|face[ds]?)\b(?! (?:for|against|with))",
        r"which teams \1 \2 play against",
        text,
    )
    text = re.sub(
        r"^who (does|did|has) (.+?) (play(?:ed)?) for\b", r"which teams \1 \2 \3 for", text
    )
    text = re.sub(
        r"^who (did|have|has) (.+?) (beat|defeat(?:ed)?|lose to|lost to)\b",
        r"which teams \1 \2 \3",
        text,
    )
    text = re.sub(
        r"^who (?:leads?|led) (?:the )?(east|west)(?:ern)?(?: conference)?\b",
        r"best record in the \1",
        text,
    )

    # The unknown in these questions is the opponent, not the scorer.
    def opponent_rank(m):
        verb, measure = m[2], m[4]
        mode = "average " if verb.startswith("averag") or " per game" in measure else "total "
        if re.search(r"%|\b(?:pct|percentage)\b", measure):
            mode = ""
        return f"{m[1]} {m[3]} {mode}{measure} by opponent"

    text = re.sub(
        r"^(?:what|which) (?:team|opponent) (?:did|does|has) (.+?) "
        r"(score|scored|average|averaged|have|had) (?:the )?(most|fewest|highest|lowest) "
        r"(.+?) (?:against|vs|versus)(?= |$)",
        opponent_rank,
        text,
    )
    text = re.sub(r"\bwith & without\b", "with and without", text)
    text = re.sub(r"\b(highest|lowest) scoring bench\b", r"\1 team bench points", text)
    text = re.sub(r"\b(?:which|what) bench\b", "which team bench", text)
    text = re.sub(r"\bbench units?\b", "team bench", text)
    text = re.sub(r"\bin a losing (?:effort|game)\b", "in a loss", text)
    text = re.sub(r"\bin a winning (?:effort|game)\b", "in a win", text)
    text = re.sub(r"\bin (?:any (?:single )?|(?:the )?same )game\b", "in a game", text)
    text = re.sub(
        r"\bin (?:a|1|any) (?:single )?(playoff|postseason|regular season) game\b",
        r"in a game in the \1",
        text,
    )
    text = re.sub(
        r"^how many (\d+)\+? (point|assist|rebound|steal|block|turnover) performances "
        r"(?:were there|did players have)\b",
        r"how many performances \1+ \2s",
        text,
    )
    text = re.sub(r"\b(top|bottom) (\d+) scoring performances\b", r"\1 \2 scoring games", text)
    text = re.sub(r"\b(?:while )?playing for\b", "for", text)
    text = re.sub(r"\bplaying (with|without)\b", r"\1", text)
    text = re.sub(r"\blast night\b", "yesterday", text)
    # In a three-number game line, keep all three thresholds on one box.
    text = re.sub(
        r"(?<!\S)(\d{1,3})[-/](\d{1,2})[-/](\d{1,2}) (?=games?\b)",
        r"\1+ points \2+ rebounds \3+ assists ",
        text,
    )
    text = re.sub(
        r"\b(?:(?:in|throughout) (?:the )?(?:nba|league) history|ever)\b", "all time", text
    )
    # Remove only a verb paired with its own box credit. Keep the whole
    # comparison so that "or more" includes the boundary and keeps its order.
    quantity = r"(?:at least |at most |over |under )?\d+(?:\+| or more| or fewer)? "
    text = re.sub(
        rf"\b(?:make|makes|made|making) (?={quantity}"
        r"(?:threes|3 pointers|3pm|field goals|free throws)\b)",
        "",
        text,
    )
    text = re.sub(
        rf"\b(?:grab|grabs|grabbed|grabbing) (?={quantity}(?:rebounds?|boards|reb)\b)",
        "",
        text,
    )
    text = re.sub(
        r"\b(?:score|scored|scores|scoring) (?:in )?double (?:figures|digits)\b",
        "scored 10+ points",
        text,
    )
    text = re.sub(r"\bcareer averages\b", "career stats", text)

    text = _outcome_words(text, notes)
    text = re.sub(
        r"\b(highest|lowest) score\b(?! (?:gap|in the league))", r"\1 points in a game", text
    )
    text = re.sub(
        r"\b(?:scored|scores|score) (\d+\+?) (?:points )?the most\b",
        r"had the most games with \1 points",
        text,
    )
    text = re.sub(
        r"\b(this|last|previous) (postseason|playoffs)\b(?! teams?\b)", r"\1 season playoffs", text
    )
    text = re.sub(
        r"\b(?:h2h|play(?:ed)? against each other|fac(?:e|ed) each other)\b", "head to head", text
    )
    text = re.sub(
        r"\bwhen (.+?) (?:plays|played) (?:vs|versus|compared to) when he (?:sits|sat)\b",
        r"with and without \1",
        text,
    )
    text = re.sub(r"\b(?:on the road|away from home)\b", "away", text)
    text = re.sub(r"\bat home\b", "home", text)
    return text
