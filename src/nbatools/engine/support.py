"""Explain selected games from the same player and team rows used for selection."""

from collections import defaultdict
from dataclasses import replace

from nbatools.data.participation.clocks import short_appearances
from nbatools.data.period_samples import credit_limits
from nbatools.data.ratings import RATINGS
from nbatools.engine.analysis import AnalysisRequest
from nbatools.engine.models import Context, Participant, Presence, Threshold, walk_conditions
from nbatools.engine.selection import OWNER_PREFIX, measure
from nbatools.engine.summary import ADVANCED, INDEPENDENT, SHOTS, number
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS
from nbatools.statistics.stat_lines import MEASURES


def _observations(frame, fields):
    """Use the predicates' actual input values, including derived measurements."""
    observations = {}
    for prefix, stat in sorted(fields):
        key = prefix + stat
        if stat in ADVANCED:
            observations.update({k: frame[k] for k in ADVANCED_INPUTS[stat]})
        if stat in RATINGS and "possessions" not in frame:
            # A verified whole-season rating cannot explain an individual game.
            continue
        observations[key] = measure(frame, stat, prefix)
        low, high = credit_limits(key)
        if low in frame and observations[key].isna().any():
            observations[key + "_min"] = frame[low].where(observations[key].isna())
            observations[key + "_max"] = frame[high].where(observations[key].isna())
    return {k: list(v) for k, v in observations.items()}


def _values(observations, index):
    return {field: number(values[index]) for field, values in observations.items()}


def _participants(players, games, people):
    names, played = {}, {}
    visible = players[players.player_id.isin({pid for _, pid in people})]
    for person in visible.drop_duplicates("player_id").itertuples():
        names[person.player_id] = person.player_name
    visible = visible[visible.game_id.isin(games)]
    seconds = short_appearances(visible)
    for pid, group in visible.groupby("player_id", observed=True):
        fields = {("", k) for k in ("minutes", "pts", "reb", "ast")}
        for side in ("team", "opponent"):
            fields.update(people.get((side, pid), ()))
        observations = _observations(group, fields)
        for i, r in enumerate(group.itertuples()):
            stats = _values(observations, i)
            if (r.game_id, r.team_id, pid) in seconds:
                stats["appearance_seconds"] = seconds[r.game_id, r.team_id, pid]
            played[r.game_id, pid] = (
                r.team_id,
                r.team_abbr,
                r.participation,
                stats,
                getattr(r, "side_disputed", False) is True,
            )

    def lookup(game):
        for side, pid in people:
            team = game.team_id if side == "team" else game.opponent_team_id
            box = played.get((game.game_id, pid))
            state, stats, actual = "did_not_play", {}, None
            if box is not None:
                team_id, abbr, participation, values, disputed = box
                if disputed:
                    state = "unknown"
                if participation == "played":
                    actual = abbr
                if team_id == team:
                    state = participation
                    if state == "played":
                        stats = values
            yield Participant(pid, names.get(pid), side, state, stats, actual)

    return lookup


def _conditions(steps, split_by_player=None):
    fields = set()
    people = defaultdict(set)
    if split_by_player:
        people["team", split_by_player] = set()
    for step in walk_conditions(steps):
        if isinstance(step, Presence):
            people[step.side, step.player_id].update(
                ("", c.field if isinstance(c, Context) else c.stat) for c in step.conditions
            )
        elif isinstance(step, Threshold):
            fields.add((OWNER_PREFIX[step.owner], step.stat))
        elif isinstance(step, Context):
            key = step.value if step.field == "situation" else step.field
            fields.add(("opp_" if step.side == "opponent" else "", key))
    return fields, people


def record_observations(stage, frame):
    """Expose the actual threshold inputs on each period or event summary."""
    steps = stage.steps + (stage.window.after if stage.window else ())
    fields, _ = _conditions(steps)
    fields.update(("", k) for k in SHOTS.intersection(stage.measures))
    observations = _observations(frame, fields)
    return [_values(observations, i) for i in range(len(frame))]


def explain(request, result, selected, players):
    """Enrich only the page being inspected. Never select or qualify a second sample."""
    if request.basis != "game":
        return result
    visible = {game.game_id for row in result if isinstance(row.value, tuple) for game in row.value}
    if not visible:
        return result
    fields, people = _conditions(request.steps, request.split_by_player)
    if isinstance(request, AnalysisRequest):
        # The displayed column order cannot determine whether a drill works.
        # Leave an unavailable rate absent even when it is the primary column.
        for column in request.analysis.measures:
            spec = MEASURES[column]
            if spec.metric in SHOTS and set(spec.inputs) <= set(selected):
                fields.add(("", spec.metric))
    elif request.calculation not in INDEPENDENT and request.metric in ADVANCED | SHOTS | RATINGS:
        fields.add(("", request.metric))
    group = selected[selected.game_id.isin(visible)]
    facts = {}
    if fields:
        observations = _observations(group, fields)
        for i, r in enumerate(group.itertuples()):
            facts[r.game_id, r.team_id, getattr(r, "player_id", None)] = _values(observations, i)
    if not request.period:
        for key, seconds in short_appearances(group).items():
            facts.setdefault(key, {})["appearance_seconds"] = seconds
    if not people and not facts:
        return result
    witnesses = _participants(players, visible, people) if people else None

    def annotate(game):
        key = game.game_id, game.team_id, game.player_id
        return replace(
            game,
            stats=game.stats | facts.get(key, {}),
            participants=tuple(witnesses(game)) if witnesses else (),
        )

    return [
        replace(row, value=tuple(map(annotate, row.value))) if isinstance(row.value, tuple) else row
        for row in result
    ]
