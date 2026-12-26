"""Physical venue, weekday and All-Star predicates on the underlying game sample."""

import re
from datetime import date, timedelta

from pydantic import ValidationError

from nbatools.data.research import DAYS, break_calendar
from nbatools.data.seasons import int_to_season, season_for_date, today
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.models import (
    Context,
    Last,
    Logic,
    PlayerGameRequest,
    Threshold,
    walk_conditions,
)
from nbatools.engine.study.models import Games, StudyRequest
from nbatools.interpretation.calendar import _DATE, _HISTORY, _SEASON, _SPAN, repeating_calendar
from nbatools.interpretation.language import Clarification, Unsupported, _clean, _matching_step
from nbatools.interpretation.situations import previous_game
from nbatools.interpretation.venues import site_games, venue_filters, venue_words
from nbatools.statistics.studies import SCORE_STATES

_DAYS = "|".join(day.lower() for day in DAYS)
_DAY = re.compile(rf"\b(?:on (?:the )?)?({_DAYS}|weekend|weekday)s?\b")
_BREAK = r"(?:(?:the |this |last )?(?:all ?star (?:game|break|weekend)|asb|break))"
_COMPARISON = re.compile(
    rf"\b(?:(?:from |both )?(?:before|pre)(?: {_BREAK})? "
    rf"(?:and|vs|versus|to|/) (?:after|post) {_BREAK}"
    rf"|(?:after|post)(?: {_BREAK})? (?:and|vs|versus|/) (?:before|pre) {_BREAK}"
    rf"|(?:before|pre) {_BREAK} compared (?:to|with) (?:after|post)"
    rf"|(?:after|post) {_BREAK} compared (?:to|with) (?:before|pre)"
    rf"|(?:on )?both sides of {_BREAK}"
    r"|(?:pre|post) and (?:post|pre) all ?star(?: break)?"
    rf"|(?:by|around) {_BREAK})\b"
)
_SIDE = re.compile(
    rf"\b(before|prior to|until|pre|after|following|since|post) "
    rf"(?:{_BREAK}|(?:the )?all ?star(?! (?:game|team|selections?)))\b"
)
_CHANGE = re.compile(
    r"\b(?:impro(?:ved?|vements?)|gains?|jump(?:ed|s)?|increase[ds]?|decline[ds]?|"
    r"drops?|dropped|decrease[ds]?|change[ds]?|difference)\b"
)


_CUP = r"(?:(?:emirates )?nba cup|(?:nba )?in season tournament)"
_CUP_STAGE = re.compile(
    rf"\b(?:(?:in|during|for) )?(?:the )?(?:(non) )?{_CUP}"
    r"(?: (group (?:play|stage|round|games?)|quarter ?finals?|semi ?finals?|"
    r"championship|finals?|knockout (?:rounds?|stage)))?(?: games?)?\b"
)


def _cup_context(text, steps):
    if not re.search(rf"\b{_CUP}\b", text):
        return text
    # The NBA Cup is named for its fall calendar year, not the season's end year.
    if not _DATE.search(text):
        text = re.sub(r"\b(20\d\d)\b(?!-| season)", lambda m: int_to_season(int(m[1])), text)
    text = re.sub(
        rf"\b(group play|group stage|quarterfinals?|semifinals?|finals?) (?:of|in) "
        rf"(?:the )?((?:{_SEASON} )?)({_CUP})\b",
        r"\2\3 \1",
        text,
    )
    text = re.sub(rf"\bby (?:the )?{_CUP} stage\b", "by cup_stage", text)
    text = re.sub(
        rf"\b{_CUP} games? that count (?:toward|in) (?:the )?regular season\b",
        "regular season nba cup games",
        text,
    )

    def stage(m):
        _matching_step(text, *m.span())
        if m[1] and m[2]:
            raise Clarification("Choose either non-Cup games or one Cup round.")
        label = (m[2] or "").replace(" ", "").rstrip("s")
        if label in ("championship", "final") or re.search(r"\bwho won\b", text) and not label:
            raise Unsupported("The Cup championship is outside the regular-season game records.")
        if label.startswith("group"):
            value = "group"
        elif label in ("quarterfinal", "semifinal"):
            value = label
        elif m[1]:
            value = "non_cup"
        elif not label and "regular season" in text:
            value = "cup"
        else:
            raise Clarification(
                "Choose group play, quarterfinals, semifinals or all regular-season Cup games. "
                "The championship is outside these records."
            )
        steps.append(Context(field="cup_stage", value=value))
        return " "

    return _clean(_CUP_STAGE.sub(stage, text))


def contexts(text, *, history=False):
    """Extract reusable game filters, including a single follow-up fragment."""
    steps = []
    text = re.sub(r"\b(pre|post) */ *(post|pre)\b", r"\1 vs \2", text)
    if re.search(r"\b(?:during|on) (?:the )?all ?star (?:weekend|game|break)\b", text):
        raise Unsupported("The game records cover league play, not All-Star exhibitions.")

    text = venue_filters(text, steps)
    arena_history = bool(steps) and not _SPAN.search(text) and not _SIDE.search(text)
    text = repeating_calendar(text, steps, history=history or arena_history)
    text = _cup_context(text, steps)
    text = re.sub(
        r"\b((?:before|pre|prior to|following|post|since|after) (?:the )?)"
        r"((?:19|20)\d\d(?:-\d\d)?) (all ?star (?:game|weekend|break))\b",
        r"\1\3 in \2",
        text,
    )

    def weekday(match):
        _matching_step(text, *match.span())
        name = match[1]
        if re.search(
            r"\b(?:last|this|next|previous|past|since|before|after) *$", text[: match.start()]
        ):
            raise Clarification("Give a calendar date for that day, or use a recurring weekday.")
        if name in ("weekend", "weekday"):
            steps.append(Context(field="day_type", value=name))
        else:
            steps.append(Context(field="weekday", value=name.title()))
        return " "

    side = None
    comparison = bool(_COMPARISON.search(text))
    if comparison:
        text = _COMPARISON.sub(" ", text, count=1)

    def when(match):
        nonlocal side
        _matching_step(text, *match.span())
        if side or comparison:
            raise Clarification("Compare the two sides of the break, or select just one?")
        side = match[1]
        value = "before" if side in ("pre", "before", "prior to", "until") else "after"
        steps.append(Context(field="all_star", value=value))
        return " "

    text = _SIDE.sub(when, text)
    if re.search(r"\b(?:all ?star (?:weekend|break)|asb)\b", text):
        raise Clarification("Select before, after, or both sides of the All-Star break.")
    text = re.sub(rf"\b(?:last|previous) ({_DAYS})\b", _last_weekday, text)
    text = re.sub(r"\bby (?:day of (?:the )?week|weekday)\b", "by day_of_week", text)
    text = re.sub(r"\bweekdays? (?:and|vs|versus) weekends?\b", "by day_type", text)
    text = _DAY.sub(weekday, text)
    fields = {getattr(s, "field", "arena") for s in steps}
    if (
        len(fields) != len(steps)
        or {"weekday", "day_type"} <= fields
        or {"calendar_month", "calendar_day"} <= fields
    ):
        raise Clarification("Choose one arena, one day or day type, and one side of the break.")
    return _clean(text), steps, side, comparison


def _last_weekday(m):
    current = today()
    day = DAYS.index(m[1].title())
    return (current - timedelta(days=(current.weekday() - day) % 7 or 7)).isoformat()


def _break_scope(text, side, steps, notes):
    if _SPAN.search(text) or _HISTORY.search(text) or _DATE.search(text):
        return text
    current = season_for_date(today())
    breaks = break_calendar(current, int_to_season(int(current[:4]) - 1))
    completed = [(k, v) for k, v in breaks.items() if v[2] <= today().isoformat()]
    if not completed:
        raise Clarification("Which season's All-Star break should be used?")
    season, (_, event, first) = max(completed)
    if today().year > date.fromisoformat(event).year:
        # Do not let the latest known historical date drift into later seasons.
        return f"{text} {season_for_date(today())}"
    if side == "since":
        steps[:] = [s for s in steps if getattr(s, "field", None) != "all_star"]
        notes.append(f"Since the last verified All-Star break includes games from {first} onward.")
        return f"{text} since {first}"
    notes.append(f"Using the latest completed All-Star break ({event}) in {season}.")
    return f"{text} {season}"


def apply_steps(request, steps):
    """Select games before aggregating, including stat-line floors and studies."""
    if not steps:
        return request
    if isinstance(request, StudyRequest):
        sources = [s for s in request.stages if isinstance(s, Games)]
        if not sources or any(s.kind == "ratings" for s in request.stages):
            raise Unsupported(
                "This statistic needs whole-season evidence and cannot be filtered by game."
            )
        if any(s.boundary or s.member for s in sources):
            raise Clarification("Which sample should have these game conditions?")
    else:
        sources = [request]
    data = request.model_dump()
    for source in sources:
        if source.basis not in ("game", "clutch", "shots") or getattr(source, "matchup", None):
            raise Unsupported("This game filter is unavailable for the selected study.")
        if source.season_type != "Regular Season" and any(
            getattr(s, "field", None) in {"all_star", "cup_stage"} for s in steps
        ):
            raise Clarification("These splits require the regular season. Choose one competition.")
        if isinstance(source, Games):
            stage = next(s for s in data["stages"] if s["name"] == source.name)
        else:
            stage = data
        stage["steps"] = [*steps, *stage["steps"]]
    try:
        return type(request).model_validate(data)
    except ValidationError as exc:
        raise Unsupported(
            "These game conditions cannot be combined with this calculation."
        ) from exc


def grouped_sample(source, field):
    return type(source).model_validate(source.model_dump() | {"group_by": (*source.groups, field)})


_ANNUAL = re.compile(
    r"\b(?:(?<!within )(?<!of )(?:(?:in|for|during) )?each (?:season|year)|by season)\b"
)
_LEADER = re.compile(
    r"\b(?:led|leads) (?:the )?(?:league|nba) in\b|"
    r"^(?:who|(?:which|what) (?:team|player)) .*\b(?:most|fewest|best|worst|highest|lowest)\b"
)


def season_words(text):
    """A breakdown in each season is different from the best single season."""
    text, annual = _ANNUAL.subn("by season", text)
    if annual and not (_SPAN.search(text) or _DATE.search(text)):
        text += " all time"
    return text


def _annual_ranking(request, text, keys):
    if not request.end_season or "season" not in request.groups or not _ANNUAL.search(text):
        return False
    return "game" in request.groups or any(
        isinstance(s, Context)
        and s.field in keys
        or isinstance(s, Threshold)
        and (s.stat in SCORE_STATES or s.stat == "previous_margin")
        for s in walk_conditions(request.steps)
    )


def split_result(request, notes, *, existing=(), question=""):
    """Qualify per split. Only rank within a split when comparing multiple subjects or games."""
    if not isinstance(request, PlayerGameRequest):
        return request, notes
    from nbatools.data.research import GAME_CONTEXT

    keys = GAME_CONTEXT | {"previous_result", "previous_venue"}
    annual = _annual_ranking(request, question, keys)
    if annual:
        keys.add("season")
    if request.metric in SCORE_STATES and "game" in request.groups:
        keys.update(set(request.groups) - {request.subject, "game"})
    fields = tuple(key for key in request.groups if key in keys and key not in existing)
    if not fields:
        return request, notes
    ids = request.player_ids if request.subject == "player" else request.team_ids
    compare_subjects = not ids or len(ids) > 1 or "game" in request.groups
    peers = (
        fields if request.rank and compare_subjects and request.subject in request.groups else ()
    )
    if peers:
        if "season" in request.groups and "season" not in peers:
            peers = (*peers, "season")
        label = ", ".join(k.replace("_", " ") for k in peers)
        notes = (*notes, f"Ranking independently within each {label} group.")
    leader = annual and peers and _LEADER.search(question)
    try:
        if isinstance(request, AnalysisRequest):
            data = request.model_dump()
            line = data["analysis"]
            if leader and not line["top"]:
                line["top"] = 1
            for floor in line["minimums"]:
                floor["by"] = tuple(dict.fromkeys((*floor["by"], *fields)))
            line["within"] = tuple(dict.fromkeys((*line["within"], *peers)))
            return AnalysisRequest.model_validate(data), notes
        if not (peers or request.minimum > 1 or request.min_attempts):
            return request, notes
        # The original flat request qualifies before ordinary splits.
        # Use the existing keyed floors to qualify buildings, days and
        # sides of the break separately, even for a single named subject.
        from nbatools.interpretation.plans import ranked_boxes

        if leader and not request.limit:
            request = request.model_copy(update={"limit": 1, "include_ties": True})
        if peers and request.calculation in ("high", "low"):
            # Rank game rows within the split. A per-subject maximum alone
            # loses the games that achieved it and cannot represent ties.
            from nbatools.engine.summary import RATES

            if request.metric in SCORE_STATES and "game" not in request.groups:
                raise Clarification("Rank games by the lead or teams by the number of games?")
            mode = request.calculation
            if request.metric not in SCORE_STATES:
                mode = "rate" if request.metric in RATES else "total"
            request = request.model_copy(
                update={
                    "calculation": mode,
                    "group_by": tuple(dict.fromkeys((*request.groups, "game"))),
                    "limit": request.limit or 1,
                    "include_ties": True,
                }
            )
        if "game" in request.groups and request.minimum > 1:
            raise Clarification("Count games for each subject or rank individual performances?")
        if request.score_coverage:
            raise Clarification("Choose complete seasons to rank within game splits.")
        return ranked_boxes(request, within=peers), notes
    except ValidationError as exc:
        raise Clarification("Choose a single grouping and qualification sample.") from exc


def _completed_history(request, notes):
    """Pin an open-ended history to completed breaks in the saved request."""
    current = season_for_date(today())
    last = int_to_season(int(current[:4]) - 1)
    breaks = break_calendar(current, last)
    if last not in breaks or current in breaks or breaks[last][2] > today().isoformat():
        return request, notes
    data = request.model_dump()
    changed = False
    for stage in data.get("stages", [data]):
        if (
            stage.get("end_season") == current
            and stage["season"] <= last
            and not (stage.get("end_date") or stage.get("game_ids"))
            and (
                "all_star" in stage.get("by", ())
                or "all_star" in stage.get("group_by", ())
                or any(step.get("field") == "all_star" for step in stage.get("steps", ()))
            )
        ):
            stage["end_season"] = last if stage["season"] != last else None
            changed = True
    if not changed:
        return request, notes
    notes = (*notes, f"Comparing completed All-Star breaks only, through {last}.")
    try:
        return type(request).model_validate(data), notes
    except ValidationError as exc:
        raise Clarification("Specify the completed seasons for this All-Star split.") from exc


def check_bubble(text, request):
    if not re.search(r"\bbubble\b", text):
        return
    for source in getattr(request, "stages", (request,)):
        if isinstance(source, (Games, PlayerGameRequest)) and not (
            source.season <= "2019-20" <= (source.end_season or source.season)
        ):
            raise Clarification("The NBA bubble was in 2019-20. Change the season or the venue?")


def research_question(text, translate):
    """Recognize scope before entity resolution can claim a building or a date."""
    text, prior = previous_game(text)
    # A dated 'since' is a continuous range, unlike post-break games
    # within an explicitly named season, or a change across one break.
    anchor = re.search(r"\bsince (?:the )?((?:19|20)\d\d) all ?star (?:game|break|weekend)\b", text)
    if anchor and not _CHANGE.search(text):
        season = int_to_season(int(anchor[1]) - 1)
        boundary = break_calendar(season).get(season)
        if boundary and boundary[2] <= today().isoformat():
            _matching_step(text, *anchor.span())
            text = text[: anchor.start()] + "since " + boundary[2] + text[anchor.end() :]
            request, notes = _within_games(text, translate)
            check_bubble(text, request)
            notes = (*notes, f"Play resumed on {boundary[2]} after the {anchor[1]} All-Star break.")
            return apply_steps(request, prior), notes
    request, notes = _within_games(text, translate)
    check_bubble(text, request)
    if (
        not re.search(rf"\b(?:through|thru|to) {_SEASON}\b", text)
        and _HISTORY.search(season_words(text))
        and (_SIDE.search(text) or _COMPARISON.search(text))
    ):
        request, notes = _completed_history(request, notes)
    return apply_steps(request, prior), notes


_BY_ARENA = re.compile(
    r"\b(?:by arena(?! and )|per arena|(?:in|at|for) (?:each|every) (?:arena|building))\b"
)


def _within_games(text, translate):
    original = text
    text = re.sub(
        r"^(?:what|which) arena (?:does|did) (.+?) average (?:the )?"
        r"(most|fewest) (points|assists|rebounds|steals|blocks)(?: (?:in|at))?\b",
        r"\1 \2 \3 per game by arena",
        text,
    )
    text, grouped = _BY_ARENA.subn(" ", text)
    text, steps, side, comparison = contexts(_clean(text))
    pair = "by arena" in text and any(isinstance(s, Logic) and s.op == "or" for s in steps)
    if pair:
        text = _clean(text.replace("by arena", " "))
    if grouped + int(pair) > 1:
        raise Clarification("Choose one arena breakdown or a pair of named buildings.")
    from nbatools.interpretation.breaks import league_shooting

    league = re.search(r"\b(?:league|nba)(?: ?wide)?\b", text) and (
        "%" in text or re.search(r"\b(?:shooting|percentages?)\b", text)
    )
    if not steps and not comparison and text == original and not re.search(r"\bneutral\b", text):
        if league and (
            "league average" not in text
            or _ANNUAL.search(text)
            or re.search(r"\b(?:by|and|vs|versus|splits|percentages)\b", text)
        ):
            if result := league_shooting(season_words(text), (), []):
                return result
        return translate(text)
    notes = []
    # "Since the break, by season" still starts at the latest break.
    # "After the break each season" asks about each season's own break.
    since_by_year = (
        side == "since"
        and "by season" in text
        and not _CHANGE.search(text)
        and not (_SPAN.search(text) or _DATE.search(text))
    )
    if since_by_year:
        text = _clean(text.replace("by season", " "))
    else:
        text = season_words(text)
    if side or comparison:
        if re.search(r"\b(?:playoffs?|postseason)\b(?! (?:teams?|entrants?|opponents?)\b)", text):
            raise Clarification("Choose the regular-season All-Star split or a playoff sample.")
        changing = _CHANGE.search(text)
        if (comparison or changing) and (grouped or pair):
            raise Clarification("Compare arenas or both sides of the break in one arena?")
        text = _break_scope(text, "after" if changing else side, steps, notes)
        if since_by_year:
            text += " by season"
        if changing:
            from nbatools.interpretation.breaks import changes

            return changes(text, steps, notes, side, translate)
        from nbatools.interpretation.breaks import break_words, split

        text = break_words(text, notes)
        if comparison:
            clause = _COMPARISON.search(original)
            together = bool(clause and re.search(r"\b(?:and|both)\b", clause[0]))
            return split(text, steps, notes, translate, together=together)
    if re.search(r"\bbubble\b", original):
        if not _SPAN.search(text) and not _DATE.search(text):
            text += " 2019-20"
        if not re.search(r"\b(?:postseason|playoffs?)\b", text):
            notes.append(
                "Regular-season bubble games are the 2020 seeding games, excluding the play-in."
            )
        text = re.sub(r"\bseeding games\b", "regular season games", text)
    named_site = any(getattr(s, "field", "arena") == "arena" for s in steps)
    if grouped or named_site:
        text = venue_words(text, notes, history=named_site)
        if any(isinstance(s, Logic) and s.op == "not" for s in steps):
            notes.append("Excluding the physical building, regardless of home designation.")
    if league:
        if result := league_shooting(text, steps, notes, arena=bool(grouped or pair)):
            return result
    if not text or re.fullmatch(r"(?:in )?(?:\d{4}(?:-\d\d)?|all time)", text):
        raise Clarification("Which statistic or game list should the filter apply to?")
    request, defaults = translate(site_games(text))
    if grouped or pair:
        if not isinstance(request, PlayerGameRequest) or request.sequence or request.matchup:
            raise Clarification("Which game statistic should be compared across arenas?")
        try:
            request = grouped_sample(request, "arena")
        except ValidationError as exc:
            raise Clarification("Choose one ranking to compare across arenas.") from exc
    if (
        steps
        and isinstance(request, PlayerGameRequest)
        and any(isinstance(s, Last) for s in request.steps)
    ):
        notes.append("Selecting recent games within the requested game filters.")
    return apply_steps(request, steps), (*defaults, *notes)
