"""Translate questions where the sampling unit differs from the displayed result."""

import re

from pydantic import ValidationError

from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.context import _PERIOD
from nbatools.interpretation.history import _total
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.measures import COMPARISON, METRICS, STAT, canonicalize
from nbatools.interpretation.plans import distinct_count
from nbatools.interpretation.stat_lines import _OPS, _bound
from nbatools.interpretation.studies import _filter, _identity, _metric, _sample, _scope
from nbatools.interpretation.study_words import PERIOD_WORDS, SPLIT, STATISTIC
from nbatools.interpretation.subjects import club_id
from nbatools.notes import Note
from nbatools.statistics.studies import GAME_MEASURES

_BOX_LINE = ["avg_pts", "avg_reb", "avg_ast", "fg_pct"]
_TEAM_GAME = dict(team="team", game="game")


def _calendar(tail, notes):
    rest, calendar, minimum = _scope(tail, notes)
    if rest or minimum != 1:
        raise Unsupported("Give a season or date range without extra filters for this sample.")
    return calendar


def minutes_line(text, resolver):
    """With a named player, per-36 shorthand requests a normalized stat line."""
    notes = []
    words, calendar, minimum = _scope(text, notes)
    match = re.fullmatch(
        r"(?:(?:show|list|what (?:are|were)) )?(.+?) (?:stats? )?per (36|48) minutes?(?: stats?)?"
        r"(?: (?:against|vs|versus) (?:the )?(.+?))?"
        rf"(?: (?:(?:in|at|on) (?:the )?)?({SPLIT}))?",
        words,
    )
    if not match:
        raise Clarification("Which player and statistics should be scaled by minutes played?")
    player = _identity(match[1], resolver)
    scale = int(match[2])
    if match[3]:
        calendar["opponent_ids"] = [
            club_id(match[3], calendar["season"], calendar["end_season"], notes)
        ]
    stats = ("pts", "reb", "ast", "stl", "blk", "tov")
    measures = ["total_minutes", *("total_" + key for key in stats)]
    compute = []
    for key in stats:
        rate = key + "_per_minute"
        compute.extend(
            [
                dict(id=rate, op="per_minute", args=["total_" + key, "total_minutes"]),
                dict(id=f"{key}_per_{scale}", op="product", args=[rate, scale]),
            ]
        )
    notes.append(
        Note(
            "per_minutes",
            f"Points, rebounds, assists, steals, blocks and turnovers per {scale} minutes, "
            "using totals across the selected appearances.",
        )
    )
    try:
        stage = _sample(
            "production",
            calendar,
            measures,
            minimum,
            player_ids=[player],
            compute=compute,
            steps=_filter(match[4]),
        )
        return StudyRequest(version="2", stages=[stage]), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Check the player, minutes and game sample.") from exc


def _wins(text, notes):
    m = re.fullmatch(
        r"(?:(which|how many|list|show) )?teams (?:(?:that|who) )?"
        rf"(won|lost|win|lose) (?:({COMPARISON}) )?(\d+)(\+)? games?\b(.*)",
        text,
    )
    if not m:
        return None
    action, verb, bound, number, suffix, tail = m.groups()
    if bound and suffix:
        raise Clarification("Use one cutoff for the number of wins or losses.")
    if not bound and not suffix:
        notes.append("Treating the number of games as a minimum. Say exactly for an exact count.")
    calendar = _calendar(tail, notes)
    field = "wins" if verb in ("won", "win") else "losses"
    test = dict(column=field, op=_OPS[_bound(bound)] if bound else "ge", value=int(number))
    count = action == "how many"
    teams = _sample(
        "records",
        calendar,
        ["wins", "losses"],
        subject="team",
        by=["team"],
        having=[test],
        rank=None if count else dict(column=field, order="desc"),
    )
    return [teams, distinct_count("records", "team")] if count else [teams]


def _period_high(text, notes):
    m = re.fullmatch(
        r"(?:(?:who|which player|which team) (?:has|had|scored|recorded) (?:the )?)?"
        rf"(most|fewest|highest|lowest) ({STAT})(?: by (?:a )?(team|player))? "
        r"in (?:a|one|1)(?: single)? (quarter|half)\b(.*)",
        text,
    )
    if not m:
        return None
    direction, stat, actor, unit, tail = m.groups()
    subject = actor or ("team" if text.startswith("which team") else "player")
    field = "total_" + METRICS[stat]
    if field not in GAME_MEASURES:
        raise Clarification("Which box count should rank individual periods?")
    if not actor:
        notes.append(f"Ranking each {subject}'s individual {unit}, excluding overtime.")
    return [
        _sample(
            "periods",
            _calendar(tail, notes),
            [field],
            subject=subject,
            period="quarters" if unit == "quarter" else "halves",
            by=[subject, "game", "period"],
            rank=dict(
                column=field, order="desc" if direction in {"most", "highest"} else "asc", top=1
            ),
        )
    ]


def _period_pair(text, notes, resolver):
    m = re.fullmatch(
        rf"(?:compare )?(.+?)(?: ({STATISTIC}|stats))? (?:in )?(?:the )?({PERIOD_WORDS}) "
        rf"(?:vs|versus|compared to) (?:the )?({PERIOD_WORDS})\b(.*)",
        text,
    )
    if not m:
        return None
    name, stat, first, second, tail = m.groups()
    player = _identity(name, resolver)
    periods = [_PERIOD.fullmatch(p).lastgroup for p in (first, second)]
    if len(set(periods)) != 2:
        raise Clarification("Choose two different periods.")
    calendar = _calendar(tail, notes)
    cols = [_metric(stat)] if stat and stat != "stats" else _BOX_LINE
    notes.append("Each period uses its own participating games.")
    return [
        _sample(label, calendar, cols, period=period, player_ids=[player], by=["player"])
        for label, period in zip(("before", "after"), periods)
    ] + [
        dict(
            kind="match",
            name="comparison",
            left="before",
            right="after",
            on=["player"],
            compute=[
                dict(
                    id="difference", op="difference", args=[f"after.{cols[0]}", f"before.{cols[0]}"]
                )
            ],
        )
    ]


def _game_state(text, notes):
    m = re.fullmatch(
        r"(?:the )?(.+?) record (?:when|while|after) (?:they (?:were )?)?"
        r"(leading|trailing|tied|ahead|behind) (?:at|after|through|entering|going into) (?:the )?"
        r"(halftime|half time|half|first half|(?:1|first|1st|2|second|2nd|"
        r"3|third|3rd|4|fourth|4th) quarters?|q[1-4])\b(.*)",
        text,
    )
    if not m:
        return None
    name, state, point, tail = m.groups()
    calendar = _calendar(tail, notes)
    club = club_id(name, calendar["season"], calendar["end_season"], notes)
    quarter = (
        2
        if "half" in point
        else next(
            i
            for i, term in enumerate(("first", "second", "third", "fourth"), 1)
            if point.startswith(term) or str(i) in point
        )
    )
    if re.search(r"\b(?:entering|going into)\b", text):
        if "half" in point:
            raise Clarification("Choose the score at halftime or entering a particular quarter.")
        quarter -= 1
    if quarter not in {1, 2, 3}:
        raise Clarification("Choose a score checkpoint after one, two or three quarters.")
    op = (
        "gt" if state in {"leading", "ahead"} else "lt" if state in {"trailing", "behind"} else "eq"
    )

    def part(period):
        return _sample(
            "period_" + period.lower(),
            calendar,
            ["total_margin"],
            subject="team",
            team_ids=[club],
            by=["team", "game"],
            period=period,
        )

    stages = [part("Q1" if quarter == 1 else "H1")]
    if quarter == 3:
        stages += [
            part("Q3"),
            dict(
                kind="match",
                name="score",
                left="period_h1",
                right="period_q3",
                on=["team", "game"],
                compute=[
                    dict(
                        id="lead",
                        op="sum",
                        args=["period_h1.total_margin", "period_q3.total_margin"],
                    )
                ],
            ),
        ]
    score = stages[-1]
    score["having"] = [dict(column="lead" if quarter == 3 else "total_margin", op=op, value=0)]
    notes.append("The score at the checkpoint selects games. The record uses final outcomes.")
    stages.append(
        _sample(
            "record",
            calendar,
            ["wins", "losses", "win_pct"],
            subject="team",
            team_ids=[club],
            by=["team"],
            member=dict(stage=score["name"], on=_TEAM_GAME),
        )
    )
    return stages


def _history(tail, notes):
    rest, calendar = extract_calendar(tail, notes, [], historical=True)
    if rest not in {"", "in", "during", "for", "in the"}:
        raise Unsupported("Give a season or date range for this historical sample.")
    return calendar


def _debut(text, notes):
    m = re.fullmatch(
        r"(?:(?:who|which player) (?:had|has|scored|recorded) (?:the )?)?"
        rf"(most|fewest) ({STAT})(?: by (?:a )?player)? (?:in|through|over) "
        r"(?:(?:his|their|the) )?first (\d+) career (?:games|appearances)\b(.*)",
        text,
    )
    if not m:
        return None
    direction, stat, size, tail = m.groups()
    field = _total(stat)
    calendar = _history(tail, notes)
    notes.append(
        "Requires a verified debut in the selected range and the full number of appearances."
    )
    return [
        _sample(
            "opening",
            calendar,
            [field, "games"],
            by=["player"],
            window=dict(mode="first", size=int(size), reset="career"),
            having=[dict(column="games", op="eq", value=int(size))],
            rank=dict(column=field, order="desc" if direction == "most" else "asc", top=1),
        )
    ]


def _ages(text, notes, resolver):
    m = re.fullmatch(
        r"(?:(?:who (?:is|was)|show) (?:the )?)?(oldest|youngest) player "
        r"to (score|record|have|grab|make) (?:at least )?(\d+)\+?"
        rf"(?: ({STAT}))?(?: in (?:a|one) game)?\b(.*)",
        text,
    )
    if m:
        direction, action, number, stat, tail = m.groups()
        if not stat and action != "score":
            raise Clarification("Which statistic must the player reach in one game?")
        stat = stat or "pts"
        notes.append(
            "Using at least the stated number in one game. Ranking by age in days, "
            "with completed years also shown."
        )
        return [
            _sample(
                "games_by_age",
                _history(tail, notes),
                ["avg_age", _total(stat)],
                by=["player", "game"],
                steps=[dict(stat=METRICS[stat], min_value=int(number))],
                rank=dict(
                    column="age_days", order="asc" if direction == "youngest" else "desc", top=1
                ),
            )
        ]
    m = re.fullmatch(
        r"(?:(?:which|show|list) )?players (under|over|younger than|older than) "
        r"(?:age )?(\d+) (?:who )?(?:averaging|averaged|average) (?:at least )?"
        rf"(\d+(?:\.\d+)?)\+? ({STATISTIC})\b(.*)",
        text,
    )
    if m:
        comparison, age, value, stat, tail = m.groups()
        field = _metric(stat)
        if not field.startswith("avg_"):
            raise Clarification("Choose a per-game count for the age group.")
        less = comparison in {"under", "younger than"}
        cut = int(age) + (0 if less else 1)
        # Lower-inclusive age bands keep birthdays on the right side of
        # the cutoff. Never qualify a whole season by its mean age.
        notes.append(
            "Age is tested on each game date. The per-game average must reach at least the cutoff."
        )
        return [
            _sample(
                "age_group",
                _calendar(tail, notes),
                ["avg_age", field, "games"],
                by=["player"],
                bands=[dict(id="age_group", stat="age", cuts=[cut])],
                having=[
                    dict(column="avg_age", op="lt" if less else "ge", value=cut),
                    dict(column=field, op="ge", value=float(value)),
                ],
                rank=dict(column=field, order="desc"),
            )
        ]
    m = re.fullmatch(
        r"(?:compare )?(.+?) at (?:age )?(\d+) (?:and|vs|versus|to) (.+?) at (?:age )?"
        rf"(\d+)(?: ({STATISTIC}|stats))?",
        text,
    )
    if m:
        one, age, two, age2, measure = m.groups()
        if age != age2:
            raise Clarification("Choose one age for both players or compare two named seasons.")
        year = int(age)
        if not 1 <= year <= 100:
            raise Clarification("Give an age on the game date in completed years.")
        columns = [_metric(measure)] if measure and measure != "stats" else _BOX_LINE
        players = [_identity(name, resolver) for name in (one, two)]
        notes.append("Comparing appearances at the specified age on the game date.")
        return [
            _sample(
                "same_age",
                _history("", notes),
                ["games", "avg_age", *columns],
                by=["player"],
                player_ids=players,
                bands=[dict(id="age_group", stat="age", cuts=[year, year + 1])],
                having=[dict(column="avg_age", op="eq", value=year)],
            )
        ]


def _competitions(text, notes, resolver):
    m = re.fullmatch(
        rf"(.+?) (?:total )?career (?:total )?({STAT}) "
        r"(?:including (?:the )?(?:playoffs?|postseason)"
        r"|(?:regular season and (?:playoffs?|postseason))(?: combined)?)",
        text,
    )
    if not m:
        return None
    field = _total(m[2])
    player = _identity(m[1], resolver)
    regular = _history("career regular season", notes)
    playoffs = _history("career playoffs", [])
    notes.append("Adding regular-season and playoff totals across the covered seasons.")
    return [
        _sample(label, calendar, [field, "games"], by=["player"], player_ids=[player])
        for label, calendar in (("regular", regular), ("post", playoffs))
    ] + [
        dict(
            kind="match",
            name="combined",
            left="regular",
            right="post",
            on=["player"],
            compute=[dict(id=field, op="sum", args=[f"regular.{field}", f"post.{field}"])],
        )
    ]


def _team_share(text, notes, resolver):
    m = re.fullmatch(
        r"(?:what|which) (?:share|percentage|percent|fraction) of (?:the )?(.+?) "
        r"(pts|reb|ast|stl|blk|fg3m) (?:did|does) (.+?) "
        r"(?:score|contribute|record|have|make|account for)\b(.*)",
        text,
    )
    if not m:
        return None
    team, stat, name, tail = m.groups()
    calendar = _calendar(tail, notes)
    club = club_id(team, calendar["season"], calendar["end_season"], notes)
    player = _identity(name, resolver)
    measure = _total(stat)
    notes.append(
        "The denominator uses every selected team game, including those the player missed."
    )
    return [
        _sample(
            "individual",
            calendar,
            [measure],
            by=["player", "team"],
            team_ids=[club],
            player_ids=[player],
        ),
        _sample("club", calendar, [measure], subject="team", by=["team"], team_ids=[club]),
        dict(
            kind="match",
            mode="benchmark",
            name="contribution",
            left="individual",
            right="club",
            on=["team"],
            compute=[
                dict(id="share", op="share", args=["individual." + measure, "club." + measure])
            ],
        ),
    ]


def _box_combination(text, notes, resolver):
    if not re.search(r"\b(?:pra|plus)\b|\s\+\s", text):
        return None
    text = re.sub(r"\bpra\b", "pts plus reb plus ast", text)
    words, calendar, minimum = _scope(text, notes)
    m = re.fullmatch(
        r"(?:(?:who|which player) (?:has|had|recorded) (?:the )?)?"
        r"(?:(most|fewest|highest|lowest) )?(?:(.+?) )??(?:(total|average|avg) )?"
        r"((?:pts|reb|ast|stl|blk)(?: (?:plus|\+) (?:pts|reb|ast|stl|blk)){1,4})"
        r"(?: (per game|average|total|in (?:a|one|1) (?:single )?game))?(?: leaders)?",
        words,
    )
    if not m:
        return None
    direction, name, basis, stats, mode = m.groups()
    if name and not direction and (m := re.fullmatch(r"(.+?) (highest|lowest|most|fewest)", name)):
        name, direction = m.groups()
    game = bool(mode and mode.startswith("in "))
    per_game = basis in {"average", "avg"} or mode in {"per game", "average"}
    if per_game and (game or "total" in (basis, mode)):
        raise Clarification("Sum the per-game averages or totals?")
    if game and not direction:
        raise Clarification("Rank the highest or lowest individual game?")
    if name and direction and not game:
        raise Clarification("Rank individual games or compare players?")
    fields = re.split(r" (?:plus|\+) ", stats)
    if len(set(fields)) != len(fields):
        raise Clarification("Give each box statistic once for the combined count.")
    players = [_identity(name, resolver)] if name and name != "players" else None
    total = game or "total" in (mode, basis) or (not per_game and direction in {"most", "fewest"})
    prefix = "total_" if total else "avg_"
    measures = [prefix + k for k in fields]
    operations = []
    key = measures[0]
    for index, field in enumerate(measures[1:], 2):
        column = "_".join(fields[:index])
        operations.append(dict(id=column, op="sum", args=[key, field]))
        key = column
    unit = "in each game" if game else "as totals" if total else "per appearance"
    notes.append(f"Adding the selected counts {unit}.")
    stage = _sample("combined", calendar, measures, minimum, player_ids=players, compute=operations)
    if game or not players:
        order = "asc" if direction in {"lowest", "fewest"} else "desc"
        stage["rank"] = dict(column=key, order=order)
        if game:
            stage["by"] = [*stage["by"], "game"]
            stage["rank"]["top"] = 1
    return [stage]


def _average_test(text, notes, resolver):
    m = re.fullmatch(
        rf"(?:did|does|is|was|has) (.+?) (?:average|averaging|averaged) "
        rf"(?:({COMPARISON}) )?(\d{{1,3}}(?:\.\d+)?)(\+)?(?: ({STATISTIC}))?\b(.*)",
        text,
    )
    if m:
        name, comparison, amount, suffix, stat, tail = m.groups()
        if comparison and suffix:
            raise Clarification("Choose one comparison for the average.")
        if not stat:
            notes.append("Using points per game for the unspecified scoring average.")
        field = _metric(stat or "pts")
        if not field.startswith("avg_"):
            raise Clarification("Give the per-game count to compare with the cutoff.")
        if not comparison and not suffix:
            notes.append("Checking whether the average reached at least the stated value.")
        tests = [
            dict(
                column=field,
                op=_OPS[_bound(comparison)] if comparison else "ge",
                value=float(amount),
            )
        ]
    elif m := re.fullmatch(
        r"(.+?) (\d{1,2})[ /-](\d{1,2})[ /-](\d{1,2}) (?:average|averages|avg)\b(.*)", text
    ):
        name, pts, reb, ast, tail = m.groups()
        tests = [
            dict(column=field, op="ge", value=int(value))
            for field, value in zip(_BOX_LINE, (pts, reb, ast))
        ]
        notes.append("Testing minimum averages in points, rebounds and assists, in that order.")
    else:
        return None
    return [
        _sample(
            "averages",
            _calendar(tail, notes),
            [test["column"] for test in tests],
            by=["player"],
            player_ids=[_identity(name, resolver)],
            compute=[dict(id="targets_met", op="count_if", tests=tests)],
        )
    ]


def sample_question(text, resolver):
    if not re.search(
        r"\b(?:won|lost|win|lose|quarter|quarters|half|halftime|q[1-4]|career|oldest|"
        r"youngest|under|over|older|younger|at|share|percentage|percent|fraction|pra|"
        r"plus|averag\w*|avg)\b|\s\+\s",
        text,
    ):
        return None
    words = canonicalize(text)
    notes = []
    stages = (
        _wins(words, notes)
        or _period_high(words, notes)
        or _period_pair(words, notes, resolver)
        or _game_state(words, notes)
        or _debut(words, notes)
        or _ages(words, notes, resolver)
        or _competitions(words, notes, resolver)
        or _team_share(words, notes, resolver)
        or _box_combination(words, notes, resolver)
        or _average_test(words, notes, resolver)
    )
    if not stages:
        return None
    try:
        return StudyRequest(version="2", stages=stages), tuple(notes)
    except ValidationError as exc:
        raise Clarification("Check the measure, game sample and grouping.") from exc
