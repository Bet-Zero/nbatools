import { Fragment, type ReactNode } from "react";
import { periodExcerpt } from "../../lib/groupDisplay";
import { cardText } from "./cardText";

export default function PeriodValues({
  heading,
  who,
  points,
  period,
  minimal,
  more,
  time,
}: {
  heading: string;
  who?: string | null;
  points: {
    label: string;
    value: ReactNode;
    sample?: string;
    attempts?: string;
    unavailable?: string;
  }[];
  period?: string;
  minimal: boolean;
  more?: string;
  time?: { detail?: string; gaps?: Map<number, string>; gapLabel?: string };
}) {
  const excerpt = periodExcerpt(points, period, minimal);
  const shown = excerpt?.shown ?? points;
  const gaps = !excerpt && time?.gaps;
  const summary = excerpt?.detail ?? more;
  const reason = shown.find((p) => p.unavailable)?.unavailable;
  const detail = [reason && "— " + reason, summary, !gaps && time?.detail]
    .filter(Boolean)
    .join(" · ");
  const before = (index: number) =>
    gaps &&
    gaps.has(index) && (
      <small className="calendarGap">
        {cardText(gaps.get(index)!)} · {time?.gapLabel}
      </small>
    );
  return (
    <>
      <h4>{cardText(heading)}</h4>
      {who && <h2>{who}</h2>}
      <div className={"periodValues " + (period ? "calendar" : "breakdown")}>
        {shown.map(({ label, value, sample, attempts }, i) => (
          <Fragment key={i}>
            {before(i)}
            <div>
              <span>{label}</span>{" "}
              <div>
                <b>{value}</b>{" "}
                {sample && (
                  <small className={attempts ? "monthShots" : undefined}>
                    {sample}
                    {attempts && (
                      <>
                        {" "}
                        <span>{attempts}</span>
                      </>
                    )}
                  </small>
                )}
              </div>
            </div>
          </Fragment>
        ))}
        {before(shown.length)}
      </div>
      {detail && <small>{cardText(detail)}</small>}
    </>
  );
}
