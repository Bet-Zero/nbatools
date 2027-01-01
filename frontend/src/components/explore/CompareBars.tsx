import { cardText } from "./cardText";
import { Rounding } from "./BoardDifference";
import { ComparisonScale } from "./ComparisonScale";
import { barDomain, type DisplayGap } from "../../lib/quantities";

type Bar = {
  label?: string;
  count: string;
  value: number | null | undefined;
  text: string;
  reveal?: (button: HTMLButtonElement) => void;
};

// Each chart uses the same domain and signed operands as its card.
// The calling table owns the drill, including the original row locator.
export default function CompareBars({
  bars,
  title,
  quantity,
  relativeAxis,
  fraction,
  percent,
  gap,
  operands,
  directed,
  relative,
  presence,
}: {
  bars: Bar[];
  title: string;
  quantity?: string;
  relativeAxis?: boolean;
  fraction?: boolean;
  percent?: boolean;
  gap?: DisplayGap;
  operands?: string[];
  directed?: boolean;
  relative?: boolean;
  presence?: boolean;
}) {
  const readings = bars
    .map((x) => x.value)
    .filter((v): v is number => v != null && Number.isFinite(v));
  const domain = barDomain(
    readings,
    relativeAxis
      ? "relative"
      : fraction
        ? "fraction"
        : percent
          ? "percent"
          : "value",
    true,
  );
  const { low: lower, high: upper } = domain;
  const scale = (v: number) =>
    Number((fraction || relativeAxis ? v * 100 : v).toPrecision(4)) +
    (fraction || percent || relativeAxis ? "%" : "");
  const direction = gap && operands?.[gap.delta < 0 ? 1 : 0];
  return (
    <>
      {gap && operands?.length === 2 && (
        <div className="chartDelta">
          <strong>
            {!gap.delta
              ? "Tie"
              : directed
                ? gap.signed + (relative ? "" : " ") + gap.unit
                : gap.magnitude +
                  " " +
                  (gap.rate ? gap.unit : (quantity ?? title))}
          </strong>
          <span>
            {directed
              ? relative
                ? operands.join(" vs ")
                : operands.join(" minus ")
              : !gap.delta
                ? "Equal " +
                  title +
                  (bars.length > 2 ? " · " + operands.join(" and ") : "")
                : presence && direction
                  ? "Higher " + direction.replace(/^W/, "w")
                  : direction +
                    " higher" +
                    (bars.length > 2 && gap && operands
                      ? " than " + operands[gap.delta < 0 ? 0 : 1]
                      : "")}
          </span>
        </div>
      )}
      {gap?.rounding && <Rounding gaps={[gap]} directed={directed} />}
      <div className="compareBars">
        {bars.map(({ value, text, count, label, reveal }, i) => {
          const Tag = reveal ? "button" : "div";
          return (
            <Tag
              className="chartBar"
              type={reveal ? "button" : undefined}
              key={i}
              aria-description={
                reveal ? "Go to the game log for this sample" : undefined
              }
              onClick={
                reveal
                  ? (e) => reveal(e.currentTarget as HTMLButtonElement)
                  : undefined
              }
            >
              <div className="spread">
                {label && <span>{label}</span>}
                <small>{cardText(count)}</small>
                <b>{text}</b>
              </div>
              {value != null && (
                <ComparisonScale value={value} domain={domain} />
              )}
            </Tag>
          );
        })}
        {readings.length > 0 && (
          <div className="spread chartTicks">
            <small>{scale(lower)}</small>
            <small>{scale((upper + lower) / 2)}</small>
            <small>
              {scale(upper)} {title}
            </small>
          </div>
        )}
      </div>
    </>
  );
}
