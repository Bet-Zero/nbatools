import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import type { GameResult, GameRequest } from "../../api/search";
import { newRequest } from "../../lib/search";
import { splitColumns } from "./boardColumns";
import { splitInfo, withMeasures, competition } from "./split";
import SplitHeadline from "./SplitHeadline";
import { copyCard } from "./snapshot";

const q: GameRequest = {
  ...newRequest(),
  season: "2025-26",
  rank: null,
  player_ids: [1],
  steps: [{ player_id: 2, state: "without" }, { wl: "W" }],
};
function show(
  card: string,
  values = [18, 15],
  request = q,
  delta: number | null = values[0] - values[1],
) {
  const rows = values.map((value, i) => ({
    value,
    values: { avg_pts: value, total_ast: i ? 25 : 4 },
    player_id: 1,
    player_name: "Lee Chase",
    sample: { performances: i ? 5 : 1 },
  }));
  const result = {
    request,
    rows: rows.slice(0, 1),
    identities: { players: [{ id: 2, name: "Jay Blue" }] },
    counterpart: {
      request: {
        ...request,
        steps: [{ player_id: 2, state: "with" }, { wl: "W" }],
      },
      rows: rows.slice(1),
    },
    differences:
      delta == null ? {} : { primary: delta, avg_pts: delta, total_ast: -21 },
  } as unknown as GameResult;
  const { requested } = splitColumns(result, "Compact", []);
  const { container } = render(
    <article>
      <SplitHeadline info={splitInfo(result)} columns={requested} card={card} />
      <footer>
        {competition(request)}
        <button>private</button>
      </footer>
    </article>,
  );
  return container.querySelector("article")!;
}
it("gives the requested side one complete standalone sentence in Classic", () => {
  const card = show("Classic");
  expect(card).toHaveTextContent(
    "Lee Chase averaged 18.0 PPG in 1 win without Jay Blue during the 2025–26 regular season.",
  );
  expect(card).not.toHaveTextContent("15.0");
});

it("attaches each Context count to the corresponding condition and gives the leading side", () => {
  const card = show("Context", [479 / 16, 671 / 22]);
  expect(card.querySelector(".hero")).toHaveTextContent(
    "Without Jay Blue29.9 PPG1 win",
  );
  expect(card.querySelector(".contextOther")).toHaveTextContent(
    "With Jay Blue5 wins30.5 PPG",
  );
  expect(card.querySelector(".differenceBand")).toHaveTextContent(
    "+0.6 PPG with Blue",
  );
  expect(card.querySelector("p")).toBeNull();
  const exported = copyCard(card);
  expect(exported).toHaveTextContent("With Jay Blue5 wins30.5 PPG");
  expect(exported).toHaveTextContent("+0.6 PPG with Blue");
  expect(exported).not.toHaveTextContent("private");
});

it("exports real labeled common-scale bars with opposite signs placed around the same zero", () => {
  const card = copyCard(
    show("Comparison", [-3, 9], { ...q, metric: "plus_minus" }),
  );
  const bars = card.querySelectorAll<HTMLElement>(".barTrack span");
  expect(
    [...bars].map((bar) => [bar.style.marginLeft, bar.style.width]),
  ).toEqual([
    ["0%", "25%"],
    ["25%", "75%"],
  ]);
  expect(card.querySelectorAll(".barTrack i")).toHaveLength(2);
  expect(card).toHaveTextContent("Without Blue · 1 win");
  expect(card).toHaveTextContent("With Blue · 5 wins");
  expect(card).toHaveTextContent("with Jay Blue than without him");
});

it("distinguishes ties, sub-display gaps, percentages and unknown differences", () => {
  expect(show("Comparison", [0, 0])).toHaveTextContent("same points per game");
  expect(show("Comparison", [18.01, 18])).toHaveTextContent(
    "less than 0.1 more points per game without Jay Blue",
  );
  expect(
    show("Context", [0.41, 0.45], {
      ...q,
      calculation: "rate",
      metric: "fg_pct",
    }),
  ).toHaveTextContent("+4.00 percentage points with Blue");
  expect(
    show("Comparison", [4, 3], q, null).querySelector(".compareExplanation"),
  ).toBeNull();
  expect(show("Context", [0]).querySelector(".differenceBand")).toBeNull();
});

it("keeps Minimal complete without a repeated Classic paragraph", () => {
  const card = show("Minimal");
  expect(card).toHaveTextContent("Lee Chase18.0 PPGWithout Blue · 1 win");
  expect(card).toHaveTextContent("2025–26 regular season");
  expect(card).not.toHaveTextContent("15.0");
  expect(card.querySelector("p")).toBeNull();
});

it("scales each requested measure independently and preserves its direction", () => {
  const card = show(
    "Comparison",
    [18, 9],
    withMeasures(q, ["avg_pts", "total_ast"]),
  );
  const values = card.querySelectorAll<HTMLElement>(".barTrack span");
  expect([...values].map((bar) => bar.style.width)).toEqual([
    "100%",
    "50%",
    "16%",
    "100%",
  ]);
  expect(card).toHaveTextContent("+9.0 PPG without Blue");
  expect(card).toHaveTextContent("+21 Total AST with Blue");
});
