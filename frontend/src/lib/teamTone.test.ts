import { it, expect } from "vitest";
import { teamTone } from "./teamTone";
import teams from "../styles/team-colors.json";

const components = (hex: string) =>
  hex
    .slice(1)
    .match(/../g)!
    .map((v) => parseInt(v, 16));
function light(rgb: number[]) {
  const [r, g, b] = rgb.map((v) =>
    v <= 10 ? v / 3294.6 : Math.pow((v / 255 + 0.055) / 1.055, 2.4),
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
it.each([
  ["Black", "#191919", "#060606"],
  ["Graphite", "#1f2022", "#131415"],
  ["Blue", "#132037", "#0a1221"],
  ["Light", "#ffffff", "#f2f3f5"],
])("meets AA against both card and table colors on %s", (theme, card, page) => {
  for (const team of Object.keys(teams)) {
    for (const secondary of [false, true]) {
      const tone = teamTone(team, theme, secondary);
      const ink = components(
        tone === "var(--accent)"
          ? theme === "Light"
            ? "#0755AE"
            : "#83baff"
          : tone,
      );
      for (const [color, tint] of [
        [card, 0.2],
        [card, 0],
        [page, 0.14],
        [page, 0],
      ] as const) {
        const surface = components(color).map((c, i) =>
          Math.round(c * (1 - tint) + tint * ink[i]),
        );
        const [lo, hi] = [light(ink), light(surface)].sort((a, b) => a - b);
        expect(
          (hi + 0.05) / (lo + 0.05),
          team + " " + tone + " on " + color,
        ).toBeGreaterThanOrEqual(4.5);
      }
    }
  }
  expect(teamTone("LAL", theme)).not.toBe(teamTone("LAL", theme, true));
  expect(teamTone("SEA", theme)).toBe("var(--accent)");
  expect(teamTone("SEA · OKC", theme)).toBe("var(--accent)");
});
