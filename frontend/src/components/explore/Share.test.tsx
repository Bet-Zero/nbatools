import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { runSearch } from "../../api/client";
import * as budget from "../../api/collectionBudget";
import { ApiRequestError } from "../../api/requestError";
import type { GameResult } from "../../api/search";
import { newRequest } from "../../lib/search";
import Share from "./Share";
import Inline from "./Inline";
import { useCollection } from "./collection";
import { snapshot } from "./snapshot";

vi.mock("../../api/client", () => ({ runSearch: vi.fn() }));
vi.mock("./snapshot", () => ({
  snapshot: vi.fn(async () => new File([], "result.png")),
}));

function page(offset = 0, more = true): GameResult {
  const sample = {
    start_date: null,
    end_date: null,
    players: 1,
    performances: 7,
    total: null,
    average: null,
    numerator: 5,
    denominator: 6,
  };
  const population = {
    ...sample,
    players: 3,
    performances: 21,
    numerator: 15,
    denominator: 18,
  };
  return {
    request: {
      ...newRequest(),
      rank: "desc",
      metric: "fg_pct",
      calculation: "rate",
      season: "2025-26",
    },
    offset,
    has_more: more,
    cutoff: "2026-04-12",
    generation: "test-version",
    drill: null,
    page_size: 25,
    group_count: 3,
    matched: population,
    qualified: population,
    notes: [],
    complete: true,
    unit: "FG%",
    rows: Array.from({ length: more ? 1 : 3 - offset }, (_, i) => ({
      rank: offset + i + 1,
      player_name: "Player " + (i + offset),
      sample,
      player_id: i + offset + 1,
      game_ids: [],
      venue: null,
      tied: 3,
      value: 5 / 6,
    })),
  };
}
function Sharing({ result }: { result: GameResult }) {
  const collection = useCollection(result, 0);
  const { data } = collection;
  return (
    <article className="answerCard">
      <div className="hero">Player 0 · 83.33% · 5 of 6 attempts</div>
      <Share
        data={data}
        result={result}
        collection={data.has_more ? collection : undefined}
        wording="FG% leaders"
        selfContainedCard
        label="Ranking"
        close={() => {}}
        grid={{
          columns: [{ name: "Player", fixed: true }],
          rows: data.rows.map((r) => [r.player_name!]),
        }}
      />
    </article>
  );
}
const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const run = vi.mocked(runSearch);

it("shares the card without paging, then gathers a complete table once with pinned generation and qualifications", async () => {
  run.mockReset().mockResolvedValueOnce(page(1, false));
  const result = page();
  const view = render(<Sharing result={result} />);
  expect(await screen.findByAltText("Card preview 1")).toBeVisible();
  expect(run).not.toHaveBeenCalled();
  expect(screen.queryByLabelText("Save JSON")).toBeNull();
  press("Table");
  press("Both");
  await screen.findByAltText("Both preview 1");
  expect(run).toHaveBeenCalledTimes(1);
  expect(run.mock.calls[0][0]).toMatchObject({
    generation: result.generation,
    offset: 1,
    page_size: 50,
  });
  expect(screen.getByText("Ranking · All 3 rows")).toBeInTheDocument();
  press("Table");
  await screen.findByAltText("Table preview 1");
  const [, grid, , context] = vi.mocked(snapshot).mock.calls.at(-1)!;
  expect(grid.rows).toEqual([["Player 0"], ["Player 1"], ["Player 2"]]);
  expect(context).toContain("No minimum attempts for FG%");
  view.unmount();
  render(<Sharing result={result} />);
  await screen.findByAltText("Both preview 1");
  expect(run).toHaveBeenCalledTimes(1);
});

it("stops a table read on Card, retains the last verified page and never downloads a mix of generations", async () => {
  let finish!: (data: GameResult) => void;
  const delayed = new Promise<GameResult>((resolve) => {
    finish = resolve;
  });
  run
    .mockReset()
    .mockResolvedValueOnce(page(1))
    .mockReturnValueOnce(delayed)
    .mockResolvedValueOnce({ ...page(2, false), generation: "changed" });
  render(<Sharing result={page()} />);
  press("Both");
  await waitFor(() => expect(run).toHaveBeenCalledTimes(2));
  expect(screen.queryByLabelText("Save CSV")).toBeNull();
  press("Card");
  expect(run.mock.calls[1][1].aborted).toBe(true);
  await act(async () => finish(page(2, false)));
  await screen.findByAltText("Card preview 1");
  press("Table");
  expect(await screen.findByRole("alert")).toHaveTextContent("Data changed");
  expect(
    run.mock.calls.map(([input]) => "offset" in input && input.offset),
  ).toEqual([1, 2, 2]);
  expect(screen.queryByLabelText("Save CSV")).toBeNull();
  expect(screen.queryByLabelText("Save JSON")).toBeNull();
  expect(screen.queryByText("Resume")).toBeNull();
});

it("pauses before the next bulk read, then resumes once at the first missing row on demand", async () => {
  vi.useFakeTimers();
  const gate = vi
    .spyOn(budget, "checkContinuation")
    .mockImplementationOnce(() => {})
    .mockImplementationOnce(() => {
      throw new ApiRequestError(
        "Paused for the search limit.",
        "rate_limited",
        undefined,
        undefined,
        3,
      );
    });
  try {
    run
      .mockReset()
      .mockResolvedValueOnce(page(1))
      .mockResolvedValueOnce(page(2, false));
    render(<Sharing result={page()} />);
    press("Table");
    const tick = (ms: number) =>
      act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });
    await tick(50);
    await tick(50);
    expect(
      screen.getByText("2 of 3 rows · Paused for the search limit."),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Resume in 3s" })).toBeDisabled();
    expect(screen.queryByLabelText("Save JSON")).toBeNull();
    expect(screen.queryByLabelText("Save CSV")).toBeNull();
    await tick(4100);
    expect(run).toHaveBeenCalledOnce();
    press("Resume");
    await tick(50);
    await tick(150);
    expect(screen.getByAltText("Table preview 1")).toBeVisible();
    expect(
      run.mock.calls.map(([input]) => "offset" in input && input.offset),
    ).toEqual([1, 2]);
    expect(screen.getByText("Ranking · All 3 rows")).toBeInTheDocument();
  } finally {
    gate.mockRestore();
    vi.useRealTimers();
  }
});

it("shares the split plan, keeping optional context selectable without another statistical read", async () => {
  const row = {
    ...page().rows[0],
    rank: null,
    line: { pts: 8, ast: 3, reb: 4 },
    value: 8,
  };
  const request = {
    ...newRequest(),
    rank: null,
    player_ids: [1],
    steps: [{ player_id: 2, state: "without" as const }, { wl: "W" as const }],
  };
  const r = {
    ...page(0, false),
    request,
    group_count: 1,
    rows: [row],
    unit: "PPG",
    notes: ["Shared caveat.", "Only the requested sample."],
    identities: { players: [{ id: 2, name: "Sky Blue" }], teams: [] },
  };
  const result = {
    ...r,
    counterpart: {
      ...r,
      request: {
        ...request,
        steps: [{ player_id: 2, state: "with" as const }, { wl: "W" as const }],
      },
      rows: [{ ...row, value: 15 }],
      notes: ["Shared caveat.", "No free throw attempts in this sample."],
    },
  };
  run.mockClear();
  const { container } = render(
    <Inline
      result={result}
      refresh={vi.fn()}
      wording="Scoring"
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      ask={vi.fn()}
      bookmarked={false}
      steps={[]}
    />,
  );
  expect(container.querySelector(".answerCard")).not.toHaveTextContent("15.0");
  expect(
    container.querySelectorAll(".splitTable button[aria-expanded=false]"),
  ).toHaveLength(2);
  expect(
    container.querySelector(".splitTable [data-context]"),
  ).toHaveTextContent("With Blue Context");
  press("Share");
  await screen.findByAltText("Both preview 1");
  const last = () => vi.mocked(snapshot).mock.calls.at(-1)!;
  expect(last()[1].rows.map((r) => r[0])).toEqual([
    "Without Blue",
    "With Blue (context)",
  ]);
  expect(last()[3]).toContain(
    "With Blue (context) · No free throw attempts in this sample.",
  );
  fireEvent.click(screen.getByRole("checkbox", { name: /as context/ }));
  await waitFor(() => expect(last()[1].rows).toHaveLength(1));
  expect(last()[1].rows[0][0]).toBe("Without Blue");
  expect(last()[3].join(" ")).not.toContain("No free throw attempts");
  expect(screen.getByText("Selected CSV")).toBeInTheDocument();
  press("Table");
  await screen.findByAltText("Table preview 1");
  expect(last()[3].join(" ")).toContain("without Sky Blue");
  expect(last()[1].rows).toHaveLength(1);
  press("Card");
  await screen.findByAltText("Card preview 1");
  expect(last()[3].join(" ")).not.toContain("No free throw attempts");
  press("Both");
  await screen.findByAltText("Both preview 1");
  expect(last()[1].rows).toHaveLength(1);
  fireEvent.click(screen.getByRole("checkbox", { name: /as context/ }));
  await waitFor(() => expect(last()[1].rows).toHaveLength(2));
  press("Table");
  fireEvent.change(screen.getByLabelText("From"), { target: { value: "2" } });
  await waitFor(() => expect(last()[1].rows).toHaveLength(1));
  expect(last()[1].rows[0][0]).toBe("With Blue (context)");
  expect(last()[3].join(" ")).toContain("Context for ");
  expect(last()[3]).toContain("Shared caveat.");
  expect(last()[3]).not.toContain("Only the requested sample.");
  expect(screen.getByRole("checkbox", { name: /as context/ })).toBeChecked();
  expect(run).not.toHaveBeenCalled();
});

it("labels a complete single row without implying a range or a subset", async () => {
  const result = page(0, false);
  result.group_count = 1;
  result.rows = [{ ...result.rows[0], tied: 1 }];
  render(<Sharing result={result} />);
  press("Table");
  expect(await screen.findByAltText("Table preview 1")).toBeVisible();
  expect(screen.getByText("Ranking · 1 row")).toBeInTheDocument();
});
