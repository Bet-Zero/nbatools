import catalog from "../api/statLines.json";
import type { ColumnId } from "../api/search";
import { withMeasures } from "../lib/statLines";
import StatLineEditor from "./builder/StatLineEditor";
import { useRef, useState, type FormEvent } from "react";
import {
  clutchRule,
  sources,
  periods,
  type Basis,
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
  describeScope,
  calculationLabel,
  calculationLabels,
  canSetAttempts,
  currentSeasonYear,
  groupLabels,
  metricLabel,
  postseason,
  individual,
  playerOnly,
  ratings,
  seasonName,
} from "../lib/search";
import Filters from "./builder/Filters";
import {
  calculationAllowed,
  calculationForMeasure,
  groupAllowed,
  measureAllowed,
  startSource,
} from "./builder/sources";
import IdentityInput from "./builder/IdentityInput";
import {
  identify,
  needsNames,
  resolveStep,
  useIdentities,
} from "./builder/inputs";
import styles from "./SearchForm.module.css";

interface Props {
  initial: GameRequest;
  onEdit: () => void;
  onText?: (request: GameRequest) => void;
  onSearch: (request: GameRequest) => void;
  busy: boolean;
}

function needsFullGame(step: Step): boolean {
  return (
    "player_id" in step ||
    ("stat" in step && ratings.has(step.stat)) ||
    ("op" in step && step.conditions.some(needsFullGame))
  );
}

interface SourceDraft {
  request: GameRequest;
  players: string;
  teams: string;
  opponents: string;
  games: string;
  compare: string;
}

export default function SearchForm({
  initial,
  onEdit,
  onSearch,
  busy,
  onText,
}: Props) {
  const drafts = useRef<Partial<Record<Basis, SourceDraft>>>({});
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
  const [lookingUp, setLookup] = useState("");
  const directory = request.season + request.season_type;
  const showNames =
    lookingUp === directory ||
    !!(players || teams || opponents || compare) ||
    request.steps.some(
      (step) => "ids" in step || "player_id" in step || "op" in step,
    );
  const { names, retry } = useIdentities(request, showNames);
  const season = currentSeasonYear();
  const seasons = Array.from({ length: season - 1995 }, (_, index) =>
    seasonName(season - index),
  );
  const basis = request.basis ?? "game";
  const game = basis === "game";
  const lineup = basis === "lineup";
  const rotation = basis === "on_off";
  const gameIdsRequired = !game && !lineup;
  const team = request.subject === "team";
  const compatible = (
    name: GameRequest["calculation"],
    metric: Metric,
    isTeam: boolean,
  ) =>
    request.court_minutes
      ? metric === "minutes" && (name === "total" || name === "average")
      : calculationAllowed(name, metric, isTeam, basis);
  const rating = ratings.has(request.metric);
  const periodAllowed =
    !rating &&
    !request.sequence &&
    !compare.trim() &&
    !request.steps.some(needsFullGame);
  const streak = request.sequence && request.sequence !== "rolling";
  const rolling = request.sequence === "rolling";
  const playoffs = request.season_type === "Playoffs";
  const by =
    request.group_by === "player_venue"
      ? (["player", "venue"] as Dimension[])
      : Array.isArray(request.group_by)
        ? request.group_by
        : [request.group_by];
  const needsParticipation = team && !lineup && !!players.trim();
  const resolvingNames =
    names === undefined &&
    [players, teams, lineup ? "" : opponents, compare, ...request.steps].some(
      needsNames,
    );
  const incompatibleAttempts =
    request.min_attempts != null && !canSetAttempts.has(request.metric);

  function canGroup(key: string) {
    return (
      groupAllowed(basis, key) &&
      !(team && (key.startsWith("player") || individual.has(key))) &&
      (playoffs || (key !== "round" && key !== "series"))
    );
  }

  function edit() {
    setError("");
    onEdit();
  }
  function patch(changes: Partial<GameRequest>) {
    const next = { ...request, ...changes };
    if (!next.rank || !next.limit || next.analysis || next.matchup)
      delete next.include_ties;
    setRequest(next);
    edit();
  }
  function chooseSource(source: Basis) {
    drafts.current[basis] = {
      request,
      players,
      teams,
      opponents,
      games,
      compare,
    };
    const saved = drafts.current[source];
    setRequest(saved?.request ?? startSource(source, request));
    setPlayers(saved?.players ?? players);
    setTeams(saved?.teams ?? teams);
    setGames(saved?.games ?? games);
    setOpponents(saved?.opponents ?? opponents);
    setCompare(saved?.compare ?? "");
    edit();
  }
  const line = request.analysis;
  const lineGroups = by.filter((k): k is Dimension => k !== "all");
  function toggleLine() {
    if (line) {
      patch({ analysis: undefined, rank: null });
      return;
    }
    const subject = request.subject ?? "player";
    const first =
      (Object.keys(catalog) as ColumnId[]).find(
        (k) =>
          catalog[k].metric === request.metric &&
          catalog[k].calculation === request.calculation,
      ) ?? "avg_pts";
    const measures: ColumnId[] = [
      ...new Set<ColumnId>([first, "avg_reb", "avg_ast"]),
    ];
    const next = withMeasures(request, measures, true);
    patch({
      ...next,
      group_by: lineGroups.includes(subject)
        ? request.group_by
        : [subject, ...lineGroups],
    });
  }
  function setSubject(subject: "player" | "team") {
    const mapped = [
      ...new Set(
        by.map((key) =>
          key === (request.subject ?? "player") ? subject : key,
        ),
      ),
    ];
    patch({
      subject,
      ...(line && {
        analysis: {
          ...line,
          within: line.within.filter((k) => k !== "player" && k !== "team"),
          minimums: line.minimums.map((m) => ({
            ...m,
            by: [
              ...new Set([
                subject,
                ...m.by.filter((k) => k !== "player" && k !== "team"),
              ]),
            ],
          })),
        },
      }),
      group_by: mapped.length === 1 ? mapped[0] : (mapped as Dimension[]),
    });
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
      calculation: window
        ? request.calculation === "games"
          ? "average"
          : request.calculation
        : "count",
      rank: window ? (request.rank ?? "desc") : request.rank,
    });
  }
  function setMeasure(metric: Metric) {
    patch({ metric, calculation: calculationForMeasure(request, metric) });
  }
  function groupBy(values: typeof by) {
    if (
      line &&
      by.some(
        (dim) =>
          dim !== "all" && !values.includes(dim) && line.within.includes(dim),
      )
    ) {
      setError("Remove this grouping from the peer ranking first.");
      return;
    }
    patch({
      group_by: values.length === 1 ? values[0] : (values as Dimension[]),
    });
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (resolvingNames) return;
    if (needsParticipation) {
      setError(
        "Team searches use participation for player filters. Clear the player list or switch back to Players.",
      );
      return;
    }
    if (incompatibleAttempts) {
      setError(
        "Clear the attempt minimum or choose a shooting measure with an attempt count.",
      );
      return;
    }
    if (request.calculation === "games" && request.limit != null) {
      setError(
        "Clear the display limit for a game log. Add Last games to limit each subject’s sample.",
      );
      return;
    }
    if (
      !compatible(request.calculation, request.metric, team) ||
      (!line && team && playerOnly.has(request.metric)) ||
      (!playoffs && postseason.has(request.calculation))
    ) {
      setError(
        "Choose a measure and calculation supported by this subject and competition.",
      );
      return;
    }
    if (!request.sequence && by.some((dim) => !canGroup(dim))) {
      setError("Choose groupings supported by this subject and competition.");
      return;
    }
    const ids = team && !lineup ? null : identify(players, names?.players);
    if (request.court_minutes && ids?.length !== 2) {
      setError(
        "Choose two teammates, with the player whose minutes you want first.",
      );
      return;
    }
    const teamIds = identify(teams, names?.teams);
    const opponentIds = lineup ? null : identify(opponents, names?.teams);
    const split =
      !game || request.sequence ? null : identify(compare, names?.players);
    if (lineup && ids && ids.length > 5) {
      setError("Choose at most five lineup members.");
      return;
    }
    if (gameIdsRequired && !games.trim()) {
      setError("Enter the game IDs to check for verified coverage.");
      return;
    }
    if (
      !lineup &&
      games.trim() &&
      games.split(",").some((id) => !/^\d{10}$/.test(id.trim()))
    ) {
      setError(
        "Each game ID needs 10 digits including leading zeros. Separate IDs with commas.",
      );
      return;
    }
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
      group_by: request.sequence
        ? (request.subject ?? "player")
        : request.group_by,
      player_ids: ids,
      split_by_player: split?.[0],
      team_ids: teamIds ?? undefined,
      opponent_ids: opponentIds ?? undefined,
      game_ids:
        !lineup && games.trim()
          ? games.split(",").map((id) => id.trim())
          : undefined,
      steps: request.steps.map((step) => resolveStep(step, names)),
    };
    if (
      line &&
      new Set(line.minimums.map((m) => [m.stat, ...[...m.by].sort()].join("/")))
        .size !== line.minimums.length
    ) {
      setError(
        "Combine repeated minimums for the same shot type or games and grouping.",
      );
      return;
    }
    if (line && !validRequest(resolved)) {
      setError(
        "Check the stat line. Keep the subject in the grouping and use valid keys for each minimum and ranking.",
      );
      return;
    }
    if (!validRequest(resolved)) {
      setError(
        "Check each condition, player, date and group. Groups need at least one condition.",
      );
      return;
    }
    if (
      onText &&
      ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)
        ?.value === "text"
    )
      onText(resolved);
    else onSearch(resolved);
  }

  return (
    <form
      className={styles.form}
      onSubmit={submit}
      aria-label="Build a search"
      onFocusCapture={(event) => {
        if (event.target instanceof HTMLInputElement && event.target.list)
          setLookup(directory);
      }}
    >
      <div className="guidedPreview">
        <small>Game builder</small>
        <b>
          {line ? (
            line.measures.map((k) => catalog[k].label).join(" · ")
          ) : (
            <>
              {calculationLabel(
                request.calculation,
                request.period,
                request.metric,
              )}{" "}
              · {metricLabel(request.metric, request.period)}
            </>
          )}
        </b>
        <p>
          {describeScope(
            {
              ...request,
              player_ids: identify(players, names?.players),
              team_ids: identify(teams, names?.teams),
              opponent_ids: identify(opponents, names?.teams),
              split_by_player: identify(compare, names?.players)?.[0],
              game_ids: games ? games.split(",") : null,
            },
            names ?? undefined,
            !!line,
          )}
        </p>
      </div>
      <h3 className={styles.sectionTitle}>Who and when</h3>
      <div className={styles.grid}>
        <label>
          Source
          <select
            value={basis}
            onChange={(e) => chooseSource(e.target.value as Basis)}
          >
            {Object.entries(sources).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Subject
          <select
            disabled={lineup || rotation}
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
      </div>
      {!game && (
        <p className={styles.hint}>
          Each source keeps its own filters.{" "}
          {lineup
            ? "Season lineups have at least 10 minutes. You can filter by team, members and lineup minutes."
            : rotation
              ? "Compare matched on-court and off-court minutes or point differentials. Enter game IDs with verified rotations."
              : `${clutchRule} Enter game IDs with verified play-by-play.`}
        </p>
      )}
      <div className={styles.subjects}>
        {rotation && (
          <label>
            Rotation clock
            <select
              value={request.court_minutes ?? ""}
              onChange={(e) => {
                const clock = e.target.value as GameRequest["court_minutes"];
                patch(
                  clock
                    ? {
                        court_minutes: clock,
                        metric: "minutes",
                        calculation:
                          request.calculation === "average"
                            ? "average"
                            : "total",
                      }
                    : { court_minutes: null },
                );
              }}
            >
              <option value="">Individual on/off</option>
              <option value="together">Two teammates together</option>
              <option value="without">First player without second</option>
            </select>
          </label>
        )}
        {game && (
          <label>
            Period
            <select
              value={request.period ?? ""}
              disabled={!!line || !periodAllowed}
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
        )}
        {(!team || lineup || needsParticipation) && (
          <IdentityInput
            label={
              lineup
                ? "Lineup members"
                : request.court_minutes
                  ? "Two teammates, in order"
                  : "Players (optional)"
            }
            placeholder={
              request.court_minutes
                ? "First player, second player"
                : "All players"
            }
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
        {!lineup && (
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
        )}
      </div>
      {needsParticipation && (
        <p role="status" className={styles.hint}>
          The player list still has names or IDs. To filter team games by
          player, use + Participation and clear the list.
        </p>
      )}
      <p className={styles.hint}>
        {names === null ? (
          <>
            Name suggestions unavailable. Enter IDs or{" "}
            <Button size="sm" onClick={retry}>
              Retry names
            </Button>
          </>
        ) : names || !showNames ? (
          "Enter names or IDs, separated by commas."
        ) : (
          "Loading names…"
        )}
      </p>

      {!lineup && (
        <details
          key={basis}
          open={
            gameIdsRequired ||
            !!(
              request.start_date ||
              request.end_date ||
              request.end_season ||
              games
            )
          }
          className={styles.range}
        >
          <summary>
            {game ? "Season range, dates and game IDs" : "Game IDs and dates"}
          </summary>
          <div className={styles.grid}>
            {game && (
              <label>
                End season
                <select
                  value={request.end_season ?? ""}
                  onChange={(e) =>
                    patch({ end_season: e.target.value || null })
                  }
                >
                  <option value="">Same season</option>
                  {seasons.map((name) => (
                    <option key={name} disabled={name < request.season}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
            )}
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
            <label className={game ? undefined : styles.span}>
              Game IDs
              <input
                value={games}
                placeholder={
                  gameIdsRequired
                    ? "10-digit IDs, comma separated"
                    : "All games"
                }
                onChange={(e) => {
                  setGames(e.target.value);
                  edit();
                }}
              />
            </label>
          </div>
        </details>
      )}
      {request.period && (
        <p className={styles.hint}>
          {request.period === "OT" &&
            "All overtime periods in a game count together. "}
          Periods can’t be combined with full-game participation, ratings or
          sequences. Wins and losses use the final score.
        </p>
      )}
      <fieldset className={styles.filters}>
        <legend>{lineup ? "Filter lineups" : "Filter games"}</legend>
        {request.steps.length > 1 && (
          <p>Filters apply in order from top to bottom.</p>
        )}
        <Filters
          steps={request.steps}
          names={names}
          subject={request.subject}
          period={request.period}
          basis={basis}
          onChange={(steps) => patch({ steps })}
        />
      </fieldset>
      <h3 className={styles.sectionTitle}>Stats and ranking</h3>
      {game && !request.period && !request.sequence && (
        <div className={styles.buttons}>
          <Button
            size="sm"
            disabled={
              !line &&
              !lineGroups.includes(request.subject ?? "player") &&
              lineGroups.length >= 4
            }
            onClick={toggleLine}
          >
            {line ? "Switch to a single measure" : "Build a stat line"}
          </Button>
        </div>
      )}
      {line && (
        <StatLineEditor request={request} by={lineGroups} patch={patch} />
      )}
      <div className={styles.grid}>
        {!line && (
          <>
            <label>
              Measure
              <select
                value={request.metric}
                onChange={(e) => setMeasure(e.target.value as Metric)}
              >
                {Object.keys(metricLabels)
                  .filter(
                    (key) =>
                      measureAllowed(basis, key as Metric) &&
                      (!request.court_minutes || key === "minutes") &&
                      (request.period ||
                        !key.startsWith("final_") ||
                        request.metric === key),
                  )
                  .map((key) => (
                    <option
                      key={key}
                      value={key}
                      disabled={
                        (team && playerOnly.has(key as Metric)) ||
                        (ratings.has(key as Metric) &&
                          (!team || !!request.period || !!streak))
                      }
                    >
                      {metricLabel(key as Metric, request.period)}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Calculation
              <select
                disabled={!!streak || lineup}
                value={request.calculation}
                onChange={(e) => {
                  const calculation = e.target
                    .value as GameRequest["calculation"];
                  patch({
                    calculation,
                    rank: calculation === "games" ? null : request.rank,
                  });
                }}
              >
                {Object.keys(calculationLabels).map((key) => (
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
                    {calculationLabel(
                      key as GameRequest["calculation"],
                      request.period,
                      request.metric,
                    )}
                  </option>
                ))}
              </select>
            </label>
            {!lineup && (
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
            )}
            <label>
              Rank
              <select
                disabled={request.calculation === "games"}
                value={request.rank ?? ""}
                onChange={(e) =>
                  patch({
                    rank: (e.target.value || null) as GameRequest["rank"],
                  })
                }
              >
                <option value="desc">Highest first</option>
                <option value="asc">Lowest first</option>
                <option value="" disabled={rolling}>
                  Unranked
                </option>
              </select>
            </label>
            {(canSetAttempts.has(request.metric) || incompatibleAttempts) && (
              <label>
                {rolling
                  ? "Minimum attempts per window"
                  : streak
                    ? "Minimum attempts per streak"
                    : "Minimum attempts"}
                <input
                  type="number"
                  min="1"
                  max="2147483647"
                  inputMode="numeric"
                  placeholder="None"
                  value={request.min_attempts ?? ""}
                  onChange={(e) =>
                    patch({
                      min_attempts: e.target.value
                        ? Number(e.target.value)
                        : null,
                    })
                  }
                />
              </label>
            )}
            {game && (
              <label>
                Sequence
                <select
                  disabled={!!request.period || !!compare.trim()}
                  value={request.sequence ?? ""}
                  onChange={(e) =>
                    setSequence(
                      (e.target.value || null) as GameRequest["sequence"],
                    )
                  }
                >
                  <option value="">All matches</option>
                  {Object.entries(sequences).map(([key, label]) => (
                    <option
                      key={key}
                      value={key}
                      disabled={rating && key !== "rolling"}
                    >
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            )}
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
                    onChange={(e) =>
                      patch({ overlap: e.target.value === "yes" })
                    }
                  >
                    <option value="yes">Allow</option>
                    <option value="no">Disallow</option>
                  </select>
                </label>
              </>
            )}
          </>
        )}
        <label>
          {request.include_ties ? "Rank cutoff" : "Display limit"}
          <input
            type="number"
            min="1"
            max="100000"
            inputMode="numeric"
            disabled={request.calculation === "games" && request.limit == null}
            placeholder="All"
            value={request.limit ?? ""}
            onChange={(e) =>
              patch({ limit: e.target.value ? Number(e.target.value) : null })
            }
          />
        </label>
      </div>
      {request.rank &&
        !!request.limit &&
        !request.analysis &&
        !request.matchup && (
          <label>
            <input
              type="checkbox"
              checked={!!request.include_ties}
              onChange={(e) =>
                patch({ include_ties: e.target.checked || undefined })
              }
            />
            Include ties at the cutoff
          </label>
        )}
      {incompatibleAttempts && (
        <p role="status" className={styles.hint}>
          The attempt minimum only applies to shooting measures with an attempt
          count.
        </p>
      )}
      {request.sequence && (
        <p className={styles.hint}>
          Sequences group by {team ? "team" : "player"}. A verified miss breaks
          a run. Uncertain appearances can leave it incomplete.
          {(by.length !== 1 || by[0] !== (request.subject ?? "player")) &&
            " Other groupings are paused. Choose All matches to restore them."}
        </p>
      )}
      {!request.sequence && !lineup && (
        <div className={styles.subjects}>
          <h3 className={styles.sectionTitle}>Split the results</h3>
          {by.map((dim, index) => (
            <label key={index}>
              {index === 0 ? "Group by" : "Then by"}
              <select
                value={dim}
                disabled={
                  (rotation && dim === "player") ||
                  (!!line && dim === (request.subject ?? "player"))
                }
                onChange={(e) =>
                  groupBy(
                    e.target.value
                      ? by.with(index, e.target.value as Dimension)
                      : by.filter((_, i) => i !== index),
                  )
                }
              >
                {(index > 0 || (line && by.length > 1)) && (
                  <option value="">Remove</option>
                )}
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
          {by.length < 4 && by[0] !== "all" && (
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
          {game && !request.period && (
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
      {resolvingNames && (
        <p role="status">Loading names for this competition…</p>
      )}
      <Button
        variant="primary"
        type="submit"
        loading={busy}
        disabled={resolvingNames}
      >
        {busy ? "Searching…" : "Search"}
      </Button>
      {onText && (
        <Button
          type="submit"
          value="text"
          disabled={resolvingNames || busy}
          size="sm"
        >
          Edit as text
        </Button>
      )}
    </form>
  );
}
