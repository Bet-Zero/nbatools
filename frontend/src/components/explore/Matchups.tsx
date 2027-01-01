import { artSeason } from "../../lib/artwork";
import { useRef, useState } from "react";
import type { GameRequest, GameResult, SearchPage } from "../../api/search";
import Details from "./MatchupGames";
import { amount, plural } from "../../lib/resultDisplay";
import Art, { HeroArt } from "./Art";
import {
  matchupAnswer,
  recordCell,
  winRate,
  type MatchupPlan,
} from "./answerMatchup";
import { matchupStat as measure } from "../../lib/search";
import Icon from "./Icon";

export function MatchupHeadline({
  result,
  plan = matchupAnswer(result),
  style = "Classic",
}: {
  result: GameResult;
  plan?: MatchupPlan;
  style?: string;
}) {
  if (!plan) return null;
  const a = plan,
    info = result.matchup!,
    m = result.request.matchup!;
  const entering = m.kind === "matrix" && m.ranking?.clock === "entering";
  const note = a.matrix
    ? [
        a.rule,
        !a.rule && !a.pair && a.opponents,
        entering &&
          "Both teams must qualify before the game date. " +
            info.missing_prior +
            " games lacked a prior record.",
        a.pair &&
          a.sample > 0 &&
          !a.record &&
          "Head-to-head record not confirmed.",
      ]
        .filter(Boolean)
        .join(" · ")
    : a.detail;
  return (
    <>
      <div className="hero">
        {a.mark && (
          <HeroArt
            season={artSeason(result.request)}
            teamId={a.mark.id}
            team={a.mark.abbr}
          />
        )}
        <h4>{a.season}</h4>
        <h2>{a.title}</h2>
        {!a.complete && <small>Partial coverage · Verified games only</small>}
        <div className="heroValue">
          {a.empty || (!a.matrix && !a.rateKnown) ? (
            a.value
          ) : (
            <strong>{a.value}</strong>
          )}
          {a.record && <> {a.team(a.record.team)} W–L</>}
        </div>
        {style === "Comparison" && a.rate != null && (
          <div className="barTrack" aria-hidden="true">
            <span style={{ width: 100 * a.rate + "%" }} />
          </div>
        )}
        {a.time && <small>{a.time}</small>}
        {a.matrix ? (
          a.record && (
            <p>
              {plural(a.sample, "game")} against {a.team(a.record.opponent)}
            </p>
          )
        ) : (
          <p className="frequencySample">
            {a.empty ? (
              <>
                No verified games where {a.subject || "one team"} {a.clause}.
              </>
            ) : a.sampleText ? (
              <>
                {a.teaser} <b>{a.sampleText}</b>
                {a.subject && " in which it " + a.clause}.
              </>
            ) : (
              a.caption
            )}
          </p>
        )}
      </div>
      {style === "Context" && a.context && (
        <div className="differences">{a.context}</div>
      )}
      {note && <p className="note">{note}</p>}
      {a.notices.map((n) => (
        <p className="note" key={n}>
          {n}
        </p>
      ))}
      {!a.complete && (
        <p className="note">
          {info.unresolved > 0 && info.unresolved + " unresolved finals. "}
          Counts cover verified games through {result.cutoff} only.
        </p>
      )}
      {style === "Context" && a.matrix && !a.pair && (
        <div className="differences">
          {plural(a.ids.length, "team")} · Each meeting counts once
        </div>
      )}
    </>
  );
}

export default function Matchups({
  result,
  plan = matchupAnswer(result),
  apply,
  onPage,
}: {
  result: GameResult;
  plan?: MatchupPlan;
  apply?: (request: GameRequest) => void;
  onPage?: (page: SearchPage) => void;
}) {
  const [open, inspect] = useState<{ index: number; opponent?: number }>();
  const origin = useRef<HTMLButtonElement | null>(null);
  const q = result.request,
    m = q.matchup!,
    info = result.matchup!;
  if (!plan) return null;
  const { ids, byTeam, team } = plan;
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
      {m.kind === "frequency" && !plan.empty && (
        <small className="gameCue">
          Select {byTeam ? "a team" : m.band ? "a range" : "the sample"} for
          games
        </small>
      )}
      {m.kind === "matrix" && !plan.empty && (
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
                  {!plan.evidence(r) ? (
                    plan.rowName(r)
                  ) : (
                    <button
                      aria-expanded={
                        open?.index === i + result.offset && !open.opponent
                      }
                      onClick={(e) => show(e.currentTarget, i + result.offset)}
                    >
                      {byTeam && r.team_id && (
                        <Art
                          teamId={r.team_id}
                          team={r.label ?? undefined}
                          season={artSeason(q)}
                          compact
                        />
                      )}{" "}
                      {plan.rowName(r)}{" "}
                      <Icon
                        name={
                          open?.index === i + result.offset && !open.opponent
                            ? "down"
                            : "forward"
                        }
                        size={13}
                      />
                    </button>
                  )}
                </th>
                {byTeam && <td>{r.sample.performances}</td>}
                <td>
                  {!plan.evidence(r)
                    ? "—"
                    : r.team_id
                      ? plan.teamRecord(r)
                      : amount(r.sample.numerator) +
                        " / " +
                        amount(r.sample.denominator)}
                </td>
                <td className="featured">{winRate(r.value)}</td>
                {ids.map((id) => {
                  const c = info.cells?.find(
                    (x) => x.team === r.team_id && x.opponent === id,
                  );
                  return (
                    <td key={id}>
                      {r.team_id === id ? (
                        "—"
                      ) : !c || c.unknown || (!c.wins && !c.losses) ? (
                        recordCell(c)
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
                          {recordCell(c)}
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
            origin.current?.focus({ preventScroll: true });
          }}
        />
      )}
    </section>
  );
}
