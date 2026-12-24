"""Resolve the oriented side, denominator and any signed game margins independently."""

import re

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import resolve_team
from nbatools.data.identity.franchise import franchise_team_id
from nbatools.engine.models import PlayerGameRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.language import Clarification
from nbatools.interpretation.measures import canonicalize


def group_names(text):
    words = text.split()
    ids = []
    while words:
        if words[0] in {"and", "the", "&"}:
            words.pop(0)
            continue
        for n in range(min(len(words), 5), 0, -1):
            team = resolve_team(" ".join(words[:n]))
            if team.is_confident and (team_id := franchise_team_id(team.resolved)):
                ids.append(team_id)
                del words[:n]
                break
        else:
            raise Clarification(f"Check the team name near “{words[0][:50]}”.")
    return ids


def _ranked_matrix(words, text, calendar):
    """Only a defined metric and clock establish the group. Never assume a final table."""
    if not re.search(r"\b(?:top|bottom) \d+\b", words):
        return None
    each = r"(?:each other|1 another)"
    words = re.sub(
        r"^(?:what (?:are|were) |show (?:me )?)?(?:the )?records? (?:for |of )?", "", words
    )
    words = re.sub(rf"\b(?:against|vs|versus) {each}\b", "", words)
    words = re.sub(r"\b(?:records?|among|for|of|the)\b", "", words)
    words = " ".join(words.split())
    group = re.fullmatch(
        r"(top|bottom) (\d+) (?:nba )?teams? (?:ranked )?by (final )?"
        r"(?:win (?:percentage|pct|%)|win%|winning percentage|win_pct)"
        r"( entering each game| before each game| going into each game| at season end)?",
        words,
    )
    if not group:
        raise Clarification(
            "Choose teams by win percentage and give a date, final or entering each game."
        )
    dated = re.search(r"\bas of\b", text)
    final = group[3] or group[4] == " at season end"
    entering = group[4] and not group[4].endswith("season end")
    if sum(map(bool, (dated, final, entering))) != 1 or dated and not calendar["end_date"]:
        raise Clarification(
            "Which ranking should apply? Use as of a date, final, or entering each game."
        )
    if calendar["season_type"] != "Regular Season" or calendar["end_season"]:
        raise Clarification("Rank teams in one regular season.")
    return dict(
        kind="matrix",
        ranking=dict(
            clock="as_of" if dated else "final" if final else "entering",
            size=int(group[2]),
            order="desc" if group[1] == "top" else "asc",
        ),
    )


def matchup_line(text):
    each = r"(?:each other|1 another)"
    if not re.search(rf"\b(?:{each}|more|fewer|battle|outrebounded|out rebounded)\b", text):
        return None
    if not re.search(
        r"\b(?:records?|how often|fraction|percentage|share|percent|win rate|win percentage)\b",
        text,
    ):
        return None
    notes = []
    words, calendar = extract_calendar(text, notes, [])
    words = re.sub(r"(?: (?:during|in|for|the))+$", "", words)
    reverse = re.fullmatch(
        rf"(?:what (?:are|were) )?(?:the )?records? (?:against|vs|versus) {each} "
        r"(?:for|among|of) (.+)",
        words,
    )
    teams = reverse or re.fullmatch(
        r"(?:what (?:are|were) )?(?:the )?(?:records? (?:for |of )?)?"
        rf"(.+?)(?: records?)? (?:against|vs|versus) {each}",
        words,
    )
    base = dict(**calendar, subject="team", metric="win_pct", calculation="record")
    try:
        if re.search(rf"\b(?:against|vs|versus) {each}\b", words) and (
            ranked := _ranked_matrix(words, text, calendar)
        ):
            return PlayerGameRequest(**base, group_by="team", matchup=ranked), tuple(notes)
        if teams:
            return PlayerGameRequest(
                **base, team_ids=group_names(teams[1]), group_by="team", matchup={"kind": "matrix"}
            ), tuple(notes)
        words = canonicalize(re.sub(r"\b3 (?:point|pt) battle\b", "threes battle", words))
        words = re.sub(r"\bwin_pct\b", "win rate", words)
        words = re.sub(
            r"^when (?:a team|teams) (.+) what (?:is|was|were) (?:their|its) records?$",
            r"what was the win rate for teams that \1",
            words,
        )
        words = re.sub(
            r" (and|but|while) (?:(?:were|got|was) )?out ?rebounded$", r" \1 fewer reb", words
        )
        words = re.sub(
            r"\bout ?rebounded(?: by (?:at least )?(\d+))?\b",
            lambda m: (m[1] or "1") + " fewer reb",
            words,
        )
        words = re.sub(
            r"\bwin (?:despite|while|when|even after) losing (?:the )?(\w+) battle$",
            lambda m: ("more " if m[1] in ("tov", "pf") else "fewer ") + m[1] + " win",
            words,
        )
        words = re.sub(r"\b(?:(?:that|who) )?(?:were |are )?(\d+ fewer reb)\b", r"\1", words)

        # Parse optional trailing band definition before the primary comparison.
        bands = {}
        band = re.search(
            r" (?:by|grouped by) (\w+) (?:differential|difference|margin)"
            r" bands?(?: at)? ((?:-?\d+ )*-?\d+)$",
            words,
        )
        if band:
            words = words[: band.start()]
            bands = dict(band=band[1], cuts=list(map(int, band[2].split())))
        all_games = re.fullmatch(
            r"(?:(?:in )?what (?:fraction|percentage|share|percent) of (?:all )?games|how often)"
            r" (?:did|does) (?:the )?(winner|winning team|loser|losing team) (.+)",
            words,
        )
        eligible = re.fullmatch(
            r"(?:how often (?:did|does|do)|what (?:is|was) the win rate (?:of|for))"
            r" (?:the )?(?:teams?|side) (?:that |with |making |when )?(.+?)(?: win| won)?",
            words,
        )
        named = re.fullmatch(
            r"how often (?:did|do|does) (?:the )?(.+?) win when (?:they )?(.+)", words
        )
        if not (all_games or eligible or named):
            return None
        clause = all_games[2] if all_games else eligible[1] if eligible else named[2]
        extra = re.search(
            r" (?:but|and|while|despite) (?:also )?(?:loses?|lost|losing)"
            r" (?:the )?(\w+)(?: battle)?$",
            clause,
        )
        secondary = {}
        if extra:
            key = (
                "also_more"
                if extra[1] in ("tov", "pf") and extra[0].endswith(" battle")
                else "lose"
            )
            secondary[key] = extra[1]
            clause = clause[: extra.start()]
        elif extra := re.search(
            r" (?:but|and|while|despite) (?:also )?(?:making |having |grabbing |with )?"
            r"(more|fewer) (\w+)$",
            clause,
        ):
            secondary["also_more" if extra[1] == "more" else "lose"] = extra[2]
            clause = clause[: extra.start()]
        primary = re.fullmatch(
            r"(?:(?:made|makes?|had|has|have|attempts?|take|takes"
            r"|gets?|got|hit|hits|hitting|making) )?"
            r"(?:(?:at least )?(\d+)\+? )?(more|fewer) (\w+)"
            r"(?: than (?:their|its|the) (?:opponents?|loser))?",
            clause,
        )
        if not primary:
            return None
        if named and not eligible:
            team = resolve_team(named[1])
            if not team.is_confident or not (identity := franchise_team_id(team.resolved)):
                raise Clarification("Name a single team for this comparison.")
            base["team_ids"] = [identity]
        reverse = all_games and all_games[1] in ("loser", "losing team")
        direction = primary[2]
        if reverse:
            # All-final questions display each winning side. Reverse every
            # predicate, not just the primary one, when asked about the loser.
            direction = "fewer" if direction == "more" else "more"
            secondary = {
                ("lose" if k == "also_more" else "also_more"): v for k, v in secondary.items()
            }
            notes.append("The losing side's differences are reversed for the winning side.")
        return PlayerGameRequest(
            **base,
            group_by="all",
            matchup=dict(
                kind="frequency",
                stat=primary[3],
                direction=direction,
                margin=int(primary[1] or 1),
                **secondary,
                denominator="all" if all_games else "eligible",
                **bands,
            ),
        ), tuple(notes)
    except ValidationError as exc:
        raise Clarification(
            "Choose distinct teams or supported box counts and increasing band edges."
        ) from exc
