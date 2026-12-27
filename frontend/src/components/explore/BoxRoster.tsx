import { basketballNumber } from "../../lib/resultDisplay";
import type { Game } from "../../api/search";
import type { GameBox } from "../../api/client";
import { definition } from "./boardColumns";
import { gameLabel } from "./logs";
import WideTable from "./WideTable";
import Art from "./Art";

const categories = {
  Traditional: [
    "minutes",
    "pts",
    "reb",
    "ast",
    "stl",
    "blk",
    "tov",
    "plus_minus",
  ],
  Shooting: [
    "fgm",
    "fga",
    "fg_pct",
    "fg3m",
    "fg3a",
    "fg3_pct",
    "ftm",
    "fta",
    "ft_pct",
  ],
  More: ["oreb", "dreb", "pf", "plus_minus", "efg_pct", "ts_pct", "fta_rate"],
};
export type Category = keyof typeof categories;
export function Categories({
  tab,
  select,
}: {
  tab: Category;
  select: (k: Category) => void;
}) {
  return (
    <nav aria-label="Box score category">
      {(Object.keys(categories) as Category[]).map((k) => (
        <button key={k} aria-pressed={tab === k} onClick={() => select(k)}>
          {k}
        </button>
      ))}
    </nav>
  );
}
const listings = {
  inactive: "Inactive",
  did_not_dress: "Did not dress",
  not_with_team: "Not with team",
  did_not_play: "Did not play",
};
const boxRate = (k: string) => k.endsWith("_pct") || k === "fta_rate";
const boxCell = (k: string, value: number | null | undefined) =>
  value != null && boxRate(k)
    ? basketballNumber(value, true)
    : formatted(value);
const formatted = (n: number | null | undefined) =>
  n == null
    ? "—"
    : n !== 0 && Math.abs(n) < 0.05
      ? n < 0
        ? "−<0.1"
        : "<0.1"
      : Number(n.toFixed(1));

type Team = GameBox["teams"][number];
export function TeamOrder({
  teams,
  first,
  choose,
  season,
}: {
  teams: Team[];
  first: number;
  choose: (id: number) => void;
  season?: string;
}) {
  return (
    <nav className="teamOrder" aria-label="Show team first">
      {teams.map((t) => (
        <button
          type="button"
          key={t.id}
          aria-label={t.abbr}
          aria-pressed={first === t.id}
          onClick={() => choose(t.id)}
        >
          <span aria-hidden="true">
            <Art team={t.abbr} season={season} teamId={t.id} />
          </span>
          {t.abbr} <small>{t.venue}</small>
        </button>
      ))}
    </nav>
  );
}

export function BoxRoster({
  g,
  t,
  tab,
  season,
}: {
  season?: string;
  g: Game;
  t: Team;
  tab: keyof typeof categories;
}) {
  const fields = categories[tab];
  const label = t.abbr + " " + tab + " box score";
  const played = t.players.filter((p) => p.participation !== "did_not_play");
  // Group only explicit starter and reserve classifications. A missing role
  // never implies a bench appearance.
  const roles = [
    { label: "Starters", players: played.filter((p) => p.role === "starter") },
    { label: "Bench", players: played.filter((p) => p.role === "bench") },
    { label: "Players", players: played.filter((p) => !p.role) },
  ].filter((group) => group.players.length);
  return (
    <section className="roster" aria-label={t.abbr + " roster"}>
      <h3>
        {t.abbr} · {t.venue}
      </h3>
      <WideTable
        key={g.game_id + ":" + t.id + ":" + tab}
        owner={t}
        label={label}
      >
        <table aria-label={label}>
          <thead>
            <tr>
              <th scope="col">{roles[0]?.label ?? "Players"}</th>
              {fields.map((k) => (
                <th key={k} scope="col" data-rate={boxRate(k) || undefined}>
                  <button
                    type="button"
                    aria-description={definition(k, "game")}
                  >
                    {gameLabel(k)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          {roles.map(({ label, players }, i) => (
            <tbody key={label} aria-label={label}>
              {i > 0 && (
                <tr className="roleHeading">
                  <th scope="rowgroup">
                    {label === "Players" ? "Role unavailable" : label}
                  </th>
                  {fields.map((k) => (
                    <td key={k}>{gameLabel(k)}</td>
                  ))}
                </tr>
              )}
              {players.map((p) => (
                <tr
                  key={p.id}
                  className={
                    p.id === g.player_id
                      ? "featured"
                      : g.participants?.some(
                            (person) => person.player_id === p.id,
                          )
                        ? "related"
                        : ""
                  }
                >
                  <th scope="row">
                    {p.participation === "played" && (
                      <Art
                        compact
                        kind="thumbnail"
                        person={p.id}
                        team={t.abbr}
                        teamId={t.id}
                        season={season}
                      />
                    )}{" "}
                    {p.name}
                  </th>
                  {p.participation === "played" ? (
                    fields.map((k) => <td key={k}>{boxCell(k, p.stats[k])}</td>)
                  ) : (
                    <td colSpan={fields.length}>
                      {p.side_disputed
                        ? "Team disputed"
                        : "Participation unverified"}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          ))}
          <tfoot>
            <tr>
              <th scope="row">Team</th>
              {fields.map((k) => (
                <td key={k}>{boxCell(k, t.stats[k])}</td>
              ))}
            </tr>
          </tfoot>
        </table>
      </WideTable>
      {t.players.some((p) => p.participation === "did_not_play") && (
        <div className="boxAbsences">
          {Object.entries(listings).map(([code, label]) => {
            const names = t.players.filter(
              (p) =>
                p.participation === "did_not_play" &&
                (p.listing ?? "did_not_play") === code,
            );
            if (!names.length) return null;
            return (
              <p key={code}>
                <b>{label}</b>{" "}
                {names.map((p, i) => (
                  <span key={p.id}>
                    {i > 0 && ", "}
                    {g.participants?.some(
                      (person) => person.player_id === p.id,
                    ) ? (
                      <strong>{p.name}</strong>
                    ) : (
                      p.name
                    )}
                  </span>
                ))}
              </p>
            );
          })}
        </div>
      )}
    </section>
  );
}
