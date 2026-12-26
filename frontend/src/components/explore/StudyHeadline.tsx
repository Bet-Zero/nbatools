import { attendanceFor } from "../../lib/missedGames";
import { shootingRank } from "../../lib/shooting";
import { artSeason } from "../../lib/artwork";
import type { StudyResult, StudyRow } from "../../api/study";
import {
  name,
  columnLabel,
  format,
  attendanceRange,
  possibilities,
  histories,
} from "../../lib/studyDisplay";
import { featured, planStudy } from "./presentation";
import { studyScale, studyPeriod, studyLabel } from "./studyCard";
import { sideLabel, subjectLabel, timing } from "./studyContext";
import { type StudyStory } from "./studyStory";
import { HeroArt } from "./Art";
import "./research.css";

// Coverage can be complete for the ranking while a later box revision
// remains unattributable to any particular quarter. Keep that distinction
// on the visible card, including the DOM captured for sharing.
function warnings(notes: string[]) {
  return notes.filter((note) =>
    /affected period is unknown|unavailable|alternative histor|remaining coverage|partial sample|missing|incomplete|stale|unresolved|only one possible/i.test(
      note.replace(/\b0 unresolved\b/g, ""),
    ),
  );
}

function Story({
  story,
  playerName,
  question,
  result: r,
}: {
  story: StudyStory;
  playerName?: string;
  question: string;
  result: StudyResult;
}) {
  const { identity: row, heading, unit, value, sample, alternatives } = story;
  const player = story.player ?? row?.keys.player;
  const who =
    story.displayName ??
    (row ? subjectLabel(row) : story.player ? playerName : undefined);
  const teamId = row?.keys.team;
  const team = row?.context.team_abbr ?? row?.labels.team;
  const seasons = new Set(
    r.request.stages.flatMap((stage) =>
      "season" in stage ? [artSeason(stage)] : [],
    ),
  );
  return (
    <>
      <div className="hero researchHero story">
        {who && (
          <HeroArt
            name={who}
            season={seasons.size === 1 ? [...seasons][0] : undefined}
            person={typeof player === "number" ? player : null}
            teamId={typeof teamId === "number" ? teamId : undefined}
            team={typeof team === "string" ? team : undefined}
          />
        )}
        <h4>{heading}</h4>
        {who && <h2>{who}</h2>}
        {alternatives ? (
          <div className="histories">
            <small>Partial coverage · Possible averages</small>
            {alternatives.map(({ value, end }, i) => (
              <div key={i}>
                <b>
                  {value} {unit}
                </b>
                <small>Through {end}</small>
              </div>
            ))}
          </div>
        ) : (
          <div className={"heroValue" + (!who ? " count" : "")}>
            <strong>{value}</strong> {unit}
          </div>
        )}
        {sample && (
          <small className="storySample">
            {sample.split(" · ").map((part, i) => (
              <span key={i}>{part}</span>
            ))}
          </small>
        )}
      </div>
      <p className="storyAnswer">{story.sentence}</p>
      {story.player && !who && <p className="note">{question}</p>}
      {story.conditions && <p className="note">{story.conditions}</p>}
      {warnings(r.notes).map((n) => (
        <p className="note" key={n}>
          {n}
        </p>
      ))}
      <p className="note storyPeriod">{studyPeriod(r)}</p>
    </>
  );
}

function cell(r: StudyResult, row: StudyRow, k: string) {
  const c = r.columns[k],
    e = row.evidence;
  if (e.uncertain_measures.includes(k))
    return possibilities(r, row, k) ?? "No exact value";
  if (row.missing.includes(k)) return "Missing";
  if (row.values[k] == null) return row.context.empty ? "—" : "Undefined";
  const value = row.values[k];
  // Keep the study table and uncertain histories at inspection precision.
  if (c.unit === "PTS/G" && typeof value === "number") {
    if (value !== 0 && Math.abs(value) < 0.05)
      return value > 0 ? "<0.1" : "−<0.1";
    return value.toFixed(1);
  }
  return format(value, c.unit, c.precision);
}
function headlineLabel(r: StudyResult, key: string) {
  const label = studyLabel(r, key);
  const unit = r.columns[key].unit;
  const formula = r.request.stages
    .find((stage) => stage.name === r.view)
    ?.compute?.find((m) => m.id === key);
  if (!formula) return label;
  if (formula.op === "ratio" && formula.id === "ratio") return unit;
  if (["scaled", "per_minute"].includes(key) && /\/(\d+ )?min$/.test(unit))
    return unit;
  const [a, b] = formula.args ?? [];
  const difference =
    formula.op === "difference" &&
    typeof a === "string" &&
    typeof b === "string" &&
    a.includes(".") &&
    b.includes(".") &&
    a.split(".")[0] !== b.split(".")[0];
  const title = difference
    ? sideLabel(r, a.split(".")[0]) + " minus " + sideLabel(r, b.split(".")[0])
    : key === "delta" && formula.op === "difference"
      ? "Difference"
      : label;
  return ["fraction", "relative change", "percentage points"].includes(unit)
    ? title
    : title + " · " + unit;
}
export default function StudyHeadline({
  result: r,
  wording,
  playerName,
  style = "Classic",
  plan = planStudy(r),
}: {
  result: StudyResult;
  wording: string;
  playerName?: string;
  style?: string;
  plan?: ReturnType<typeof planStudy>;
}) {
  const { story } = plan;
  if (story)
    return (
      <Story
        story={story}
        result={r}
        playerName={playerName}
        question={wording}
      />
    );
  const {
    stage,
    rank,
    share,
    peers,
    displayed,
    keys,
    unsafe,
    label,
    sample,
    step,
    scope,
    timeframe,
    ranges,
  } = plan;
  const shooting = shootingRank(r);
  const scale = style === "Comparison" ? studyScale(r) : undefined;
  const nested = r.view !== r.request.stages.at(-1)?.name || r.drill != null;
  const seasonRank =
    stage.kind === "ratings" &&
    rank?.within?.join() === "season" &&
    !stage.having?.length &&
    !stage.compute?.length &&
    rank.top &&
    !rank.percentile &&
    (rank.column === "def_rating" || rank.column === "off_rating") &&
    !r.support &&
    r.complete;
  const attendance = attendanceFor(r);
  if (
    attendance &&
    r.drill == null &&
    !r.support &&
    !r.possible_entrants?.length &&
    !r.withheld?.length &&
    (!r.group_count ||
      (!r.complete &&
        r.rows[0]?.evidence.uncertain_measures.includes(attendance.rate)))
  ) {
    const range = attendanceRange(r);
    return (
      <>
        <div className="hero researchHero">
          <h4>Games missed{!r.complete && " · Partial coverage"}</h4>
          {playerName && <h2>{playerName}</h2>}
          <h2>{r.complete ? "No eligible games" : "No confirmed rate"}</h2>
          {range && <p>Possible range {range}</p>}
        </div>
        <p>
          {r.complete
            ? "No appearances or verified rostered absences matched this sample."
            : "Unresolved roster dates or appearances can change both the number missed and the total games counted."}
        </p>
        <p className="note">{wording}</p>
        {timeframe && !wording.includes(timeframe) && (
          <p className="note storyPeriod">{timeframe}</p>
        )}
      </>
    );
  }
  const featuredRow =
    displayed.length === 1 && !peers.length ? displayed[0] : undefined;
  const club = featuredRow?.context?.team_abbr ?? featuredRow?.labels?.team;
  const person = featuredRow?.keys?.player;
  const teamId = featuredRow?.keys?.team;
  const first = r.request.stages[0];
  return (
    <>
      <div className="hero researchHero">
        {featuredRow && (person || teamId) && (
          <HeroArt
            name={subjectLabel(featuredRow)}
            season={
              first &&
              "season" in first &&
              !first.end_season &&
              r.request.stages.every(
                (s) =>
                  !("season" in s) ||
                  (s.season === first.season && !s.end_season),
              )
                ? artSeason(first)
                : undefined
            }
            person={typeof person === "number" ? person : null}
            team={typeof club === "string" ? club : undefined}
            teamId={typeof teamId === "number" ? teamId : undefined}
          />
        )}
        <h4>
          {step}
          {ranges
            ? " · " + ranges.rows.length + " ranges"
            : (!share || r.group_count !== 1) && " · " + sample}
        </h4>
        {timeframe && <small>{timeframe}</small>}
        {unsafe && <p className="caution">Partial coverage · {label}</p>}
        {!r.group_count ? (
          <h2>
            {!r.complete
              ? "No confirmed groups"
              : rank?.focus_id
                ? "No qualifying rank for this selection"
                : r.stages.find((s) => s.name === r.view)?.keys?.join() ===
                    "player"
                  ? "No qualifying players"
                  : "No qualifying groups"}
          </h2>
        ) : ranges ? (
          <div className="peerLeaders">
            <h2>
              {ranges.band.stat.replaceAll("_", " ").toUpperCase()} ·{" "}
              {keys.length ? headlineLabel(r, keys[0]) : "Games"}
            </h2>
            {ranges.rows.map((row) => (
              <div key={row.keys[ranges.band.id]}>
                <span>{row.labels[ranges.band.id]}</span>
                {keys.length > 0 && <b>{cell(r, row, keys[0])}</b>}
                <small>{row.values.games} GP</small>
              </div>
            ))}
          </div>
        ) : peers.length && rank ? (
          <div className="peerLeaders">
            <h2>{headlineLabel(r, rank.column)} leaders</h2>
            {peers.map((row, i) => (
              <div key={i}>
                <span>
                  {name(row)}
                  {(row.tied ?? 0) > 1 && " · Tied"}
                </span>
                <b>{cell(r, row, rank.column)}</b>
                {row.values.games != null && rank.column !== "games" && (
                  <small>{row.values.games} GP</small>
                )}
              </div>
            ))}
          </div>
        ) : !displayed.length &&
          !rank &&
          r.complete &&
          !r.support &&
          stage.kind === "games" &&
          !stage.grid &&
          stage.measures.length &&
          r.rows.length ? (
          <div className="peerLeaders">
            <h2>{headlineLabel(r, stage.measures[0])}</h2>
            <small>Sample of results · Unranked</small>
            {r.rows.slice(0, 4).map((row, i) => (
              <div key={i}>
                <span>{name(row)}</span>
                <b>{cell(r, row, stage.measures[0])}</b>
                {row.values.games != null && stage.measures[0] !== "games" && (
                  <small>{row.values.games} GP</small>
                )}
              </div>
            ))}
          </div>
        ) : !displayed.length ? (
          <h2>
            {r.group_count.toLocaleString()}{" "}
            {r.membership_complete ? "qualifying" : "verified"} groups
          </h2>
        ) : (
          displayed.map((row, i) => {
            const outcomes = histories(r, row);
            const e = row.evidence;
            const values = featured(
              keys.filter((k) => k !== "slots" || !row.context.window_size),
              displayed.length > 1,
              style === "Minimal",
            );
            const [hit, eligible] = share?.args?.map(String) ?? [];
            const base = row.values[eligible];
            const certain =
              share &&
              !unsafe &&
              !outcomes.length &&
              e.eligibility_complete &&
              e.membership_complete &&
              !e.uncertain_measures.length &&
              ![hit, eligible].some((k) => row.missing.includes(k)) &&
              typeof base === "number";
            const count = row.values.games;
            const gamesLabel = r.columns.games
              ? columnLabel(r, "games")
              : "Games";
            return (
              <div key={i} className="cardSubject">
                {(row.rank != null ||
                  e.rank_range ||
                  e.position_complete === false) && (
                  <div className={rank?.focus_id ? "rankFocus" : undefined}>
                    {e.position_complete === false || row.rank == null
                      ? e.rank_range
                        ? "Provisional rank " + e.rank_range.join("–")
                        : "Rank unresolved"
                      : "Rank " + row.rank}
                    {e.ties_complete === false
                      ? " · Tie uncertain"
                      : (row.tied ?? 0) > 1
                        ? " · " + row.tied + " tied"
                        : ""}
                  </div>
                )}
                <h2>{subjectLabel(row)}</h2>
                {timing(r, row).map((detail, i) => (
                  <small key={i}>{detail}</small>
                ))}
                {count != null && keys.length === 0 && (
                  <div className="heroValue">
                    <strong>
                      {r.columns.games ? cell(r, row, "games") : count}
                    </strong>{" "}
                    {gamesLabel}
                  </div>
                )}
                {count != null && keys.length > 0 && (
                  <small>
                    {gamesLabel} ·{" "}
                    {r.columns.games ? cell(r, row, "games") : count}
                  </small>
                )}
                {certain && base === 0 ? (
                  <strong>No eligible observations · Rate undefined</strong>
                ) : certain &&
                  base > 0 &&
                  row.values[hit] != null &&
                  row.values[share.id] != null &&
                  !row.missing.includes(share.id) ? (
                  <div className="heroValue frequencyValue">
                    <strong>{cell(r, row, share.id)}</strong>{" "}
                    {columnLabel(r, share.id)}
                    <small>
                      {cell(r, row, hit)} {columnLabel(r, hit)} of{" "}
                      {cell(r, row, eligible)} {columnLabel(r, eligible)}
                    </small>
                  </div>
                ) : outcomes.length ? (
                  <div className="alternatives">
                    <b>Possible histories</b>
                    {outcomes.map((s, j) => (
                      <div key={j}>{s}</div>
                    ))}
                  </div>
                ) : (
                  <div className="researchMetrics">
                    {values
                      .filter((k) => !scale?.covered.includes(k))
                      .map((k) => (
                        <div key={k}>
                          <small>{headlineLabel(r, k)}</small>{" "}
                          <b>{cell(r, row, k)}</b>
                          {shooting && k === shooting.key ? (
                            <small> · {shooting.inputs(row).basis}</small>
                          ) : (
                            row.rate_inputs[k] && (
                              <small>
                                {" "}
                                ·{" "}
                                {row.rate_inputs[k]
                                  .map(
                                    (v, i) =>
                                      row.evidence.rate_ranges?.[k]?.[i]?.join(
                                        "–",
                                      ) ??
                                      v ??
                                      "?",
                                  )
                                  .join(" / ")}
                              </small>
                            )
                          )}
                        </div>
                      ))}
                  </div>
                )}
                {stage.compute?.some(
                  (m) =>
                    m.op === "difference" &&
                    values.includes(m.id) &&
                    r.columns[m.id]?.unit === "percentage points",
                ) && <small>pp = percentage points</small>}
                {row.values.first_date && row.values.last_date && (
                  <small>
                    {row.values.first_date}
                    {row.values.first_date !== row.values.last_date &&
                      " to " + row.values.last_date}
                  </small>
                )}
                {e.membership_complete === false && (
                  <div>Membership uncertain</div>
                )}
              </div>
            );
          })
        )}
        {scale && (
          <section className="studyScale" aria-label="Common scale">
            {scale.bars.map((b) => (
              <div key={b.label}>
                <small>
                  {b.label} · <b>{b.value}</b> · {b.count}
                </small>
                <span className="barTrack">
                  <span
                    style={{ marginLeft: b.start + "%", width: b.size + "%" }}
                  />
                </span>
              </div>
            ))}
            <small>
              Common scale {scale.range} · {scale.direction}
            </small>
          </section>
        )}
      </div>
      {seasonRank && rank ? (
        <p>
          Each season’s {rank.top} {rank.order === "asc" ? "lowest" : "highest"}{" "}
          {rank.column === "def_rating" ? "defensive" : "offensive"} ratings
          qualify, including ties.
        </p>
      ) : scope ? (
        <p>{scope}</p>
      ) : (
        !nested && <p>{wording}</p>
      )}
      {r.support?.scope && <p>{r.support.scope}</p>}
      {!!r.withheld?.length && (
        <p>
          Withheld from this calculation · {r.withheld.map(name).join(", ")}.
        </p>
      )}
      {!!r.possible_entrants?.length && (
        <p>
          Possible additions include {r.possible_entrants.map(name).join(", ")}.
        </p>
      )}
      {warnings(r.notes).map((n) => (
        <p className="note" key={n}>
          {n}
        </p>
      ))}
    </>
  );
}
