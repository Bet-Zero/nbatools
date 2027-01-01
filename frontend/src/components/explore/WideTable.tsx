import { tableEdges } from "./tableEdges";
import "./evidence.css";
import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import usePresentation from "../../hooks/usePresentation";
import Icon from "./Icon";

function viewportColumns(node: HTMLDivElement) {
  const table = node.querySelector<HTMLTableElement>(":scope>table");
  const cells = table?.tHead?.rows[0]?.cells;
  const name = table?.tBodies[0]?.rows[0]?.querySelector("th");
  const box = node.getBoundingClientRect();
  const width = node.clientWidth;
  const scale =
    box.width && node.offsetWidth ? node.offsetWidth / box.width : 1;
  const bounds = (el: Element) => {
    const { left, right } = el.getBoundingClientRect();
    return {
      left: Math.round((left - box.left) * scale),
      right: Math.round((right - box.left) * scale),
    };
  };
  // A rank can precede the pinned name until it scrolls off. Clip
  // numeric fragments beyond the name's current edge, not at its width.
  const pin =
    name && getComputedStyle(name).position === "sticky"
      ? Math.min(width, Math.max(0, bounds(name).right))
      : 0;
  return {
    ...tableEdges(Array.from(cells ?? [], bounds), pin, width),
    pin,
    width,
    bounds,
  };
}
function edges(node: HTMLDivElement) {
  const table = node.querySelector<HTMLTableElement>(":scope>table");
  if (!table) return;
  if (node.scrollWidth <= node.clientWidth + 1) {
    table.style.removeProperty("--column-window");
    return;
  }
  const { start, end, pin, width } = viewportColumns(node);
  if (start === pin && end === width) {
    table.style.removeProperty("--column-window");
    return;
  }
  // Clip the individual rows, leaving the scrollbar, gestures and any
  // nested evidence untouched. Hidden fragments cannot receive taps.
  const x = Math.round(node.scrollLeft);
  const gap =
    start > pin
      ? `${x + pin}px 0, ${x + pin}px 100%, ${x + start}px 100%, ${x + start}px 0,`
      : "";
  const edge = x + end;
  table.style.setProperty(
    "--column-window",
    `polygon(0 0, ${gap} ${edge}px 0, ${edge}px 100%, 0 100%)`,
  );
}
/** Native scrolling plus explicit controls only when columns fall off screen.
 * Keep a separate position for each answer, table and expanded game list. */
export default function WideTable({
  children,
  owner,
  className,
  focusable = false,
  label,
}: {
  children: ReactNode;
  owner: object;
  className?: string;
  focusable?: boolean;
  label: string;
}) {
  const [left, move] = usePresentation(owner, "horizontal " + label, 0);
  const start = useRef(left);
  const [limit, measure] = useState(0);
  const viewport = useRef<HTMLDivElement>(null);
  const [hint, show] = useState<{
    label: string;
    top: number;
    above: boolean;
  }>();
  function explain(root: HTMLDivElement, target: EventTarget) {
    if (!(target instanceof Element) || target.closest(".wideTable") !== root)
      return;
    const heading = target.closest("thead th button[aria-description]");
    const text = heading?.getAttribute("aria-description");
    if (heading && text) {
      const cell = heading.getBoundingClientRect();
      const above = cell.top > 155;
      show({
        label: text,
        above,
        top:
          (above ? cell.top - 3 : cell.bottom + 3) -
          root.getBoundingClientRect().top,
      });
    } else show(undefined);
  }

  useLayoutEffect(() => {
    const node = viewport.current!;
    node.scrollLeft = start.current;
    const update = () => {
      measure(Math.max(0, node.scrollWidth - node.clientWidth));
      edges(node);
    };
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    return () => observer.disconnect();
  }, []);
  function advance(direction: number) {
    const node = viewport.current!;
    const { next, previous } = viewportColumns(node);
    const delta = direction > 0 ? next : previous;
    node.scrollBy({
      left: delta,
      behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
        ? "instant"
        : "smooth",
    });
  }
  function reveal(target: EventTarget) {
    const node = viewport.current!;
    if (
      !(target instanceof Element) ||
      node.scrollWidth <= node.clientWidth + 1 ||
      target.closest("[role=region]") !== node ||
      target.closest('tr[data-game][aria-selected="true"]')
    )
      return;
    const cell = target.closest("td,th");
    if (!cell || getComputedStyle(cell).position === "sticky") return;
    const { bounds, pin, width } = viewportColumns(node);
    const { left, right } = bounds(cell);
    if (right - left > width - pin) return;
    if (left < pin) node.scrollLeft += left - pin;
    else if (right > width) node.scrollLeft += right - width;
  }
  return (
    <div
      className="wideTable"
      onFocus={(e) => explain(e.currentTarget, e.target)}
      onClickCapture={(e) => explain(e.currentTarget, e.target)}
      onBlur={() => show(undefined)}
      onKeyDown={(e) => {
        if (e.key === "Escape") show(undefined);
      }}
    >
      {hint && (
        <div
          aria-hidden="true"
          className="columnTip"
          style={{
            top: hint.top,
            transform: hint.above ? "translateY(-100%)" : undefined,
          }}
        >
          {hint.label}
        </div>
      )}
      {limit > 1 && (
        <div className="columnControls">
          <button
            type="button"
            disabled={left <= 1}
            onClick={() => advance(-1)}
            aria-label={"Previous columns in " + label}
          >
            <Icon name="back" size={16} />
          </button>
          <small>Scroll for more columns</small>
          <button
            type="button"
            disabled={left >= limit - 1}
            onClick={() => advance(1)}
            aria-label={"Next columns in " + label}
          >
            <Icon name="back" size={16} />
          </button>
        </div>
      )}
      <div
        ref={viewport}
        className={className || "pan"}
        role="region"
        aria-label={label}
        tabIndex={focusable || limit > 1 ? 0 : undefined}
        onFocus={(e) => reveal(e.target)}
        onScroll={(e) => {
          edges(e.currentTarget);
          move(e.currentTarget.scrollLeft);
        }}
      >
        {children}
      </div>
    </div>
  );
}
