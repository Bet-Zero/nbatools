"""Qualified played checks on one original team game, never an appearance cohort."""

from __future__ import annotations

import json
import re

from nbatools.commands.structured_results import FinderResult, NoResult

_PREFIX = "yes_no_last_game: "


def read_request(text: str) -> dict | None:
    """Consume the entire bounded question, including both complete identities."""
    from nbatools.commands._matchup_utils import _is_exact_player_reference_phrase, detect_player
    from nbatools.commands._teammate_resolution import _only_the_name

    text = text.lower().replace("’", "'").strip(" ?.!")
    if not re.search(r"\bboth\b", text):
        return None
    # The scope may lead the question or follow the complete Boolean check.
    pair = r"(?:(?:both\s+)?(?P<a>.+?)\s+and\s+(?P<b>.+?)\s+(?P<both>both\s+)?play)"
    match = re.fullmatch(rf"(?P<scope>.+?)\s*,?\s*did\s+{pair}", text)
    if match is None:
        match = re.fullmatch(rf"did\s+{pair}\s+(?P<scope>.+)", text)
    if match is None or not re.search(r"\bboth\b", match.group(0)):
        return None
    players = []
    for key in ("a", "b"):
        fragment = match[key].strip()
        name = detect_player(fragment)
        if not name or not (
            _is_exact_player_reference_phrase(fragment, name) or _only_the_name(fragment, name)
        ):
            return None
        players.append(name)
    if players[0] == players[1]:
        return None

    scope = _read_scope(match["scope"])
    return {**scope, "event": "played_pair", "players": players} if scope else None


def _read_scope(scope: str, *, require_matchup=True, require_season=True) -> dict | None:
    """Static original-game scope shared by one- and two-player checks."""
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    scope = scope.strip(" ,")
    seasons = list(
        re.finditer(
            r"\b(?:in|during|of)\s+(?:the\s+)?(?P<season>(?:19|20)\d{2}-\d{2})(?:\s+(?:regular\s+)?season)?\b",
            scope,
        )
    )
    if len(seasons) > 1 or (require_season and not seasons):
        return None
    season_match = seasons[0] if seasons else None
    season = season_match["season"] if season_match else None
    # Reject malformed years instead of letting a resolver silently repair them.
    if season and int(season[-2:]) != (int(season[:4]) + 1) % 100:
        return None
    if season_match:
        scope = (scope[: season_match.start()] + " " + scope[season_match.end() :]).strip()
    dates = list(re.finditer(r"\b(?:before|after|since|through|on)\s+\d{4}-\d{2}-\d{2}\b", scope))
    if len(dates) > 1:
        return None
    start_date = end_date = None
    if dates:
        from datetime import date

        from nbatools.commands._date_utils import extract_date_range

        date_match = dates[0]
        try:
            date.fromisoformat(date_match.group().split()[-1])
        except ValueError:
            return None
        start_date, end_date = extract_date_range(date_match.group(), season)
        if start_date is None and end_date is None:
            return None
        scope = scope[: date_match.start()] + " " + scope[date_match.end() :]
    aliases = "|".join(re.escape(a) for a in sorted(TEAM_ALIASES, key=len, reverse=True))
    last_game = (
        r"(?:last|latest|most\s+recent)\s+(?:original\s+)?(?:(?:1|one)\s+)?"
        r"(?:(?P<venue>home|road|away)\s+)?(?:game|meeting|matchup)"
    )
    matchup = rf"\s+(?:against|versus|vs\.?)\s+(?:the\s+)?(?P<opponent>{aliases})"
    if not require_matchup:
        matchup = rf"(?:{matchup})?"
    pattern = (
        rf"(?:(?:of|in|during|from|for)\s+)?(?:the\s+)?(?P<team>{aliases})(?:'s|')?\s+"
        + last_game
        + matchup
    )
    clean = re.sub(r"\s+", " ", scope).strip()
    scope_match = re.fullmatch(pattern, clean)
    if scope_match:
        team = TEAM_ALIASES[scope_match["team"]]
        opponent = TEAM_ALIASES[scope_match["opponent"]] if scope_match["opponent"] else None
    elif not require_matchup:
        scope_match = re.fullmatch(
            r"(?:(?:in|of)\s+)?(?:(?:(?:his|her|their)(?:\s+team's)?|the|team's)\s+)?" + last_game,
            clean,
        )
        if not scope_match:
            return None
        team = opponent = None
    else:
        return None
    if team and team == opponent:
        return None
    return {
        "team": team,
        "opponent": opponent,
        "season": season,
        "start_date": start_date,
        "end_date": end_date,
        "home_only": scope_match["venue"] == "home",
        "away_only": scope_match["venue"] in ("road", "away"),
    }


def _read_scalar_request(text: str, out: dict) -> dict | None:
    from nbatools.commands._matchup_utils import _is_exact_player_reference_phrase, detect_player
    from nbatools.commands._teammate_resolution import _only_the_name

    # Preserve the existing scalar yes/no auxiliaries, not just Did. Every
    # reading still consumes the complete single identity and original scope.
    verb = r"(?:did|does|do|was|were|is|has|have|had)"
    played = r"play(?:ed|s)?"
    match = re.fullmatch(rf"(?P<scope>.+?)\s*,?\s*{verb}\s+(?P<name>.+?)\s+{played}", text)
    if match is None:
        match = re.fullmatch(rf"{verb}\s+(?P<name>.+?)\s+{played}\s+(?P<scope>.+)", text)
        # Playing FOR a team has separate ownership meaning, not merely the
        # game selected by the leading scope "For the Lakers' last game ...".
        if match and match["scope"].startswith("for "):
            return None
    if match is None:
        return None
    fragment = match["name"].strip()
    player = detect_player(fragment)
    if not player or not (
        _is_exact_player_reference_phrase(fragment, player) or _only_the_name(fragment, player)
    ):
        return None
    scope = _read_scope(match["scope"], require_matchup=False, require_season=False)
    if scope is None or (out.get("season_type") or "Regular Season") != "Regular Season":
        return None
    # Keep the existing implicit-season choice, not a new calendar/freshness rule.
    scope["season"] = scope["season"] or out.get("season")
    if not scope["season"]:
        return None
    return {**scope, "event": "played_scalar", "players": [player]}


def _admitted_minutes_check(text: str, out: dict) -> bool:
    """Keep statistical ``play <minutes bound>`` distinct from presence.

    A legacy note alone is insufficient: "play and win" can still mean an
    unqualified presence check. Require a direct minutes predicate and consume
    every remaining predicate and the original-game scope before deferring.
    """
    from nbatools.commands._constants import contains_boolean_or
    from nbatools.commands._matchup_utils import _is_exact_player_reference_phrase, detect_player
    from nbatools.commands._parse_helpers import extract_stat_predicate_spans
    from nbatools.commands._teammate_resolution import _only_the_name

    kwargs = out.get("route_kwargs") or {}
    if out.get("route") != "player_game_finder" or kwargs.get("unsupported_filters"):
        return False
    note = next((n for n in out.get("notes") or [] if n.startswith(_PREFIX)), None)
    if note is None:
        return False
    check = json.loads(note[len(_PREFIX) :])
    checks = check.get("checks") or []
    if check.get("event") or not any(c.get("stat") == "minutes" for c in checks):
        return False
    match = re.fullmatch(
        r"(?:did|does|do|was|were|is|has|have|had)\s+(?P<name>.+?)"
        r"\s+play(?:ed|s)?\s+(?P<tail>.+)",
        text.strip(" ?.!"),
    )
    if not match:
        return False
    name = detect_player(match["name"])
    if (
        not name
        or name != kwargs.get("player")
        or not (
            _is_exact_player_reference_phrase(match["name"], name)
            or _only_the_name(match["name"], name)
        )
    ):
        return False
    tail = match["tail"]
    # The static scope must be a complete suffix; unknown words cannot be
    # hidden by a previously admitted numerical/outcome note.
    for boundary in re.finditer(r"\s+", tail):
        scope = _read_scope(tail[boundary.end() :], require_matchup=False, require_season=False)
        if scope is None:
            continue
        predicates = tail[: boundary.start()]
        # Restore native implicit-actor statistical verbs on bare AND checks.
        # Explicit team-original combinations use the qualified consumer above;
        # never reopen an older appearance fallback for a newly read clause.
        bounds = (
            [
                b
                for b in extract_stat_predicate_spans(predicates)
                if b.get("verb") not in ("have", "has", "had", "record", "records", "recorded")
            ]
            if scope["team"] or contains_boolean_or(predicates)
            else extract_stat_predicate_spans(predicates)
        )
        if not bounds or bounds[0]["start"] != 0 or bounds[0]["stat"] != "minutes":
            continue

        def signature(c):
            return c.get("stat"), c.get("min_value"), c.get("max_value")

        if set(map(signature, bounds)) != set(map(signature, checks)):
            continue
        spans = [(bound["start"], bound["end"]) for bound in bounds]
        outcomes = list(re.finditer(r"\b(?:win|won|lose|lost)\b", predicates))
        if len(outcomes) > 1:
            continue
        if outcomes:
            expected = "W" if outcomes[0][0] in ("win", "won") else "L"
            # The existing OR consumer converts the outcome branch into a
            # check and sets any=True AFTER prepare. Non-OR outcome checks
            # already name their outcome in this note.
            if check.get("outcome") != expected and not re.search(r"\bor\b", predicates):
                continue
            spans.append(outcomes[0].span())
        elif check.get("outcome"):
            continue
        cursor, pieces = 0, []
        for start, end in sorted(set(spans)):
            if start < cursor:
                break
            pieces.extend((predicates[cursor:start], " CHECK "))
            cursor = end
        else:
            pieces.append(predicates[cursor:])
            structure = "".join(pieces).strip()
            # Homogeneous AND/OR is the legacy admitted contract. Do not
            # silently reinterpret a mixed tree, extra identity or unread tail.
            if any(
                re.fullmatch(rf"CHECK(?:\s*{operator}\s*CHECK)*", structure)
                for operator in (r"(?:,?\s*and|,)", "or")
            ):
                return True
    return False


def prepare(out: dict) -> dict:
    """Use the existing yes/no note boundary without introducing a request field."""
    text = out.get("normalized_query") or ""
    from nbatools.commands._original_minutes import read_request as read_minutes_request

    request = (
        read_request(text) or _read_scalar_request(text, out) or read_minutes_request(text, out)
    )
    if request is None:
        # A failed full pair reading must not fall back to the one recognized
        # player (notably an unknown first name followed by a known second).
        attempt = re.search(
            r"\bdid\s+(?:both\s+.+?\s+and\s+.+?|.+?\s+and\s+.+?\s+both)"
            r"\s+(?:not\s+)?play\b",
            text,
        )
        scalar_match = re.search(
            r"\b(?:did|does|do|was|were|is|has|have|had)\s+.+?\s+play(?:ed|s)?\b", text
        )
        scalar_attempt = False
        if scalar_match:
            prefix = text[: scalar_match.start()].strip()
            # "What was the Lakers record ... Reaves plays" is a record,
            # not a failed scalar question. A leading scope must itself be
            # consumed, or delimit the auxiliary with a question comma.
            scalar_attempt = (
                not prefix
                or prefix.endswith(",")
                or _read_scope(prefix, require_matchup=False, require_season=False) is not None
            )
        if not attempt and not scalar_attempt:
            return out
        if not attempt and _admitted_minutes_check(text, out):
            return out
        result = dict(out)
        kwargs = dict(out.get("route_kwargs") or {})
        kwargs["unsupported_filters"] = list(
            dict.fromkeys(
                [
                    *(kwargs.get("unsupported_filters") or []),
                    "multi_player_availability" if attempt else "scalar_participation",
                ]
            )
        )
        # None of the recognized names is the primary answer subject, and
        # an unadmitted check did not apply a with/without matching cohort.
        for key in (
            "player",
            "player_a",
            "player_b",
            "opponent_player",
            "with_player",
            "without_player",
        ):
            result[key] = None
            kwargs[key] = None
        result["route_kwargs"] = kwargs
        return result
    kwargs = {
        k: request[k]
        for k in ("team", "opponent", "season", "start_date", "end_date", "home_only", "away_only")
    }
    kwargs.update(
        season_type="Regular Season",
        last_n=1,
        last_n_scope="window",
        sort_by="game_date",
        limit=1,
        unsupported_filters=[],
    )
    from nbatools.commands._confidence import compute_parse_confidence, generate_alternates
    from nbatools.commands._constants import route_to_intent

    result = dict(out)
    result.update(
        route="game_finder",
        intent=route_to_intent("game_finder"),
        route_kwargs=kwargs,
        unsupported_filters=[],
        season_type="Regular Season",
        player=request["players"][0] if len(request["players"]) == 1 else None,
        player_a=None,
        player_b=None,
        opponent_player=None,
        with_player=None,
        without_player=None,
        season=request["season"],
        start_season=None,
        end_season=None,
        start_date=request["start_date"],
        end_date=request["end_date"],
        team=request["team"],
        opponent=request["opponent"],
        last_n=1,
        last_n_scope="window",
        stat=None,
        min_value=None,
        max_value=None,
        threshold_conditions=None,
        conditions=None,
        extra_conditions=None,
        count_intent=False,
        home_only=request["home_only"],
        away_only=request["away_only"],
    )
    # The whole request is now admitted by this reader. Retain contextual
    # notes, but replace the old reader's refusal rather than contradict the
    # executed answer with "no result was executed".
    result["notes"] = [
        note
        for note in out.get("notes") or []
        if not (
            isinstance(note, str)
            and note.startswith(("unsupported_boundary:", "sample_advanced_metrics:", _PREFIX))
        )
    ] + [_PREFIX + json.dumps(request)]
    result["confidence"] = compute_parse_confidence(result)
    result["alternates"] = generate_alternates(result)
    return result


def request_from_notes(notes: list | None) -> dict | None:
    for note in notes or []:
        if isinstance(note, str) and note.startswith(_PREFIX):
            request = json.loads(note[len(_PREFIX) :])
            if request.get("event") in ("played_pair", "played_scalar"):
                return request
    return None


def build_result(kwargs: dict, request: dict) -> FinderResult | NoResult:
    """Run inside the service's execution boundary: unknown is never a Boolean No."""
    import pandas as pd

    from nbatools.commands._player_identity import select_player_rows
    from nbatools.commands.data_utils import load_player_games_for_seasons
    from nbatools.commands.freshness import compute_current_through_for_seasons
    from nbatools.commands.game_summary import select_team_summary_sample

    def unavailable(note: str) -> NoResult:
        return NoResult(query_class="finder", reason="filter_not_supported", notes=[note])

    season, season_type = kwargs["season"], kwargs["season_type"]
    players = request["players"]
    scalar = len(players) == 1
    team = kwargs["team"]
    inferred = team is None
    if inferred:
        # A historical appearance supplies a candidate team, not membership
        # proof. Qualification below must establish the player's subject side.
        appearances = load_player_games_for_seasons([season], season_type)
        try:
            own = select_player_rows(appearances, players[0])
        except ValueError as exc:
            return unavailable(str(exc))
        own = own.loc[pd.to_numeric(own.minutes, errors="coerce").gt(0)]
        if own.empty:
            return unavailable("No qualified candidate team for the participation check")
        team = str(own.sort_values(["game_date", "game_id"]).iloc[-1].team_abbr)
    original = select_team_summary_sample(
        season=season,
        season_type=season_type,
        team=team,
        opponent=kwargs["opponent"],
        home_only=kwargs["home_only"],
        away_only=kwargs["away_only"],
        last_n=1,
        last_n_scope="window",
        start_date=kwargs["start_date"],
        end_date=kwargs["end_date"],
    )
    if isinstance(original, NoResult):
        return original
    if original.empty:
        return NoResult(
            query_class="finder",
            notes=["No original team game is available for the played check"],
        )
    if len(original) != 1:
        raise ValueError("The original participation check requires exactly one matchup game")
    # Who played comes from box scores (query guide, "Who played"): listed
    # with minutes is Yes; a complete box score without him is No.
    states = {name: _played_in(original, name, season, season_type) for name in players}
    if any(state is False for state, _ in states.values()):
        passed = False
    elif any(state is None for state, _ in states.values()):
        return unavailable("; ".join(note for state, note in states.values() if state is None))
    else:
        passed = True
    row = original.iloc[0]
    day = str(pd.Timestamp(row["game_date"]).date())
    minutes_check = (request.get("checks") or [None])[0]
    if minutes_check:
        from nbatools.commands._original_minutes import answer_phrase, box_line, decide_rounded

        count_check = next((c for c in request["checks"] if c["stat"] != "minutes"), None)
        seconds = count = rounded = None
        if passed:
            try:
                minutes, count, _ = box_line(
                    row, players[0], [season], season_type, count_check and count_check["stat"]
                )
            except (FileNotFoundError, ValueError) as exc:
                return unavailable(str(exc))
            decided = decide_rounded(minutes, minutes_check)
            if decided is not None:
                rounded = (minutes, decided)
            else:
                # Box-score minutes are rounded; the official report's MM:SS
                # settles a bound the rounding can't.
                from nbatools.commands._participation_observations import (
                    qualified_report_seconds,
                )

                try:
                    seconds = qualified_report_seconds(
                        row, players[0], [season], season_type, played=True
                    )
                except (FileNotFoundError, ValueError):
                    return unavailable(
                        f"{players[0]}'s box score gives {minutes:g} minutes, rounded to the "
                        "minute, which can't settle this bound, and no exact report time "
                        "is available"
                    )
                # The stored minute stands for [m - 0.5, m + 1) minutes (0 for under
                # one); a report time outside it contradicts the box score.
                low = max(minutes - 0.5, 0) * 60
                if not low <= seconds < (minutes + 1) * 60:
                    return unavailable(
                        f"{players[0]}'s box score ({minutes:g} minutes) and the official "
                        "report's time disagree"
                    )
        phrase = answer_phrase(
            row,
            players[0],
            minutes_check,
            seconds,
            count_check=count_check,
            count=count,
            rounded=rounded,
        )
    elif scalar:
        verb = "played" if passed else "did not play"
        matchup = f" against the {row['opponent_team_name']}" if kwargs["opponent"] else ""
        where = f"({day})" if matchup else f"({day} vs the {row['opponent_team_name']})"
        phrase = (
            f"{'Yes' if passed else 'No'}: {players[0]} {verb} in the "
            f"{row['team_name']}' last game{matchup} {where}"
        )
        if passed:
            # Keep useful basic Yes details only from this game's positive row.
            try:
                appearances = load_player_games_for_seasons([season], season_type)
            except FileNotFoundError:
                appearances = pd.DataFrame()
            if not appearances.empty:
                own = select_player_rows(appearances, players[0])
                own = own.loc[
                    own.game_id.astype(int).eq(int(row.game_id))
                    & pd.to_datetime(own.game_date).dt.date.eq(pd.Timestamp(row.game_date).date())
                    & own.team_id.astype(int).isin([int(row.team_id), int(row.opponent_team_id)])
                    & pd.to_numeric(own.minutes, errors="coerce").gt(0)
                ]
                if len(own) == 1:
                    actual = own.iloc[0]
                    values = [
                        f"{float(actual[c]):g} {word}"
                        for c, word in [("pts", "points"), ("reb", "rebounds"), ("ast", "assists")]
                        if c in actual and pd.notna(actual[c])
                    ]
                    if values:
                        line = ", ".join(values)
                        phrase += ": " + (" and".join(line.rsplit(",", 1)) if "," in line else line)
        phrase += "."
    else:
        verb = "both played" if passed else "did not both play"
        phrase = (
            f"{'Yes' if passed else 'No'}: {' and '.join(players)} {verb} in the "
            f"{row['team_name']}' latest original game against the "
            f"{row['opponent_team_name']} ({day})."
        )
    games = original.reset_index(drop=True).copy()
    games.insert(0, "rank", [1])
    return FinderResult(
        games=games,
        current_through=compute_current_through_for_seasons([season], season_type),
        metadata={"answer_phrase": phrase},
        caveats=[
            "The minutes check uses the box score's playing time on the selected game, "
            "or the official report's MM:SS where the box score's whole minutes can't settle it. "
            "The table shows team-game totals, not the checked player's statistics. "
            "Not playing is not a zero-stat appearance."
        ]
        if minutes_check
        else [
            "Who played comes from the selected game's box score. "
            "Table values are team-game totals, not the checked player's statistics."
        ]
        if scalar
        else [
            "Both played predicates were checked on the selected original game. "
            "A No answer means at least one player did not play; "
            "it does not imply that neither played."
        ],
    )


def _played_in(game, name: str, season: str, season_type: str) -> tuple[bool | None, str | None]:
    """Whether he played in this one team-game, read on the side he played for:
    True, False, or None (unknown) with the reason."""
    from nbatools.commands import _box_score_participation as box

    try:
        chosen = box.select_games(game, [(name, True)], [season], season_type, side="auto")
    except ValueError as exc:
        return None, str(exc)
    if not chosen.games.empty:
        return True, None
    unknown = [note for note in chosen.notes if "left out" in note]
    listed_team = _listed_without_minutes(game, name, season, season_type)
    if listed_team is not None:
        # Box-score minutes are rounded: a row with 0 may be a few seconds, so
        # only the official report's exact time, for the same team, can say he played.
        from nbatools.commands import _participation_observations as reports

        try:
            reports.qualified_report_seconds(game.iloc[0], name, [season], season_type, played=True)
            report = reports.qualified_report_observation(game.iloc[0], name, [season], season_type)
            if int(report.team_id) != listed_team:
                raise ValueError("The report and the box score list him for different teams")
        except (FileNotFoundError, ValueError):
            return None, unknown[0] if unknown else (
                f"{name} is listed in that game's box score with 0 minutes (rounded to the "
                "minute), so whether he played isn't known"
            )
        return True, None
    if unknown:
        return None, unknown[0]
    return _ruled_out(game, name, season, season_type)


def _ruled_out(game, name: str, season: str, season_type: str) -> tuple[bool | None, str | None]:
    """A No for the whole game needs each team ruled out: its box score is
    complete without him, or by his nearest games he wasn't on it that day."""
    import pandas as pd

    from nbatools.commands import _box_score_participation as box

    row = game.iloc[0]
    teams = [int(row.team_id), int(row.opponent_team_id)]
    complete = box._complete_boxes([season], season_type)
    open_teams = [t for t in teams if (int(row.game_id), t) not in complete]
    if not open_teams:
        return False, None
    try:
        player_id = box.player_id_for(
            name, box._identity_rows([season], season_type), [season], season_type, set(teams)
        )
    except ValueError as exc:
        return None, str(exc)
    history = box._history(player_id, [season])
    dates = pd.Series([pd.to_datetime(row.game_date, errors="coerce")])
    for team in open_teams:
        if box._team_on_dates(history, dates, team).iloc[0] is not False:
            return None, ("1 game left out: the box score is incomplete, so who played is unknown.")
    return False, None


def _listed_without_minutes(game, name: str, season: str, season_type: str) -> int | None:
    """The team whose box score lists him in this game, only ever with 0 minutes."""
    from nbatools.commands import _box_score_participation as box

    row = game.iloc[0]
    teams = {int(row.team_id), int(row.opponent_team_id)}
    rows = box._player_rows([season], season_type)
    try:
        player_id = box.player_id_for(
            name, box._identity_rows([season], season_type), [season], season_type, teams
        )
    except ValueError:
        return None
    listed = rows.loc[
        rows.player_id.eq(player_id) & rows.game_id.eq(int(row.game_id)) & rows.team_id.isin(teams)
    ]
    if listed.empty or listed.played.any():
        return None
    # Listed for both teams is contradictory: 0 matches no team, so never confirmed.
    return int(listed.team_id.iloc[0]) if listed.team_id.nunique() == 1 else 0
