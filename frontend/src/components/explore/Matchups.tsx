import RetryButton from "../RetryButton";
import { ApiRequestError } from "../../api/requestError";
import { useCallback, useEffect, useRef, useState } from "react";
import type { GameRequest, GameResult, SearchPage } from "../../api/search";
import {
  teamName,
  rankedScope,
  matchupStat as measure,
  matchupSide,
} from "../../lib/search";
import ResultActions from "../ResultActions";
import { runSearch } from "../../api/client";
import { Box } from "./Games";

const pct = (n: number | null) =>
  n == null ? "Undefined" : (n * 100).toFixed(1) + "%";

function Details({
  result,
  drill,
  opponent,
  closeDetails,
}: {
  result: GameResult;
  drill: number;
  opponent?: number;
  closeDetails: () => void;
}) {
  const [offset, page] = useState(0),
    [issue, fail] = useState(""),
    [batch, set] = useState<GameResult>(),
    [game, select] = useState<number | null>(null);
  const [attempt, retry] = useState(0);
  const [retryAt, delay] = useState<number>();
  const [changed, invalidate] = useState(false);
  const close = useCallback(() => select(null), []);
  const heading = useRef<HTMLHeadingElement>(null);
  const row = result.rows[drill - result.offset];
  const label = row.team_id
    ? teamName(result.identities, row.team_id) +
      (opponent ? " vs " + teamName(result.identities, opponent) : " vs group")
    : row.label;
  useEffect(() => {
    heading.current?.focus();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    // A cell is exactly the selected team's row in a two-member group.
    // Restrict before paging so a meeting outside the first page cannot disappear.
    const pair: [number, number] | null =
      opponent && row.team_id ? [row.team_id, opponent] : null;
    const m = result.request.matchup;
    const request: GameRequest = pair
      ? m?.kind === "matrix" && m.ranking
        ? { ...result.request, matchup: { ...m, pair } }
        : { ...result.request, team_ids: pair }
      : result.request;
    const cell = result.matchup?.cells?.find(
      (c) => c.team === row.team_id && c.opponent === opponent,
    );
    const expected = cell ? cell.wins + cell.losses : row.sample.performances;
    runSearch(
      {
        request,
        generation: result.generation,
        drill: pair ? 0 : drill,
        offset,
        page_size: 50,
      },
      AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
    )
      .then((r) => {
        if (controller.signal.aborted) return;
        if (
          "view" in r ||
          r.generation !== result.generation ||
          r.cutoff !== result.cutoff ||
          r.rows[0]?.team_id !== row.team_id ||
          r.rows[0].sample.performances !== expected ||
          !Array.isArray(r.rows[0].value) ||
          r.rows[0].value.some(
            (g) => opponent && g.opponent_team_id !== opponent,
          )
        )
          throw Error("This selection changed. Run the question again.");
        set(r);
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          delay(e instanceof ApiRequestError ? e.retryAt : undefined);
          invalidate(
            e instanceof ApiRequestError && e.code === "generation_changed",
          );
          fail(
            e.name === "TimeoutError"
              ? "Loading the game evidence timed out."
              : e.message,
          );
        }
      });
    return () => controller.abort();
  }, [offset, result, drill, attempt, opponent, row]);
  const rows = batch?.rows[0].value;
  return (
    <section className="subpanel pairedLog">
      <div className="spread">
        <h3 ref={heading} tabIndex={-1}>
          {label} · Supporting games
        </h3>
        <button onClick={closeDetails}>Close</button>
      </div>
      {issue ? (
        <p role="alert">
          {issue}{" "}
          {!changed && (
            <RetryButton
              until={retryAt}
              onClick={() => {
                fail("");
                retry(attempt + 1);
              }}
            />
          )}
        </p>
      ) : !batch || batch.offset !== offset || !Array.isArray(rows) ? (
        <p role="status">Loading games…</p>
      ) : (
        <>
          {rows.map((g, i) => (
            <div key={g.game_id}>
              <button
                onClick={() => {
                  history.pushState({ ...history.state, nbaBox: true }, "");
                  select(i);
                }}
              >
                <small>{g.game_date}</small> · {g.team_abbr} {g.pts}–
                {g.stats?.opp_pts} {g.opponent_team_abbr} ·{" "}
                <b data-result={g.wl}>{g.wl}</b>
                {g.stats?.prior_rank != null && (
                  <small>
                    {" "}
                    · Entering #{g.stats.prior_rank} ({g.stats.prior_wins}–
                    {g.stats.prior_losses}) vs #{g.stats.opp_prior_rank} (
                    {g.stats.opp_prior_wins}–{g.stats.opp_prior_losses})
                  </small>
                )}
                {g.stats?.matched_test != null &&
                  (g.stats.matched_test ? " · Hit" : " · Miss")}{" "}
                {Object.entries(g.stats || {})
                  .filter(([k]) => k.startsWith("diff_"))
                  .map(
                    ([k, v]) =>
                      " · Δ" +
                      measure(k.slice(5)) +
                      " " +
                      (typeof v === "number" && v > 0 ? "+" : "") +
                      (v ?? "Unknown"),
                  )}
              </button>
            </div>
          ))}
          {!rows.length && <p>No verified games.</p>}
          {(offset > 0 || batch.has_more) && (
            <div className="spread">
              <button disabled={!offset} onClick={() => page(offset - 50)}>
                Previous
              </button>
              {offset + 1}–{offset + rows.length} of{" "}
              {batch.rows[0].sample.performances}
              <button
                disabled={!batch.has_more}
                onClick={() => page(offset + 50)}
              >
                Next
              </button>
            </div>
          )}
          {game != null && (
            <Box
              games={rows}
              result={batch}
              index={game}
              setIndex={select}
              close={close}
            />
          )}
          <ResultActions
            result={batch}
            graphic={
              label + " · " + batch.rows[0].sample.performances + " games"
            }
          />
        </>
      )}
    </section>
  );
}

export function MatchupHeadline({ result }: { result: GameResult }) {
  const q = result.request,
    m = q.matchup!,
    info = result.matchup!;
  const context =
    [q.season, q.end_season].filter(Boolean).join(" through ") +
    " " +
    q.season_type.toLowerCase();
  const all = m.kind === "frequency" && m.denominator === "all";
  const club =
    m.kind === "frequency" && q.team_ids?.length
      ? teamName(result.identities, q.team_ids[0])
      : null;
  const side = m.kind === "frequency" ? matchupSide(m) : "";
  return (
    <>
      <div className="hero">
        <h4>{context}</h4>
        {m.kind === "matrix" ? (
          <>
            <h2>Records against one another</h2>
            <div className="heroValue">
              <strong>{info.eligible}</strong> distinct finals
            </div>
            {m.ranking && <b>{rankedScope(m.ranking, q.end_date)}</b>}
            {q.team_ids
              ?.map((id) => teamName(result.identities, id))
              .join(" · ")}
          </>
        ) : (
          <>
            <h2>
              {all
                ? "Share of all finals"
                : club
                  ? club + " win rate"
                  : "Win rate"}
            </h2>
            <div className="heroValue">
              {info.eligible ? (
                <strong>{pct(result.matched.average)}</strong>
              ) : (
                "No qualifying games"
              )}
            </div>
            <b>
              {info.successes} of {info.eligible} games
            </b>
          </>
        )}
      </div>
      {m.kind === "frequency" ? (
        <>
          <p>
            {all
              ? "The winner had "
              : club
                ? club + " with "
                : "The side with "}
            {side}
            {all
              ? " in " + info.successes + " games."
              : " won " +
                info.successes +
                (info.successes === 1 ? " game." : " games.")}
          </p>
          <p className="note">
            {info.ties} tied on {measure(m.stat)} · {info.excluded} excluded ·{" "}
            {info.finals} finals.{" "}
            {all
              ? "Winner shown first. Ties count as misses."
              : "Selected side shown first. Ties are excluded."}{" "}
            {m.band &&
              "Δ" + measure(m.band) + " uses that side minus its opponent."}
          </p>
        </>
      ) : (
        <p>
          {m.ranking?.clock === "entering"
            ? "Both teams must qualify before the game date. " +
              info.missing_prior +
              " games lacked a prior record."
            : "Only meetings between the " +
              (q.team_ids?.length ?? info.members?.length) +
              " selected teams count."}{" "}
          Read each record from the row team’s perspective.
        </p>
      )}
      {(q.start_date || q.end_date || q.game_ids) && (
        <p>
          Games {q.start_date && "from " + q.start_date + " "}
          {q.end_date && "through " + q.end_date}
          {q.game_ids && " · " + q.game_ids.length + " selected games"}
        </p>
      )}
      {!result.complete && (
        <p className="note">
          {info.unresolved > 0 && info.unresolved + " unresolved finals. "}
          Counts cover verified games through {result.cutoff} only.
        </p>
      )}
    </>
  );
}

export default function Matchups({
  result,
  apply,
  onPage,
}: {
  result: GameResult;
  apply?: (request: GameRequest) => void;
  onPage?: (page: SearchPage) => void;
}) {
  const [open, inspect] = useState<{ index: number; opponent?: number }>();
  const origin = useRef<HTMLButtonElement | null>(null);
  const q = result.request,
    m = q.matchup!,
    info = result.matchup!,
    ids = q.team_ids ?? info.members?.map((t) => t.id) ?? [];
  const moving = m.kind === "matrix" && m.ranking?.clock === "entering";
  function page(offset: number) {
    inspect(undefined);
    onPage?.({
      request: q,
      offset,
      page_size: result.page_size,
      generation: result.generation,
    });
  }
  const team = (id: number) => teamName(result.identities, id);
  function show(button: HTMLButtonElement, index: number, opponent?: number) {
    origin.current = button;
    inspect(
      open?.index === index && open?.opponent === opponent
        ? undefined
        : { index, opponent },
    );
  }
  return (
    <section className="explore evidence">
      <h3>
        {m.kind === "matrix"
          ? "Team records"
          : m.band
            ? measure(m.band) + " margin"
            : "Game outcomes"}
      </h3>
      {info.members && (
        <details>
          <summary>
            {moving
              ? "Ranked teams by qualifying date count"
              : "League records used for membership"}{" "}
            · {ids.length} teams
          </summary>
          <p>
            {moving
              ? "Number of selected game dates in the group. Membership can change each day."
              : "Season-to-date wins and losses include all opponents. Equal percentages share a rank."}
          </p>
          {info.members.map((t) => (
            <div key={t.id}>
              <b>{team(t.id)}</b>{" "}
              {moving
                ? t.days + " dates"
                : "#" + t.rank + " · " + t.wins + "–" + t.losses}
            </div>
          ))}
          {!moving && apply && ids.length >= 2 && ids.length <= 16 && (
            <button
              onClick={() =>
                apply({ ...q, team_ids: ids, matchup: { kind: "matrix" } })
              }
            >
              Use as a fixed list
            </button>
          )}
        </details>
      )}
      <small>
        Choose a row or record to see its games.
        {m.kind === "matrix"
          ? " A dash marks the same team. Unknown means evidence is incomplete."
          : ""}
      </small>
      <div
        className="pan matchupGrid"
        tabIndex={0}
        aria-label="Scrollable results"
      >
        <table className="matrix">
          <thead>
            <tr>
              <th scope="col">{m.kind === "matrix" ? "Team" : "Sample"}</th>
              <th scope="col">{m.kind === "matrix" ? "W–L" : "Hits"}</th>
              <th scope="col">Rate</th>
              {ids.map((id) => (
                <th key={id} scope="col">
                  {team(id)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {result.rows.map((r, i) => (
              <tr
                key={r.label}
                aria-selected={open?.index === i + result.offset}
              >
                <th scope="row">
                  <button
                    aria-expanded={
                      open?.index === i + result.offset && !open.opponent
                    }
                    onClick={(e) => show(e.currentTarget, i + result.offset)}
                  >
                    {r.team_id ? team(r.team_id) : r.label}
                  </button>
                </th>
                <td>
                  {r.team_id
                    ? r.sample.wins + "–" + r.sample.losses
                    : r.sample.numerator + " / " + r.sample.denominator}
                </td>
                <td className="featured">{pct(r.value as number | null)}</td>
                {ids.map((id) => {
                  const c = info.cells?.find(
                    (x) => x.team === r.team_id && x.opponent === id,
                  );
                  return (
                    <td key={id}>
                      {r.team_id === id ? (
                        "—"
                      ) : !c || c.unknown ? (
                        "Unknown"
                      ) : !c.wins && !c.losses ? (
                        "Unplayed"
                      ) : (
                        <button
                          aria-expanded={
                            open?.index === i + result.offset &&
                            open.opponent === id
                          }
                          aria-label={
                            team(r.team_id!) +
                            " vs " +
                            team(id) +
                            " " +
                            c.wins +
                            " wins " +
                            c.losses +
                            " losses"
                          }
                          onClick={(e) =>
                            show(e.currentTarget, i + result.offset, id)
                          }
                        >
                          {c.wins}–{c.losses}
                        </button>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(result.offset > 0 || result.has_more) && (
        <div className="spread">
          <button
            disabled={!result.offset}
            onClick={() => page(Math.max(0, result.offset - result.page_size))}
          >
            Previous
          </button>
          {result.offset + 1}–{result.offset + result.rows.length} of{" "}
          {result.group_count}
          <button
            disabled={!result.has_more}
            onClick={() => page(result.offset + result.page_size)}
          >
            Next
          </button>
        </div>
      )}
      {open && (
        <Details
          key={JSON.stringify(open)}
          result={result}
          drill={open.index}
          opponent={open.opponent}
          closeDetails={() => {
            inspect(undefined);
            origin.current?.focus();
          }}
        />
      )}
    </section>
  );
}
