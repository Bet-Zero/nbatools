import { getTeamColors } from "./identity";

function rgb(hex: string) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}

function luminance(color: number[]) {
  return color.reduce((sum, value, i) => {
    const s = value / 255;
    const linear = s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    return sum + linear * [0.2126, 0.7152, 0.0722][i];
  }, 0);
}

const colors = new Map<string, string>();

/** Reserve contrast for the tint behind small type as well as the plain card.
 * Use the same opaque sRGB color in screenshots and in the live table. */
export function teamTone(
  team: string | undefined,
  theme: string,
  secondary = false,
) {
  const base = getTeamColors(team)?.[secondary ? "secondary" : "primary"];
  if (!base || (team === "PHI" && !secondary)) return "var(--accent)";
  const bg =
    theme === "Light"
      ? "#ffffff"
      : theme === "Blue"
        ? "#132037"
        : theme === "Graphite"
          ? "#1f2022"
          : "#191919";
  const id = base + bg;
  const cached = colors.get(id);
  if (cached) return cached;
  const card = rgb(bg);
  const color = rgb(base);
  const target = theme === "Light" ? 0 : 255;
  for (let step = 0; step <= 20; step++) {
    const ink = color.map((v) => Math.round(v + ((target - v) * step) / 20));
    const tint = ink.map((v, i) => Math.round(0.24 * v + 0.76 * card[i]));
    const text = luminance(ink) + 0.05;
    const surface = luminance(tint) + 0.05;
    if (Math.max(text / surface, surface / text) >= 4.8) {
      const hex =
        "#" + ink.map((c) => c.toString(16).padStart(2, "0")).join("");
      colors.set(id, hex);
      return hex;
    }
  }
  return "var(--text-primary)";
}
