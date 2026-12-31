// Prevent a line break between an amount and its basketball unit. At extreme
// zoom overflow-wrap still lets words break instead of clipping the answer.
export function keepUnits(text: string) {
  return text
    .replace(
      /(\d\+?) (?=(?:confirmed |verified )?(?:[QH][1-4] |OT |home |road |regular-season |playoff |total |free throw |three-point |field goal |bench )?(?:appearances?|games?|seasons?|teams?|possessions?|wins?|players?|loss(?:es)?|assists?|points?|minutes?|rebounds?|steals?|blocks?|turnovers?|attempts?|shots?|threes?|[A-Z]{2,5})\b)/g,
      "$1\u00a0",
    )
    .replace(
      /\b(exactly|at least|at most|more than|less than|[Uu]p to|[Tt]op|[Bb]ottom|Lowest|Minimum) (?=\d)/g,
      (threshold) => threshold.replaceAll(" ", "\u00a0"),
    )
    .replace(
      /\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (?:\d{4}|\d{1,2}(?:, \d{4})?)\b/g,
      (date) => date.replaceAll(" ", "\u00a0"),
    )
    .replace(/\bper (?=\d+\u00a0minutes?\b)/g, "per\u00a0")
    .replace(/\bNBA ID (\d+)/g, "NBA\u00a0ID\u00a0$1")
    .replace(/\b(3PM\/3PA|FGM\/FGA|FTM\/FTA) (?=[\d,]+\/)/g, "$1\u00a0")
    .replace(/(\d) of (\d)/g, "$1\u00a0of\u00a0$2")
    .replace(/([≥≤<>]) (?=\d)/g, "$1\u00a0");
}

// A bounded inline block keeps a short phrase together. If the whole
// threshold is wider than the card, allow a break before its number
// without splitting the unit. Seasons and records also stay together.
// Preserve the actual characters for assistive technology, copy and Share.
export function cardText(value: string) {
  const label = keepUnits(value);
  const parts = label.split(
    /(\(?\b\d[\d,]*\u00a0of\u00a0\d[\d,]*\u00a0[A-Za-z]\S*|\b(?!per\b)(?:[A-Za-z]+\u00a0)+\d[\d,+.]*\u00a0[A-Za-z]\S*|\b(?:triple|double)-doubles?\b|\b(?:first|second|third|fourth)-(?:quarter|half)\b|\b\d[\d,]*(?:\.\d+)?%?–\d[\d,]*(?:\.\d+)?\b%?)/,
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
