import { useContext, useState } from "react";
import {
  Settings,
  defaults,
  themes,
  cards,
  pageSizes,
} from "../../hooks/preferences";
export default function Preferences() {
  const { prefs: p, update } = useContext(Settings);
  const [reset, confirm] = useState(false);
  function select(
    label: string,
    k: "theme" | "card" | "density" | "art" | "home" | "size",
    values: (number | string)[],
  ) {
    return (
      <label>
        {label}
        <select
          value={p[k]}
          onChange={(e) =>
            update({
              [k]: k === "size" ? Number(e.target.value) : e.target.value,
            })
          }
        >
          {values.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <div className="explore">
      <section className="subpanel preferences">
        <h3>Appearance</h3>
        {select("Theme", "theme", themes)}
        <label>
          Team colors on {p.theme}
          <input
            type="checkbox"
            checked={p.adaptive[p.theme]}
            onChange={(e) =>
              update({
                adaptive: { ...p.adaptive, [p.theme]: e.target.checked },
              })
            }
          />
        </label>
        {select("Default card", "card", cards)}
        <h3>Results</h3>
        {select("Spacing", "density", ["Compact", "Roomy"])}
        {select("Leaderboard", "art", ["Team logos", "Headshots"])}
        {select("Rows per page", "size", pageSizes)}
        <h3>Search</h3>
        {select("Home", "home", ["Examples", "Recent", "Nothing"])}
        <label>
          Suggest follow-ups
          <input
            type="checkbox"
            checked={p.follow}
            onChange={(e) => update({ follow: e.target.checked })}
          />
        </label>
        <label>
          Keep recent searches
          <input
            type="checkbox"
            checked={p.history}
            onChange={(e) => update({ history: e.target.checked })}
          />
        </label>
        <button
          onClick={() => {
            if (reset) update(defaults);
            confirm(!reset);
          }}
        >
          {reset ? "Confirm reset preferences only" : "Reset preferences"}
        </button>
        {reset && <button onClick={() => confirm(false)}>Cancel</button>}
      </section>
    </div>
  );
}
