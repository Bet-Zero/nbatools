import "./evidence.css";
import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import usePresentation from "../../hooks/usePresentation";
import Icon from "./Icon";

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
    const heading = target.closest("th button[aria-description]");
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
    const update = () =>
      measure(Math.max(0, node.scrollWidth - node.clientWidth));
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    return () => observer.disconnect();
  }, []);
  function advance(direction: number) {
    const node = viewport.current!;
    const name = node.querySelector("table>tbody>tr>th");
    const frozen =
      name && getComputedStyle(name).position === "sticky"
        ? name.getBoundingClientRect().width
        : 0;
    node.scrollLeft += direction * Math.max(46, node.clientWidth - frozen - 44);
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
        onScroll={(e) => move(e.currentTarget.scrollLeft)}
      >
        {children}
      </div>
    </div>
  );
}
