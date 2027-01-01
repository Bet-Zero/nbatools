import { Fragment } from "react";
import CardNotes from "./CardNotes";
import WideTable from "./WideTable";
import type { Answer } from "./answer";
import SingleHero from "./SingleHero";
import { SampleBars } from "./SplitHeadline";
import { Rounding } from "./BoardDifference";
import { cardText } from "./cardText";
import type { RowControls } from "./useSampleEvidence";
import type { LinkedSamples } from "./linkedSamples";
import Icon from "./Icon";
import "./linkedAnswer.css";

function dateLabel(dates: string) {
  return cardText(dates.replace(" – ", "\u00a0– "));
}

export function LinkedAnswer({
  answer,
  style,
}: {
  answer: Answer;
  style: string;
}) {
  const { linked: exact, bounded } = answer;
  const pair = exact ?? bounded!;
  const { who, art, order, sides, fields } = pair;
  const many = fields.length > 1;
  const { headline: readings, shown } = pair;
  return (
    <>
      <SingleHero
        who={who}
        art={art}
        tag={pair.tag}
        basis={order}
        readings={readings}
      />
      {bounded && <p className="note matchScope">{cardText(bounded.scope)}</p>}
      {style === "Comparison" && exact ? (
        <div className="linkBars" data-card-content="">
          {exact.featured.map((f, i) => (
            <SampleBars
              key={f.key}
              title={f.unit}
              basis={f.now.basis}
              showTitle={many}
              rows={exact.sides.map((x) => {
                const v = x.highlights[i];
                return {
                  label: x.label,
                  count: x.labeledCount ? "" : x.count,
                  support: [v.support, exact.endpoints && x.dates]
                    .filter(Boolean)
                    .join(" · "),
                  text: v.barText,
                  value: v.raw,
                };
              })}
            />
          ))}
        </div>
      ) : style === "Classic" && exact?.sentence ? (
        <p className="matchSummary">{cardText(exact.sentence)}</p>
      ) : (
        <div
          className="linkReadings"
          data-bounded={!!bounded || undefined}
          data-card-content=""
        >
          {sides.map((s) => (
            <div key={s.stage.name}>
              <span>{cardText(s.label)}</span>
              {s.highlights.map((v) => (
                <div key={v.key} className="linkValue">
                  <strong>{v.value}</strong>
                  {many && <span> {v.unit}</span>}
                  {v.detail && <small>{cardText(v.detail)}</small>}
                </div>
              ))}
              {!("labeledCount" in s && s.labeledCount) && (
                <small>{s.count}</small>
              )}
              {(style === "Context" || exact?.endpoints) && (
                <small>{dateLabel(s.dates)}</small>
              )}
            </div>
          ))}
        </div>
      )}
      {style === "Classic" && exact?.insight && (
        <p className="matchSummary">{cardText(exact.insight)}</p>
      )}
      {exact?.overlap && (
        <p className="note" data-card-content="">
          {exact.overlap}
        </p>
      )}
      {bounded ? (
        <p className="note caution">{cardText(bounded.warning)}</p>
      ) : exact?.cardNote ? (
        <p className="note rounding" data-card-content="">
          {exact.cardNote}
        </p>
      ) : (
        exact?.rounding && (
          <Rounding gaps={exact.featured.map((f) => f.gap)} directed />
        )
      )}
      {fields.length > shown && (
        <p className="note" data-card-content="">
          Showing {shown} of {fields.length} measures
        </p>
      )}
      <CardNotes notes={bounded?.notices ?? answer.notices} />
    </>
  );
}

export function LinkedEvidence({
  pair,
  controls,
  onSource,
}: {
  pair: LinkedSamples | NonNullable<Answer["bounded"]>;
  controls?: RowControls;
  onSource?: (stage: string) => void;
}) {
  const commonUnit =
    !onSource &&
    pair.fields.length > 2 &&
    pair.fields.every(
      (f) =>
        f.rate && !f.relative && f.deltaLabel === pair.fields[0].deltaLabel,
    )
      ? pair.fields[0].deltaLabel
      : undefined;
  return (
    <div className="explore">
      <WideTable owner={pair} label={pair.caption + " game logs"}>
        <table
          className="linkedData"
          data-bounded={!!onSource || undefined}
          data-multiple={pair.fields.length > 1 || undefined}
          style={
            onSource
              ? { minWidth: 10 + pair.fields.length * 7 + "rem" }
              : undefined
          }
        >
          <thead>
            <tr>
              <th scope="col">{pair.axis}</th>
              <th scope="col">GP</th>
              {pair.fields.map((f) => (
                <th
                  key={f.key}
                  scope="col"
                  className="featured"
                  data-log-stat={"stat" in f.now ? f.now.stat.metric : undefined}
                >
                  {f.unit}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pair.sides.map((s) => {
              const c = controls?.[s.index];
              return (
                <Fragment key={s.stage.name}>
                  <tr data-open={c?.open || undefined}>
                    <th scope="row">
                      {c ? (
                        <button
                          type="button"
                          ref={c.anchor}
                          aria-controls={c.id}
                          aria-expanded={c.open}
                          aria-label={
                            "View games for " + c.label + " · " + s.count
                          }
                          onClick={(event) => c.toggle(event.currentTarget)}
                        >
                          {c.label}
                          <Icon name={c.open ? "up" : "down"} size={14} />
                        </button>
                      ) : onSource ? (
                        <button
                          type="button"
                          aria-label={"View available games for " + s.label}
                          onClick={() => onSource(s.stage.name)}
                        >
                          {s.label}
                          <Icon name="forward" size={14} />
                        </button>
                      ) : (
                        s.label
                      )}
                      <small>{dateLabel(s.dates)}</small>
                    </th>
                    <td>{s.games}</td>
                    {s.readings.map((v) => (
                      <td key={v.key} className="featured">
                        {v.value}
                        {v.detail && <small>{cardText(v.detail)}</small>}
                      </td>
                    ))}
                  </tr>
                  {c?.content && (
                    <tr>
                      <td className="inset" colSpan={pair.fields.length + 2}>
                        {c.content}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
            {pair.fields.length > 2 && (
              <tr>
                <th scope="row">
                  {pair.deltaHeading}
                  {commonUnit && <small>{commonUnit}</small>}
                </th>
                <td>—</td>
                {pair.fields.map((f) => (
                  <td key={f.key} className="featured">
                    {f.value}
                    {!commonUnit &&
                      f.rate &&
                      !f.relative &&
                      (!("gap" in f) || f.gap?.delta !== 0) && (
                        <small>{f.deltaLabel}</small>
                      )}
                  </td>
                ))}
              </tr>
            )}
          </tbody>
        </table>
      </WideTable>
    </div>
  );
}
