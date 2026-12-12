import { useState, type FormEvent } from "react";
import {
  periods,
  sequences,
  dimensions,
  metricLabels,
  type GameRequest,
  type Metric,
  type Step,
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
  postseason,
  individual,
  playerOnly,
  rates,
  ratings,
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

function hasParticipation(step: Step): boolean {
  return (
    "player_id" in step ||
    ("op" in step && step.conditions.some(hasParticipation))
  );
}

function compatible(
  name: GameRequest["calculation"],
  metric: Metric,
  team: boolean,
) {
  if (ratings.has(metric))
    return team && (name === "rate" || name === "average");
  if (name === "distinct_players") return !team;
  if (postseason.has(name)) return team;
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
  const [compare, setCompare] = useState(
    initial.split_by_player ? String(initial.split_by_player) : "",
  );
  const [error, setError] = useState("");
  const { names, retry } = useIdentities(request);
  const season = currentSeasonYear();
  const seasons = Array.from({ length: season - 1995 }, (_, index) =>
    seasonName(season - index),
  );
  const team = request.subject === "team";
  const rating = ratings.has(request.metric);
  const periodAllowed =
    !rating &&
    !request.sequence &&
    !compare.trim() &&
    !request.steps.some(hasParticipation);
  const streak = request.sequence && request.sequence !== "rolling";
  const rolling = request.sequence === "rolling";
  const playoffs = request.season_type === "Playoffs";
  const by = Array.isArray(request.group_by)
    ? request.group_by
    : [request.group_by];

  function canGroup(key: string) {
    return (
      !(team && (key.startsWith("player") || individual.has(key))) &&
      (playoffs || (key !== "round" && key !== "series"))
    );
  }

  function edit() {
    setError("");
    onEdit();
  }
  function patch(changes: Partial<GameRequest>) {
    setRequest({ ...request, ...changes });
    edit();
  }
  function setSubject(subject: "player" | "team") {
    const group_by =
      request.sequence ||
      by.some(
        (dim) =>
          dim === (request.subject ?? "player") ||
          dim === "player_venue" ||
          (subject === "team" && individual.has(dim)),
      )
        ? subject
        : request.group_by;
    const metric =
      (subject === "team" && playerOnly.has(request.metric)) ||
      (subject === "player" && rating)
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
  function setSequence(sequence: GameRequest["sequence"]) {
    if (!sequence) {
      patch({ sequence: null, width: null, overlap: true });
      return;
    }
    const window = sequence === "rolling";
    patch({
      sequence,
      width: window ? (request.width ?? 5) : null,
      overlap: true,
      group_by: request.subject ?? "player",
      split_by_player: null,
      calculation: window
        ? request.calculation === "games"
          ? "average"
          : request.calculation
        : "count",
      rank: window ? (request.rank ?? "desc") : request.rank,
    });
  }
  function setMeasure(metric: Metric) {
    const calculation = streak
      ? "count"
      : rates.has(metric) || ratings.has(metric)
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
    const split = request.sequence ? null : identify(compare, names?.players);
    if (split && !validIds(split, 1)) {
      setError("Choose one player to compare games with and without them.");
      return;
    }
    if ([ids, teamIds, opponentIds].some((list) => list && !validIds(list))) {
      setError(
        "Select a unique name or enter up to 64 distinct positive IDs separated by commas.",
      );
      return;
    }
    const resolved: GameRequest = {
      ...request,
      player_ids: ids,
      split_by_player: split?.[0],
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
        <label>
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
        <label>
          Period
          <select
            value={request.period ?? ""}
            disabled={!periodAllowed}
            onChange={(e) =>
              patch({
                period: (e.target.value || null) as GameRequest["period"],
              })
            }
          >
            <option value="">Full game</option>
            {Object.entries(periods).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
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
        {names === null ? (
          <>
            Name suggestions unavailable. Enter IDs or{" "}
            <Button size="sm" onClick={retry}>
              Retry names
            </Button>
          </>
        ) : names ? (
          "Enter names or IDs separated by commas. Suggestions use the selected season."
        ) : (
          "Loading names… You can also enter IDs."
        )}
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
      {request.period && (
        <p className={styles.hint}>
          {request.period === "OT" &&
            "All overtime periods in a game count together. "}
          Periods can’t be combined with full-game participation, ratings or
          sequences. Wins and losses use the final score.
        </p>
      )}
      <fieldset className={styles.filters}>
        <legend>Filter games</legend>
        {request.steps.length > 1 && (
          <p>Filters apply in order from top to bottom.</p>
        )}
        <Filters
          steps={request.steps}
          names={names}
          subject={request.subject}
          period={request.period}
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
                disabled={
                  (team && playerOnly.has(key as Metric)) ||
                  (ratings.has(key as Metric) &&
                    (!team || !!request.period || !!streak))
                }
              >
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Calculation
          <select
            disabled={!!streak}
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
                  (key === "games" && rolling) ||
                  (!playoffs &&
                    postseason.has(key as GameRequest["calculation"])) ||
                  !compatible(
                    key as GameRequest["calculation"],
                    request.metric,
                    team,
                  )
                }
              >
                {request.period && key === "average"
                  ? request.period === "OT"
                    ? "Per OT game"
                    : "Per period"
                  : label}
              </option>
            ))}
          </select>
        </label>
        <label>
          {streak
            ? "Minimum streak"
            : request.period
              ? request.period === "OT"
                ? "Min. OT games"
                : "Minimum periods"
              : "Minimum games"}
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
            <option value="" disabled={rolling}>
              Unranked
            </option>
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
          Sequence
          <select
            disabled={!!request.period || rating || !!compare.trim()}
            value={request.sequence ?? ""}
            onChange={(e) =>
              setSequence((e.target.value || null) as GameRequest["sequence"])
            }
          >
            <option value="">All matches</option>
            {Object.entries(sequences).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {rolling && (
          <>
            <label>
              Window games
              <input
                type="number"
                min="1"
                max="100"
                inputMode="numeric"
                required
                value={request.width || ""}
                onChange={(e) => patch({ width: Number(e.target.value) })}
              />
            </label>
            <label>
              Overlap
              <select
                value={request.overlap === false ? "no" : "yes"}
                onChange={(e) => patch({ overlap: e.target.value === "yes" })}
              >
                <option value="yes">Allow</option>
                <option value="no">Disallow</option>
              </select>
            </label>
          </>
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
      {request.sequence && (
        <p className={styles.hint}>
          Sequences group by {team ? "team" : "player"}. A failed or unknown
          condition breaks the run.
        </p>
      )}
      {!request.sequence && (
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
                        !canGroup(key) ||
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
                    disabled={!canGroup(key) || by.some((x) => x === key)}
                  >
                    {label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {!request.period && (
            <IdentityInput
              label="With vs. without"
              names={names?.players}
              text={compare}
              setText={(text) => {
                setCompare(text);
                edit();
              }}
              placeholder="Optional player"
            />
          )}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <Button variant="primary" type="submit" loading={busy}>
        {busy ? "Searching…" : "Search"}
      </Button>
    </form>
  );
}
