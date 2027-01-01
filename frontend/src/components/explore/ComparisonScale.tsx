import type { barDomain } from "../../lib/quantities";

// Every surface gets its domain from the full comparison, including
// subjects that are in the table but not featured on a compact card.
export function ComparisonScale({
  value,
  domain,
}: {
  value: number;
  domain: ReturnType<typeof barDomain>;
}) {
  const { low, high } = domain;
  const percent = (v: number) =>
    high === low ? "0%" : (100 * v) / (high - low) + "%";
  return (
    <span className="barTrack" aria-hidden="true">
      <span
        style={{
          marginLeft: percent(Math.min(0, value) - low),
          width: percent(Math.abs(value)),
        }}
      />
      {low < 0 && high > 0 && <i style={{ left: percent(-low) }} />}
    </span>
  );
}
