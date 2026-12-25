import { useContext, useState, type Ref } from "react";
import {
  Settings,
  defaults,
  themes,
  cards,
  pageSizes,
} from "../../hooks/preferences";
import type { GameResult } from "../../api/search";
import { Sheet, Segments, Toggle } from "./Controls";
import Icon from "./Icon";
import Art from "./Art";
import { name, requestedColumns } from "./boardColumns";
import { club } from "./leader";
import { rowArt } from "./artwork";
import { initials } from "./uniform";
import "./preferences.css";

const choices = (names: string[]) => names.map((k) => [k, k] as const);

function TableSample({ result }: { result?: GameResult }) {
  const { prefs: p, accent } = useContext(Settings);
  const row = result?.rows.find((r) => r.player_name && r.line);
  const team = row && club(row);
  const col = result && row ? requestedColumns(result)[0] : undefined;
  return (
    <div
      className="tableSample"
      data-spacing={p.density}
      aria-label="Row preview"
    >
      {row?.rank && <small>{row.rank}</small>}
      {row && result ? (
        <span style={{ color: accent(team) }}>
          <Art
            {...rowArt(row, result.request)}
            kind={p.art === "Headshots" ? "thumbnail" : "mark"}
            label={p.art === "Headshots" ? initials(name(row)) : team}
          />
        </span>
      ) : (
        <Icon name={p.art === "Headshots" ? "player" : "team"} size={17} />
      )}
      <span>{row ? name(row) : "Player name"}</span>
      <small>{row?.sample.performances} GP</small>
      <b>{row && col ? col.show(row) + " " + col.title : "PPG"}</b>
    </div>
  );
}
export default function Preferences({
  close,
  preview,
  recent,
  status,
}: {
  close: () => void;
  preview?: GameResult;
  recent?: string;
  status?: Ref<HTMLDivElement>;
}) {
  const { prefs: p, update, blocked } = useContext(Settings);
  const [tab, select] = useState("Appearance");
  const [reset, confirm] = useState(false);
  return (
    <Sheet
      title="Search preferences"
      close={close}
      action="Done"
      className="preferencesSheet"
    >
      <div className="prefTabs">
        <Segments
          label="Preference group"
          hideLabel
          choices={choices(["Appearance", "Results", "Search"])}
          value={tab}
          onPick={(k) => {
            confirm(false);
            select(k);
          }}
        />
      </div>
      <div className="sheetBody" key={tab}>
        {tab === "Appearance" && (
          <>
            <section>
              <h3>Theme</h3>
              <div className="themePalette" role="group" aria-label="Theme">
                {["Black", "Light", "Graphite", "Blue", "System"]
                  .filter((k) => themes.includes(k))
                  .map((k) => (
                    <button
                      key={k}
                      type="button"
                      data-look={k}
                      aria-label={k}
                      aria-pressed={p.theme === k}
                      onClick={() => update({ theme: k })}
                    >
                      {k === "System" ? (
                        <>
                          System <span>· Follow device</span>
                        </>
                      ) : (
                        <>
                          <i aria-hidden="true" />
                          {k}
                        </>
                      )}
                    </button>
                  ))}
              </div>
            </section>
            <section>
              <Toggle
                label="Use team colors"
                help="Each theme keeps its own setting."
                checked={p.adaptive[p.theme]}
                onChange={(checked) =>
                  update({ adaptive: { ...p.adaptive, [p.theme]: checked } })
                }
              />
            </section>
            <section>
              <Segments
                label="Default answer card"
                choices={choices(cards)}
                value={p.card}
                onPick={(card) => update({ card })}
              />
              <small>
                Applies to new answers. Change an individual card from its
                options.
              </small>
            </section>
          </>
        )}
        {tab === "Results" && (
          <>
            <section>
              <Segments
                label="Table spacing"
                choices={choices(["Compact", "Roomy"])}
                value={p.density}
                onPick={(density) => update({ density })}
              />
              <Segments
                label="Player rows"
                choices={choices(["Team logos", "Headshots"])}
                value={p.art}
                onPick={(art) => update({ art })}
              />
              <TableSample result={preview} />
            </section>
            <section>
              <Segments
                label="Rows per page"
                choices={choices(pageSizes.map(String))}
                value={String(p.size)}
                onPick={(v) => update({ size: Number(v) })}
              />
              <small>Rankings and ties always use the full result.</small>
            </section>
            <section>
              <div className="chartHint">
                <h3>Charts</h3>
                <span>Closed by default</span>
              </div>
              <small>Open a chart beneath a supported table.</small>
            </section>
          </>
        )}
        {tab === "Search" && (
          <>
            <section>
              <Segments
                label="Below the search bar"
                choices={choices(["Examples", "Recent", "Nothing"])}
                value={p.home}
                onPick={(home) => update({ home })}
              />
              <div className="homeSample" aria-hidden="true">
                <div>
                  <Icon name="search" size={14} /> Ask an NBA question{" "}
                  <Icon name="submit" size={16} />
                </div>
                {p.home === "Examples" && (
                  <>
                    <span>Maxey w/o Embiid</span>
                    <span>Scoring leaders</span>
                  </>
                )}
                {p.home === "Recent" && <p>{recent || "No recent searches"}</p>}
              </div>
            </section>
            <section>
              <Toggle
                label="Follow-up suggestions"
                help="Show shortcuts below an answer."
                checked={p.follow}
                onChange={(follow) => update({ follow })}
              />
              <Toggle
                label="Keep recent searches"
                help="Turning this off keeps existing history intact."
                checked={p.history}
                onChange={(history) => update({ history })}
              />
            </section>
            <section>
              <h3>New searches start fresh</h3>
              <small>
                Only follow-ups and edits carry over players, seasons and
                filters.
              </small>
            </section>
            {status && <div className="dataCheck" ref={status} />}
          </>
        )}
      </div>
      <div className="prefBottom">
        {reset ? (
          <>
            <button type="button" onClick={() => confirm(false)}>
              Cancel
            </button>
            <button
              type="button"
              onClick={() => {
                update(defaults);
                confirm(false);
              }}
            >
              Confirm reset preferences only
            </button>
          </>
        ) : (
          <>
            <small>
              {blocked ? "This session only" : "Auto-save · This browser"}
            </small>
            <button type="button" onClick={() => confirm(true)}>
              Restore defaults
            </button>
          </>
        )}
      </div>
    </Sheet>
  );
}
