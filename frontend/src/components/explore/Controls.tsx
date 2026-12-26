import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { currentSeasonYear, seasonName } from "../../lib/search";
import "./controls.css";

export function Sheet({
  title,
  close,
  action = "Cancel",
  confirm,
  children,
  className = "",
}: {
  title: string;
  close: () => void;
  action?: string;
  confirm?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const id = useId();
  const panel = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = panel.current!;
    const before = document.activeElement;
    if (dialog.showModal) dialog.showModal();
    else dialog.open = true;
    return () => {
      dialog.close?.();
      if (before instanceof HTMLElement && before.isConnected)
        before.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      ref={panel}
      aria-labelledby={id}
      className={"searchSheet " + className}
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        close();
      }}
      onClick={(event) => {
        if (event.target === panel.current) close();
      }}
    >
      <div className="sheetLayout">
        <div className="sheetHeading">
          <h2 id={id}>{title}</h2>
          <button type="button" onClick={close}>
            {action}
          </button>
          {confirm}
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function Segments<T extends string>({
  label,
  choices,
  value,
  onPick,
  hint,
  hideLabel,
  disabled = false,
}: {
  label: string;
  choices: readonly (readonly [T, string])[];
  value?: string;
  onPick: (next: T) => void;
  hint?: ReactNode;
  hideLabel?: boolean;
  disabled?: boolean;
}) {
  return (
    <div className="choiceField">
      {(!hideLabel || hint) && (
        <div className="choiceLabel">
          {!hideLabel && label}
          {hint}
        </div>
      )}
      <div className="segments" role="group" aria-label={label}>
        {choices.map(([id, name]) => (
          <button
            key={id}
            type="button"
            disabled={disabled}
            aria-pressed={value === id}
            onClick={() => onPick(id)}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}

export function SeasonChoice({
  value,
  initial,
  onPick,
  label = "Season",
}: {
  value: string;
  initial: string;
  onPick: (value: string) => void;
  label?: string;
}) {
  const latest = currentSeasonYear();
  const start = Number(initial.slice(0, 4));
  const options = Array.from({ length: latest - 1995 }, (_, i) =>
    seasonName(latest - i),
  );
  const pair = [seasonName(start > 1996 ? start - 1 : start + 1), initial];
  if (!pair.includes(value)) pair[0] = value;
  return (
    <Segments
      label={label}
      value={value}
      choices={pair.sort().map((s) => [s, s.replace("-", "–")])}
      onPick={onPick}
      hint={
        <label className="moreSeasons">
          All seasons
          <select
            aria-label={label}
            value={value}
            onChange={(e) => onPick(e.target.value)}
          >
            {[...new Set([...options, ...pair])].map((s) => (
              <option value={s} key={s}>
                {s.replace("-", "–")}
              </option>
            ))}
          </select>
        </label>
      }
    />
  );
}

export function Toggle({
  label,
  help,
  checked,
  onChange,
}: {
  label: string;
  help?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const hint = useId();
  return (
    <label className="settingToggle">
      <span>
        {label}
        {help && <small id={hint}>{help}</small>}
      </span>
      <input
        type="checkbox"
        role="switch"
        aria-label={label}
        aria-describedby={help ? hint : undefined}
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
    </label>
  );
}
