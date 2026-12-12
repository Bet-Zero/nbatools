import { useState, type FormEvent } from "react";
import {
  metricLabels,
  type GameRequest,
  type Step,
  type Threshold,
} from "../api/search";
import { validIds, validRequest } from "../lib/answerLink";
import { Button, IconButton } from "../design-system";
import {
  calculationLabels,
  currentSeasonYear,
  groupLabels,
  seasonName,
} from "../lib/search";
import styles from "./SearchForm.module.css";

type Comparison = "min" | "max" | "equal" | "range";
type EditStep =
  | Exclude<Step, Threshold>
  | (Threshold & { comparison: Comparison });

function editStep(step: Step): EditStep {
  if (!("stat" in step)) return step;
  const { min_value: low, max_value: high } = step;
  const comparison =
    low == null
      ? "max"
      : high == null
        ? "min"
        : low === high
          ? "equal"
          : "range";
  return { ...step, comparison };
}

function toStep(step: EditStep): Step {
  if (!("stat" in step)) return step;
  const { comparison, min_value, max_value, ...fields } = step;
  const value = min_value ?? max_value;
  if (comparison === "equal")
    return { ...fields, min_value: value, max_value: value };
  if (comparison === "max") return { ...fields, max_value: value };
  if (comparison === "min") return { ...fields, min_value: value };
  return { ...fields, min_value, max_value };
}

function options(labels: Record<string, string>) {
  return Object.entries(labels).map(([value, label]) => (
    <option key={value} value={value}>
      {label}
    </option>
  ));
}

function Filter({
  step,
  update,
}: {
  step: EditStep;
  update: (step: EditStep) => void;
}) {
  if ("wl" in step)
    return (
      <label>
        Outcome
        <select
          value={step.wl}
          onChange={(e) => update({ wl: e.target.value as "W" | "L" })}
        >
          <option value="W">Wins</option>
          <option value="L">Losses</option>
        </select>
      </label>
    );
  if ("last" in step)
    return (
      <label>
        Last games per player
        <input
          type="number"
          inputMode="numeric"
          min="1"
          max="100000"
          required
          value={step.last || ""}
          onChange={(e) => update({ last: Number(e.target.value) })}
        />
      </label>
    );
  const value =
    step.comparison === "range"
      ? step.min_value
      : (step.min_value ?? step.max_value);
  return (
    <>
      <label>
        Stat
        <select
          value={step.stat}
          onChange={(e) =>
            update({ ...step, stat: e.target.value as Threshold["stat"] })
          }
        >
          {options(metricLabels)}
        </select>
      </label>
      <label>
        Condition
        <select
          value={step.comparison}
          onChange={(e) =>
            update({
              ...step,
              comparison: e.target.value as Comparison,
              min_value: value,
              max_value: null,
            })
          }
        >
          {options({
            min: "At least",
            equal: "Exactly",
            max: "At most",
            range: "Between",
          })}
        </select>
      </label>
      <label>
        {step.comparison === "range" ? "From" : "Value"}
        <input
          type="number"
          inputMode="numeric"
          min="0"
          required
          value={value ?? ""}
          onChange={(e) =>
            update({
              ...step,
              min_value: e.target.value === "" ? null : Number(e.target.value),
              max_value: step.comparison === "range" ? step.max_value : null,
            })
          }
        />
      </label>
      {step.comparison === "range" && (
        <label>
          Through
          <input
            type="number"
            inputMode="numeric"
            min={value ?? 0}
            required
            value={step.max_value ?? ""}
            onChange={(e) =>
              update({
                ...step,
                max_value:
                  e.target.value === "" ? null : Number(e.target.value),
              })
            }
          />
        </label>
      )}
    </>
  );
}

interface Props {
  initial: GameRequest;
  onEdit: () => void;
  onSearch: (request: GameRequest) => void;
  busy: boolean;
}

export default function SearchForm({ initial, onEdit, onSearch, busy }: Props) {
  const [request, setRequest] = useState(initial);
  const [players, setPlayers] = useState(initial.player_ids?.join(", ") ?? "");
  const [steps, setSteps] = useState(() => initial.steps.map(editStep));
  const [error, setError] = useState("");
  const season = currentSeasonYear();

  function edit() {
    setError("");
    onEdit();
  }
  function patch(changes: Partial<GameRequest>) {
    setRequest({ ...request, ...changes });
    edit();
  }
  function changeSteps(updated: EditStep[]) {
    setSteps(updated);
    edit();
  }
  function moveEarlier(index: number) {
    const updated = [...steps];
    [updated[index - 1], updated[index]] = [updated[index], updated[index - 1]];
    changeSteps(updated);
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    const ids = players.trim() ? players.split(",").map(Number) : null;
    if (ids && !validIds(ids)) {
      setError(
        "Enter up to 64 distinct positive player IDs separated by commas.",
      );
      return;
    }
    const resolved = { ...request, player_ids: ids, steps: steps.map(toStep) };
    if (!validRequest(resolved)) {
      setError("Check your filters and ranking settings.");
      return;
    }
    onSearch(resolved);
  }

  return (
    <form className={styles.form} onSubmit={submit} aria-label="Build a search">
      <div className={styles.grid}>
        <label>
          Season
          <select
            value={request.season}
            onChange={(e) => patch({ season: e.target.value })}
          >
            {Array.from({ length: season - 1995 }, (_, i) =>
              seasonName(season - i),
            ).map((name) => (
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
        <label className={styles.span}>
          Player IDs (optional)
          <input
            value={players}
            placeholder="All players"
            inputMode="text"
            pattern="[0-9, ]+"
            maxLength={1200}
            title="Enter player IDs separated by commas"
            onChange={(e) => {
              setPlayers(e.target.value);
              edit();
            }}
          />
        </label>
      </div>

      <fieldset className={styles.filters}>
        <legend>Filter games</legend>
        {steps.length > 1 && <p>Filters apply in order from top to bottom.</p>}
        {steps.map((step, index) => (
          <div
            key={index}
            className={styles.step}
            role="group"
            aria-label={"Step " + (index + 1)}
          >
            <div className={styles.fields}>
              <Filter
                step={step}
                update={(value) => changeSteps(steps.with(index, value))}
              />
            </div>
            <div className={styles.buttons}>
              {index > 0 && (
                <IconButton
                  aria-label={"Move step " + (index + 1) + " earlier"}
                  title="Move earlier"
                  icon="↑"
                  size="sm"
                  onClick={() => moveEarlier(index)}
                />
              )}
              <IconButton
                aria-label={"Remove step " + (index + 1)}
                title="Remove"
                icon="×"
                size="sm"
                onClick={() => changeSteps(steps.filter((_, i) => i !== index))}
              />
            </div>
          </div>
        ))}
        <div className={styles.buttons}>
          <Button
            size="sm"
            disabled={steps.length >= 32}
            onClick={() => changeSteps([...steps, { wl: "W" }])}
          >
            + Outcome
          </Button>
          <Button
            size="sm"
            disabled={steps.length >= 32}
            onClick={() =>
              changeSteps([...steps, { stat: "pts", comparison: "min" }])
            }
          >
            + Stat
          </Button>
          <Button
            size="sm"
            disabled={steps.length >= 32}
            onClick={() => changeSteps([...steps, { last: 10 }])}
          >
            + Last games
          </Button>
        </div>
      </fieldset>

      <div className={styles.grid}>
        <label>
          Measure
          <select
            value={request.metric}
            onChange={(e) =>
              patch({ metric: e.target.value as GameRequest["metric"] })
            }
          >
            {options(metricLabels)}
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
            {options(calculationLabels)}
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
            {options({
              desc: "Highest first",
              asc: "Lowest first",
              "": "Unranked",
            })}
          </select>
        </label>
      </div>
      <div className={styles.grid}>
        <label className={styles.span}>
          Group by
          <select
            value={request.group_by}
            onChange={(e) =>
              patch({ group_by: e.target.value as GameRequest["group_by"] })
            }
          >
            {options(groupLabels)}
          </select>
        </label>
        <label className={styles.span}>
          {request.calculation === "games" ? "Games per log" : "Display limit"}
          <input
            type="number"
            min="1"
            max="100000"
            inputMode="numeric"
            placeholder="All"
            value={request.limit ?? ""}
            onChange={(e) =>
              patch({
                limit: e.target.value === "" ? null : Number(e.target.value),
              })
            }
          />
        </label>
      </div>

      {error && <p role="alert">{error}</p>}
      <Button variant="primary" type="submit" loading={busy}>
        {busy ? "Searching…" : "Search"}
      </Button>
    </form>
  );
}
