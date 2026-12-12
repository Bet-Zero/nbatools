"""Explain selected games from the same player and team rows used for selection."""

from collections import defaultdict
from dataclasses import replace

from nbatools.data.participation.clocks import short_appearances
from nbatools.data.ratings import RATINGS, possession_rate
from nbatools.engine.models import Context, Logic, Participant, Presence, Threshold
from nbatools.engine.selection import OWNER_PREFIX, measure
from nbatools.engine.summary import ADVANCED, INDEPENDENT, SHOTS, number
from nbatools.statistics.player_advanced_metrics import ADVANCED_INPUTS, advanced_measure


def conditions(steps):
    """Walk all game conditions, keeping named players' own filters with them."""
    for step in steps:
        if isinstance(step, Logic):
            yield from conditions(step.conditions)
        else:
            yield step


def _observations(frame, fields):
    """Use the predicates' actual input values, including derived measurements."""
    observations = {}
    for prefix, stat in sorted(fields):
        key = prefix + stat
        if stat in ADVANCED:
            inputs = ADVANCED_INPUTS[stat]
            observations.update({k: frame[k] for k in inputs})
            observations[key] = [
                advanced_measure(record, stat)[0]
                for record in frame[list(inputs)].to_dict("records")
            ]
        elif stat in RATINGS:
            if "possessions" in frame:
                cols = ("possessions", "opp_possessions", "team_pts", "opp_pts", "elapsed")
                observations[key] = possession_rate(stat, *(frame[k].astype(float) for k in cols))[
                    0
                ]
        else:
            observations[key] = measure(frame, stat, prefix)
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
            )

    def lookup(game):
        for side, pid in people:
            team = game.team_id if side == "team" else game.opponent_team_id
            box = played.get((game.game_id, pid))
            state, stats, actual = "did_not_play", {}, None
            if box is not None:
                team_id, abbr, participation, values = box
                if participation == "played":
                    actual = abbr
                if team_id == team:
                    state = participation
                    if state == "played":
                        stats = values
            yield Participant(pid, names.get(pid), side, state, stats, actual)

    return lookup


def explain(request, result, selected, players):
    """Enrich only the page being inspected. Never select or qualify a second sample."""
    if request.basis != "game":
        return result
    visible = {game.game_id for row in result if isinstance(row.value, tuple) for game in row.value}
    if not visible:
        return result
    fields = set()
    people = defaultdict(set)
    if request.split_by_player:
        people["team", request.split_by_player] = set()
    for step in conditions(request.steps):
        if isinstance(step, Presence):
            people[step.side, step.player_id].update(("", c.stat) for c in step.conditions)
        elif isinstance(step, Threshold):
            fields.add((OWNER_PREFIX[step.owner], step.stat))
        elif isinstance(step, Context):
            key = step.value if step.field == "situation" else step.field
            fields.add(("opp_" if step.side == "opponent" else "", key))
    if request.calculation not in INDEPENDENT and request.metric in ADVANCED | SHOTS | RATINGS:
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
