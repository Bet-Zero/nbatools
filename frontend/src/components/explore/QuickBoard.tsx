import { useState } from "react";
import type {
  GameResult,
  GameRequest,
  Metric,
  Step,
  ColumnId,
  StatLine,
} from "../../api/search";
import catalog from "../../api/statLines.json";
import { describeScope, metricLabel } from "../../lib/search";
import { validSeason } from "../../lib/answerLink";
import { isFraction, labels, resultFilter, withOutcome } from "./split";
import { keyFor } from "../../lib/statLines";
import { canUseLine } from "./measureChanges";
import { MeasurePicker } from "./SplitMeasures";
type Props = {
  result: GameResult;
  apply: (q: GameRequest) => void;
  cancel: () => void;
  edit: () => void;
};

export default function QuickBoard({ result, apply, cancel, edit }: Props) {
  const [q, write] = useState(result.request);
  const plan = q.analysis;
  const picker =
    canUseLine(q) &&
    (!!plan || q.calculation === "record" || !!keyFor(q.metric, q.calculation));
  const range = !!result.request.end_season;
  const seasonError =
    !validSeason(q.season) || (range && !validSeason(q.end_season))
      ? "Use consecutive years for each season, such as 2024–25."
      : q.end_season && q.end_season < q.season
        ? "The last season must be the same as or later than the first season."
        : "";
  function set(changes: Partial<GameRequest>) {
    write({ ...q, ...changes });
  }
  function line(changes: Partial<StatLine>) {
    if (plan) set({ analysis: { ...plan, ...changes } });
  }
  function replace(i: number, next: Step) {
    set({ steps: q.steps.map((s, j) => (i === j ? next : s)) });
  }
  const simple =
    q.steps.every((s) => !("op" in s)) &&
    q.steps.filter((s) => "wl" in s).length <= 1;
  return (
    <form
      className="subpanel quickBoard"
      onSubmit={(e) => {
        e.preventDefault();
        if (!seasonError) apply(q);
      }}
    >
      <h3>Quick edit</h3>
      <p>{describeScope(q, result.identities)}</p>
      <label>
        {range ? "First season" : "Season"}
        <input
          required
          pattern="[0-9]{4}-[0-9]{2}"
          value={q.season}
          onChange={(e) => set({ season: e.target.value })}
        />
      </label>
      {range && (
        <label>
          Last season
          <input
            required
            pattern="[0-9]{4}-[0-9]{2}"
            value={q.end_season ?? ""}
            onChange={(e) => set({ end_season: e.target.value })}
          />
        </label>
      )}
      {seasonError && <p role="alert">{seasonError}</p>}
      <label>
        Competition
        <select
          value={q.season_type}
          onChange={(e) =>
            set({ season_type: e.target.value as GameRequest["season_type"] })
          }
        >
          <option>Regular Season</option>
          <option>Playoffs</option>
        </select>
      </label>
      {simple && (
        <label>
          Outcome
          <select
            value={resultFilter(q) ?? ""}
            onChange={(e) => write(withOutcome(q, e.target.value))}
          >
            <option value="">All games</option>
            <option value="W">Wins</option>
            <option value="L">Losses</option>
          </select>
        </label>
      )}
      {q.steps.map((s, i) => {
        if ("last" in s)
          return (
            <label key={i}>
              Last games
              <input
                type="number"
                required
                min={1}
                value={s.last}
                onChange={(e) => replace(i, { last: Number(e.target.value) })}
              />
            </label>
          );
        if (!("stat" in s)) return null;
        const exact = s.min_value != null && s.min_value === s.max_value;
        return (
          <div key={i}>
            <h4>
              {s.owner && s.owner !== "subject" ? s.owner + " " : ""}
              {metricLabel(s.stat)} in each game
            </h4>
            {s.min_value != null && s.max_value == null && !s.strict_min && (
              <button
                type="button"
                onClick={() => replace(i, { ...s, max_value: s.min_value })}
              >
                Require exactly {s.min_value}
              </button>
            )}
            {exact && (
              <button
                type="button"
                onClick={() => replace(i, { ...s, max_value: null })}
              >
                Use at least {s.min_value}
              </button>
            )}
            {s.min_value != null && (
              <label>
                {exact ? "Exactly" : s.strict_min ? "More than" : "At least"}
                <input
                  required
                  type="number"
                  step="any"
                  value={s.min_value}
                  onChange={(e) =>
                    replace(i, {
                      ...s,
                      min_value: Number(e.target.value),
                      ...(exact && { max_value: Number(e.target.value) }),
                    })
                  }
                />
              </label>
            )}
            {!exact && s.max_value != null && (
              <label>
                {s.strict_max ? "Less than" : "At most"}
                <input
                  required
                  type="number"
                  step="any"
                  value={s.max_value}
                  onChange={(e) =>
                    replace(i, { ...s, max_value: Number(e.target.value) })
                  }
                />
              </label>
            )}
          </div>
        );
      })}
      {picker && <MeasurePicker q={q} change={write} />}
      {plan ? (
        <>
          {(plan.minimums.length > 0 || plan.having.length > 0) && (
            <h4>Qualifying sample</h4>
          )}
          {plan.minimums.map((f, i) => (
            <label key={i}>
              Minimum {f.stat} per {f.by.join(" and ")}
              <input
                type="number"
                min={1}
                required
                value={f.minimum}
                onChange={(e) =>
                  line({
                    minimums: plan.minimums.map((x, j) =>
                      j === i ? { ...x, minimum: Number(e.target.value) } : x,
                    ),
                  })
                }
              />
            </label>
          ))}
          {plan.having.map((h, i) => (
            <label key={i}>
              {catalog[h.column].label}{" "}
              {{ ge: "≥", gt: ">", lt: "<", le: "≤", eq: "=", ne: "≠" }[h.op]}{" "}
              {catalog[h.column].unit === "fraction" ? "(fraction)" : ""}
              <input
                type="number"
                step="any"
                required
                value={h.value}
                onChange={(e) =>
                  line({
                    having: plan.having.map((x, j) =>
                      j === i ? { ...h, value: Number(e.target.value) } : x,
                    ),
                  })
                }
              />
            </label>
          ))}
          {q.rank && (
            <label>
              Rank by
              <select
                value={plan.rank_by}
                onChange={(e) => line({ rank_by: e.target.value as ColumnId })}
              >
                {plan.measures.map((k) => (
                  <option key={k} value={k}>
                    {catalog[k].label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {q.rank && (
            <label>
              Rank cutoff including ties
              <input
                type="number"
                min={1}
                placeholder="All"
                value={plan.top ?? ""}
                onChange={(e) =>
                  line({ top: Number(e.target.value) || undefined })
                }
              />
            </label>
          )}
        </>
      ) : (
        <>
          {!picker &&
            (q.calculation === "average" || q.calculation === "total") && (
              <label>
                Measure
                <select
                  value={q.metric}
                  onChange={(e) => set({ metric: e.target.value as Metric })}
                >
                  {[
                    ...new Set([
                      q.metric,
                      ...Object.keys(labels).filter((k) => !isFraction(k)),
                    ]),
                  ].map((k) => (
                    <option value={k} key={k}>
                      {metricLabel(k as Metric)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          <label>
            Minimum qualifying games
            <input
              type="number"
              required
              min={1}
              value={q.minimum}
              onChange={(e) => set({ minimum: Number(e.target.value) })}
            />
          </label>
          {q.min_attempts != null && (
            <label>
              Minimum attempts
              <input
                required
                type="number"
                min={1}
                value={q.min_attempts}
                onChange={(e) => set({ min_attempts: Number(e.target.value) })}
              />
            </label>
          )}
        </>
      )}
      {!plan && q.rank && !q.matchup && (
        <label>
          {q.limit && !q.include_ties
            ? "Display limit"
            : "Rank cutoff including ties"}
          <input
            type="number"
            min={1}
            max={100000}
            placeholder="All"
            value={q.limit ?? ""}
            onChange={(e) =>
              set({
                limit: Number(e.target.value) || undefined,
                include_ties: e.target.value
                  ? q.limit
                    ? q.include_ties
                    : true
                  : undefined,
              })
            }
          />
        </label>
      )}
      {q.rank && (
        <label>
          Order
          <select
            value={q.rank}
            onChange={(e) =>
              set({ rank: e.target.value as GameRequest["rank"] })
            }
          >
            <option value="desc">Highest first</option>
            <option value="asc">Lowest first</option>
          </select>
        </label>
      )}
      <button type="submit" disabled={!!seasonError}>
        Update answer
      </button>
      <button type="button" onClick={edit}>
        All fields in Guided
      </button>
      <button type="button" onClick={cancel}>
        Cancel
      </button>
    </form>
  );
}
