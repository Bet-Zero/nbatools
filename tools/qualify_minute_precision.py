"""Reconcile complete clock vectors without modifying original minute tokens."""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction

from tools.period_event_evidence import (
    clock_facts,
    period_facts,
    require,
    same_clock_score_evidence,
)


def minute_mean_interval(tokens):
    """Bound serialization ambiguity without inventing source clock resolution.

    A CSV decimal token and the rounding cell of its nearest binary64 value
    delimit the representational information available here. Use exact rational
    midpoints to adjacent floats, not a numeric epsilon. A source comparison
    crossing either unchanged acceptance boundary remains an unmet obligation;
    this interval neither repairs a clock nor establishes its true precision.
    """
    tokens = list(tokens)
    require(bool(tokens), "Cannot compare an empty minute population")
    lower = upper = Fraction(0)
    for token in tokens:
        value = float(token)
        require(math.isfinite(value) and value >= 0, "Invalid serialized minute value")
        center = Fraction.from_float(value)
        before, after = math.nextafter(value, -math.inf), math.nextafter(value, math.inf)
        require(math.isfinite(before) and math.isfinite(after), "Unbounded minute serialization")
        decimal = Fraction(str(token))
        lower += min(decimal, (Fraction.from_float(before) + center) / 2)
        upper += max(decimal, (center + Fraction.from_float(after)) / 2)
    return lower / len(tokens), upper / len(tokens)


def exact_game_clock(raw, whole_raw):
    """Reject score, timeline, substitution and event-actor contradictions intact."""
    box = json.loads(whole_raw)["boxScoreTraditional"]
    final = {
        box[side]["teamId"]: box[side]["statistics"]["points"] for side in ["homeTeam", "awayTeam"]
    }
    strict_failure = None
    try:
        facts = period_facts(raw, game_id=box["gameId"], final_teams=final)
    except ValueError as exc:
        if str(exc) != "Unexplained event score change":
            raise
        strict_failure = str(exc)
        proof = same_clock_score_evidence(raw, game_id=box["gameId"], final_teams=final)
        facts = period_facts(raw, game_id=box["gameId"], final_teams=final, score_snapshots=proof)
    clocks = clock_facts(raw, whole_raw, period_report=facts)
    return facts, clocks, strict_failure


def event_clock_copy(pair, event_raw, whole_raw, *, start, end, score_snapshots=None):
    """Explicit copied full-vector refinement; original malformed tokens survive.

    Only the diagnosed display rollover ':60' is interpreted for a <=1 second
    proximity check. Exact replacement clocks come solely from validated events.
    The unchanged importer still rejects each malformed original.
    """
    import copy
    import re
    from fractions import Fraction

    from tools.period_event_evidence import clock_facts, period_facts
    from tools.season_rollover_core_bridge import _literal_clock_seconds

    whole = json.loads(whole_raw)["boxScoreTraditional"]
    facts = period_facts(
        event_raw,
        game_id=whole["gameId"],
        final_teams={
            whole[side]["teamId"]: whole[side]["statistics"]["points"]
            for side in ["homeTeam", "awayTeam"]
        },
        score_snapshots=score_snapshots,
    )
    clocks = clock_facts(event_raw, whole_raw, period_report=facts)
    ledger, result = [], {}
    for ep, raw in pair.items():
        doc = json.loads(raw)
        candidate = copy.deepcopy(doc)
        boxkey = "boxScoreTraditional" if ep == "boxscoretraditionalv3" else "boxScoreAdvanced"
        for side in ["homeTeam", "awayTeam"]:
            team = candidate[boxkey][side]
            times = {}
            for q in range(start, end + 1):
                for pid, seconds in clocks[q][team["teamId"]].items():
                    times[pid] = times.get(pid, Fraction(0)) + seconds
            for player in team["players"]:
                before = player["statistics"]["minutes"]
                try:
                    displayed = _literal_clock_seconds(before)
                except ValueError:
                    if not isinstance(before, str) or not re.fullmatch(r"\d+:60", before):
                        raise
                    displayed = Fraction(int(before.split(":")[0]) * 60 + 60)
                seconds = times.get(player["personId"], Fraction(0))
                if abs(seconds - displayed) > 1 or (seconds * 100).denominator != 1:
                    raise ValueError("Independent full-vector clock exceeds display precision")
                centis = int(seconds * 100)
                after = f"{centis // 6000}:{centis % 6000 // 100:02d}.{centis % 100:02d}"
                player["statistics"]["minutes"] = after
                ledger.append(
                    dict(
                        endpoint=ep,
                        team_id=team["teamId"],
                        player_id=player["personId"],
                        original_literal=before,
                        derived_literal=after,
                        exact_seconds=str(seconds),
                        source_sha256=hashlib.sha256(raw).hexdigest(),
                        event_sha256=hashlib.sha256(event_raw).hexdigest(),
                        whole_identity_sha256=hashlib.sha256(whole_raw).hexdigest(),
                    )
                )
        restored = copy.deepcopy(candidate)
        for side in ["homeTeam", "awayTeam"]:
            for old, changed in zip(
                doc[boxkey][side]["players"], restored[boxkey][side]["players"], strict=True
            ):
                changed["statistics"]["minutes"] = old["statistics"]["minutes"]
        if restored != doc:
            raise ValueError("Non-clock source mutation")
        result[ep] = json.dumps(candidate, separators=(",", ":")).encode()
    return result, ledger
