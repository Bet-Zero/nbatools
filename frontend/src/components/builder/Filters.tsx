import type { GameStage, PeriodScope } from "../../api/study";
import { allowsMetric, isAction, isCollection } from "../../lib/records";
import type {
  Basis,
  Condition,
  GameRequest,
  Identities,
  Metric,
  PlayerCondition,
  Presence,
  Threshold,
} from "../../api/search";
import { metricLabels, contexts } from "../../api/search";
import { Button, IconButton } from "../../design-system";
import {
  individual,
  metricLabel,
  advanced,
  negative,
  playerOnly,
  percentages,
  ratings,
} from "../../lib/search";
import { measureAllowed } from "./sources";
import IdentityInput from "./IdentityInput";
import type { Comparison, Draft } from "./inputs";
import styles from "../SearchForm.module.css";

function comparisonOf(step: Threshold): Comparison {
  const { min_value: low, max_value: high } = step;
  if (low == null && high == null) return "min";
  if (low == null) return step.strict_max ? "under" : "max";
  if (high == null) return step.strict_min ? "over" : "min";
  return low === high && !step.strict_min && !step.strict_max
    ? "equal"
    : "range";
}

function thresholdUnit(stat: Metric) {
  if (advanced.has(stat)) return "Percentage points (20 = 20%)";
  if (stat === "pace") return "Possessions per 48 minutes";
  if (ratings.has(stat)) return "Points per 100 possessions";
  if (stat === "fta_rate" || stat === "efg_pct" || stat === "ts_pct")
    return "Fraction (1 = 100%)";
  if (percentages.has(stat)) return "Fraction (0–1)";
  return null;
}

interface Props {
  steps: Draft[];
  onChange: (steps: Draft[]) => void;
  subject: GameRequest["subject"];
  names?: Identities | null;
  depth?: number;
  single?: boolean;
  forPlayer?: boolean;
  period?: PeriodScope | null;
  sample?: GameStage;
  basis?: Basis;
}

function StatFields({
  step,
  update,
  subject,
  forPlayer,
  period,
  sample,
  basis = "game",
}: Pick<Props, "subject" | "forPlayer" | "basis" | "period" | "sample"> & {
  step: Threshold & { comparison?: Comparison };
  update: (step: Draft) => void;
}) {
  const op = step.comparison ?? comparisonOf(step);
  const value =
    op === "range" ? step.min_value : (step.min_value ?? step.max_value);
  const owner = step.owner ?? "subject";
  const isPlayer = forPlayer || (subject !== "team" && owner === "subject");
  const unit = thresholdUnit(step.stat);
  const action = sample && isAction(sample);
  const supplied = (key: Metric) =>
    action
      ? allowsMetric(sample, key) && key !== "win_pct"
      : measureAllowed(basis, key);
  const incompatible = (key: Metric) =>
    !supplied(key) ||
    (!isPlayer && playerOnly.has(key)) ||
    (ratings.has(key) && (isPlayer || !!period));
  const invalid = incompatible(step.stat);
  const min = basis === "lineup" ? 10 : negative.has(step.stat) ? -100000 : 0;
  return (
    <div className={styles.fields}>
      {!forPlayer && basis === "game" && (!action || owner !== "subject") && (
        <label>
          Applies to
          <select
            value={owner === "team" && subject === "team" ? "subject" : owner}
            onChange={(e) =>
              update({ ...step, owner: e.target.value as Threshold["owner"] })
            }
          >
            <option value="subject">
              {subject === "team" ? "This team" : "Player"}
            </option>
            {subject !== "team" && <option value="team">Player’s team</option>}
            <option value="opponent">Opponent</option>
          </select>
        </label>
      )}
      <label>
        Stat
        <select
          required
          value={invalid ? "" : step.stat}
          disabled={basis === "lineup"}
          onChange={(e) => update({ ...step, stat: e.target.value as Metric })}
        >
          {invalid && (
            <option disabled value="">
              {metricLabel(step.stat, period)} unavailable · choose a stat
            </option>
          )}
          {Object.keys(metricLabels).map((name) => {
            const key = name as Metric;
            return (
              supplied(key) &&
              (period || !key.startsWith("final_") || step.stat === key) &&
              (basis === "game" || !ratings.has(key)) && (
                <option key={key} value={key} disabled={incompatible(key)}>
                  {metricLabel(key, period)}
                </option>
              )
            );
          })}
        </select>
      </label>
      <label>
        Condition
        <select
          value={op}
          onChange={(e) =>
            update({
              ...step,
              comparison: e.target.value as Comparison,
              min_value: value,
              max_value: null,
              strict_min: undefined,
              strict_max: undefined,
            })
          }
        >
          <option value="min">At least</option>
          <option value="equal">Exactly</option>
          <option value="max">At most</option>
          <option value="over">Over</option>
          <option value="under">Under</option>
          <option value="range">Between</option>
        </select>
      </label>
      <label>
        {op === "range" ? "From" : (unit ?? "Value")}
        <input
          type="number"
          step="any"
          inputMode="decimal"
          min={min}
          max="100000"
          required
          value={value ?? ""}
          onChange={(e) =>
            update({
              ...step,
              comparison: op,
              min_value: e.target.value === "" ? null : Number(e.target.value),
              max_value: op === "range" ? step.max_value : null,
            })
          }
        />
      </label>
      {op === "range" && (
        <>
          {unit && <p className={styles.hint}>{unit}</p>}
          <label>
            Through
            <input
              type="number"
              step="any"
              inputMode="decimal"
              min={value ?? min}
              max="100000"
              required
              value={step.max_value ?? ""}
              onChange={(e) =>
                update({
                  ...step,
                  comparison: op,
                  max_value:
                    e.target.value === "" ? null : Number(e.target.value),
                })
              }
            />
          </label>
          <label>
            Endpoints
            <select
              value={Number(!!step.strict_min) + 2 * Number(!!step.strict_max)}
              onChange={(e) =>
                update({
                  ...step,
                  comparison: op,
                  strict_min: !!(Number(e.target.value) & 1),
                  strict_max: !!(Number(e.target.value) & 2),
                })
              }
            >
              <option value={0}>Include both</option>
              <option value={1}>Exclude low</option>
              <option value={2}>Exclude high</option>
              <option value={3}>Exclude both</option>
            </select>
          </label>
        </>
      )}
    </div>
  );
}

function Editor({
  step,
  update,
  names,
  subject,
  forPlayer,
  period,
  sample,
  basis,
  depth = 1,
}: Omit<Props, "steps" | "onChange"> & {
  step: Draft;
  update: (value: Draft) => void;
}) {
  if ("stat" in step)
    return (
      <StatFields
        step={step}
        update={update}
        subject={subject}
        forPlayer={forPlayer}
        period={period}
        sample={sample}
        basis={basis}
      />
    );
  if ("op" in step)
    return (
      <div className={styles.nested}>
        <label>
          Match conditions
          <select
            value={step.op}
            onChange={(e) =>
              update({ ...step, op: e.target.value as typeof step.op })
            }
          >
            <option value="and">All (AND)</option>
            <option value="or">Any (OR)</option>
            <option value="not" disabled={step.conditions.length > 1}>
              Exclude (NOT)
            </option>
          </select>
        </label>
        <Filters
          steps={step.conditions}
          period={period}
          sample={sample}
          basis={basis}
          single={step.op === "not"}
          names={names}
          subject={subject}
          depth={depth + 1}
          onChange={(conditions) =>
            update({ ...step, conditions: conditions as Condition[] })
          }
        />
      </div>
    );
  if ("wl" in step)
    return (
      <label>
        {period || (sample && isAction(sample)) ? "Final outcome" : "Outcome"}
        <select
          value={step.wl}
          onChange={(e) => update({ wl: e.target.value as "W" | "L" })}
        >
          <option value="W">Wins</option>
          <option value="L">Losses</option>
        </select>
      </label>
    );
  if ("venue" in step)
    return (
      <label>
        Venue
        <select
          value={step.venue}
          onChange={(e) =>
            update({ venue: e.target.value as typeof step.venue })
          }
        >
          <option value="home">Home</option>
          <option value="away">Away</option>
          <option value="neutral">Neutral</option>
        </select>
      </label>
    );
  if ("last" in step)
    return (
      <label>
        Last games per {subject ?? "player"}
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
  const side = (
    <label>
      Side
      <select
        value={step.side ?? "team"}
        onChange={(e) =>
          update({ ...step, side: e.target.value as "team" | "opponent" })
        }
      >
        <option value="team">Team</option>
        <option value="opponent">Opponent</option>
      </select>
    </label>
  );
  if ("field" in step)
    return (
      <div className={styles.fields}>
        <label>
          {forPlayer ? "Player context" : "Context"}
          <select
            value={step.field}
            onChange={(e) => {
              const field = e.target.value as typeof step.field;
              update({
                field,
                value: contexts[field].values[0],
                side: individual.has(field) ? undefined : step.side,
              });
            }}
          >
            {Object.entries(contexts)
              .filter(([field]) => !forPlayer || individual.has(field))
              .filter(
                ([field]) =>
                  !sample ||
                  !isAction(sample) ||
                  field === "role" ||
                  field === step.field,
              )
              .map(([field, item]) => (
                <option
                  key={field}
                  value={field}
                  disabled={
                    (subject === "team" || step.side === "opponent") &&
                    individual.has(field)
                  }
                >
                  {item.label}
                </option>
              ))}
          </select>
        </label>
        <label>
          Matches
          <select
            value={step.value}
            onChange={(e) => update({ ...step, value: e.target.value })}
          >
            {contexts[step.field].values.map((value) => (
              <option key={value} value={value}>
                {value.charAt(0).toUpperCase() + value.slice(1)}
              </option>
            ))}
          </select>
        </label>
        {!individual.has(step.field) && side}
      </div>
    );
  if ("ids" in step)
    return (
      <div className={styles.fields}>
        {side}
        <IdentityInput
          label="Step teams"
          text={step.text ?? step.ids.join(", ")}
          names={names?.teams}
          setText={(text) => update({ ...step, text })}
        />
      </div>
    );
  return (
    <div className={styles.nested}>
      <div className={styles.fields}>
        <label>
          Participation
          <select
            value={step.state ?? "with"}
            onChange={(e) =>
              update({
                ...step,
                state: e.target.value as Presence["state"],
                reason: undefined,
              })
            }
          >
            <option value="with">With</option>
            <option disabled={!!step.conditions?.length} value="without">
              Without
            </option>
            <option disabled={!!step.conditions?.length} value="missed">
              Missed
            </option>
          </select>
        </label>
        <IdentityInput
          single
          label="Player"
          text={step.text ?? (step.player_id ? String(step.player_id) : "")}
          names={names?.players}
          setText={(text) => update({ ...step, text })}
        />
        {side}
        {step.state === "missed" && (
          <label>
            Reported reason
            <select
              value={step.reason ?? ""}
              onChange={(e) =>
                update({
                  ...step,
                  reason: e.target.value ? "reported_rest" : undefined,
                })
              }
            >
              <option value="">Any</option>
              <option value="reported_rest">Rest</option>
            </select>
          </label>
        )}
      </div>
      {step.state === "without" && (
        <p>Includes games before joining or after leaving that side.</p>
      )}
      {step.state === "missed" && <p>Counts verified roster dates only.</p>}
      {(!step.state || step.state === "with") && depth < 4 && (
        <Filters
          forPlayer
          steps={step.conditions ?? []}
          names={names}
          subject="player"
          depth={depth + 1}
          onChange={(conditions) =>
            update({ ...step, conditions: conditions as PlayerCondition[] })
          }
        />
      )}
    </div>
  );
}

export default function Filters({
  steps,
  onChange,
  subject,
  names,
  depth = 1,
  single,
  forPlayer,
  period,
  sample,
  basis = "game",
}: Props) {
  const action = sample && isAction(sample);
  const full =
    steps.length >= (single ? 1 : forPlayer ? 8 : depth === 1 ? 32 : 16);
  const add = (step: Draft) => onChange([...steps, step]);
  function move(index: number) {
    const next = [...steps];
    [next[index - 1], next[index]] = [next[index], next[index - 1]];
    onChange(next);
  }
  return (
    <div className={styles.filters}>
      {steps.map((step, index) => (
        <div
          key={index}
          role="group"
          aria-label={"Step " + (index + 1)}
          className={styles.step}
        >
          <Editor
            step={step}
            update={(value) => onChange(steps.with(index, value))}
            subject={subject}
            names={names}
            depth={depth}
            period={period}
            sample={sample}
            basis={basis}
            forPlayer={forPlayer}
          />
          <div className={styles.buttons}>
            {index > 0 && depth === 1 && (
              <IconButton
                size="sm"
                aria-label={"Move step " + (index + 1) + " earlier"}
                icon="↑"
                onClick={() => move(index)}
              />
            )}
            <IconButton
              size="sm"
              aria-label={"Remove step " + (index + 1)}
              icon="×"
              onClick={() => onChange(steps.filter((_, i) => i !== index))}
            />
          </div>
        </div>
      ))}
      {!full && basis === "lineup" && (
        <div className={styles.buttons}>
          <Button
            size="sm"
            onClick={() => add({ stat: "minutes", min_value: 10 })}
          >
            + Minutes
          </Button>
        </div>
      )}
      {!full && basis !== "lineup" && (
        <div className={styles.buttons}>
          {!forPlayer && (
            <Button size="sm" onClick={() => add({ wl: "W" })}>
              + Outcome
            </Button>
          )}
          {basis !== "on_off" && (
            <Button
              size="sm"
              onClick={() => add({ stat: "pts", comparison: "min" })}
            >
              {forPlayer ? "+ Player stat" : "+ Stat"}
            </Button>
          )}
          {forPlayer ? (
            <Button
              size="sm"
              onClick={() => add({ field: "role", value: "starter" })}
            >
              + Player context
            </Button>
          ) : (
            <>
              {depth === 1 &&
                !isCollection(sample?.period) &&
                !sample?.by?.includes("passer") && (
                  <Button size="sm" onClick={() => add({ last: 10 })}>
                    + Last games
                  </Button>
                )}
              {basis === "game" && !action && (
                <Button
                  size="sm"
                  disabled={!!period}
                  onClick={() => add({ player_id: 0 })}
                >
                  + Participation
                </Button>
              )}
              <Button size="sm" onClick={() => add({ venue: "home" })}>
                + Venue
              </Button>
              {basis === "game" && (!action || subject !== "team") && (
                <Button
                  size="sm"
                  onClick={() =>
                    add(
                      subject === "team"
                        ? { field: "conference", value: "East" }
                        : { field: "role", value: "starter" },
                    )
                  }
                >
                  + Context
                </Button>
              )}
              <Button
                size="sm"
                onClick={() => add({ side: "opponent", ids: [] })}
              >
                + Teams
              </Button>
              {depth < 4 && (
                <Button
                  size="sm"
                  onClick={() => add({ op: "or", conditions: [] })}
                >
                  + Group
                </Button>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
