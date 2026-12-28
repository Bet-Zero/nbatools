const day = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
export const shortDate = (s: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(Date.parse(s))
    ? day.format(new Date(s + "T12:00Z"))
    : s;
export function dateSpan(a?: string | null, b?: string | null) {
  if (a && b && a === b) return shortDate(a);
  if (!a) return b ? "through " + shortDate(b) : "";
  if (!b) return "from " + shortDate(a);
  const from = shortDate(a);
  return (
    (a.slice(0, 4) === b.slice(0, 4) ? from.replace(/, \d{4}$/, "") : from) +
    " – " +
    shortDate(b)
  );
}
