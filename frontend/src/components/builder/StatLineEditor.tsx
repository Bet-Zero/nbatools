import catalog from "../../api/statLines.json";
import {
  dimensions,
  type ColumnId,
  type GameRequest,
  type Floor,
  type Cutoff,
  type Dimension,
  type StatLine,
} from "../../api/search";
import {
  comparisons,
  cutoffLimits,
  floorLabels,
  sampleKeyAllowed,
  primary,
} from "../../lib/statLines";
import { Button } from "../../design-system";
import styles from "../SearchForm.module.css";

type Props = {
  request: GameRequest;
  by: Dimension[];
  patch: (changes: Partial<GameRequest>) => void;
};

export default function StatLineEditor({ request, by, patch }: Props) {
  const line = request.analysis!;
  const { measures, minimums, having, rank_by, within } = line;
  const subject = request.subject ?? "player";
  function change(update: Partial<StatLine>, rank = request.rank) {
    const analysis = { ...line, ...update };
    patch({ analysis, rank, ...primary(analysis.measures[0]) });
  }
  const options = measures.map((k) => (
    <option key={k} value={k}>
      {catalog[k].label}
    </option>
  ));
  function updateColumn(i: number, next?: ColumnId) {
    const old = measures[i];
    const ranked = rank_by === old;
    change(
      {
        measures: next
          ? measures.with(i, next)
          : measures.filter((k) => k !== old),
        having: having.filter((t) => t.column !== old),
        ...(ranked
          ? { rank_by: next, ...(!next && { top: undefined, within: [] }) }
          : {}),
      },
      ranked && !next ? null : request.rank,
    );
  }
  function toggle(keys: Dimension[], key: Dimension) {
    return keys.includes(key) ? keys.filter((k) => k !== key) : [...keys, key];
  }
  return (
    <fieldset className={styles.filters + " " + styles.statLine}>
      <legend>Stat line</legend>
      <p>
        Each column uses the same games. Removing a column also removes its
        cutoffs and ranking.
        {having.length > 0 &&
          " Change or remove a cutoff before replacing its measure."}
      </p>
      <div className={styles.measures}>
        {measures.map((key, i) => (
          <div className={styles.step} key={i}>
            <label className={styles.grow}>
              Measure {i + 1}
              <select
                value={key}
                disabled={having.some((t) => t.column === key)}
                onChange={(e) => updateColumn(i, e.target.value as ColumnId)}
              >
                {Object.entries(catalog).map(([k, d]) => (
                  <option
                    key={k}
                    value={k}
                    disabled={key !== k && measures.includes(k as ColumnId)}
                  >
                    {d.label}
                  </option>
                ))}
              </select>
            </label>
            <Button
              size="sm"
              disabled={measures.length === 1}
              aria-label={"Remove " + catalog[key].label}
              onClick={() => updateColumn(i)}
            >
              ×
            </Button>
          </div>
        ))}
        <label>
          Add measure
          <select
            value=""
            disabled={measures.length >= 20}
            onChange={(e) =>
              change({ measures: [...measures, e.target.value as ColumnId] })
            }
          >
            <option disabled value="">
              Choose a statistic…
            </option>
            {Object.entries(catalog)
              .filter(([k]) => !measures.includes(k as ColumnId))
              .map(([k, d]) => (
                <option key={k} value={k}>
                  {d.label}
                </option>
              ))}
          </select>
        </label>
      </div>
      <h3>Who qualifies</h3>
      <p>
        Each minimum tests the same filtered games. You can qualify separately
        by team, season or another category without adding it to the result
        rows.
      </p>
      {minimums.map((m, i) => {
        const visible = new Set<Dimension>(["season", "team", ...by, ...m.by]);
        const other = (Object.keys(dimensions) as Dimension[]).filter(
          (k) =>
            !visible.has(k) &&
            sampleKeyAllowed(
              k,
              subject === "team",
              request.season_type === "Playoffs",
            ),
        );
        function edit(item: Partial<Floor>) {
          change({ minimums: minimums.with(i, { ...m, ...item }) });
        }
        return (
          <div key={i} className={styles.rule}>
            <div className={styles.step}>
              <div className={styles.floor}>
                <label>
                  Minimum {i + 1}
                  <input
                    required
                    type="number"
                    min={1}
                    max={100000}
                    value={m.minimum || ""}
                    onChange={(e) => edit({ minimum: Number(e.target.value) })}
                  />
                </label>
                <label>
                  Count
                  <select
                    value={m.stat}
                    onChange={(e) =>
                      edit({ stat: e.target.value as Floor["stat"] })
                    }
                  >
                    {Object.entries(floorLabels).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <Button
                size="sm"
                aria-label={"Remove minimum " + (i + 1)}
                onClick={() =>
                  change({ minimums: minimums.filter((x) => x !== m) })
                }
              >
                ×
              </Button>
            </div>
            <div className={styles.checks}>
              Per {subject}
              {[...visible]
                .filter((k) => k !== subject)
                .map((k) => (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={m.by.includes(k)}
                      disabled={m.by.length >= 4 && !m.by.includes(k)}
                      onChange={() => edit({ by: toggle(m.by, k) })}
                    />
                    {dimensions[k]}
                  </label>
                ))}
            </div>
            {other.length > 0 && m.by.length < 4 && (
              <label>
                <select
                  aria-label={"Additional category for minimum " + (i + 1)}
                  value=""
                  onChange={(e) =>
                    edit({ by: [...m.by, e.target.value as Dimension] })
                  }
                >
                  <option disabled value="">
                    Also qualify by…
                  </option>
                  {other.map((key) => (
                    <option key={key} value={key}>
                      {dimensions[key]}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        );
      })}
      <div className={styles.buttons}>
        <Button
          size="sm"
          disabled={minimums.length >= 8}
          onClick={() =>
            change({
              minimums: [
                ...minimums,
                { by: [subject], stat: "games", minimum: 1 },
              ],
            })
          }
        >
          + Minimum
        </Button>
      </div>
      <h3>Filter calculated columns</h3>
      <p>
        All cutoffs must pass after grouping. Use fractions for rates (0.5 means
        50%).
      </p>
      {having.map((t, i) => {
        function edit(item: Partial<Cutoff>) {
          change({ having: having.with(i, { ...t, ...item }) });
        }
        return (
          <div className={styles.step} key={i}>
            <div className={styles.cutoff}>
              <label>
                Column {i + 1}
                <select
                  value={t.column}
                  onChange={(e) => edit({ column: e.target.value as ColumnId })}
                >
                  {options}
                </select>
              </label>
              <label>
                Comparison
                <select
                  value={t.op}
                  onChange={(e) => edit({ op: e.target.value as Cutoff["op"] })}
                >
                  {Object.entries(comparisons).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Cutoff {i + 1}
                <input
                  type="number"
                  step="any"
                  required
                  {...cutoffLimits(t.column)}
                  value={Number.isFinite(t.value) ? t.value : ""}
                  onChange={(e) => edit({ value: e.target.valueAsNumber })}
                />
              </label>
            </div>
            <Button
              size="sm"
              aria-label={"Remove cutoff " + (i + 1)}
              onClick={() => change({ having: having.filter((x) => x !== t) })}
            >
              ×
            </Button>
          </div>
        );
      })}
      <div className={styles.buttons}>
        <Button
          size="sm"
          disabled={having.length >= 16}
          onClick={() =>
            change({
              having: [...having, { column: measures[0], op: "ge", value: 0 }],
            })
          }
        >
          + Calculated cutoff
        </Button>
      </div>
      <div className={styles.order}>
        <label>
          Rank by
          <select
            value={rank_by ?? ""}
            onChange={(e) =>
              e.target.value
                ? change(
                    { rank_by: e.target.value as ColumnId },
                    request.rank ?? "desc",
                  )
                : change(
                    { rank_by: undefined, within: [], top: undefined },
                    null,
                  )
            }
          >
            <option value="">Unranked</option>
            {options}
          </select>
        </label>
        {rank_by && (
          <>
            <label>
              Order
              <select
                value={request.rank!}
                onChange={(e) =>
                  change({}, e.target.value as GameRequest["rank"])
                }
              >
                <option value="desc">Highest first</option>
                <option value="asc">Lowest first</option>
              </select>
            </label>
            <label>
              Top ranks incl. ties
              <input
                type="number"
                min={1}
                max={100000}
                value={line.top ?? ""}
                placeholder="All"
                onChange={(e) =>
                  change({
                    top: e.target.value ? Number(e.target.value) : undefined,
                  })
                }
              />
            </label>
          </>
        )}
      </div>
      {rank_by && by.length > 1 && (
        <div className={styles.checks}>
          Rank separately within each
          {by.map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={within.includes(k)}
                disabled={
                  within.length === by.length - 1 && !within.includes(k)
                }
                onChange={() => change({ within: toggle(within, k) })}
              />
              {dimensions[k]}
            </label>
          ))}
        </div>
      )}
    </fieldset>
  );
}
