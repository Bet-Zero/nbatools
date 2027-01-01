import { useLayoutEffect, type RefObject } from "react";

type Track = { metric?: string; width: number };

/** Match only consecutive, equivalent credits. Opponent and teammate
 * credits have separate keys. Record, count and qualification fields
 * must not borrow a stat's position just because they are numeric. */
export function logTracks(parent: Track[], fields: string[], unit: number) {
  if (!fields.length) return;
  const start = parent.findIndex((c) => c.metric === fields[0]);
  if (start < 1) return;
  const lead = parent.slice(0, start).reduce((sum, c) => sum + c.width, 0);
  if (lead < 8 * unit) return;
  const widths = [lead * 0.31, lead * 0.31, lead * 0.38];
  let matched = 0;
  for (const key of fields) {
    const track = parent[start + matched];
    if (track?.metric !== key || track.width < 2.5 * unit) break;
    widths.push(track.width);
    matched++;
  }
  if (!matched) return;
  // Keep the requested columns aligned. Additional, separately named
  // evidence scrolls beyond them instead of compressing the shared ones.
  for (const key of fields.slice(matched))
    widths.push(unit * Math.max(3.5, key.length * 0.5 + 1));
  return widths;
}

export function useLogGeometry(
  root: RefObject<HTMLElement | null>,
  fields: string[],
  enabled: boolean,
) {
  const signature = fields.join(",");
  useLayoutEffect(() => {
    const host = root.current;
    const parent = host?.closest("td.inset")?.closest("table");
    const table = host?.querySelector<HTMLTableElement>(
      ".wideTable > .pan > table",
    );
    const outer = parent?.parentElement;
    const inner = table?.parentElement;
    if (
      !enabled ||
      !parent ||
      !outer ||
      !table ||
      !inner ||
      typeof ResizeObserver === "undefined"
    )
      return;
    const cells = Array.from(parent.tHead?.rows[0]?.cells ?? []);
    const columns = Array.from(table.querySelectorAll("col"));
    const keys = signature.split(",");
    const clear = () => {
      table.removeAttribute("data-aligned");
      table.style.removeProperty("width");
      columns.forEach((c) => c.style.removeProperty("width"));
    };
    const update = () => {
      const widths = logTracks(
        cells.map((cell) => ({
          metric: cell.dataset.logStat,
          width: cell.getBoundingClientRect().width,
        })),
        keys,
        parseFloat(getComputedStyle(document.documentElement).fontSize),
      );
      if (!widths || widths.length !== columns.length) return clear();
      table.dataset.aligned = "true";
      table.style.width = widths.reduce((a, b) => a + b, 0) + "px";
      columns.forEach((col, i) => (col.style.width = widths[i] + "px"));
      inner.scrollLeft = outer.scrollLeft;
    };
    const observer = new ResizeObserver(update);
    cells.forEach((c) => observer.observe(c));
    update();
    // Only synchronize the overlapping range. A log may have additional
    // columns of its own, or several siblings may be open at once.
    const sync = (from: HTMLElement, to: HTMLElement) => {
      if (
        !table.dataset.aligned ||
        from.scrollLeft > to.scrollWidth - to.clientWidth + 1
      )
        return;
      if (Math.abs(to.scrollLeft - from.scrollLeft) > 1)
        to.scrollLeft = from.scrollLeft;
    };
    const forward = () => sync(outer, inner),
      back = () => sync(inner, outer);
    outer.addEventListener("scroll", forward);
    inner.addEventListener("scroll", back);
    return () => {
      observer.disconnect();
      outer.removeEventListener("scroll", forward);
      inner.removeEventListener("scroll", back);
      clear();
    };
  }, [root, signature, enabled]);
}
