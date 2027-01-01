import { periodExcerpt } from "../../lib/groupDisplay";
import CardNotes from "./CardNotes";
import type { ReactNode } from "react";
import type { Sample } from "./answer";
import { SampleBars } from "./SplitHeadline";
import PeriodValues from "./PeriodValues";
import type { Answer } from "./answer";
import { cardText } from "./cardText";
import Art, { HeroArt } from "./Art";
import { plural } from "../../lib/resultDisplay";
import SingleHero from "./SingleHero";
import { attemptsLabel } from "./linePhrase";

type Field = NonNullable<Answer["field"]>;

export function PeriodLine({
  heading,
  caption,
  columns,
  shown,
  gp,
  bar,
}: {
  heading: string;
  caption: string;
  columns: {
    key: string;
    support?: boolean;
    label: string;
    read: (x: Sample) => { value: ReactNode; detail?: ReactNode };
  }[];
  shown: { x: Sample; label: ReactNode }[];
  gp: boolean;
  bar?: (x: Sample, key: string) => ReactNode;
}) {
  return (
    <table
      className="periodLine"
      aria-label={heading}
      data-single={columns.length === 1 || undefined}
    >
      <thead>
        <tr>
          <th scope="col">
            <span>{caption}</span>
          </th>
          {gp && (
            <th scope="col">
              <span>GP</span>
            </th>
          )}
          {columns.map((m) => (
            <th
              scope="col"
              data-unit={
                m.label.length <= 4 ||
                (m.label.length <= 8 && !/\s/.test(m.label)) ||
                undefined
              }
              key={m.key}
            >
              <span>{m.label}</span>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {shown.map(({ x, label }) => {
          return (
            <tr key={x.drill}>
              <th scope="row">{label}</th>
              {gp && (
                <td>
                  {x.games}
                  <span className="sampleUnit" aria-hidden="true">
                    {" "}
                    GP
                  </span>
                </td>
              )}
              {columns.map((m) => {
                const { value, detail } = m.read(x);
                return (
                  <td key={m.key} data-support={m.support || undefined}>
                    <span className="sampleUnit" aria-hidden="true">
                      {m.label}{" "}
                    </span>
                    <b
                      data-number={
                        (typeof value === "string" &&
                          value.length <= 9 &&
                          /^[+−]?[\d,.]+(?:–[\d,.]+)?%?$/.test(value)) ||
                        undefined
                      }
                    >
                      {value}
                    </b>
                    {detail && <small>{detail}</small>}
                    {bar?.(x, m.key)}
                  </td>
                );
              })}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Samples({
  field: f,
  minimal,
  total,
}: {
  field: Field;
  minimal: boolean;
  total: number;
}) {
  const { points, c, time, leaders, tied } = f;
  const list = leaders.length ? leaders : points;
  const excerpt =
    !f.joint && time && f.line && list.length === total
      ? periodExcerpt(list, f.key, minimal)
      : undefined;
  const shown =
    f.runningPage?.points ??
    excerpt?.shown ??
    (f.joint
      ? (f.preview?.points ?? list.slice(0, 4))
      : f.showAll && list.length === total
        ? list
        : (f.examples?.entries ?? list).slice(0, minimal ? 2 : 3));
  const more =
    f.runningPage?.detail ??
    excerpt?.detail ??
    (!leaders.length && total > shown.length
      ? (f.preview?.paired
          ? "Paired examples · "
          : f.examples
            ? "A–Z examples" +
              (f.examples.page ? " from this page" : "") +
              " · "
            : "Showing ") +
        shown.length +
        " of " +
        plural(total, f.key)
      : tied > shown.length
        ? "Showing " + shown.length + " of " + tied
        : "");
  const columns = f.compact;
  if (columns) {
    const gp = !columns.some((m) => m.key === c.key && c.metric === "games");
    return (
      <>
        {!f.line && (
          <>
            <h4>{f.cardHeading}</h4>
            <h2>{f.who}</h2>
          </>
        )}
        <PeriodLine
          heading={f.cardHeading}
          caption={f.caption}
          columns={columns}
          gp={gp}
          shown={shown.map(({ x, label }) => ({
            x,
            label: f.joint?.name(x, true) ?? label,
          }))}
        />
        {more && <small>{more}</small>}
        {time?.detail && <small>{cardText(time.detail)}</small>}
      </>
    );
  }
  return (
    <PeriodValues
      heading={f.cardHeading}
      who={f.who}
      minimal={minimal}
      period={f.showAll ? f.key : undefined}
      time={time}
      more={more}
      points={shown.map(({ x, label }) => ({
        label,
        value:
          x.values[c.key].noAttempts || x.values[c.key].intervals === 0
            ? "—"
            : x.values[c.key].text,
        unavailable:
          x.values[c.key].intervals === 0
            ? "No earlier selected game"
            : x.values[c.key].noAttempts,
        sample:
          x.values[c.key].trials ??
          (c.metric !== "games" ? x.games + " GP" : undefined),
        attempts:
          x.values[c.key].intervals != null
            ? plural(x.values[c.key].intervals!, "interval")
            : attemptsLabel(x, c),
      }))}
    />
  );
}

export default function FieldAnswer({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const f = a.field!;
  const { lead: leader, runner, who, art, story } = f;
  const classic = style === "Classic" && story;
  const dates = style === "Context" && leader && f.during;
  const samples = (
    <Samples
      field={f}
      minimal={style === "Minimal"}
      total={a.source.group_count}
    />
  );
  const scope = classic
    ? f.note
    : style === "Context" || leader
      ? f.summary
      : f.cardScope;
  const context = (
    <>
      {classic && <p className="matchSummary">{cardText(story)}</p>}
      {scope && <p className="matchScope">{cardText(scope)}</p>}
    </>
  );
  return (
    <>
      {leader ? (
        <SingleHero
          art={art}
          who={who}
          tag={f.leaderTag}
          readings={f.leadReadings}
          basis={f.volume}
        />
      ) : f.line ? (
        <>
          <SingleHero
            who={who}
            art={art}
            tag={f.cardHeading}
            condition={f.peer}
            readings={f.tie ? [f.tie.reading] : []}
            basis={f.tie?.caption}
          />
          {context}
          <div className="researchHero sampleLines" data-card-content="">
            {samples}
          </div>
        </>
      ) : (
        <div className="hero researchHero">
          <HeroArt {...art} name={who} />
          {samples}
        </div>
      )}
      {(leader || !f.line) && context}
      {style === "Comparison" && runner && (
        <p className="note">{cardText(runner)}</p>
      )}
      {dates && <p className="note">{cardText(dates)}</p>}
      {f.extras.length > 0 && (
        <p className="note">Also in the table · {f.extras.join(" · ")}</p>
      )}
      <CardNotes source={a.source} notes={f.notices} />
    </>
  );
}

export function GroupRates({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const { who, measure: m } = a.pool!;
  const { heading, scope, line, chart } = a.listing!;
  const title = [heading, scope[0]].join(" · ");
  const points = a.ordered.map((x) => {
    const v = x.values[m.key];
    return {
      label: x.name,
      value: v.text,
      sample: plural(x.games!, "game"),
      attempts: attemptsLabel(x, m),
      unavailable: v.noAttempts,
      raw: v.raw,
    };
  });
  return (
    <>
      <div className="hero researchHero pooled">
        <HeroArt {...a.pool!.reference} />
        {style === "Comparison" && chart ? (
          <>
            <h4>{cardText(title)}</h4>
            <h2>{who}</h2>
            <SampleBars
              title={m.label}
              basis={m.basis}
              showTitle={false}
              rows={points.map(
                ({ label, value, sample, attempts, unavailable, raw }) => ({
                  label,
                  text: value,
                  count: sample,
                  support: unavailable ?? attempts,
                  value: raw,
                }),
              )}
            />
          </>
        ) : (
          <PeriodValues
            who={who}
            heading={title}
            minimal={style === "Minimal"}
            points={points}
          />
        )}
      </div>
      {scope.length > 1 && (
        <p className="matchScope">{cardText(scope.slice(1).join(" · "))}</p>
      )}
      {style === "Classic" && (
        <p className="matchSummary">{cardText(line(points.length))}</p>
      )}
      {style === "Context" && (
        <p className="matchScope">
          Total makes divided by total attempts in each sample.
        </p>
      )}
      <CardNotes source={a.source} notes={a.notices} />
    </>
  );
}

export function ObservedLine({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const {
    warning,
    notices,
    art,
    who,
    tag,
    caption,
    countLabel,
    dated,
    ranked,
    mixed,
    preview,
    verified,
    get,
  } = a.observed!;
  const { heading, scope, line, splits, featured } = a.observed!.listing;
  const { solo } = a.observed!;
  const count = style === "Minimal" ? 3 : ranked ? 5 : 4;
  const rowCount =
    a.observed!.appearances && !featured.some((c) => c.metric === "games");
  const shown = preview(count).map(({ x, label }) => {
    const name =
      (ranked ? (x.row.tied! > 1 ? "T" : "#") + x.row.rank + " · " : "") +
      (who ? splits!.parts.get(x.drill)! : label);
    return {
      x,
      label: rowCount ? (
        <>
          {name}
          <small className="sampleVolume">
            {plural(x.games!, "appearance")}
          </small>
        </>
      ) : (
        name
      ),
    };
  });
  const columns = [
    ...(!rowCount &&
    (!dated || mixed) &&
    !featured.some((c) => c.metric === "games")
      ? [
          {
            key: "gp",
            support: true,
            label: countLabel,
            read: (x: Sample) => ({
              value: verified ? x.games?.toLocaleString("en-US") : get(x)!.gp,
            }),
          },
        ]
      : []),
    ...featured.slice(0, style === "Minimal" ? 1 : 2).map((c) => ({
      key: c.key,
      label: c.label,
      read(x: Sample) {
        const cell = get(x)!.readings[c.key];
        return {
          value: cell.value,
          detail: [cell.unbounded ? "May change" : "", cell.inputs]
            .filter(Boolean)
            .join(" · "),
        };
      },
    })),
  ];
  if (a.observed!.tally && columns[0]?.key === "gp")
    columns.push(columns.shift()!);
  return (
    <>
      {solo ? (
        <SingleHero {...solo} />
      ) : (
        <>
          {who && art && (
            <SingleHero
              who={who}
              art={art}
              tag={heading}
              condition={a.observed!.peer}
              readings={[]}
            />
          )}
          <div
            className={
              (who ? "" : "hero ") + "researchHero sampleLines observedLines"
            }
            data-card-content=""
          >
            <h4>{tag}</h4>
            {!who && <h2>{heading}</h2>}
            <PeriodLine
              heading={heading}
              caption={caption}
              columns={columns}
              shown={shown}
              gp={false}
            />
            {shown.length < a.source.group_count && line(shown.length) && (
              <small>{line(shown.length)}</small>
            )}
          </div>
        </>
      )}
      <p className="matchScope">{cardText(scope.join(" · "))}</p>
      {warning && <p className="note">{cardText(warning)}</p>}
      <CardNotes source={a.source} notes={notices} />
    </>
  );
}

export function SummaryLine({
  answer: a,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const {
    leaders,
    first,
    basis,
    who,
    tag,
    story,
    order,
    listing,
    mark,
    notices,
    possible,
    marked,
    supporting,
    record,
    rec,
  } = a.summary!;
  const { club } = a.summary!;
  const banner = club?.banner;
  const sentence = (style === "Classic" || (club && !first)) && story;
  const { scope, splits, heading, line } = listing;
  const shown = (leaders.length ? leaders : order).slice(
    0,
    style === "Minimal" ? 3 : 4,
  );
  const main = a.measures[0];
  const values = record ? [main] : a.measures.slice(0, 2);
  const note = first ? "" : line(shown.length);
  return (
    <>
      {first ? (
        <SingleHero
          who={who(first)}
          art={first.art}
          tag={tag}
          readings={
            club?.readings ?? [
              { value: first.values[main.key].text, unit: main.label },
            ]
          }
          basis={basis}
        />
      ) : (
        <div className="hero researchHero sampleLines observedLines">
          {leaders.length > 0 && <h4>{tag}</h4>}
          {banner && (
            <h4>
              {banner.art && (
                <>
                  <Art compact {...banner.art} fallback={null} />{" "}
                </>
              )}
              {banner.name}
            </h4>
          )}
          <h2>{banner?.captionLine ?? heading}</h2>
          <PeriodLine
            heading={heading}
            caption={splits.caption}
            gp={!!club?.showGames}
            shown={shown.map((x) => ({
              x,
              label: (
                <>
                  {splits.by === "team" && (
                    <Art compact {...x.art} fallback={null} />
                  )}{" "}
                  {splits.names.get(x.drill)!}
                </>
              ),
            }))}
            columns={[
              ...(record
                ? [
                    {
                      key: "record",
                      label: "W–L",
                      read: (x: Sample) => ({ value: rec(x) }),
                    },
                  ]
                : []),
              ...values.map((m) => ({
                key: m.key,
                support: supporting(m.key),
                label: m.label,
                read: (x: Sample) => ({
                  value: possible(x, m.key) ?? x.values[m.key].text,
                  detail: club?.detail(x, m.key) ?? marked(x, m.key)?.text,
                }),
              })),
            ]}
          />
          {note && <small>{note}</small>}
        </div>
      )}
      {sentence ? (
        <p className="matchSummary">{cardText(sentence)}</p>
      ) : (
        mark && <p className="matchSummary">{cardText(mark.text)}</p>
      )}
      <p className="matchScope">
        {cardText((sentence && club ? club.afterStory : scope).join(" · "))}
      </p>
      <CardNotes source={a.source} notes={notices} />
    </>
  );
}
