import { createContext, useEffect, useState } from "react";
import { getTeamColors } from "../lib/identity";
export const themes = ["Black", "Graphite", "Blue", "Light", "System"];
export const cards = ["Classic", "Context", "Comparison", "Minimal"];
export const pageSizes = [10, 25, 50, 100];
export const defaults = {
  theme: "Black",
  adaptive: {
    Black: true,
    Graphite: true,
    Blue: false,
    Light: true,
    System: true,
  } as Record<string, boolean>,
  card: "Classic",
  density: "Compact",
  art: "Team logos",
  size: 25,
  home: "Examples",
  follow: true,
  history: true,
  mine: ["pts", "reb", "ast"],
};
const key = "nbatools_preferences_v1";
type Preferences = typeof defaults;
function read() {
  const value = JSON.parse(localStorage.getItem(key) || "{}");
  const prefs = structuredClone(defaults);
  for (const [name, values] of Object.entries({
    theme: themes,
    card: cards,
    density: ["Compact", "Roomy"],
    art: ["Team logos", "Headshots"],
    home: ["Examples", "Recent", "Nothing"],
  })) {
    if (values.includes(value[name]))
      Object.assign(prefs, { [name]: value[name] });
  }
  if (pageSizes.includes(value.size)) prefs.size = value.size;
  for (const k of ["follow", "history"] as const)
    if (typeof value[k] === "boolean") prefs[k] = value[k];
  for (const k of themes)
    if (typeof value.adaptive?.[k] === "boolean")
      prefs.adaptive[k] = value.adaptive[k];
  if (
    Array.isArray(value.mine) &&
    value.mine.length <= 24 &&
    value.mine.every(
      (k: unknown) => typeof k === "string" && /^[a-z0-9_]{1,16}$/.test(k),
    )
  )
    prefs.mine = Array.from(new Set<string>(value.mine));
  return prefs;
}
export function usePreferences() {
  const [state, set] = useState(() => {
    try {
      return { prefs: read(), blocked: false };
    } catch {
      return { prefs: defaults, blocked: true };
    }
  });
  const { prefs, blocked } = state;
  function update(changes: Partial<Preferences>) {
    const next = { ...prefs, ...changes };
    try {
      localStorage.setItem(key, JSON.stringify(next));
      set({ prefs: next, blocked: false });
    } catch {
      set({ prefs: next, blocked: true });
    }
  }
  const [systemLight, light] = useState(
    () =>
      window.matchMedia?.("(prefers-color-scheme: light)")?.matches ?? false,
  );
  useEffect(() => {
    const media = window.matchMedia?.("(prefers-color-scheme: light)");
    function change() {
      light(!!media?.matches);
    }
    media?.addEventListener?.("change", change);
    return () => media?.removeEventListener?.("change", change);
  }, []);
  const theme =
    prefs.theme === "System" ? (systemLight ? "Light" : "Black") : prefs.theme;
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.density = prefs.density;
  }, [theme, prefs.density]);
  function accent(team?: string, secondary = false) {
    if (!prefs.adaptive[prefs.theme]) return "var(--text-primary)";
    const color = getTeamColors(team)?.[secondary ? "secondary" : "primary"];
    if (!color || (team === "PHI" && !secondary)) return "var(--accent)";
    return (
      "color-mix(in srgb, " +
      color +
      " 42%, " +
      (theme === "Light" ? "#080808" : "white") +
      ")"
    );
  }
  return { prefs, update, blocked, accent };
}
export const Settings = createContext<ReturnType<typeof usePreferences>>({
  prefs: defaults,
  update: () => {},
  blocked: false,
  accent: () => "var(--accent)",
});
