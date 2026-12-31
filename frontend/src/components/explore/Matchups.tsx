import { artSeason } from "../../lib/artwork";
import { useRef, useState } from "react";
import type { GameRequest, GameResult, SearchPage } from "../../api/search";
import Details from "./MatchupGames";
import { amount, plural, basketballNumber } from "../../lib/resultDisplay";
import Art, { HeroArt } from "./Art";
import {
  teamName,
  rankedScope,
  matchupStat as measure,
  matchupSide,
} from "../../lib/search";

const pct = (n: number | null) =>
  n == null ? "Undefined" : basketballNumber(n, true);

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
  const clause =
    m.kind === "frequency" && m.stat === "fg3m" && !m.lose && !m.also_more
      ? "made " + side.replace("made threes", "threes")
      : "had " + side;
  const sample =
    amount(info.successes) + " of " + plural(info.eligible, "game");
  const team = club
    ? result.identities?.teams.find((t) => t.id === q.team_ids?.[0])
    : undefined;
  return (
    <>
      <div className="hero">
        {team && (
          <HeroArt season={artSeason(q)} teamId={team.id} team={team.abbr} />
        )}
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
                ? "Share of all games"
                : club
                  ? club + " win rate"
                  : q.group_by === "team"
                    ? "Combined win rate"
                    : "Win rate"}
            </h2>
            {!result.complete && (
              <small>Partial coverage · Verified games only</small>
            )}
            <div className="heroValue">
              {info.eligible ? (
                <strong>{pct(result.matched.average)}</strong>
              ) : result.complete ? (
                "No eligible games"
              ) : (
                "No verified eligible games"
              )}
            </div>
            <p className="frequencySample">
              {!info.eligible ? (
                <>
                  No verified games where {club || "one team"} {clause}.
                </>
              ) : club ? (
                <>
                  {club} won <b>{sample}</b> in which it {clause}.
                </>
              ) : (
                <>
                  {all ? "The winner " : "The team that "}
                  {clause}
                  {all ? " in " : " won "}
                  <b>{sample}</b>.
                </>
              )}
            </p>
          </>
        )}
      </div>
      {m.kind === "frequency" ? (
        <>
          <p className="note">
            {amount(info.ties)} tied on {measure(m.stat)}.{" "}
            {all ? "Ties count as misses." : "Ties are excluded."}{" "}
            {!all &&
              info.excluded !== info.ties &&
              amount(info.excluded) + " excluded in all. "}
            {!all && plural(info.finals, "completed game") + " in scope. "}
            {m.band &&
              "Δ" +
                measure(m.band) +
                " uses the selected team minus its opponent."}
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
    ids =
      m.kind === "matrix"
        ? (q.team_ids ?? info.members?.map((t) => t.id) ?? [])
        : [];
  const byTeam = m.kind === "frequency" && q.group_by === "team";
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
        {m.kind === "matrix" || byTeam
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
      {m.kind === "matrix" && (
        <small>
          Choose a team or record to see its games. A dash marks the same team.
          Unknown means evidence is incomplete.
        </small>
      )}
      <div
        className="pan matchupGrid"
        tabIndex={0}
        aria-label="Scrollable results"
      >
        <table className="matrix">
          <thead>
            <tr>
              <th scope="col">
                {m.kind === "matrix" || byTeam ? "Team" : "Sample"}
              </th>
              {byTeam && <th scope="col">GP</th>}
              <th scope="col">
                {m.kind === "matrix" || byTeam
                  ? "W–L"
                  : m.denominator === "all"
                    ? "Matches / games"
                    : "Wins / games"}
              </th>
              <th scope="col">
                {m.kind === "frequency" && m.denominator === "all"
                  ? "Share"
                  : "Win %"}
              </th>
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
                key={r.team_id ?? r.label}
                aria-selected={open?.index === i + result.offset}
              >
                <th scope="row">
                  <button
                    aria-expanded={
                      open?.index === i + result.offset && !open.opponent
                    }
                    onClick={(e) => show(e.currentTarget, i + result.offset)}
                  >
                    {byTeam && r.team_id ? (
                      <>
                        <Art
                          teamId={r.team_id}
                          team={r.label ?? undefined}
                          season={artSeason(q)}
                          compact
                        />{" "}
                        {r.label || team(r.team_id)}
                      </>
                    ) : r.team_id ? (
                      team(r.team_id)
                    ) : (
                      r.label
                    )}
                  </button>
                </th>
                {byTeam && <td>{r.sample.performances}</td>}
                <td>
                  {r.team_id
                    ? r.sample.wins + "–" + r.sample.losses
                    : amount(r.sample.numerator) +
                      " / " +
                      amount(r.sample.denominator)}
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
