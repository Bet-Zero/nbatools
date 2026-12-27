// Prevent a line break between an amount and its basketball unit. At extreme
// zoom overflow-wrap still lets words break instead of clipping the answer.
export function keepUnits(text: string) {
  return text
    .replace(
      /(\d\+?) (?=(?:confirmed )?(?:home |road |regular-season |playoff |total |free throw |three-point |field goal |bench )?(?:appearances?|games?|wins?|loss(?:es)?|assists?|points?|minutes?|rebounds?|steals?|blocks?|turnovers?|attempts?|shots?|threes?|[A-Z]{2,5})\b)/g,
      "$1\u00a0",
    )
    .replace(
      /(at least|at most|more than|less than|up to|Top|Minimum) (?=\d)/g,
      "$1\u00a0",
    )
    .replace(
      /\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}(?:, \d{4})?\b/g,
      (date) => date.replaceAll(" ", "\u00a0"),
    )
    .replace(/up to\u00a0(\d)/g, "up\u00a0to\u00a0$1")
    .replace(/(\d) of (\d)/g, "$1\u00a0of\u00a0$2")
    .replace(/([≥≤<>]) (?=\d)/g, "$1\u00a0");
}

// A season or record has an internal dash where browsers can wrap.
// Preserve the actual characters for assistive technology, copy and Share.
export function cardText(value: string) {
  const label = keepUnits(value);
  const parts = label.split(/(\b\d[\d,]*(?:\.\d+)?%?–\d[\d,]*(?:\.\d+)?\b%?)/);
  return parts.length === 1
    ? label
    : parts.map((part, i) =>
        i % 2 === 1 ? (
          <span key={i} style={{ display: "inline-block", maxWidth: "100%" }}>
            {part}
          </span>
        ) : (
          part
        ),
      );
}
