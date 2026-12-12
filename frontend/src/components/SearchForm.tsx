import { useState, type FormEvent } from "react";
import {
  dimensions,
  metricLabels,
  type GameRequest,
  type Metric,
  type Dimension,
} from "../api/search";
import { Button } from "../design-system";
import { validIds, validRequest } from "../lib/answerLink";
import {
  advanced,
  calculationLabels,
  canSetAttempts,
  currentSeasonYear,
  groupLabels,
  independent,
  playerOnly,
  rates,
  seasonName,
} from "../lib/search";
import Filters from "./builder/Filters";
import IdentityInput from "./builder/IdentityInput";
import { identify, resolveStep, useIdentities } from "./builder/inputs";
import styles from "./SearchForm.module.css";

interface Props {
  initial: GameRequest;
  onEdit: () => void;
  onSearch: (request: GameRequest) => void;
  busy: boolean;
}

function compatible(
  name: GameRequest["calculation"],
  metric: Metric,
  team: boolean,
) {
  if (name === "distinct_players") return !team;
  if (independent.has(name)) return true;
  if (name === "rate") return rates.has(metric);
  if (name === "total") return !rates.has(metric);
  return !advanced.has(metric) || name === "average";
}

export default function SearchForm({ initial, onEdit, onSearch, busy }: Props) {
  const [request, setRequest] = useState(initial);
  const [players, setPlayers] = useState(initial.player_ids?.join(", ") ?? "");
  const [teams, setTeams] = useState(initial.team_ids?.join(", ") ?? "");
  const [opponents, setOpponents] = useState(
    initial.opponent_ids?.join(", ") ?? "",
  );
  const [games, setGames] = useState(initial.game_ids?.join(", ") ?? "");
  const [error, setError] = useState("");
  const names = useIdentities(request);
  const season = currentSeasonYear();
  const seasons = Array.from({ length: season - 1995 }, (_, index) =>
    seasonName(season - index),
  );
  const team = request.subject === "team";
  const by = Array.isArray(request.group_by)
    ? request.group_by
    : [request.group_by];

  function edit() {
    setError("");
    onEdit();
  }
  function patch(changes: Partial<GameRequest>) {
    setRequest({ ...request, ...changes });
    edit();
  }
  function setSubject(subject: "player" | "team") {
    const group_by = subject === "team" ? "team" : "player";
    const metric =
      subject === "team" && playerOnly.has(request.metric)
        ? "pts"
        : request.metric;
    const calculation = compatible(
      request.calculation,
      metric,
      subject === "team",
    )
      ? request.calculation
      : "average";
    patch({ subject, group_by, metric, calculation });
  }
  function setMeasure(metric: Metric) {
    const calculation = rates.has(metric)
      ? "rate"
      : compatible(request.calculation, metric, team)
        ? request.calculation
        : "average";
    patch({
      metric,
      calculation,
      min_attempts: canSetAttempts.has(metric)
        ? request.min_attempts
        : undefined,
    });
  }
  function groupBy(values: typeof by) {
    patch({
      group_by: values.length === 1 ? values[0] : (values as Dimension[]),
    });
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    const ids = team ? null : identify(players, names?.players);
    const teamIds = identify(teams, names?.teams);
    const opponentIds = identify(opponents, names?.teams);
    if ([ids, teamIds, opponentIds].some((list) => list && !validIds(list))) {
      setError(
        "Select a unique name or enter up to 64 distinct positive IDs separated by commas.",
      );
      return;
    }
    const resolved: GameRequest = {
      ...request,
      player_ids: ids,
      team_ids: teamIds ?? undefined,
      opponent_ids: opponentIds ?? undefined,
      game_ids: games.trim()
        ? games.split(",").map((id) => id.trim())
        : undefined,
      steps: request.steps.map((step) => resolveStep(step, names)),
    };
    if (!validRequest(resolved)) {
      setError(
        "Check each condition, player, date and group. Groups need at least one condition.",
      );
      return;
    }
    onSearch(resolved);
  }

  return (
    <form className={styles.form} onSubmit={submit} aria-label="Build a search">
      <div className={styles.grid}>
        <label>
          Subject
          <select
            value={request.subject ?? "player"}
            onChange={(e) => setSubject(e.target.value as "player" | "team")}
          >
            <option value="player">Players</option>
            <option value="team">Teams</option>
          </select>
        </label>
        <label>
          Season
          <select
            value={request.season}
            onChange={(e) => patch({ season: e.target.value })}
          >
            {seasons.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label className={styles.span}>
          Competition
          <select
            value={request.season_type}
            onChange={(e) =>
              patch({
                season_type: e.target.value as GameRequest["season_type"],
              })
            }
          >
            <option>Regular Season</option>
            <option>Playoffs</option>
          </select>
        </label>
      </div>
      <div className={styles.subjects}>
        {!team && (
          <IdentityInput
            label="Player IDs (optional)"
            placeholder="All players"
            names={names?.players}
            text={players}
            setText={(value) => {
              setPlayers(value);
              edit();
            }}
          />
        )}
        <IdentityInput
          label="Teams"
          placeholder="All teams"
          names={names?.teams}
          text={teams}
          setText={(value) => {
            setTeams(value);
            edit();
          }}
        />
        <IdentityInput
          label="Opponents"
          placeholder="All opponents"
          names={names?.teams}
          text={opponents}
          setText={(value) => {
            setOpponents(value);
            edit();
          }}
        />
      </div>
      <p className={styles.hint}>
        {names === null
          ? "Name suggestions unavailable. Enter IDs."
          : names
            ? "Enter names or IDs separated by commas. Suggestions use the selected season."
            : "Loading names… You can also enter IDs."}
      </p>

      <details
        open={
          !!(
            initial.start_date ||
            initial.end_date ||
            initial.end_season ||
            initial.game_ids
          )
        }
        className={styles.range}
      >
        <summary>Season range, dates and game IDs</summary>
        <div className={styles.grid}>
          <label>
            End season
            <select
              value={request.end_season ?? ""}
              onChange={(e) => patch({ end_season: e.target.value || null })}
            >
              <option value="">Same season</option>
              {seasons.map((name) => (
                <option key={name} disabled={name < request.season}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label>
            From date
            <input
              type="date"
              value={request.start_date ?? ""}
              onChange={(e) => patch({ start_date: e.target.value || null })}
            />
          </label>
          <label>
            Through date
            <input
              type="date"
              value={request.end_date ?? ""}
              onChange={(e) => patch({ end_date: e.target.value || null })}
            />
          </label>
          <label>
            Game IDs
            <input
              value={games}
              placeholder="All games"
              onChange={(e) => {
                setGames(e.target.value);
                edit();
              }}
            />
          </label>
        </div>
      </details>
      <fieldset className={styles.filters}>
        <legend>Filter games</legend>
        {request.steps.length > 1 && (
          <p>Filters apply in order from top to bottom.</p>
        )}
        <Filters
          steps={request.steps}
          names={names}
          subject={request.subject}
          onChange={(steps) => patch({ steps })}
        />
      </fieldset>
      <div className={styles.grid}>
        <label>
          Measure
          <select
            value={request.metric}
            onChange={(e) => setMeasure(e.target.value as Metric)}
          >
            {Object.entries(metricLabels).map(([key, label]) => (
              <option
                key={key}
                value={key}
                disabled={team && playerOnly.has(key as Metric)}
              >
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Calculation
          <select
            value={request.calculation}
            onChange={(e) => {
              const calculation = e.target.value as GameRequest["calculation"];
              patch({
                calculation,
                rank: calculation === "games" ? null : request.rank,
              });
            }}
          >
            {Object.entries(calculationLabels).map(([key, label]) => (
              <option
                key={key}
                value={key}
                disabled={
                  !compatible(
                    key as GameRequest["calculation"],
                    request.metric,
                    team,
                  )
                }
              >
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Minimum games
          <input
            type="number"
            min="1"
            max="100000"
            required
            inputMode="numeric"
            value={request.minimum || ""}
            onChange={(e) => patch({ minimum: Number(e.target.value) })}
          />
        </label>
        <label>
          Rank
          <select
            disabled={request.calculation === "games"}
            value={request.rank ?? ""}
            onChange={(e) =>
              patch({ rank: (e.target.value || null) as GameRequest["rank"] })
            }
          >
            <option value="desc">Highest first</option>
            <option value="asc">Lowest first</option>
            <option value="">Unranked</option>
          </select>
        </label>
        {canSetAttempts.has(request.metric) && (
          <label>
            Minimum attempts
            <input
              type="number"
              min="1"
              inputMode="numeric"
              placeholder="None"
              value={request.min_attempts ?? ""}
              onChange={(e) =>
                patch({
                  min_attempts: e.target.value ? Number(e.target.value) : null,
                })
              }
            />
          </label>
        )}
        <label>
          Display limit
          <input
            type="number"
            min="1"
            max="100000"
            inputMode="numeric"
            placeholder="All"
            value={request.limit ?? ""}
            onChange={(e) =>
              patch({ limit: e.target.value ? Number(e.target.value) : null })
            }
          />
        </label>
      </div>
      <div className={styles.subjects}>
        {by.map((dim, index) => (
          <label key={index}>
            {index === 0 ? "Group by" : "Then by"}
            <select
              value={dim}
              onChange={(e) =>
                groupBy(
                  e.target.value
                    ? by.with(index, e.target.value as Dimension)
                    : by.filter((_, i) => i !== index),
                )
              }
            >
              {index > 0 && <option value="">Remove</option>}
              {Object.entries(by.length === 1 ? groupLabels : dimensions).map(
                ([key, label]) => (
                  <option
                    key={key}
                    value={key}
                    disabled={
                      (team && key.startsWith("player")) ||
                      (dim !== key && by.some((x) => x === key))
                    }
                  >
                    {label}
                  </option>
                ),
              )}
            </select>
          </label>
        ))}
        {by.length < 4 && by[0] !== "player_venue" && by[0] !== "all" && (
          <label>
            Add split
            <select
              value=""
              onChange={(e) => groupBy([...by, e.target.value as Dimension])}
            >
              <option value="" disabled>
                Choose split…
              </option>
              {Object.entries(dimensions).map(([key, label]) => (
                <option
                  key={key}
                  value={key}
                  disabled={
                    (team && key === "player") || by.some((x) => x === key)
                  }
                >
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <Button variant="primary" type="submit" loading={busy}>
        {busy ? "Searching…" : "Search"}
      </Button>
    </form>
  );
}
