import { useState } from "react";
import type { Identity } from "../../api/search";
import { normalize } from "../builder/inputs";
import Icon from "./Icon";
import Art from "./Art";

export default function EntityPicker({
  label,
  selected,
  options,
  onPick,
  retry,
  omit,
  season,
  team = false,
  compact = false,
}: {
  label: string;
  selected?: Identity;
  options?: Identity[] | null;
  onPick: (item: Identity) => void;
  retry: () => void;
  omit?: number;
  season?: string;
  team?: boolean;
  compact?: boolean;
}) {
  const [text, type] = useState("");
  const query = normalize(text).replace(/[.’']/g, "");
  const matches = options
    ?.filter(
      (p) =>
        p.id !== omit &&
        (normalize(p.name).replace(/[.’']/g, "").includes(query) ||
          p.abbr?.toLowerCase().startsWith(query)),
    )
    .slice(0, 8);
  return (
    <div className="entityPicker">
      <label>
        {!compact && label}
        <input
          aria-label={label}
          type="search"
          ref={(el) =>
            el?.setCustomValidity(
              text ? "Choose a name from the list or clear this field." : "",
            )
          }
          onInvalid={(e) => {
            const details = e.currentTarget.closest("details");
            if (details) details.open = true;
          }}
          autoComplete="off"
          placeholder={
            selected?.name || (team ? "Find a team" : "Find a player")
          }
          value={text}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.preventDefault();
              if (query && matches?.length === 1) {
                onPick(matches[0]);
                type("");
              }
            }
          }}
        />
      </label>
      {options === null ? (
        <button type="button" className="textAction" onClick={retry}>
          Retry name lookup
        </button>
      ) : !matches ? (
        <small role="status">Finding names…</small>
      ) : !matches.length ? (
        <small role="status">No matches for this season.</small>
      ) : (
        ((!selected && !compact) || text) && (
          <div
            className="personOptions"
            role="group"
            aria-label={label + " suggestions"}
          >
            {matches.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  type("");
                  onPick(p);
                }}
              >
                <Art
                  season={season}
                  teamId={p.abbr ? p.id : undefined}
                  person={p.abbr ? undefined : p.id}
                  kind={p.abbr ? "mark" : "thumbnail"}
                  team={
                    p.abbr ?? (p.clubs?.length === 1 ? p.clubs[0] : undefined)
                  }
                  label={
                    p.abbr ||
                    p.name
                      .split(" ")
                      .slice(0, 2)
                      .map((w) => w[0])
                      .join("")
                  }
                />
                <strong>{p.name}</strong>
                <small>{p.clubs?.join(" / ")}</small>
                <Icon name="fill" size={15} />
              </button>
            ))}
          </div>
        )
      )}
    </div>
  );
}
