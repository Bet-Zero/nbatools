import { readDefinition } from "../../lib/definitionText";
import * as exportFile from "../../lib/resultExport";
import { Coverage } from "../../hooks/coverage";
import { validNotes } from "../../api/notes";
import { openStandings } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { evidence } from "./evidence";
import { solo } from "../../test/answerSamples";
import Research from "./Research";
import type { StudyResult } from "../../api/study";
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

vi.mock("../../api/client", () => ({
  runSearch: vi.fn(),
  cachedIdentities: vi.fn(),
}));
vi.mock("./snapshot", () => ({
  snapshot: vi.fn(async () => new File([], "result.png")),
}));

it("keeps two displayed operands inseparable when they belong to one comparison record", async () => {
  const r = {
    ...page(0, false),
    request: { version: "2", stages: [] },
    view: "pair",
    group_count: 1,
    rows: [{}],
    stages: [],
    possible_entrants: [],
    columns: {},
  } as unknown as StudyResult;
  render(
    <article className="answerCard">
      <div className="hero">Rate change</div>
      <Share
        data={r}
        result={r}
        wording="Since last season"
        label="FT% comparison"
        selfContainedCard
        close={() => {}}
        grid={{
          comparison: true,
          columns: [{ name: "Season", fixed: true }, { name: "GP" }],
          rows: [
            ["2024–25", "45"],
            ["2023–24", "70"],
          ],
        }}
      />
    </article>,
  );
  expect(await screen.findByAltText("Both preview 1")).toBeVisible();
  fireEvent.click(screen.getByText("More export options"));
  expect(screen.getByText("FT% comparison · 2 samples")).toBeVisible();
  fireEvent.click(screen.getByText("Choose columns"));
  expect(screen.queryByLabelText("From")).toBeNull();
  expect(screen.getByLabelText("GP")).toBeChecked();
});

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

function savedResult() {
  const spy = vi.spyOn(exportFile, "download").mockImplementation(() => {});
  try {
    fireEvent.click(screen.getByLabelText("Save JSON"));
    const file = JSON.parse(spy.mock.calls.at(-1)![0]).result as GameResult;
    expect(validNotes(file.notes, file.note_info)).toBe(true);
    return file;
  } finally {
    spy.mockRestore();
  }
}

it("keeps an uncoded coverage caveat beside the original data note, outside its annotation", async () => {
  const r = page(0, false);
  r.notes = ["The minimum applies here."];
  r.note_info = [{ code: "existing_requirement" }];
  const status = {
    active_generation: r.generation,
    status: "failed",
    seasons: [
      {
        season: r.request.season,
        season_type: r.request.season_type,
        status: "failed",
      },
    ],
  } as import("../../api/types").FreshnessResponse;
  render(
    <Coverage.Provider value={status}>
      <Sharing result={r} />
    </Coverage.Provider>,
  );
  await screen.findByAltText("Both preview 1");
  const saved = savedResult();
  expect(saved.notes).toEqual([
    ...r.notes,
    "The latest update failed. Some games may be missing.",
  ]);
  expect(saved.note_info).toEqual([...r.note_info, null]);
  expect(r.notes).toHaveLength(1);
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
    note_info: [{ code: "unknown_both" }, { code: "unknown_first" }],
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
      note_info: [{ code: "unknown_both" }, { code: "context_warning" }],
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
  // With a structured search the caption is display copy. Editing and
  // copying must still round trip the actual request.
  fireEvent.click(container.querySelector("button.wording")!);
  expect(screen.getByRole("combobox")).toHaveValue("");
  press("Edit definition");
  expect(
    readDefinition((screen.getByRole("combobox") as HTMLTextAreaElement).value),
  ).toEqual(request);
  press("Cancel");
  expect(container.querySelector(".answerCard")).not.toHaveTextContent("15.0");
  expect(
    container.querySelectorAll(".splitTable button[aria-expanded=false]"),
  ).toHaveLength(2);
  expect(
    container.querySelector(".splitTable [data-context]"),
  ).toHaveTextContent("With Blue Comparison");
  press("Share");
  await screen.findByAltText("Both preview 1");
  const last = () => vi.mocked(snapshot).mock.calls.at(-1)!;
  expect(last()[1].rows.map((r) => r[0])).toEqual([
    "Without Blue",
    "With Blue (comparison)",
  ]);
  expect(last()[3]).toContain(
    "With Blue (comparison) · No free throw attempts in this sample.",
  );
  expect(savedResult().note_info).toEqual([
    ...r.note_info,
    { code: "context_warning" },
  ]);
  fireEvent.click(screen.getByRole("checkbox", { name: /as a comparison/ }));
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
  fireEvent.click(screen.getByRole("checkbox", { name: /as a comparison/ }));
  await waitFor(() => expect(last()[1].rows).toHaveLength(2));
  press("Table");
  fireEvent.change(screen.getByLabelText("From"), { target: { value: "2" } });
  await waitFor(() => expect(last()[1].rows).toHaveLength(1));
  expect(last()[1].rows[0][0]).toBe("With Blue (comparison)");
  expect(last()[3].join(" ")).toContain("Comparison for ");
  expect(last()[3]).toContain("Shared caveat.");
  expect(last()[3]).not.toContain("Only the requested sample.");
  const file = savedResult();
  expect(file.notes).toEqual(result.counterpart.notes);
  expect(file.note_info).toEqual(result.counterpart.note_info);
  expect(
    screen.getByRole("checkbox", { name: /as a comparison/ }),
  ).toBeChecked();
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

it("offers a verified single appearance as a log without offering a trend or issuing a second read", async () => {
  const { study } = solo(false, false);
  Object.assign(study, {
    cutoff: "2026-01-19",
    page_size: 25,
    possible_entrants: [],
    unmatched: {},
    withheld: [],
  });
  Object.assign(study.stages[0], { notes: [], excluded: {}, parents: [] });
  const row = study.rows[0];
  Object.assign(row.values, {
    games: 1,
    first_date: row.values.last_date,
    avg_pts: 22,
  });
  vi.mocked(runSearch)
    .mockClear()
    .mockImplementationOnce(() => new Promise(() => {}));
  study.note_info = [{ code: "one_game" }];
  study.notes = ["Some results use a single game."];
  const ui = render(
    <Research
      result={study}
      wording="Question"
      steps={[]}
      onOpen={vi.fn()}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  await waitFor(() => expect(runSearch).toHaveBeenCalledTimes(1));
  expect(ui.queryByRole("button", { name: "Show chart" })).toBeNull();
  expect(ui.container).not.toHaveTextContent("Some results use a single game.");
  fireEvent.click(ui.getByRole("button", { name: "Share" }));
  const select = ui.getByLabelText("Include");
  expect(select).toHaveTextContent(/North Park.*Game log/i);
  fireEvent.change(select, { target: { value: "0" } });
  expect(runSearch).toHaveBeenCalledTimes(1);
});

it.each([0, 1])(
  "scopes a selected ranking download to its field and the visible row (%i)",
  async (i) => {
    const r = openStandings()[i];
    r.notes = [
      "A notice about the full ranking.",
      "Keep this separate caveat.",
    ];
    r.note_info = [{ code: "provisional_rank" }, null];
    const a = answerFor(r);
    const source = evidence(r, undefined, undefined, undefined, a);
    expect(source.wording).toMatch(/1–6/);
    render(
      <article className="answerCard">
        <div className="hero">The full leaderboard</div>
        <Share
          data={r}
          facts={a}
          result={r}
          close={vi.fn()}
          {...source}
          grid={{ ...source.grid, rows: [...source.grid.rows].reverse() }}
        />
      </article>,
    );
    press("Table");
    await screen.findByAltText("Table preview 1");
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "1" } });
    const shot = () => vi.mocked(snapshot).mock.calls.at(-1)!;
    await waitFor(() => expect(shot()[1].rows).toHaveLength(1));
    expect(shot()[1].rows[0].join(" ")).toMatch(/2–7.*Bonnie Foil/s);
    const lines = shot()[3].join(" ");
    expect(lines).not.toMatch(/Pat Moss|1–6|notice about the full ranking/);
    expect(lines).toMatch(/2025–26.*5 other players could enter the ranking/i);
    expect(lines).toContain("Keep this separate caveat.");
  },
);
