import { getTeamColors } from "../../lib/identity";

// An original, unnumbered warm-up singlet, never a reconstruction of a kit.
// Only initials and colors from the local palette can enter the SVG.
export function initials(name: string) {
  const parts = name
    .replace(/ (?:Jr\.?|Sr\.?|II|III|IV|V)$/i, "")
    .trim()
    .split(/\s+/);
  return [parts[0]?.[0], parts.length > 1 ? parts.at(-1)?.[0] : null]
    .join("")
    .toUpperCase()
    .replace(/[^\p{L}]/gu, "")
    .slice(0, 2);
}
export function uniform(
  team: string | undefined,
  letters: string,
  alternate = false,
) {
  const colors = getTeamColors(team);
  const base = colors?.primary ?? "#415674";
  const trim = colors?.secondary ?? "#92b7d3";
  const color = alternate ? trim : base;
  const accent = alternate ? base : trim;
  const text = letters.replace(/[^\p{L}]/gu, "").slice(0, 2);
  const light =
    [1, 3, 5].reduce(
      (y, i, j) =>
        y + parseInt(color.slice(i, i + 2), 16) * [0.299, 0.587, 0.114][j],
      0,
    ) > 158;
  const ink = light ? "#131820" : "#fff";
  const top =
    "M7 146L10 70Q27 60 21 15L47 5Q64 14 81 5L107 15Q101 60 118 70L121 146Z";
  const neck = "M47 5Q49 30 64 34Q79 30 81 5";
  const arms = "M21 11Q27 60 10 70L7 146M107 11Q101 60 118 70L121 146";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="384" height="438" viewBox="0 0 128 146">
  <defs>
   <linearGradient id="fabric" x2="1" y2=".12">
    <stop stop-opacity=".36"/><stop offset=".18" stop-opacity=".12"/><stop offset=".35" stop-color="white" stop-opacity=".1"/><stop offset=".5" stop-color="white" stop-opacity=".02"/><stop offset=".8" stop-opacity=".08"/><stop offset="1" stop-opacity=".46"/>
   </linearGradient>
   <linearGradient id="hem" x2="0" y2="1">
    <stop stop-color="white" stop-opacity=".12"/><stop offset=".65" stop-color="white" stop-opacity="0"/><stop offset="1" stop-opacity=".27"/>
   </linearGradient>
   <pattern id="pique" width="3" height="3" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r=".6" fill-opacity=".18"/></pattern>
   <clipPath id="cut"><path d="${top}"/></clipPath>
  </defs>
  <path d="${top}" fill="${color}"/>
  <g clip-path="url(#cut)">
   <path d="M44 3Q64 74 84 3Z" fill="#080f22" fill-opacity=".86"/>
   <path d="M46 5Q64 15 82 5" stroke="${accent}" fill="none" stroke-width="5"/>
   <path d="${arms}" stroke="${accent}" fill="none" stroke-width="15"/>
   <path d="${arms}" stroke="${ink}" fill="none" stroke-width="7"/>
   <path d="${neck}" stroke="${accent}" fill="none" stroke-width="8"/>
   <path d="${neck}" stroke="${ink}" fill="none" stroke-width="3"/>
   <path d="M30 15L23 146H31Z M100 17L102 147H110Z" fill="#081227" opacity=".13"/>
   <path d="M40 17L32 146H38Z M88 22L90 147H97Z" fill="white" opacity=".06"/>
   <path d="${top}" fill="url(#fabric)"/><path d="${top}" fill="url(#pique)"/>
   <path d="M39 67Q64 60 89 67M39 106Q64 113 89 106" fill="none" stroke="${ink}" stroke-width="1.4" opacity=".82"/>
   <text x="64" y="98" text-anchor="middle" font-family="Arial,sans-serif" font-weight="900" font-size="32" letter-spacing="-1.5" fill="${ink}">${text}</text>
   <path d="${top}" fill="url(#hem)"/>
  </g>
 </svg>`;
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
}
