"""Translate explicit lists and grouped cutoffs without consuming legacy game tests."""

import re
from decimal import Decimal

from pydantic import ValidationError

from nbatools.engine import AnalysisRequest
from nbatools.engine.summary import ATTEMPTS
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.logic import compile_conditions
from nbatools.interpretation.measures import (
    BOUNDS,
    COMPARISON,
    METRICS,
    NUMBER,
    PER_GAME,
    STAT,
    canonicalize,
    extract_conditions,
)
from nbatools.interpretation.plans import count_stat_lines
from nbatools.interpretation.sequences import extract_window
from nbatools.statistics.stat_lines import MEASURES

_DIMENSION = r"team|season|venue|conference|division|month|opponent|outcome|round"
_AVERAGE = r"averag(?:e|ed|ing|es)|avg"
_MODE = rf"{_AVERAGE}|totals?"
AGGREGATE_TEST = re.compile(
    rf"(?<!\S)(?:({COMPARISON}) *)?({NUMBER})(\+| or more| or fewer)? ({STAT})\b"
)
_MINIMUM = re.compile(
    rf"\b(?:(?:over |in |across )?(?:(?:at least|min(?:imum)?(?: of)?) (\d+)|(\d+)(?: or more|\+))"
    r" (?:such |matching )?(games?|appearances?|gp|fga|fg3a|fta)\b)"
    rf"(?: (?:per|for each) ({_DIMENSION}))?"
)
_OPS = {">=": "ge", "<=": "le", ">": "gt", "<": "lt", "=": "eq", "!=": "ne"}
_GAME_BOUND = re.compile(
    r"\b(fewer than|less than|under|at most|no more than|more than|over) "
    r"(\d+) (?:such |matching )?(?:games?|appearances?|gp)\b"
)


def _bound(prefix):
    return next(sign for pattern, sign in BOUNDS.items() if re.fullmatch(pattern, prefix))


def _column(metric, mode):
    stat = METRICS[metric]
    if stat in MEASURES:
        return stat
    key = ("total_" if mode == "total" and metric not in PER_GAME else "avg_") + stat
    if key not in MEASURES:
        raise Unsupported(f"{stat} isn't a supported stat line column.")
    return key


def _check_unit(metric, explicit):
    # In "total points and APG" the total is inherited, hence overridden.
    # In "total APG" both units are explicit on the same measure.
    if explicit == "total" and (metric in PER_GAME or metric in MEASURES):
        raise Clarification("A total cannot also be a per-game value or a rate.")


def named_columns(text: str, metrics: list[str]) -> list[str]:
    """Bind each unit before deduplicating a named player's or team's measures."""
    # A trailing unit belongs to the field immediately before it. A leading
    # unit also supplies the default for following unqualified counting fields.
    text = re.sub(rf"\b({STAT}) per game\b", r"average \1", text)
    mode = pending = None
    keys = []
    for word in text.split():
        if word in {"total", "totals", "sum", "combined"} or re.fullmatch(_AVERAGE, word):
            unit = "average" if re.fullmatch(_AVERAGE, word) else "total"
            if pending and pending != unit:
                raise Clarification("Choose a total or a per-game average for each measure.")
            mode = pending = unit
        elif word in METRICS:
            _check_unit(word, pending)
            if word in PER_GAME:
                mode = "average"
            keys.append(_column(word, mode))
            pending = None
    if keys and pending:
        raise Clarification("Which statistic should use that calculation?")
    # A general request for 'stats' supplies a default list without tokens.
    return list(dict.fromkeys(keys)) if keys else [_column(k, mode) for k in metrics]


def aggregate_cutoff(match, mode, inherited=None):
    """Use the same columns, units and bounds in flat and grouped conditions."""
    prefix, n, suffix, metric = match.groups()
    if (prefix and suffix) or (not mode and metric not in PER_GAME and metric not in MEASURES):
        raise Clarification("Specify an average, a total, or an individual game condition.")
    col = _column(metric, mode)
    sign = _bound(prefix) if prefix else None
    if suffix:
        sign = "<=" if suffix == " or fewer" else ">="
    sign = sign or inherited
    if not sign or n == "no":
        raise Clarification("Give a comparison such as at least or under for the calculated value.")
    value = float(n.rstrip("%"))
    if n.endswith("%") and MEASURES[col].unit != "fraction":
        raise Clarification("Which rate is that percentage for?")
    if MEASURES[col].unit == "fraction" and (n.endswith("%") or (value > 1 and col != "fta_rate")):
        value = float(Decimal(n.rstrip("%")) / 100)
    return dict(column=col, op=_OPS[sign], value=value), sign


def _games(text):
    remaining, predicates = extract_conditions(text)
    indices = iter(range(len(predicates)))
    marked = re.sub("!", lambda _: f"!{next(indices)}", remaining)
    words, steps = compile_conditions(marked, predicates)
    if any(w not in {"in", "on", "the", "games", "with", "and"} for w in words) or not steps:
        raise Unsupported("Keep individual game tests separate from the calculated cutoffs.")
    return steps


def line_words(text):
    return canonicalize(text.replace("shooting percentages", "fg_pct fg3_pct ft_pct"))


def stat_line_cue(text):
    # A scope or a list after an explicit aggregate is distinct from a row
    # condition introduced by 'with', 'when', or a named player's performance.
    if re.match(
        rf"^(?:(?:rank|list|show) )?(?:players|teams) by {STAT}"
        rf"(?: (?:and )?{STAT})+ per game\b",
        text,
    ):
        return True
    if match := re.match(
        rf"^(?:(?:rank|list|show) )?(?:players|teams) by ({STAT})( per game)? "
        rf"(?:and )?(?:(?:{_MODE}) )?{STAT}\b",
        text,
    ):
        if match[2] or match[1] in PER_GAME or match[1] in MEASURES:
            return True
    return re.search(
        r"\b(?:stat lines?|include|including|win_pct and|and win_pct|"
        rf"(?:per|within each|for each|on each) (?:{_DIMENSION})|"
        rf"(?:{_MODE}) (?:({COMPARISON}) )?{NUMBER}\+? {STAT}|"
        rf"(?:{_MODE}) {STAT} (?:and )?(?:(?:{_MODE}) )?{STAT})\b",
        text,
    )


def _qualified_board(text):
    """Bind per-game qualifications to group means and keep game filters separate."""
    if m := re.fullmatch(
        r"(?:which|what) teams (?:are|were|went) (undefeated|unbeaten|winless) "
        r"(?:when|in games (?:when|with)) (.+)",
        text,
    ):
        games = re.sub(
            r"^(?:shooting|they shot) (\d+(?:\.\d+)?)(?: percent|%)( or better| or worse)?"
            r"(?: from (the field|3|the line))?(?= |$)",
            lambda shot: (
                {" or better": "at least", " or worse": "at most", None: "exactly"}[shot[2]]
                + " "
                + shot[1]
                + "% "
                + {"3": "fg3_pct", "the line": "ft_pct"}.get(shot[3], "fg_pct")
            ),
            m[2],
        )
        wins = 0 if m[1] == "winless" else 100
        return f"teams exactly {wins}% win_pct include wins and losses in games with {games}"
    if m := re.fullmatch(
        r"(?:who|which players?) (?:had|shot) (?:the )?(highest|lowest|best|worst) "
        r"(\w+) (?:on|with) ((?:(?:at least|minimum|min) )?\d+(?:\.\d+)?\+?) "
        r"(attempts|fga|fta|fg3a) (?:a|per) game(.*)",
        text,
    ):
        direction, metric, floor, attempts, tail = m.groups()
        if metric not in {"fg_pct", "fg3_pct", "ft_pct", "efg_pct"} or attempts not in (
            "attempts",
            ATTEMPTS[metric],
        ):
            raise Clarification("Specify matching attempts for the shooting rate.")
        direction = "highest" if direction in ("best", "highest") else "lowest"
        return (
            f"players {metric} average {floor} {ATTEMPTS[metric]}{tail} "
            f"rank by {direction} {metric}"
        )
    if m := re.fullmatch(
        rf"(?:who|which players?) (?:had|averaged) (?:the )?(most|fewest|highest|lowest) "
        rf"({STAT})( per game)?(.*\b(?:for each|within each|on each) (?:{_DIMENSION})\b.*)",
        text,
    ):
        direction = "top" if m[1] in ("most", "highest") else "bottom"
        per_game = m[3] or m[2] in PER_GAME or " averaged " in text
        mode = "average" if per_game or m[2] in MEASURES else "total"
        # The trailing "min N games for each team" may also bind the
        # floor. Keep the rank's peer group explicit in both cases.
        peer = re.search(rf"\b(?:for each|within each|on each) ({_DIMENSION})\b", m[4])
        return f"{direction} 1 players within each {peer[1]} by {mode} {m[2]}{m[4]}"
    if re.match(r"^(?:top|bottom) \d+ ", text) and (
        _GAME_BOUND.search(text)
        or re.search(
            rf"\b(?:{COMPARISON}) {NUMBER} (?:{STAT} per game|{'|'.join(PER_GAME)})\b", text
        )
    ):
        text = re.sub(rf"\b({STAT}) average\b", r"average \1", text)
        m = re.match(rf"^((?:top|bottom) \d+ (?:(?:players|teams) )?(?:by )?)({STAT})\b", text)
        if (
            m
            and m[2] not in PER_GAME
            and m[2] not in MEASURES
            and not text[m.end() :].startswith(" per game")
        ):
            text = m[1] + "total " + text[m.start(2) :]
        return text
    return None


def _aggregate_words(text):
    """Preserve the difference between a full sample and a threshold per appearance."""
    text = re.sub(r"\b(players|teams) (?:that|who) (?=averag)", r"\1 ", text)
    text = re.sub(
        rf"\b({NUMBER}) ({STAT}(?: per game)?) or (more|fewer)\b(?! than)",
        lambda m: ("at least" if m[3] == "more" else "at most") + f" {m[1]} {m[2]}",
        text,
    )
    text = re.sub(
        rf"^(how many (?:players|teams)) (?:had|scored) "
        rf"(?=(?:(?:{COMPARISON}) )?{NUMBER}\+? (?:{STAT} per game|ppg|apg|rpg)\b)",
        r"\1 averaged ",
        text,
    )
    # A season-sized credit count can resemble a calendar year. Infer a
    # total only with a clear sample, never for an explicit game condition.
    head = r"^(who|(?:(?:which|how many) )?(?:players|teams))"
    if re.search(
        r"\b(?:\d{4}-\d{2}|career|this season|last season|by season)\b", text
    ) and not re.search(r"\b(?:game|when|where|streak|per)\b", text):
        text = re.sub(
            rf"{head} (?:had|recorded|with|scored(?= (?:(?:{COMPARISON}) )?\d+\+? pts\b)) "
            rf"(?=(?:(?:{COMPARISON}) )?\d{{4,}}\+? {STAT}\b)",
            r"\1 total ",
            text,
        )
    text = re.sub(
        rf"{head} (?:had |recorded )?((?:(?:{COMPARISON}) )?{NUMBER}\+?) total ({STAT})\b",
        r"\1 total \2 \3",
        text,
    )
    return text


def _milestones(text):
    """Qualify season lines before counting subjects, independent of game thresholds."""
    if triple := re.fullmatch(
        rf"((?:how many |which )?players(?: who)?|who) ({_AVERAGE}) "
        r"(\d{1,2})[ /-](\d{1,2})[ /-](\d{1,2})(?= |$)(.*)",
        text,
    ):
        subject, mode, pts, reb, ast, tail = triple.groups()
        return (
            f"{subject} {mode} at least {pts} pts {reb} reb {ast} ast{tail}",
            ("The three minimum averages are points, rebounds and assists, in that order.",),
        )
    if re.match(rf"^(?:players(?: who)?|who) (?:{_AVERAGE}) \d+ (?:and )?\d{{1,2}}(?= |$)", text):
        raise Clarification("After points, do you mean rebounds or assists per game?")
    if match := re.fullmatch(
        rf"((?:how many |which )?(?:players|teams)(?: who| that)?|who) ({_AVERAGE}) "
        rf"(\d{{1,3}}(?:\.\d+)?) ({STAT})(\b.*)",
        text,
    ):
        head, mode, number, stat, tail = match.groups()
        if METRICS[stat] in {"pts", "reb", "ast", "stl", "blk", "fg3m", "minutes"} and not re.match(
            r" (?:or|per game or)\b", tail
        ):
            return (
                f"{head} {mode} at least {number} {stat}{tail}",
                ("Using the stated average as a minimum. Say exactly for an exact match.",),
            )
    if match := re.match(
        rf"^((?:how many |which )?(?:players|teams)|who) (?:who |that )?"
        rf"((?:{COMPARISON}) )?({NUMBER})(\+)? (fg3_pct|fg_pct|ft_pct)\b(.*)$",
        text,
    ):
        head, bound, value, plus, rate, tail = match.groups()
        if re.search(r"\b(?:in a game|games (?:with|where)|when|times|streak)\b", tail):
            return text, ()
        if not (value.endswith("%") or value.startswith(("0.", "."))):
            raise Clarification("Give a shooting percentage for the selected sample.")
        if bound and plus:
            raise Clarification("Use one comparison for the shooting rate.")
        tail = re.sub(
            r"\b(?:(?:on|with) )?(?:(?:at least|min(?:imum)?(?: of)?) (\d+)|(\d+)\+) "
            r"(attempts|fga|fg3a|fta)\b(?! (?:per|a) game)",
            lambda m: f"min {m[1] or m[2]} {ATTEMPTS[rate] if m[3] == 'attempts' else m[3]}",
            tail,
        )
        notes = ["Shooting percentages use total makes divided by total attempts."]
        if not bound and not plus:
            notes.append("Using the percentage as a minimum. Say exactly for an exact match.")
        return f"{head} average {bound or 'at least '}{value} {rate}{tail}", tuple(notes)
    return text, ()


def _average_population(text):
    """Resolve a player's club and opponent only in a qualified aggregate question."""
    from nbatools.interpretation.subjects import _club_mentions

    text = re.sub(r"^what (players|teams)\b", r"which \1", text)
    text = re.sub(r"\b(pts|ast|reb|stl|blk) a game\b", r"\1 per game", text)
    text = re.sub(
        r"\b(?:were |are |was |is )?(?:scoring|scored|score|had|put up) "
        rf"(?=(?:(?:{COMPARISON}) )?{NUMBER}\+? (?:pts per game|ppg)\b)",
        "averaged ",
        text,
    )
    if not re.search(rf"\b(?:{_AVERAGE}) (?:(?:{COMPARISON}) )?{NUMBER}", text):
        return text, {}
    clubs = {}
    for m in reversed(list(_club_mentions(text))):
        head, tail = text[: m.start()].rstrip(), text[m.end() :].lstrip()
        if m["vs"]:
            field = "opponent_ids"
        elif re.search(r"\b(?:for|on|from)(?: the)?$", head) and re.search(
            r"\b(?:players|who)\b", head
        ):
            field = "team_ids"
            head = re.sub(r"\b(?:for|on|from)(?: the)?$", "", head)
        elif head in ("", "the", "which", "how many", "which of the") and (
            tail.startswith("players ")
            or head in ("which", "how many")
            and re.match(rf"(?:{_AVERAGE}) ", tail)
        ):
            field = "team_ids"
            head = head.removesuffix("the").removesuffix("of ").strip()
            if not tail.startswith("players "):
                tail = "players " + tail
        else:
            continue
        if field in clubs:
            raise Clarification("Choose a single team and opponent for this stat line.")
        clubs[field] = m["name"]
        text = " ".join((head + " " + tail).split())
    return text, clubs


def _season_line(text):
    """Qualify a season as a whole, without converting ordinary game thresholds."""
    if not re.search(
        rf"\b(?:{_MODE}) (?:(?:{COMPARISON}) )?{NUMBER}\+? {STAT}\b|"
        rf"\b\d{{4,}}\+? {STAT}\b",
        text,
    ) or re.search(r"\b(?:when|where|in a game|streak)\b", text):
        return text, False
    text = re.sub(r"\b(?:(?:in|for) )?each (?:year|season)\b", "by season", text)
    text, single = re.subn(r"\bin (?:a|1) (?:single )?season\b", "by season", text)
    return text, bool(single)


def stat_line(text):
    """Return None unless a stat-line cue warrants taking ownership of the question."""
    if re.search(r"\b(?:for|of) (?:each|every) (?:player|team)\b", text):
        # A measure of each team means team rows. A player leaderboard
        # *within* each team keeps its explicit player and team dimensions.
        if match := re.fullmatch(
            rf"(?:show |list )?(?:the )?((?:(?:{_MODE}) )?{STAT}(?: per game)?"
            rf"(?: (?:and )?{STAT}(?: per game)?)*) (?:for|of) (?:each|every) (player|team)(.*)",
            line_words(text),
        ):
            return _read_line(f"{match[2]}s by {match[1]}{match[3]}")
    population = re.search(r"\b(?:players|teams|who|stat lines?)\b", text)
    roster = re.match(r"^(?:which|what|how many) [\w ]+ averag", text)
    if not population and not roster and not re.match(r"^(?:top|bottom) \d+ ", text):
        return None
    text, clubs = _average_population(line_words(text))
    if clubs:
        population = re.search(r"\b(?:players|teams|who)\b", text)
    text, defaults = _milestones(text)
    text, single_season = _season_line(text)
    text = _aggregate_words(text)
    text = re.sub(r"^((?:top|bottom) \d+ (?:players |teams )?)in ", r"\1", text)
    if qualified := _qualified_board(text):
        return _read_line(qualified, qualified=True, clubs=clubs)
    if population and stat_line_cue(text):
        if re.match(r"^how many (?:players|teams) ", text):
            request, notes = _read_line(text.removeprefix("how many "), clubs=clubs)
            try:
                if "season" in request.groups:
                    notes = (
                        *notes,
                        "Counting each qualifying subject once across seasons."
                        if single_season
                        else "Counting qualifiers separately in each season.",
                    )
                return count_stat_lines(request, combine_seasons=single_season), (*notes, *defaults)
            except ValidationError as exc:
                raise Unsupported("This stat line cannot be used to qualify a count.") from exc
        request, notes = _read_line(text, clubs=clubs)
        return request, (*notes, *defaults)
    # An explicit aggregate leaderboard uses analytical ranks
    # including ties. Leave other single-stat syntax (identities, periods,
    # windows, game thresholds) to its original interpreter.
    board = re.match(r"^(?:top|bottom) \d+ (?:(?:players|teams) )?(?:by )?(\w+)\b", text)
    if board and (
        board[1] in PER_GAME
        or (board[1] in MEASURES and MEASURES[board[1]].calculation == "rate")
        or re.fullmatch(_MODE, board[1])
        or (board[1] in METRICS and text[board.end() :].startswith(" per game"))
    ):
        try:
            request, notes = _read_line(text, clubs=clubs)
            if request.analysis.top:
                return request, notes
        except (Clarification, Unsupported):
            return None
    return None


def _read_line(
    text, *, game_ids=None, attributes=None, game_filters=None, qualified=False, clubs=None
):
    notes = []
    # Keep bounded credit amounts separate from year tokens, just as
    # other grammars extract game minimums before the calendar.
    amounts = []

    def hold(match):
        if re.fullmatch(r"(?:19|20)\d\d", match[2]):
            if not match[1] and not match[3]:
                raise Clarification("Should that total be reached exactly or used as a minimum?")
            amounts.append(match[0])
            return f"@amount{len(amounts) - 1}"
        return match[0]

    if "total" in text.split():
        text = AGGREGATE_TEST.sub(hold, text)
    text, calendar = extract_calendar(text, notes, game_ids or [], historical="by season" in text)
    if clubs:
        from nbatools.interpretation.subjects import club_id

        for field, name in clubs.items():
            calendar[field] = [club_id(name, calendar["season"], calendar.get("end_season"), notes)]
    text = re.sub(r"@amount(\d+)", lambda m: amounts[int(m[1])], text)
    text = re.sub(r"\b(?:at home|on the road)\b", lambda m: m[0].split()[-1], text)
    conditions = []
    if attributes:
        text = attributes.bind(text, conditions)
    if "@" in text or not attributes and "!" in text:
        raise Unsupported("Use the builder for identity filters.")
    subject = "team" if re.search(r"\bteams\b", text) else "player"
    if subject == "team" and "team_ids" in calendar:
        raise Clarification("Select a team's players or qualify teams across the league?")
    if subject == "team" and re.search(r"\bplayers\b", text):
        raise Clarification("Should a row represent a player or a team?")
    groups = [subject]
    within, minimums, measures, having = [], [], [], []
    steps = []
    chunks = re.split(r"\b(?:in games (?:with|where)|where each game had)\b", text)
    if len(chunks) > 2:
        raise Clarification("Join game tests with AND or OR.")
    if len(chunks) == 2:
        text = chunks[0]
        predicates = _games(chunks[1].strip())
        if game_filters is None:
            steps = predicates
        else:
            game_filters.extend(predicates)

    def minimum(m):
        stat = m[3] if m[3] in ("fga", "fg3a", "fta") else "games"
        if stat != "games":
            # "Averaged at least six attempts" filters the calculated
            # average. Only unambiguous volume rules become attempt floors.
            before = text[: m.start()].rstrip()
            if re.search(rf"\b(?:{_MODE})$", before) or text[m.end() :].startswith(" per game"):
                return m[0]
            if (
                re.search(rf"\b(?:{_AVERAGE})\b", before)
                and not re.search(r"\bmin(?:imum)?\b", m[0])
                and not m[4]
            ):
                raise Clarification(
                    "Use a minimum for total attempts or specify attempts per game."
                )
        minimums.append(
            dict(
                stat=stat,
                minimum=int(m[1] or m[2]),
                by=[subject, m[4]] if m[4] and m[4] != subject else [subject],
            )
        )
        return " "

    # Keep the venue as an ordered game filter while binding the number
    # to the size of that sample, even when they share a noun phrase.
    text = re.sub(
        r"\b(\d+(?: or more|\+)?) (road|away|home) (games?|appearances?)\b",
        r"\1 \3 \2",
        text,
    )
    exact = re.findall(r"\bexactly (\d+) (?:such |matching )?(?:games?|appearances?|gp)\b", text)
    if exact:
        if len(exact) != 1 or not int(exact[0]):
            raise Clarification("Give one positive number of qualifying games.")
        text = re.sub(r"\bexactly \d+ (?:such |matching )?(?:games?|appearances?|gp)\b", " ", text)
    bounds = _GAME_BOUND.findall(text)
    text = _GAME_BOUND.sub(" ", text)
    text = _MINIMUM.sub(minimum, text)
    window = None
    if qualified or any(len(rule["by"]) > 1 for rule in minimums):
        # A scoped minimum is not expressible as a legacy overall floor.
        # Keep the same window attachment as the single-measure interpreter.
        text, window = extract_window(" ".join(text.split()), notes)
        if steps and window:
            raise Clarification("Order the window and individual game tests in the builder.")
    text = re.sub(
        rf"\bwith ((?:{COMPARISON}) {NUMBER} (?:{STAT} per game|{'|'.join(PER_GAME)}))\b",
        r"with average \1",
        text,
    )
    if re.search(rf"\bwith (?:(?:{COMPARISON}) )?{NUMBER}\+? {STAT}\b", text):
        raise Clarification(
            "Should that condition apply to individual games or to the resulting stat line?"
        )

    def group(m):
        key = m[2]
        if key not in groups:
            groups.append(key)
        if m[1] not in ("split by", "grouped by", "by") and key not in within:
            within.append(key)
        return " "

    text = re.sub(
        rf"\b(within each|for each|on each|per|split by|grouped by|by) ({_DIMENSION})\b",
        group,
        text,
    )
    limits = re.findall(r"\b(top|bottom) (\d+)\b", text)
    if len(limits) > 1:
        raise Clarification("Choose a single rank cutoff.")
    text = re.sub(r"\b(top|bottom) \d+\b", " ", text)
    text = " ".join(text.split())
    directions = set(re.findall(r"\b(ascending|descending|highest|lowest)\b", text))
    orders = {
        "asc" if d in {"ascending", "lowest", "bottom"} else "desc"
        for d in [*directions, *(d for d, _ in limits)]
    }
    if len(orders) > 1:
        raise Clarification("Should the highest or lowest value rank first?")
    # Bind a direction to its column before consuming it. Stripping
    # "lowest" early can silently make a different column the primary rank.
    text = re.sub(r"\b(?:ascending|descending)\b", " ", text)
    text = re.sub(
        rf"(?<!\S)((?:(?:{COMPARISON}) )?{NUMBER}\+? {STAT}) per game\b",
        r"average \1",
        text,
    )
    text = re.sub(rf"\b(?:{_AVERAGE}) ({STAT}) per game\b", r"average \1", text)
    text = re.sub(rf"\b({STAT}) per game\b", r"average \1", text)
    text = " ".join(text.split())
    rank_clause = re.compile(
        rf"\b(?:(?:rank(?:ed)?|sort(?:ed)?) by (?:(?:highest|lowest) )?|"
        rf"(?:highest|lowest) )(?:({_MODE}) )?({STAT}|games|wins|losses)\b"
    )
    ranks = rank_clause.findall(text)
    text = rank_clause.sub(" ", text)
    if len(ranks) > 1 or re.search(r"\b(?:(?:rank(?:ed)?|sort(?:ed)?) by|highest|lowest)\b", text):
        raise Clarification("Choose one column to rank by.")
    text = re.sub(
        rf"\b({STAT}) (?:of )?({COMPARISON}) ({NUMBER})(?![\w.%])(?! {STAT}\b)", r"\2 \3 \1", text
    )
    mode, inherited, pending = None, None, None

    def add(key):
        if key not in measures:
            measures.append(key)

    tokens = []
    rest = " ".join(text.split())
    while rest:
        if match := AGGREGATE_TEST.match(rest):
            _check_unit(match[4], pending)
            test, inherited = aggregate_cutoff(match, mode, inherited)
            pending = None
            if match[4] in PER_GAME:
                mode = "average"
            add(test["column"])
            having.append(test)
            rest = rest[match.end() :].strip()
            continue
        word, _, rest = rest.partition(" ")
        if word in ("include", "including", "total", "by") and re.match(r"(?:wins|losses)\b", rest):
            first, _, rest = rest.partition(" ")
            add(first)
            if re.match(r"and (?:wins|losses)\b", rest):
                _, second, *tail = rest.split()
                add(second)
                rest = " ".join(tail)
            inherited = None
        elif re.fullmatch(_MODE, word):
            unit = "total" if word.startswith("total") else "average"
            if pending and pending != unit:
                raise Clarification("Choose a total or a per-game average for each measure.")
            mode = pending = unit
            inherited = None
        elif word in METRICS:
            _check_unit(word, pending)
            if word in PER_GAME:
                mode = "average"
            add(_column(word, mode))
            pending = None
            inherited = None
        elif word in ("include", "including"):
            mode = "average"
            inherited = None
        else:
            tokens.append(word)
    if not measures and not ranks:
        raise Clarification("Which statistics should be calculated?")
    if ranks:
        calc, stat = ranks[0]
        if stat in METRICS and calc.startswith("total"):
            _check_unit(stat, "total")
        if stat in ("games", "wins", "losses", "win_pct"):
            rank_by = stat
        else:
            matches = [k for k in measures if k != "games" and MEASURES[k].metric == METRICS[stat]]
            if stat in PER_GAME:
                calc = "average"
            if len(matches) > 1 and not calc:
                raise Clarification("Rank by the total or the per-game value?")
            rank_by = (
                matches[0]
                if matches and not calc
                else _column(stat, "total" if calc.startswith("total") else "average")
            )
        add(rank_by)
    else:
        rank_by = measures[0]
    if exact:
        add("games")
        having.append(dict(column="games", op="eq", value=int(exact[0])))
    for prefix, count in bounds:
        add("games")
        having.append(dict(column="games", op=_OPS[_bound(prefix)], value=int(count)))
    if "or" in tokens or "not" in tokens or "(" in tokens or ")" in tokens:
        raise Unsupported("Use explicit OR and NOT groups in the game filters.")
    if window:
        words, _, context = window.compile(" ".join(tokens), conditions)
    else:
        words, context = compile_conditions(" ".join(tokens), conditions)
    allowed = set(
        "show list stat line lines which who players teams nba in on the during "
        "for and with games by rank ranked sort sorted leaders".split()
    )
    if any(w not in allowed for w in words):
        raise Unsupported(
            "I couldn't apply every clause to this stat line. Check the groups and game filters."
        )
    rank = next(iter(orders), "desc")
    if within and subject in within:
        raise Clarification("Choose a peer group containing multiple subjects.")
    # A per-team board qualifies a player on that team unless a different
    # grain was specified for the floor.
    for floor in minimums:
        if len(floor["by"]) == 1:
            floor["by"] += [k for k in ("season", "team") if k in within and k != subject]
            if "season" in groups and having and "season" not in floor["by"]:
                floor["by"].append("season")
    try:
        request = AnalysisRequest(
            **calendar,
            game_ids=game_ids or None,
            subject=subject,
            steps=[*context, *steps],
            group_by=groups[0] if len(groups) == 1 else groups,
            rank=rank,
            analysis=dict(
                version="1",
                measures=measures,
                minimums=minimums,
                having=having,
                rank_by=rank_by,
                within=within,
                top=int(limits[0][1]) if limits else None,
            ),
        )
    except ValidationError as exc:
        raise Clarification(
            "Check the stat line columns, minimums, grouping keys and rank."
        ) from exc
    return request, tuple(notes)
