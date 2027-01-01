"""Attach a record source to the normal stat-line and calculation grammar."""

import re

from pydantic import TypeAdapter, ValidationError

from nbatools.data.period_samples import WINDOWS
from nbatools.data.schemas import PERIOD_DESCRIPTOR_LOOKUP
from nbatools.engine.models import Condition, Threshold, walk_conditions
from nbatools.engine.study.models import StudyRequest
from nbatools.interpretation.context import _PERIOD, extract_context
from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.stat_lines import _read_line, line_words, stat_line_cue
from nbatools.interpretation.subjects import direct_ids, full_names
from nbatools.notes import Note
from nbatools.statistics.studies import GAME_MEASURES

_COLLECTION = re.compile(r"\b(per|for each|in each|within each|by|each) (quarter|half)\b")
_RESULT = re.compile(
    rf"\b(after|despite|when|while) (?:they )?(winning|losing|tying|won|lost|tied) "
    rf"(?:the )?({_PERIOD.pattern})"
)
_AREA = re.compile(
    r"\b(left corner|right corner|corner|above (?:the )?break) "
    r"(?=fg3[am]\b|fg3_pct\b|fg_pct\b|3s?\b|shots?\b|pts\b)"
)
_CALCULATION = re.compile(
    r"\b(?:share|median|consistent|standard deviation|percentiles?|per (?:\d+ )?minutes?|"
    r"league average|personal (?:average|baseline))\b"
)
_BOARD = re.compile(r"\b(?:split by|grouped by|by role|in games (?:with|where))\b")


def _shot_scope(words, area, context, resolver):
    scope = dict(period=context.period)
    if area:
        zone = area[1]
        scope["zone"] = "above_break" if zone.startswith("above ") else zone.replace(" ", "_")
        tail = re.sub(r"^(?:3s?|shots?)\b", "fg3m", words[area.end() :])
        words = words[: area.start()] + tail
        words = re.sub(r"\b(include|including|and) attempts\b", r"\1 total fg3a", words)
        words = re.sub(r"\battempts\b", "fg3a", words)
    else:
        words = re.sub(r"\b(?:on|from) (?:all )?shots\b", " ", words)
    if re.search(r"\bclutch\b", words):
        scope["clutch"] = True
        words = re.sub(r"\bclutch(?: time)?\b", " ", words)
    links = re.search(r"\b(by|per) (?:shooter and )?(?:credited )?passer\b", words)
    if links:
        words = words[: links.start()] + words[links.end() :]
        words = re.sub(r"\bassisted (?=fg3m|fgm|pts)", "", words)
    if "assisted by" in words:
        words = full_names(words, resolver)
        if match := re.search(r"\bassisted by @p(\d+)\b", words):
            scope["assisted_by"] = [int(match[1])]
            words = words[: match.start()] + words[match.end() :]
        else:
            raise Clarification("Name a credited passer or choose a player ID in the builder.")
    # Makes on the selected shots are cumulative unless an average was requested.
    words = re.sub(r"\bby (fg3m|fgm|pts)\b(?! per game)", r"by total \1", words)
    return words, scope, links and links[1]


def _board(words, context, game_ids, scope, by_passer, collection):
    split = re.search(r"\b(per|by|split by|for each|within each) role\b", words)
    if split:
        words = words[: split.start()] + words[split.end() :]
    game_filters = []
    line, notes = _read_line(
        " ".join(words.split()), game_ids=game_ids, attributes=context, game_filters=game_filters
    )
    plan = line.analysis
    by, within = list(line.groups), list(plan.within)
    extra = []
    if collection:
        extra.append("period")
        if collection[1] != "by":
            within.append("period")
    if split:
        extra.append("role")
        if split[1] not in ("by", "split by"):
            within.append("role")
    if by_passer:
        extra.append("passer")
        if by_passer == "per":
            within.append("passer")
    minimums = [dict(by=[*m.by, *extra], stat=m.stat, minimum=m.minimum) for m in plan.minimums]
    stage = dict(
        name="sample",
        kind="games",
        subject=line.subject,
        season=line.season,
        end_season=line.end_season,
        season_type=line.season_type,
        start_date=line.start_date,
        end_date=line.end_date,
        game_ids=line.game_ids,
        by=by + extra,
        steps=list(line.steps),
        minimums=minimums,
        measures=list(plan.measures),
        having=[test.model_dump() for test in plan.having],
        rank=dict(column=plan.rank_by, order=line.rank, top=plan.top, within=within),
        **scope,
    )
    return stage, notes, game_filters


def _qualify(stage, subject, steps, measures, period=None):
    earlier = {
        k: stage[k]
        for k in ("season", "season_type", "end_season", "start_date", "end_date", "game_ids")
    }
    earlier.update(
        name="qualifying",
        kind="games",
        subject=subject,
        period=period,
        by=[subject, "game"],
        measures=measures,
        steps=steps,
    )
    stage["member"] = dict(stage="qualifying", on={subject: subject, "game": "game"})
    return [earlier, stage]


def _apply_result(stage, result, notes):
    prior = _PERIOD.fullmatch(result[3]).lastgroup
    outcome = result[2]
    test = (
        dict(min_value=0, strict_min=True)
        if outcome in {"winning", "won"}
        else dict(max_value=0, strict_max=True)
        if outcome in {"losing", "lost"}
        else dict(min_value=0, max_value=0)
    )
    rule = dict(stat="margin", **test)
    column = stage["rank"]["column"]
    if (
        stage.get("period") == prior
        and result[1] == "after"
        and column not in {"wins", "losses", "win_pct"}
    ):
        raise Clarification("Which later period should supply the measurement?")
    if column in {"wins", "losses"}:
        outcome = "W" if column == "wins" else "L"
        if any(getattr(step, "wl", outcome) != outcome for step in stage["steps"]):
            raise Clarification("Choose one final outcome.")
        stage["steps"].append(dict(wl=outcome))
    if stage.get("period") == prior:
        stage["steps"].append(rule)
        stage["measures"] = list(
            dict.fromkeys([*stage["measures"], "avg_margin", "avg_final_margin"])
        )
        return [stage]
    if result[1] == "after":
        spans = {key: PERIOD_DESCRIPTOR_LOOKUP[value] for key, value in WINDOWS.items()}
        if stage.get("period") not in spans or spans[prior][1] >= spans[stage["period"]][0]:
            raise Clarification("Choose a later period for the measurement.")
    notes.append(
        Note(
            "period_link",
            "Match the qualifying team and game before calculating the selected period.",
        )
    )
    return _qualify(stage, "team", [rule], ["avg_margin", "avg_final_margin"], prior)


def _record_words(text: str) -> str:
    """Bind the actor of a superlative, the grain and how the stat is measured."""
    duo = r"(?:shooter (?:and )?passer|passer (?:and )?shooter) (?:duos?|pairs?|combinations?)"
    text = re.sub(
        r"^(top|bottom) (players|teams) by ",
        lambda m: m[2] + " " + ("descending" if m[1] == "top" else "ascending") + " by ",
        text,
    )
    if m := re.match(
        rf"^(?:who|(?:which|what) (?:(\d+) )?(teams?|players?|{duo})) "
        r"(?:had|hit|made|recorded|scored|put up) (?:the )?(most|fewest) (.+)",
        text,
    ):
        subject = m[2] or "players"
        subject = {"team": "teams", "player": "players"}.get(subject, subject)
        what = m[4]
        if "scored" in m[0][: m.start(4)] and re.match(r"(?:per game|in |for |each )", what):
            what = "points " + what
        direction = "top" if m[3] == "most" else "bottom"
        text = f"{direction} {m[1] or '1'} {subject} by {what}"
    text = re.sub(
        rf"^((?:top|bottom) \d+) {duo} (?:by|in|for) ",
        r"\1 players by shooter and passer by ",
        text,
    )
    if "clutch" in text:
        # Unqualified volume over a set of actions is a sum of the
        # matching credits. Keep per-game and percentage wording explicit.
        if m := re.fullmatch(
            r"(?:who led (teams|players)|(?:which|what) (teams|players) led)"
            r" in (.+?)(?: top (\d+))?",
            text,
        ):
            text = f"top {m[4] or '1'} {m[1] or m[2]} by {m[3]}"
        text = re.sub(
            r"^((?:top|bottom) \d+ (?:players|teams)) (?:in|by) "
            r"(?=clutch (?:pts|points|turnovers?|tov|threes)\b(?! per game))",
            r"\1 by total ",
            text,
        )
        if m := re.fullmatch(r"(?:show|list|rank) (.+) (?:by|for each) (team|player)( .*)?", text):
            what = line_words(m[1])
            if re.fullmatch(
                r"clutch (?:pts|tov|fg3?[am]|ft[am])"
                r"(?: (?:and )?(?:pts|tov|fg3?[am]|ft[am]|fg_pct|fg3_pct|ft_pct))*",
                what,
            ):
                text = m[2] + "s by total " + what + (m[3] or "")
    return text


def record_line(text, resolver):
    """Leave single-stat game questions on their established path."""
    if (
        _PERIOD.search(text)
        or _COLLECTION.search(text)
        or re.search(r"\b(?:clutch|corner|shots|break)\b", text)
    ):
        text = _record_words(text)
    # Translate outcome clauses into ordinary count or final-result
    # rankings, leaving dates, cutoffs, splits and other clauses in place.
    if _RESULT.search(text):
        text = re.sub(
            r"\bteams (?:that|who|which) (won|lost)(?= (?:after|despite|when|while) )",
            lambda m: "teams by " + ("wins" if m[1] == "won" else "losses"),
            text,
        )
    text = re.sub(
        rf"\bteams with (?:the )?(most|fewest) (tied|won|lost) (?={_PERIOD.pattern})",
        lambda m: (
            "teams ranked by games "
            + ("ascending" if m[1] == "fewest" else "descending")
            + " when "
            + m[2]
            + " "
        ),
        text,
    )
    collection = _COLLECTION.search(text)
    result = _RESULT.search(text)
    period = _PERIOD.search(text)
    if not (
        collection
        or period
        or re.search(r"\b(?:corner|above (?:the )?break|clutch|(?:on|from) (?:all )?shots)\b", text)
    ):
        return None
    if not result and re.search(r"\b(?:gains?|increases?|difference|change|ratio) in\b", text):
        return None
    words, ids = direct_ids(text)
    if result:
        words = _RESULT.sub(" ", words, count=1)
    if collection:
        words = _COLLECTION.sub(" ", words, count=1)
    words = line_words(" ".join(words.split()))
    words = re.sub(r"\btotal shots\b", "total fga", words)
    if result and re.search(r"\b(?:efg_pct|fg_pct)\b", words):
        words = re.sub(r"\b(minimum|min|at least) (\d+) attempts\b", r"\1 \2 fga", words)
    area = _AREA.search(words)
    shots = bool(area or re.search(r"\b(?:on|from) (?:all )?shots\b", words))
    clutch = bool(re.search(r"\bclutch\b", words))
    calculation = bool(_CALCULATION.search(words))
    if not (
        collection
        or result
        or shots
        or calculation
        or _BOARD.search(words)
        or stat_line_cue(words)
        or clutch
        and re.search(r"\b(?:teams|players) by total\b", words)
    ):
        return None
    if re.search(r"\b(?:first|second|1st|2nd) half of (?:the )?season\b", text):
        raise Unsupported("Give a date range to select part of a season.")
    notes = []
    words, context = extract_context(words, notes)
    if context.calculation or context.teams:
        raise Unsupported("Select the competition and individual period conditions in the builder.")
    if collection and (context.period or result or shots or clutch):
        raise Clarification("Use one record source per sample.")
    if not (collection or result or context.period or shots or clutch):
        return None
    if calculation and context.period and not (collection or result or shots or clutch or ids):
        from nbatools.interpretation.studies import _metrics, _scope

        body, calendar, minimum = _scope(words, notes)
        if stages := _metrics(body, calendar, minimum):
            for step in stages:
                if step["kind"] == "games":
                    step["period"] = context.period
            try:
                return StudyRequest(version="2", stages=stages), tuple(notes)
            except ValidationError as exc:
                raise Unsupported("Use measures supported by the selected period.") from exc
    scope = {}
    by_passer = None
    if shots or clutch:
        if not ids:
            raise Unsupported("Include the explicit game IDs with verified play-by-play.")
        if result:
            raise Clarification("Match period outcomes to actions explicitly in the builder.")
        if shots:
            words, filters, by_passer = _shot_scope(words, _AREA.search(words), context, resolver)
            scope.update(basis="shots", shots=filters)
        else:
            if context.period:
                raise Unsupported("Clutch credits combine the end of Q4 with overtime.")
            words = re.sub(r"\bclutch(?: time)?\b", " ", words)
            scope.update(basis="clutch")
    elif collection:
        scope["period"] = "quarters" if collection[2] == "quarter" else "halves"
    else:
        scope["period"] = context.period or _PERIOD.fullmatch(result[3]).lastgroup
    stage, defaults, filters = _board(words, context, ids, scope, by_passer, collection)
    notes.extend(defaults)
    stages = _apply_result(stage, result, notes) if result else [stage]
    if filters:
        if result:
            raise Clarification("Combine independent period and full-game tests in the builder.")
        try:
            tests = TypeAdapter(list[Condition]).validate_python(filters)
        except ValidationError as exc:
            raise Clarification("Check the full-game conditions.") from exc
        measures = []
        for step in walk_conditions(tests):
            if isinstance(step, Threshold) and step.owner == "subject":
                key = step.stat if step.stat in GAME_MEASURES else "total_" + step.stat
                if key in GAME_MEASURES and key not in measures:
                    measures.append(key)
        stages = _qualify(stage, stage["subject"], tests, measures or ["games"])
        notes.append("Apply the individual game test to the full box before matching records.")
    try:
        return StudyRequest(version="2", stages=stages), tuple(notes)
    except ValidationError as exc:
        message = exc.errors(include_input=False)[0]["msg"].removeprefix("Value error, ")
        raise Unsupported(message) from exc
