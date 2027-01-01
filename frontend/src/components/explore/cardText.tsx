import { createContext } from "react";
import type { besideCutoff } from "../../lib/studyGames";

export const FooterSeason =
  createContext<ReturnType<typeof besideCutoff>>(undefined);

// Prevent a line break between an amount and its basketball unit. At extreme
// zoom overflow-wrap still lets words break instead of clipping the answer.
export function keepUnits(text: string) {
  return text
    .replace(/(\d%) win rate\b/g, "$1\u00a0win\u00a0rate")
    .replace(/(\d) (?=W–L\b)/g, "$1\u00a0")
    .replace(/(\d%) (?=(?:e?FG|3P|FT|TS|Win)%)/g, "$1\u00a0")
    .replace(
      /(\d\+?) (?=(?:confirmed |verified )?(?:[QH][1-4] |OT |home |road |regular-season |playoff |total |free throw |three-point |field goal |bench )?(?:appearances?|games?|seasons?|teams?|opponents?|matchups?|months?|performances?|possessions?|wins?|players?|loss(?:es)?|assists?|points?|minutes?|rebounds?|steals?|blocks?|turnovers?|attempts?|shots?|threes?|[A-Z]{2,5})\b)/g,
      "$1\u00a0",
    )
    .replace(
      /\b([Ee]xactly|at least|at most|more than|less than|[Uu]p to|[Tt]op|[Bb]ottom|Lowest|Minimum) (?=\d)/g,
      (threshold) => threshold.replaceAll(" ", "\u00a0"),
    )
    .replace(
      /\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (?:\d{4}|\d{1,2}(?:, \d{4})?)\b/g,
      (date) => date.replaceAll(" ", "\u00a0"),
    )
    .replace(/\bper (?=\d+\u00a0minutes?\b)/g, "per\u00a0")
    .replace(/\bvs (?=[A-Z]{2,3}\b)/g, "vs\u00a0")
    .replace(/\bNBA ID (\d+)/g, "NBA\u00a0ID\u00a0$1")
    .replace(/\b(3PM\/3PA|FGM\/FGA|FTM\/FTA) (?=[\d,]+\/)/g, "$1\u00a0")
    .replace(/(\d) of (\d)/g, "$1\u00a0of\u00a0$2")
    .replace(/Percentile (?=\d)/g, "Percentile\u00a0")
    .replace(/No minimum/g, "No\u00a0minimum")
    .replace(/([≥≤<>]) (?=\d)/g, "$1\u00a0");
}

// A bounded inline block keeps a short phrase together. If the whole
// threshold is wider than the card, allow a break before its number
// without splitting the unit. Seasons and records also stay together.
// Preserve the actual characters for assistive technology, copy and Share.
export function cardText(value: string) {
  // Only season spans can carry a repeated coverage boundary.
  return /\d{4}–\d{2}.*\d{4}–\d{2}/.test(value) ? (
    <FooterSeason.Consumer>
      {(format) => groupedText(format ? format(value) : value)}
    </FooterSeason.Consumer>
  ) : (
    groupedText(value)
  );
}

function groupedText(value: string) {
  const label = keepUnits(value);
  const parts = label.split(
    /(\b[CFG]-[CFG]\b|\(?\b\d[\d,]*\u00a0of\u00a0\d[\d,]*\u00a0[A-Za-z]\S*|\b(?!per\b)(?:[A-Za-z]+\u00a0)+\d[\d,+.]*\u00a0[A-Za-z]\S*|\b\d+-(?:game|day|team game|qualifying game)\b|\b(?:triple|double)-doubles?\b|\b(?:first|second|third|fourth)-(?:quarter|half)\b|\(?\b\d[\d,]*(?:\.\d+)?%?–\d[\d,]*(?:\.\d+)?\b%?(?:\u00a0(?:W–L|losses|games|wins|win\u00a0rate))?)/,
  );
  return parts.length === 1
    ? label
    : parts.map((part, i) =>
        i % 2 === 1 ? (
          <span key={i} style={{ display: "inline-block", maxWidth: "100%" }}>
            {part.includes("\u00a0of\u00a0")
              ? part.replace(/\u00a0(?=[A-Za-z]\S*$)/, " ")
              : part.replace(/\u00a0(?=\d)/, " ")}
          </span>
        ) : (
          part
        ),
      );
}
