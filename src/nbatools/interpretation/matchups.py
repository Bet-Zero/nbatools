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
    teams = re.fullmatch(
        r"(?:what (?:are|were) )?(?:the )?(?:records? (?:for |of )?)?"
        rf"(.+?)(?: records?)? (?:against|vs|versus) {each}",
        words,
    )
    base = dict(**calendar, subject="team", metric="win_pct", calculation="record")
    try:
        if teams:
            return PlayerGameRequest(
                **base, team_ids=group_names(teams[1]), group_by="team", matchup={"kind": "matrix"}
            ), tuple(notes)
        words = canonicalize(re.sub(r"\b3 (?:point|pt) battle\b", "threes battle", words))
        words = re.sub(r"\bwin_pct\b", "win rate", words)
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
            r"(?:in )?what (?:fraction|percentage|share|percent) of"
            r" (?:all )?games (?:did|does) (?:the )?winner (.+)",
            words,
        )
        eligible = re.fullmatch(
            r"(?:how often (?:did|does|do)|what (?:is|was) the win rate (?:of|for))"
            r" (?:the )?(?:teams?|side) (?:that |with |making |when )?(.+?)(?: win| won)?",
            words,
        )
        if not (all_games or eligible):
            return None
        clause = (all_games or eligible)[1]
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
            r"(?: than (?:their|its|the) opponents?)?",
            clause,
        )
        if not primary:
            return None
        return PlayerGameRequest(
            **base,
            group_by="all",
            matchup=dict(
                kind="frequency",
                stat=primary[3],
                direction=primary[2],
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
