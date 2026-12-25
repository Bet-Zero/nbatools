import { useState } from "react";
import {
  battleStats,
  type GameRequest,
  type GameResult,
  type Matchup,
  type WinRank,
} from "../../api/search";
import { newRequest, currentSeasonYear, seasonName } from "../../lib/search";
import { useIdentities, identify } from "../builder/inputs";
import IdentityInput from "../builder/IdentityInput";
import { teamName, matchupStat as measure } from "../../lib/search";
const defaults: Matchup = {
  kind: "frequency",
  stat: "fg3m",
  margin: 1,
  direction: "more",
  denominator: "eligible",
  cuts: [],
};
export type EditorProps = {
  initial?: GameRequest;
  identities?: GameResult["identities"];
  run: (q: GameRequest) => void;
  onText?: (q: GameRequest) => void;
  cancel?: () => void;
  busy: boolean;
};
export function PairEditor({
  initial,
  identities,
  run,
  busy,
  cancel,
  onText,
}: EditorProps) {
  const [q, change] = useState<GameRequest>(
    initial ?? {
      ...newRequest(),
      subject: "team",
      group_by: "all",
      calculation: "record",
      metric: "win_pct",
      rank: null,
      matchup: defaults,
    },
  );
  const [teams, choose] = useState(
    q.team_ids?.map((id) => teamName(identities, id)).join(", ") ?? "",
  );
  const [club, setClub] = useState(
    q.matchup?.kind === "frequency" && q.team_ids?.length
      ? teamName(identities, q.team_ids[0])
      : "",
  );
  const [edges, setEdges] = useState(
    q.matchup?.kind === "frequency" ? q.matchup.cuts.join(", ") : "",
  );
  const [lookup, requestNames] = useState(false);
  const { names, retry } = useIdentities(q, lookup || !!(club || teams));
  const current = currentSeasonYear();
  const seasons = [
    ...new Set([
      ...Array.from({ length: current - 1995 }, (_, i) =>
        seasonName(current - i),
      ),
      q.season,
      ...(q.end_season ? [q.end_season] : []),
    ]),
  ]
    .sort()
    .reverse();
  const [error, fail] = useState("");
  const m = q.matchup!;
  function update(patch: Partial<Extract<Matchup, { kind: "frequency" }>>) {
    if (m.kind === "frequency") change({ ...q, matchup: { ...m, ...patch } });
  }
  function rank(ranking?: WinRank, clearPair = false) {
    change({
      ...q,
      team_ids: undefined,
      matchup: {
        kind: "matrix",
        ranking,
        pair: ranking && !clearPair && m.kind === "matrix" ? m.pair : undefined,
      },
    });
    fail("");
  }
  const stats = battleStats.map((k) => (
    <option key={k} value={k}>
      {measure(k)}
    </option>
  ));
  return (
    <div className="explore">
      <form
        className="subpanel pairEditor"
        onFocusCapture={(e) => {
          if (
            e.target instanceof HTMLInputElement &&
            e.target.hasAttribute("list")
          )
            requestNames(true);
        }}
        onSubmit={(e) => {
          e.preventDefault();
          if (q.end_season && q.end_season < q.season)
            return fail(
              "The last season must be the same as or later than the first season.",
            );
          const send =
            onText &&
            (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") ===
              "text"
              ? onText
              : run;
          if (m.kind === "matrix") {
            if (m.ranking) {
              if (
                q.season_type !== "Regular Season" ||
                (q.end_season && q.end_season !== q.season)
              )
                return fail(
                  "Team rankings use one regular season. Check competition and seasons.",
                );
              if (m.ranking.clock === "as_of" && !q.end_date)
                return fail("Set the Through date for the ranking and games.");
              if (
                !Number.isInteger(m.ranking.size) ||
                m.ranking.size < 1 ||
                m.ranking.size > 30
              )
                return fail("Enter a cutoff rank from 1 to 30.");
              send({ ...q, group_by: "team", team_ids: undefined });
              return;
            }
            const ids = identify(teams, names?.teams);
            if (
              !ids ||
              ids.includes(0) ||
              new Set(ids).size !== ids.length ||
              ids.length < 2 ||
              ids.length > 16
            )
              return fail("Choose 2–16 different teams by name or ID.");
            send({ ...q, group_by: "team", team_ids: ids });
          } else {
            const cuts = m.band
              ? edges.split(",").map((s) => (s.trim() ? Number(s) : NaN))
              : [];
            if (
              cuts.length > 12 ||
              cuts.some(
                (v, i) =>
                  !Number.isFinite(v) ||
                  Math.abs(v) > 100000 ||
                  (i > 0 && v <= cuts[i - 1]),
              )
            )
              return fail(
                "Use up to 12 increasing numbers separated by commas.",
              );
            const chosen = club.trim()
              ? identify(club, names?.teams)
              : undefined;
            if (club.trim() && (!chosen || chosen.length !== 1 || !chosen[0]))
              return fail(
                "Choose one team by name or ID, or leave the field blank for the league.",
              );
            send({
              ...q,
              team_ids: chosen,
              matchup: { ...m, cuts },
            });
          }
        }}
      >
        <h3>Team matchups</h3>
        <label>
          Question
          <select
            value={m.kind}
            onChange={(e) =>
              change({
                ...q,
                group_by: e.target.value === "matrix" ? "team" : "all",
                matchup:
                  e.target.value === "matrix" ? { kind: "matrix" } : defaults,
              })
            }
          >
            <option value="frequency">How often does a team win?</option>
            <option value="matrix">Records against one another</option>
          </select>
        </label>
        <label>
          First season
          <select
            value={q.season}
            onChange={(e) => change({ ...q, season: e.target.value })}
          >
            {seasons.map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          Last season
          <select
            value={q.end_season ?? ""}
            onChange={(e) =>
              change({ ...q, end_season: e.target.value || undefined })
            }
          >
            <option value="">Same season</option>
            {seasons.map((v) => (
              <option key={v} disabled={v < q.season}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          Competition
          <select
            value={q.season_type}
            onChange={(e) =>
              change({
                ...q,
                season_type: e.target.value as GameRequest["season_type"],
              })
            }
          >
            <option>Regular Season</option>
            <option>Playoffs</option>
          </select>
        </label>
        <details
          open={
            !!(
              q.start_date ||
              q.end_date ||
              q.game_ids ||
              (m.kind === "matrix" && m.ranking?.clock === "as_of")
            )
          }
        >
          <summary>Date and game limits</summary>
          <label>
            From
            <input
              type="date"
              value={q.start_date || ""}
              onChange={(e) =>
                change({ ...q, start_date: e.target.value || undefined })
              }
            />
          </label>
          <label>
            Through
            <input
              type="date"
              value={q.end_date || ""}
              onChange={(e) =>
                change({ ...q, end_date: e.target.value || undefined })
              }
            />
          </label>
          {q.game_ids && (
            <p>
              Selected game IDs · {q.game_ids.join(", ")}{" "}
              <button
                type="button"
                onClick={() => change({ ...q, game_ids: undefined })}
              >
                Remove game limit
              </button>
            </p>
          )}
        </details>
        {m.kind === "matrix" ? (
          <>
            <label>
              Membership
              <select
                value={m.ranking?.clock ?? "fixed"}
                onChange={(e) =>
                  rank(
                    e.target.value === "fixed"
                      ? undefined
                      : {
                          clock: e.target.value as WinRank["clock"],
                          size: m.ranking?.size ?? 10,
                          order: m.ranking?.order ?? "desc",
                        },
                  )
                }
              >
                <option value="fixed">Fixed team list</option>
                <option value="as_of">Win percentage as of a date</option>
                <option value="final">
                  Final regular-season win percentage
                </option>
                <option value="entering">
                  Win percentage entering each game
                </option>
              </select>
            </label>
            {m.ranking ? (
              <>
                <label>
                  Order
                  <select
                    value={m.ranking.order}
                    onChange={(e) =>
                      rank({
                        ...m.ranking!,
                        order: e.target.value as WinRank["order"],
                      })
                    }
                  >
                    <option value="desc">Top</option>
                    <option value="asc">Bottom</option>
                  </select>
                </label>
                <label>
                  Cutoff rank
                  <input
                    type="number"
                    min={1}
                    max={30}
                    required
                    value={m.ranking.size || ""}
                    onChange={(e) =>
                      rank({ ...m.ranking!, size: Number(e.target.value) })
                    }
                  />
                </label>
                <p>
                  One regular season. League win percentage includes all ties at
                  the cutoff.{" "}
                  {m.ranking.clock === "as_of"
                    ? "Through sets the date for standings and games. From only limits meetings."
                    : m.ranking.clock === "final"
                      ? "Final standings apply retrospectively to all selected games."
                      : "Both teams must qualify before the game date. Teams without a prior result have no rank."}
                </p>
                {m.pair && (
                  <p>
                    Selected pair ·{" "}
                    {m.pair.map((id) => teamName(identities, id)).join(" vs ")}{" "}
                    <button type="button" onClick={() => rank(m.ranking, true)}>
                      Show whole group
                    </button>
                  </p>
                )}
              </>
            ) : (
              <>
                <IdentityInput
                  label="Teams, separated by commas"
                  text={teams}
                  setText={choose}
                  names={names?.teams}
                />
                {names === null && (
                  <p>
                    Names unavailable. Use IDs or{" "}
                    <button type="button" onClick={retry}>
                      Retry
                    </button>
                  </p>
                )}
              </>
            )}
          </>
        ) : (
          <>
            {m.denominator === "eligible" && (
              <IdentityInput
                label="Only this team (optional)"
                text={club}
                setText={setClub}
                names={names?.teams}
              />
            )}
            <label>
              Measure
              <select
                value={m.stat}
                onChange={(e) => update({ stat: e.target.value })}
              >
                {stats}
              </select>
            </label>
            <label>
              Side
              <select
                value={m.direction}
                onChange={(e) =>
                  update({ direction: e.target.value as "more" | "fewer" })
                }
              >
                <option>more</option>
                <option>fewer</option>
              </select>
            </label>
            <label>
              Difference rule
              <select
                value={m.exact_margin ? "Exactly" : "At least"}
                onChange={(e) =>
                  update({ exact_margin: e.target.value === "Exactly" })
                }
              >
                <option>At least</option>
                <option>Exactly</option>
              </select>
            </label>
            <label>
              {m.exact_margin ? "Exact difference" : "Minimum difference"}
              <input
                type="number"
                required
                min={1}
                max={1000}
                value={m.margin}
                onChange={(e) => update({ margin: Number(e.target.value) })}
              />
            </label>
            <label>
              Same side also had
              <select
                value={
                  m.lose ? "-" + m.lose : m.also_more ? "+" + m.also_more : ""
                }
                onChange={(e) => {
                  const v = e.target.value;
                  update({
                    lose: v.startsWith("-") ? v.slice(1) : undefined,
                    also_more: v.startsWith("+") ? v.slice(1) : undefined,
                    ...(!v && {
                      secondary_margin: undefined,
                      exact_secondary: undefined,
                    }),
                  });
                }}
              >
                <option value="">No additional condition</option>
                {["-", "+"].map((sign) => (
                  <optgroup key={sign} label={sign === "-" ? "Fewer" : "More"}>
                    {battleStats.map((k) => (
                      <option key={k} value={sign + k}>
                        {sign === "-" ? "Fewer" : "More"} {measure(k)}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            {(m.lose || m.also_more) && (
              <>
                <label>
                  Second difference rule
                  <select
                    value={m.exact_secondary ? "Exactly" : "At least"}
                    onChange={(e) =>
                      update({ exact_secondary: e.target.value === "Exactly" })
                    }
                  >
                    <option>At least</option>
                    <option>Exactly</option>
                  </select>
                </label>
                <label>
                  Second difference
                  <input
                    type="number"
                    required
                    min={1}
                    max={1000}
                    value={m.secondary_margin ?? 1}
                    onChange={(e) =>
                      update({ secondary_margin: Number(e.target.value) })
                    }
                  />
                </label>
              </>
            )}
            {m.denominator === "eligible" && !m.band && (
              <label>
                Show records
                <select
                  value={q.group_by}
                  onChange={(e) =>
                    change({
                      ...q,
                      group_by: e.target.value === "team" ? "team" : "all",
                    })
                  }
                >
                  <option value="all">Combined</option>
                  <option value="team">By team</option>
                </select>
              </label>
            )}
            <label>
              Denominator
              <select
                value={m.denominator}
                onChange={(e) =>
                  update({
                    denominator: e.target.value as "eligible" | "all",
                    band: undefined,
                    cuts: [],
                  })
                }
              >
                <option value="eligible">Qualifying games</option>
                <option
                  value="all"
                  disabled={!!club.trim() || q.group_by === "team"}
                >
                  All finals
                </option>
              </select>
            </label>
            {m.denominator === "eligible" && q.group_by !== "team" && (
              <label>
                Group by signed margin
                <select
                  value={m.band || ""}
                  onChange={(e) =>
                    update({ band: e.target.value || undefined })
                  }
                >
                  <option value="">No bands</option>
                  {stats}
                </select>
              </label>
            )}
            {m.band && (
              <label>
                Lower edges
                <input
                  required
                  placeholder="-5, 0, 1, 5"
                  value={edges}
                  onChange={(e) => setEdges(e.target.value)}
                />
              </label>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <button type="submit" className="primaryAction" disabled={busy}>
          Search matchups
        </button>
        {onText && (
          <button disabled={busy} value="text">
            Edit as text
          </button>
        )}
        {cancel && (
          <button type="button" onClick={cancel}>
            Cancel
          </button>
        )}
      </form>
    </div>
  );
}
