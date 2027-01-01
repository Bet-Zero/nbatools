import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import type { GameResult, SearchPage } from "../api/search";
import GameAnswer from "../components/results/patterns/GameAnswer";
import SearchForm from "../components/SearchForm";
import { newRequest } from "../lib/search";

const sample = {
  performances: 20,
  players: 1,
  average: 6.95,
  total: 139,
  start_date: "2024-01-10",
  end_date: "2024-04-09",
};
const request = {
  ...newRequest(),
  season: "2023-24",
  metric: "ast" as const,
  minimum: 10,
  steps: [{ wl: "W" as const }, { stat: "pts" as const, min_value: 30 }],
};
function answer(changes: Partial<GameResult> = {}): GameResult {
  return {
    request,
    offset: 0,
    page_size: 20,
    drill: null,
    has_more: true,
    generation: "local-one",
    unit: "APG",
    notes: [],
    cutoff: "2024-04-12",
    matched: { ...sample, performances: 940, players: 70 },
    qualified: { ...sample, performances: 910, players: 50 },
    group_count: 50,
    rows: [
      {
        player_id: 12,
        player_name: "Second Player",
        venue: null,
        sample: { ...sample, average: 6.4, total: 128 },
        rank: 3,
        tied: 1,
        value: 6.4,
        game_ids: [],
      },
      {
        tied: 2,
        value: 6.95,
        game_ids: [],
        sample,
        venue: null,
        rank: 1,
        player_name: "First Player",
        player_id: 9,
      },
    ],
    ...changes,
  };
}

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

it("puts the full tie count on its own line under the integrated table rank", () => {
  const { container } = render(
    <GameAnswer
      result={answer()}
      tools={() => null}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  const row = within(container)
    .getByRole("button", { name: "View games for First Player" })
    .closest("tr")!;
  expect(row.querySelector("td:first-child")).toHaveTextContent(/^1 2 tied$/);
  expect(row.querySelector("td:first-child small")).toHaveTextContent(
    /^2 tied$/,
  );
});

it("uses explicit rank, ties, units and full samples regardless of column or row order", () => {
  const open = vi.fn();
  const page = vi.fn();
  const { rerender } = render(
    <GameAnswer result={answer()} onOpen={open} onPage={page} />,
  );
  const result = screen.getByLabelText("Query result");
  expect(result).toHaveTextContent("First Player7.0 APG Rank 1 · 2 tied");
  expect(result).toHaveTextContent("50 qualifiers");
  expect(result).toHaveTextContent("20 games · 139 assists");
  expect(result).toHaveTextContent("Source through 2024-04-12");
  expect(screen.getByRole("columnheader", { name: "APG" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(page).toHaveBeenCalledWith({
    request,
    generation: "local-one",
    offset: 20,
    page_size: 20,
  });
  const later = answer({
    offset: 20,
    rows: [{ ...answer().rows[1], rank: 21, tied: 1 }],
  });
  rerender(<GameAnswer result={later} onOpen={open} onPage={page} />);
  expect(result).not.toHaveTextContent("Rank 1");
  fireEvent.click(
    screen.getByRole("button", { name: "View games for First Player" }),
  );
  expect(open).toHaveBeenCalledWith({
    request,
    generation: "local-one",
    drill: 20,
  });
});

it("keeps the sample for a partial log and requests a separate split from the same generation", () => {
  const open = vi.fn();
  const log = answer({
    drill: 1,
    rows: [
      {
        ...answer().rows[1],
        value: [
          {
            game_id: "0022300123",
            game_date: "2024-04-09",
            team_id: 1,
            opponent_team_id: 2,
            team_abbr: "ATL",
            opponent_team_abbr: "BOS",
            wl: "W",
            venue: "home",
            pts: 31,
            ast: 6,
            reb: 0,
          },
        ],
      },
    ],
  });
  render(<GameAnswer result={log} onOpen={open} onPage={vi.fn()} />);
  expect(screen.getByText("7.0 APG")).toBeVisible();
  expect(screen.getByText(/20 games · 139 assists/)).toBeVisible();
  expect(screen.getByText("1–1 of 20")).toBeVisible();
  const date = screen.getByRole("button", { name: /Game details.*0022300123/ });
  expect(date.querySelector("time")).toHaveAttribute("datetime", "2024-04-09");
  expect(date).toHaveTextContent("Apr 9 2024");
  fireEvent.click(date);
  expect(
    screen.getByRole("region", { name: "Game details" }),
  ).toHaveTextContent("Game ID 0022300123");
  fireEvent.click(screen.getByRole("button", { name: "Split by venue" }));
  expect(open).toHaveBeenCalledWith({
    generation: "local-one",
    request: {
      ...request,
      rank: null,
      limit: null,
      player_ids: [9],
      group_by: "player_venue",
    },
  });
});

it("opens one game's supporting values from the keyboard and keeps the date focused", async () => {
  const user = userEvent.setup();
  const game = {
    game_id: "0022300123",
    game_date: "2024-04-09",
    team_id: 1,
    opponent_team_id: 2,
    team_abbr: "ATL",
    opponent_team_abbr: "BOS",
    wl: "W" as const,
    venue: "home",
    pts: 31,
    ast: 7,
    reb: 0,
    stats: { minutes: 34.5, fga: 19, fgm: 11, standing_pct: 0.5 },
  };
  const log = answer({
    drill: 0,
    rows: [{ ...answer().rows[0], value: [game] }],
  });
  render(<GameAnswer result={log} onOpen={vi.fn()} onPage={vi.fn()} />);
  const date = screen.getByRole("button", { name: /Game details.*0022300123/ });
  date.focus();
  await user.keyboard("{Enter}");
  const details = screen.getByRole("region", { name: "Game details" });
  expect(date).toHaveAttribute("aria-expanded", "true");
  expect(date).toHaveAttribute("aria-controls", details.id);
  expect(details).toHaveTextContent("Rebounds0");
  expect(details).toHaveTextContent("Minutes34.5");
  expect(date).toHaveFocus();
  await user.click(screen.getByText("Other recorded stats"));
  expect(within(details).getByText("50.00%")).toBeVisible();
  expect(details).toHaveTextContent("Field goal attempts19");
  date.focus();
  await user.keyboard(" ");
  expect(date).toHaveFocus();
  expect(date).toHaveAttribute("aria-expanded", "false");
  expect(details).not.toBeInTheDocument();
});

it("never narrows players to one team before an ordered window or group minimum", () => {
  const open = vi.fn();
  const team = {
    ...answer().rows[0],
    label: "LAL",
    team_id: 1,
    player_id: null,
    value: [],
  };
  const log = answer({
    request: { ...request, group_by: "team" },
    drill: 0,
    rows: [team],
  });
  const { rerender } = render(
    <GameAnswer result={log} onOpen={open} onPage={vi.fn()} />,
  );
  expect(screen.queryByText("Split by venue")).toBeNull();
  log.request = { ...log.request, minimum: 1, steps: [{ last: 10 }] };
  rerender(<GameAnswer result={log} onOpen={open} onPage={vi.fn()} />);
  expect(screen.queryByText("Split by venue")).toBeNull();
  log.request = { ...log.request, subject: "team", split_by_player: 2 };
  rerender(<GameAnswer result={log} onOpen={open} onPage={vi.fn()} />);
  fireEvent.click(
    screen.getByRole("button", { name: "Compare both groups by venue" }),
  );
  expect(open).toHaveBeenCalledWith({
    generation: log.generation,
    request: {
      ...log.request,
      team_ids: [1],
      group_by: ["team", "venue"],
      rank: null,
      limit: null,
    },
  });
});

it("sends exact inclusive bounds and preserves ordered steps through editing", async () => {
  const submit = vi.fn();
  const user = userEvent.setup();
  render(
    <SearchForm
      initial={{ ...request, steps: [...request.steps, { last: 8 }] }}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Condition" }),
    "equal",
  );
  await user.click(screen.getByRole("button", { name: "Move step 3 earlier" }));
  await user.type(screen.getByLabelText("Players (optional)"), "9, 12");
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(submit).toHaveBeenCalledWith({
    ...request,
    player_ids: [9, 12],
    steps: [
      { wl: "W" },
      { last: 8 },
      { stat: "pts", min_value: 30, max_value: 30 },
    ],
  });
});

function mockApi(search: (page: SearchPage) => Promise<Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url, init) => {
      if (url === "/health") return Response.json({ status: "ok" });
      if (url === "/freshness")
        return Response.json({ status: "unknown", seasons: [] });
      if (url === "/structured-query") {
        const body = JSON.parse(init.body);
        if (body.identities)
          return Response.json({ ok: true, players: [], teams: [] });
        return search(body);
      }
      throw Error("unexpected route");
    }),
  );
}

it("resumes each unfinished draft when switching between search modes", async () => {
  const api = vi.fn();
  mockApi(api);
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText("Ask an NBA question"), "Luka in");
  await user.click(screen.getByRole("button", { name: "Guided search" }));
  await user.click(screen.getByText("Advanced research"));
  await user.click(screen.getByRole("button", { name: "Game builder" }));
  await user.selectOptions(
    await screen.findByRole("combobox", { name: "Season" }),
    "2024-25",
  );
  await user.type(screen.getByLabelText("Players (optional)"), "Luka Don");
  await user.click(screen.getByRole("button", { name: "+ Last games" }));
  fireEvent.change(screen.getByLabelText("Last games per player"), {
    target: { value: "12" },
  });
  const compare = () =>
    user.click(screen.getByRole("button", { name: "Compare & calculate" }));
  await user.click(screen.getByRole("button", { name: "Team matchups" }));
  // Matchups and Compare are both loaded on first use. Wait for the
  // actual labelled control in each editor before changing its draft.
  const firstSeason = () =>
    screen.findByRole("combobox", { name: "First season" }, { timeout: 4000 });
  await user.selectOptions(await firstSeason(), "2021-22");
  await compare();
  const example = await screen.findByRole(
    "combobox",
    { name: "Starting example" },
    { timeout: 4000 },
  );
  await user.selectOptions(example, "Repeat seasons against top defenses");
  await user.click(screen.getByRole("button", { name: "Load example" }));
  await user.click(screen.getByText("defenses", { selector: "summary span" }));
  const step = await screen.findByDisplayValue("defenses");
  fireEvent.change(step, { target: { value: "my_defenses" } });
  await user.click(screen.getByRole("button", { name: "Ask a question" }));
  expect(screen.getByLabelText("Ask an NBA question")).toHaveValue("Luka in");
  expect(screen.queryByRole("form", { name: "Build a search" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Guided search" }));
  const advanced = screen.getByText("Advanced research").closest("details")!;
  expect(advanced).toHaveAttribute("open");
  await user.click(
    within(advanced).getByRole("button", { name: "Game builder" }),
  );
  expect(screen.getByRole("combobox", { name: "Season" })).toHaveValue(
    "2024-25",
  );
  expect(screen.getByLabelText("Players (optional)")).toHaveValue("Luka Don");
  expect(screen.getByLabelText("Last games per player")).toHaveValue(12);
  await compare();
  expect(screen.getByDisplayValue("my_defenses")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Team matchups" }));
  expect(await firstSeason()).toHaveValue("2021-22");
  await user.click(screen.getByRole("button", { name: "Game builder" }));
  expect(screen.getByLabelText("Last games per player")).toHaveValue(12);
  expect(api).not.toHaveBeenCalled();
});

it("ignores late replies after editing and keeps known zero visible", async () => {
  let resolve!: (value: Response) => void;
  const slow = new Promise<Response>((done) => {
    resolve = done;
  });
  const empty = {
    ...sample,
    performances: 0,
    players: 0,
    total: 0,
    average: null,
  };
  const api = vi
    .fn()
    .mockReturnValueOnce(slow)
    .mockResolvedValueOnce(
      Response.json({
        ok: true,
        result: answer({
          page_size: 25,
          rows: [],
          group_count: 0,
          has_more: false,
          matched: empty,
          qualified: empty,
        }),
      }),
    );
  mockApi(api);
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: "Guided search" }));
  await user.click(screen.getByText("Advanced research"));
  await user.click(screen.getByRole("button", { name: "Game builder" }));
  const form = within(
    await screen.findByRole("form", { name: "Build a search" }),
  );
  await user.click(form.getByRole("button", { name: "Search" }));
  await user.selectOptions(
    form.getByRole("combobox", { name: "Calculation" }),
    "count",
  );
  await user.click(form.getByRole("button", { name: "Search" }));
  expect(await screen.findByText("0 matching performances")).toBeVisible();
  await act(async () =>
    resolve(Response.json({ ok: true, result: answer({ page_size: 25 }) })),
  );
  expect(screen.queryByText("7.0 APG")).toBeNull();
  expect(screen.getByText("0 matching performances")).toBeVisible();
});

it("refuses a changed version on page two and offers a fresh search", async () => {
  const api = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({ ok: true, result: answer({ page_size: 25 }) }),
    )
    .mockResolvedValueOnce(
      Response.json({
        ok: true,
        result: answer({ page_size: 25, offset: 25, generation: "other" }),
      }),
    )
    .mockResolvedValueOnce(
      Response.json({
        ok: true,
        result: answer({ page_size: 25, generation: "other" }),
      }),
    );
  mockApi(api);
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: "Guided search" }));
  await user.click(screen.getByText("Advanced research"));
  await user.click(screen.getByRole("button", { name: "Game builder" }));
  await user.click(await screen.findByRole("button", { name: "Search" }));
  await user.click(await screen.findByRole("button", { name: "Next" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The data changed",
  );
  expect(screen.queryByText("Data version other")).toBeNull();
  await user.click(
    screen.getByRole("button", { name: "Run again with latest data" }),
  );
  const source = await screen.findByText("Data version other");
  expect(source).not.toBeVisible();
  await user.click(screen.getByText("Calculation details"));
  expect(source).toBeVisible();
  expect(api).toHaveBeenLastCalledWith({ request, page_size: 25 });
});

it("translates only on natural submit and reuses its resolved request when editing", async () => {
  const question =
    "Who averaged the most assists in wins with 30+ points in 2024, minimum ten games?";
  const posts: [string, unknown][] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url, init) => {
      if (url === "/health") return Response.json({ status: "ok" });
      if (url === "/freshness")
        return Response.json({ status: "unknown", seasons: [] });
      if (JSON.parse(init.body).identities)
        return Response.json({ ok: true, players: [], teams: [] });
      posts.push([url, JSON.parse(init.body)]);
      return Response.json({ ok: true, result: answer({ page_size: 25 }) });
    }),
  );
  const user = userEvent.setup();
  render(<App />);
  await user.type(
    screen.getByLabelText("Ask an NBA question"),
    question + "{Enter}",
  );
  expect(await screen.findByText("7.0 APG")).toBeVisible();
  expect(posts).toEqual([["/query", { query: question, page_size: 25 }]]);
  await user.click(screen.getByRole("button", { name: "Edit search" }));
  expect(screen.queryByText("7.0 APG")).toBeNull();
  expect(screen.getByRole("combobox", { name: "Measure" })).toHaveValue("ast");
  expect(screen.getByRole("combobox", { name: "Outcome" })).toHaveValue("W");
  expect(screen.getByRole("combobox", { name: "Stat" })).toHaveValue("pts");
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Condition" }),
    "equal",
  );
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(posts[1]).toEqual([
    "/structured-query",
    {
      generation: "local-one",
      page_size: 25,
      request: {
        ...request,
        player_ids: null,
        steps: [{ wl: "W" }, { stat: "pts", min_value: 30, max_value: 30 }],
      },
    },
  ]);
});

it.each([
  ["clarification", "Which did you mean?"],
  ["unsupported", "That search isn’t supported"],
  ["missing_evidence", "Coverage is incomplete"],
])(
  "preserves the question on %s and never shows a zero result",
  async (error, heading) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => {
        if (url === "/health") return Response.json({ status: "ok" });
        if (url === "/freshness")
          return Response.json({ status: "unknown", seasons: [] });
        return Response.json(
          { ok: false, error, detail: "Check the player." },
          { status: 422 },
        );
      }),
    );
    const user = userEvent.setup();
    render(<App />);
    const field = screen.getByLabelText("Ask an NBA question");
    await user.type(field, "Smith in wins{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(heading);
    expect(field).toHaveValue("Smith in wins");
    expect(screen.queryByLabelText("Query result")).toBeNull();
  },
);

it("does not present an uncertain sample as a leader or a definitive zero", () => {
  const missing = {
    complete: false,
    excluded: 3,
    notes: ["Unresolved minutes."],
  };
  const { rerender } = render(
    <GameAnswer result={answer(missing)} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  const result = screen.getByLabelText("Query result");
  expect(result).toHaveTextContent("Partial coverage");
  expect(result).toHaveTextContent("3 rows excluded.");
  expect(result).toHaveTextContent("Unresolved minutes.");
  expect(result).not.toHaveTextContent("Rank 1");
  expect(screen.queryByRole("columnheader", { name: "Rank" })).toBeNull();
  rerender(
    <GameAnswer
      result={answer({
        ...missing,
        matched: { ...sample, performances: 0 },
        group_count: 0,
        rows: [],
      })}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  expect(result).toHaveTextContent("No confirmed matches");
  expect(result).not.toHaveTextContent("0 matching performances");
});

it("displays the grouped basis, identity, and percentage without re-averaging rows", () => {
  const shooting = answer({
    request: {
      ...request,
      metric: "fg_pct",
      calculation: "rate",
      steps: [{ player_id: 10, state: "without" }],
    },
    unit: "FG%",
    identities: { players: [{ id: 10, name: "Another Player" }], teams: [] },
    rows: [
      {
        ...answer().rows[1],
        sample: { ...sample, total: null, numerator: 7, denominator: 12 },
        value: 7 / 12,
      },
    ],
  });
  const { rerender } = render(
    <GameAnswer result={shooting} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  const result = screen.getByLabelText("Query result");
  expect(result).toHaveTextContent("58.3% FG");
  expect(result).toHaveTextContent("7/12");
  expect(result).toHaveTextContent("Team without Another Player");
  rerender(
    <GameAnswer
      result={{
        ...shooting,
        unit: "AST%",
        request: { ...shooting.request, metric: "ast_pct" },
        rows: [{ ...shooting.rows[0], value: 31.42 }],
      }}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  expect(result).toHaveTextContent("31.4% AST");
  rerender(
    <GameAnswer
      result={{
        ...shooting,
        unit: "USG%",
        note_info: [{ code: "usage_basis" }],
        notes: [
          "Estimated usage uses player and team FGA + 0.44 × FTA + TOV and minutes played.",
        ],
        request: { ...shooting.request, metric: "usg_pct" },
        rows: [{ ...shooting.rows[0], value: 37.87 }],
      }}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  expect(result).toHaveTextContent("37.9% Estimated usage");
  expect(result).toHaveTextContent("0.44 × FTA");
  expect(result).toHaveTextContent("minute share × team actions");
  expect(
    screen.getByRole("columnheader", { name: "Estimated usage %" }),
  ).toBeVisible();
});

it("sends ranked rolling windows and retains the ordered filters", async () => {
  const submit = vi.fn();
  const user = userEvent.setup();
  render(
    <SearchForm
      initial={request}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  const choice = (name: string) => screen.getByRole("combobox", { name });
  await user.selectOptions(choice("Sequence"), "longest");
  expect(choice("Calculation")).toHaveValue("count");
  expect(screen.queryByLabelText("With vs. without")).toBeNull();
  await user.selectOptions(choice("Sequence"), "rolling");
  await user.selectOptions(choice("Calculation"), "total");
  await user.selectOptions(choice("Overlap"), "no");
  fireEvent.change(screen.getByLabelText("Window games"), {
    target: { value: "3" },
  });
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({
      steps: request.steps,
      sequence: "rolling",
      width: 3,
      overlap: false,
      calculation: "total",
      rank: "desc",
    }),
  );
});

it("identifies both sides of a with/without split even if their order changes", () => {
  const result = answer({
    request: {
      ...request,
      subject: "team",
      group_by: "team",
      calculation: "record",
      split_by_player: 78,
      rank: null,
    },
    unit: "W–L",
    group_count: 2,
    identities: { players: [{ id: 78, name: "Split Player" }], teams: [] },
    rows: [
      ["without", 8, 2],
      ["with", 6, 5],
    ].map(([presence, wins, losses]) => ({
      ...answer().rows[0],
      rank: null,
      group: { presence },
      label: "Team · " + presence,
      team_id: 9,
      team_name: "Test Team",
      sample: { ...sample, wins: Number(wins), losses: Number(losses) },
    })),
  });
  render(<GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "6–5 with · 8–2 without",
  );
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "With and without Split Player",
  );
});

it("shows both player comparison samples and never pairs different subjects", () => {
  const result = answer({
    request: {
      ...request,
      group_by: "player",
      metric: "pts",
      calculation: "total",
      split_by_player: 88,
    },
    unit: "PTS",
    group_count: 2,
    rows: ["without", "with"].map((presence, index) => ({
      ...answer().rows[0],
      group: { presence },
      label: "Second Player · " + presence,
      rank: index ? 1 : 2,
      sample: { ...sample, performances: index ? 17 : 7 },
      value: index ? 398 : 189,
    })),
  });
  const { rerender } = render(
    <GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  const card = screen.getByLabelText("Query result");
  expect(card).toHaveTextContent("With · 17 games398 PTS");
  expect(card).toHaveTextContent("Without · 7 games189 PTS");
  const unmatched = {
    ...result,
    rows: [{ ...result.rows[0], player_id: 22 }, result.rows[1]],
  };
  rerender(<GameAnswer result={unmatched} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(card).not.toHaveTextContent("Without · 7 games");
});

it("keeps periods and ratings on their own units and constrains incompatible controls", async () => {
  const user = userEvent.setup();
  const { rerender } = render(
    <SearchForm
      initial={request}
      onSearch={vi.fn()}
      onEdit={vi.fn()}
      busy={false}
    />,
  );
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Period" }),
    "H2",
  );
  expect(screen.getByRole("combobox", { name: "Sequence" })).toBeDisabled();
  expect(
    screen.getByRole("button", { name: "+ Participation" }),
  ).toBeDisabled();
  expect(screen.getByLabelText("Minimum periods")).toHaveValue(10);
  const pace = answer({
    unit: "possessions / 48 min",
    request: {
      ...request,
      subject: "team",
      group_by: "team",
      metric: "pace",
      calculation: "rate",
    },
    rows: [{ ...answer().rows[1], value: 95.43 }],
  });
  rerender(<GameAnswer result={pace} onOpen={vi.fn()} onPage={vi.fn()} />);
  const result = screen.getByLabelText("Query result");
  expect(result).toHaveTextContent("95.43 Pace");
  expect(result).toHaveTextContent("possessions / 48 min");
  expect(result).not.toHaveTextContent("95.43%");
});

it("waits for the selected competition when resolving names but accepts direct IDs immediately", async () => {
  let finish!: (data: Response) => void;
  const ready = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(() => ready),
  );
  const submit = vi.fn();
  render(
    <SearchForm
      initial={{ ...request, season: "1996-97", season_type: "Playoffs" }}
      onSearch={submit}
      onEdit={vi.fn()}
      busy={false}
    />,
  );
  const field = screen.getByLabelText("Teams");
  const search = screen.getByRole("button", { name: "Search" });
  fireEvent.change(field, { target: { value: "1610612741" } });
  expect(search).toBeEnabled();
  fireEvent.change(field, { target: { value: "CHI" } });
  expect(search).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Build a search" }));
  expect(submit).not.toHaveBeenCalled();
  await act(async () =>
    finish(
      Response.json({
        players: [],
        teams: [{ id: 1610612741, name: "Chicago Bulls", abbr: "CHI" }],
      }),
    ),
  );
  expect(search).toBeEnabled();
  fireEvent.click(search);
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({ team_ids: [1610612741] }),
  );
});

it("retries a failed name lookup without losing the typed name", async () => {
  const api = vi
    .fn()
    .mockRejectedValueOnce(new Error("Unavailable"))
    .mockResolvedValueOnce(
      Response.json({
        ok: true,
        generation: "known",
        teams: [],
        players: [{ id: 33, name: "Test Player" }],
      }),
    );
  vi.stubGlobal("fetch", api);
  const submit = vi.fn();
  const user = userEvent.setup();
  render(
    <SearchForm
      initial={{ ...request, season: "2004-05" }}
      onSearch={submit}
      onEdit={vi.fn()}
      busy={false}
    />,
  );
  const field = screen.getByLabelText("Players (optional)");
  await user.type(field, "Test Player");
  await user.click(await screen.findByRole("button", { name: "Retry names" }));
  expect(await screen.findByText(/Enter names or IDs/)).toBeVisible();
  expect(field).toHaveValue("Test Player");
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({ player_ids: [33] }),
  );
});

it("requires explicit games for credited actions and keeps drafts separate across sources", () => {
  const submit = vi.fn();
  render(
    <SearchForm
      initial={request}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  const change = (name: string, value: string) =>
    fireEvent.change(screen.getByLabelText(name), { target: { value } });
  const search = () =>
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
  change("Source", "clutch");
  search();
  expect(submit).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Enter the game IDs");
  change("Game IDs", "0022500003, 0022500622");
  search();
  expect(submit).toHaveBeenLastCalledWith(
    expect.objectContaining({
      basis: "clutch",
      game_ids: ["0022500003", "0022500622"],
      steps: [],
      metric: "pts",
      calculation: "total",
    }),
  );
  change("Source", "lineup");
  expect(screen.queryByLabelText("Game IDs")).toBeNull();
  expect(screen.getByLabelText("Subject")).toBeDisabled();
  change("Lineup members", "1,2,3,4,5,6");
  search();
  expect(screen.getByRole("alert")).toHaveTextContent("at most five");
  change("Lineup members", "1, 2");
  change("Measure", "net_rating");
  search();
  expect(submit).toHaveBeenLastCalledWith(
    expect.objectContaining({
      basis: "lineup",
      subject: "team",
      group_by: "lineup",
      player_ids: [1, 2],
      metric: "net_rating",
      calculation: "rate",
      game_ids: undefined,
    }),
  );
  change("Source", "game");
  search();
  expect(submit).toHaveBeenLastCalledWith(expect.objectContaining(request));
  change("Source", "clutch");
  expect(screen.getByText(/5:00 or less left/)).toHaveTextContent(
    "five points or less immediately before the action",
  );
  expect(screen.getByLabelText("Game IDs")).toHaveValue(
    "0022500003, 0022500622",
  );
});

it("compares on and off by identity, with signed points and matched games", () => {
  const result = answer({
    request: {
      ...request,
      basis: "on_off",
      metric: "plus_minus",
      rank: null,
      game_ids: ["0022500003", "0022500622"],
      player_ids: [12],
      calculation: "total",
      steps: [],
      minimum: 1,
    },
    unit: "points",
    group_count: 2,
    has_more: false,
    qualified: { ...sample, games: 2 },
    rows: ["off", "on"].map((state) => ({
      ...answer().rows[0],
      group: { presence_state: state },
      rank: null,
      sample: {
        ...sample,
        performances: 2,
        games: 2,
        totals: { minutes: 46.2 },
      },
      value: state === "on" ? 33 : -4,
    })),
  });
  render(<GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />);
  const card = screen.getByLabelText("Query result");
  expect(card).toHaveTextContent("+33 on · −4 off");
  expect(card).toHaveTextContent("2 matched games");
});

it("keeps game margin and period margin distinct through edits, sharing and scope", () => {
  const fixed = answer({
    request: {
      ...request,
      period: "Q3",
      steps: [
        { stat: "final_margin", min_value: -5 },
        { stat: "abs_margin", max_value: 4 },
      ],
    },
  });
  const submit = vi.fn();
  const { rerender } = render(
    <SearchForm
      initial={fixed.request}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  const [game, period] = screen.getAllByRole("combobox", { name: "Stat" });
  expect(game).toHaveDisplayValue("Game margin");
  expect(period).toHaveDisplayValue("Period margin (absolute)");
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(submit).toHaveBeenCalledWith(expect.objectContaining(fixed.request));
  rerender(<GameAnswer result={fixed} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "3rd quarter · All players · Game margin ≥ -5 → Period margin (absolute) ≤ 4 · Min. 10 periods per player",
  );
  expect(screen.getByRole("button", { name: "Copy link" })).toBeEnabled();
});

it("restores keyboard focus and scroll position after opening supporting games", async () => {
  const restoreScroll = vi.fn();
  vi.stubGlobal("scrollTo", restoreScroll);
  vi.stubGlobal("scrollY", 436);
  mockApi(async (page) => {
    const result =
      page.drill == null
        ? answer({ page_size: 25 })
        : answer({
            page_size: 25,
            drill: page.drill,
            has_more: false,
            rows: [{ ...answer({ page_size: 25 }).rows[1], value: [] }],
          });
    return Response.json({ ok: true, result });
  });
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: "Guided search" }));
  await user.click(screen.getByText("Advanced research"));
  await user.click(screen.getByRole("button", { name: "Game builder" }));
  await user.click(await screen.findByRole("button", { name: "Search" }));
  const choice = { name: "View games for First Player" };
  const first = await screen.findByRole("button", choice);
  first.focus();
  await user.keyboard("{Enter}");
  await user.click(
    await screen.findByRole("button", { name: "← Back to results" }),
  );
  await waitFor(() => expect(screen.getByRole("button", choice)).toHaveFocus());
  expect(restoreScroll).toHaveBeenLastCalledWith(0, 436);
});

it("shows playoff droughts and zero appearances for franchises without playoff games", () => {
  const absent = {
    ...sample,
    performances: 0,
    players: 0,
    teams: 0,
    team_games: 0,
    games: 0,
    start_date: null,
    end_date: null,
    total: 0,
    average: null,
  };
  const franchise = {
    ...answer().rows[0],
    player_name: null,
    player_id: null,
    label: "SAC",
    team_id: 28,
    sample: absent,
    rank: 1,
    value: 2,
  };
  const league = {
    ...absent,
    teams: 20,
    team_games: 332,
    games: 166,
    performances: 332,
  };
  const board = answer({
    request: {
      ...request,
      subject: "team",
      group_by: "team",
      season_type: "Playoffs",
      end_season: "2024-25",
      calculation: "drought",
      steps: [],
      minimum: 1,
    },
    unit: "seasons",
    group_count: 30,
    matched: league,
    qualified: league,
    rows: [
      franchise,
      {
        ...franchise,
        label: "DEN",
        team_id: 9,
        sample: league,
        rank: 11,
        value: 0,
      },
    ],
  });
  const card = (result: GameResult) => (
    <GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />
  );
  const { rerender } = render(card(board));
  const output = screen.getByLabelText("Query result");
  expect(output).toHaveTextContent("30 franchises · 20 teams with games");
  expect(
    screen.queryByRole("button", { name: "View games for SAC" }),
  ).toBeNull();
  expect(
    screen.getByRole("button", { name: "View games for DEN" }),
  ).toBeVisible();

  const single = {
    ...board,
    request: { ...board.request, team_ids: [28] },
    matched: absent,
    qualified: absent,
    group_count: 1,
    rows: [franchise],
    has_more: false,
  };
  rerender(card(single));
  expect(output).toHaveTextContent("2 seasons");
  expect(output).not.toHaveTextContent("0 matching");
  rerender(
    card({
      ...single,
      unit: "appearances",
      rows: [{ ...franchise, value: 0 }],
      request: { ...single.request, calculation: "appearances" },
    }),
  );
  expect(output).toHaveTextContent("0 appearances");
  expect(output).not.toHaveTextContent("0 matching");
});

it("retains an oversized question without submitting a truncated version", async () => {
  const api = vi.fn();
  mockApi(api);
  render(<App />);
  const question = "é".repeat(3100) + " without overtime";
  const input = screen.getByLabelText("Ask an NBA question");
  fireEvent.change(input, { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("4 KiB");
  expect(input).toHaveValue(question);
  expect(api).not.toHaveBeenCalled();
});

it("keeps malformed and mismatched pages out of results and local history", async () => {
  const api = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        ok: true,
        result: { ...answer({ page_size: 25 }), rows: [null] },
      }),
    )
    .mockResolvedValueOnce(
      Response.json({
        ok: true,
        result: answer({ page_size: 25, offset: 20 }),
      }),
    )
    .mockResolvedValueOnce(
      Response.json({ ok: true, result: answer({ page_size: 25 }) }),
    );
  mockApi(api);
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: "Guided search" }));
  await user.click(screen.getByText("Advanced research"));
  await user.click(screen.getByRole("button", { name: "Game builder" }));
  await user.click(await screen.findByRole("button", { name: "Search" }));
  for (let i = 0; i < 2; i++) {
    expect(await screen.findByRole("alert")).toHaveTextContent("valid answer");
    expect(screen.queryByLabelText("Query result")).toBeNull();
    expect(localStorage.getItem("nbatools_history_v1")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Retry" }));
  }
  expect(await screen.findByText("7.0 APG")).toBeVisible();
});

it("keeps selected players, secondary splits and attempt floors visible across measure and subject changes", () => {
  const submit = vi.fn();
  render(
    <SearchForm
      initial={{
        ...request,
        player_ids: [9],
        group_by: "player_venue",
        metric: "fg_pct",
        calculation: "rate",
        min_attempts: 20,
      }}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const search = () =>
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
  change("Subject", "team");
  expect(screen.getByLabelText("Then by")).toHaveValue("venue");
  expect(screen.getByLabelText("Players (optional)")).toHaveValue("9");
  search();
  expect(submit).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Clear the player list");
  change("Players (optional)", "");
  change("Measure", "pts");
  expect(screen.getByLabelText("Minimum attempts")).toHaveValue(20);
  search();
  expect(submit).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("attempt minimum");
  change("Measure", "fg3_pct");
  search();
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({
      subject: "team",
      group_by: ["team", "venue"],
      min_attempts: 20,
      metric: "fg3_pct",
    }),
  );
});

it("adds an ordered team condition after a recent-games step and sends rolling team ratings", () => {
  const submit = vi.fn();
  render(
    <SearchForm
      initial={{
        ...newRequest(),
        subject: "team",
        group_by: ["team", "venue"],
        metric: "pace",
        calculation: "rate",
      }}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  click("+ Last games");
  click("+ Teams");
  change("Step teams", "1,2");
  change("Sequence", "rolling");
  change("Window games", "6");
  expect(screen.getByText(/Other groupings are paused/)).toBeVisible();
  click("Search");
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({
      metric: "pace",
      calculation: "rate",
      sequence: "rolling",
      width: 6,
      group_by: "team",
      steps: [{ last: 10 }, { side: "opponent", ids: [1, 2] }],
    }),
  );
  change("Sequence", "");
  expect(screen.getByLabelText("Then by")).toHaveValue("venue");
});

it("shows the attempt floor per rolling window in both the editor and resolved scope", () => {
  const search = {
    ...request,
    metric: "fg3_pct" as const,
    calculation: "rate" as const,
    min_attempts: 20,
    sequence: "rolling" as const,
    width: 3,
  };
  const { rerender } = render(
    <SearchForm
      initial={search}
      onEdit={vi.fn()}
      onSearch={vi.fn()}
      busy={false}
    />,
  );
  expect(screen.getByLabelText("Minimum attempts per window")).toHaveValue(20);
  rerender(
    <GameAnswer
      result={answer({ request: search, unit: "3P%" })}
      onPage={vi.fn()}
      onOpen={vi.fn()}
    />,
  );
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "Min. 20 attempts per window",
  );
});

it("keeps per-game rate thresholds on the chosen side and percentage scale", () => {
  const submit = vi.fn();
  render(
    <SearchForm
      initial={newRequest()}
      onEdit={vi.fn()}
      onSearch={submit}
      busy={false}
    />,
  );
  const change = (label: string, value: string, index = 0) =>
    fireEvent.change(screen.getAllByLabelText(label)[index], {
      target: { value },
    });
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  const option = (index: number, name: string) =>
    within(screen.getAllByLabelText("Stat")[index]).getByRole("option", {
      name,
    });

  change("Measure", "usg_pct");
  change("Calculation", "high");
  click("+ Stat");
  expect(option(0, "Offensive rating")).toBeDisabled();
  expect(option(0, "Estimated usage %")).toBeEnabled();
  change("Stat", "usg_pct");
  change("Percentage points (20 = 20%)", "20");
  change("Applies to", "team");
  expect(screen.getByLabelText("Stat")).toBeInvalid();
  change("Applies to", "subject");
  expect(screen.getByLabelText("Stat")).toHaveValue("usg_pct");
  click("+ Stat");
  change("Applies to", "opponent", 1);
  expect(option(1, "Offensive rating")).toBeEnabled();
  expect(option(1, "Assist %")).toBeDisabled();
  change("Stat", "off_rating", 1);
  change("Points per 100 possessions", "108");
  expect(screen.getByLabelText("Period")).toBeDisabled();
  click("Search");
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({
      metric: "usg_pct",
      calculation: "high",
      steps: [
        expect.objectContaining({ stat: "usg_pct", min_value: 20 }),
        expect.objectContaining({
          stat: "off_rating",
          owner: "opponent",
          min_value: 108,
        }),
      ],
    }),
  );
});

it("admits named-player rate conditions in team searches and labels game lows", () => {
  const onSearch = vi.fn();
  render(
    <SearchForm
      initial={{
        ...newRequest(),
        subject: "team",
        group_by: "team",
        metric: "pace",
        calculation: "low",
      }}
      onEdit={vi.fn()}
      onSearch={onSearch}
      busy={false}
    />,
  );
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  change("Measure", "def_rating");
  expect(screen.getByRole("option", { name: "Game low" })).toBeEnabled();
  expect(screen.getByLabelText("Calculation")).toHaveValue("low");
  click("+ Participation");
  change("Player", "1641705");
  click("+ Player stat");
  change("Stat", "usg_pct");
  change("Percentage points (20 = 20%)", "30");
  click("Search");
  expect(onSearch).toHaveBeenCalledWith(
    expect.objectContaining({
      metric: "def_rating",
      calculation: "low",
      steps: [
        expect.objectContaining({
          player_id: 1641705,
          conditions: [
            expect.objectContaining({ stat: "usg_pct", min_value: 30 }),
          ],
        }),
      ],
    }),
  );
});

it("distinguishes game extremes from rate answers and preserves rating units", async () => {
  const high = answer({
    request: { ...request, metric: "usg_pct", calculation: "high" },
    unit: "USG%",
    rows: [{ ...answer().rows[1], value: 49.9534735104 }],
  });
  const low = answer({
    request: {
      ...request,
      subject: "team",
      group_by: "team",
      metric: "def_rating",
      calculation: "low",
    },
    unit: "points / 100 possessions",
    rows: [{ ...answer().rows[1], value: 95.430225 }],
  });
  const { rerender } = render(
    <GameAnswer result={high} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  const result = screen.getByLabelText("Query result");
  expect(result).toHaveTextContent("Game high");
  expect(result).toHaveTextContent("50.0% Estimated usage");
  const { report } = await import("../lib/resultExport");
  expect(JSON.parse(report(high, "json")).result.rows[0].value).toBe(
    49.9534735104,
  );
  expect(report(high, "csv")).toContain("49.9534735104");
  rerender(<GameAnswer result={low} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(result).toHaveTextContent("Game low");
  expect(result).toHaveTextContent("95.43 Defensive rating");
  expect(result).not.toHaveTextContent("95.43%");
});

it("shows percentage conditions consistently while retaining their different wire scales", () => {
  const fixed = answer({
    request: {
      ...request,
      steps: [
        { stat: "usg_pct", min_value: 20.5 },
        { stat: "fg_pct", min_value: 0.5, strict_min: true },
        { stat: "ts_pct", min_value: 0.29, max_value: 1.125, strict_max: true },
        { stat: "standing_pct", owner: "opponent", max_value: 0.375 },
      ],
    },
  });
  const onSearch = vi.fn();
  const { rerender } = render(
    <SearchForm
      initial={fixed.request}
      onEdit={vi.fn()}
      onSearch={onSearch}
      busy={false}
    />,
  );
  expect(screen.getByLabelText("Percentage points (20 = 20%)")).toHaveValue(
    20.5,
  );
  expect(screen.getAllByLabelText("Fraction (0–1)")[0]).toHaveValue(0.5);
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
  expect(onSearch).toHaveBeenCalledWith(expect.objectContaining(fixed.request));
  rerender(<GameAnswer result={fixed} onPage={vi.fn()} onOpen={vi.fn()} />);
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "Estimated usage % ≥ 20.5% → Field goal % > 50% → True shooting % [29%, 112.5%) → Opponent Standings win % ≤ 37.5%",
  );
});

it("allows averages and extremes but no sums or pooled rates for contextual win percentages", () => {
  const onSearch = vi.fn();
  render(
    <SearchForm
      initial={{ ...newRequest(), calculation: "total" }}
      onEdit={vi.fn()}
      onSearch={onSearch}
      busy={false}
    />,
  );
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const option = (name: string) =>
    within(screen.getByLabelText("Calculation")).getByRole("option", { name });
  for (const metric of ["standing_pct", "pregame_pct"]) {
    change("Measure", metric);
    expect(option("Average per team game")).toBeEnabled();
    expect(option("Game high")).toBeEnabled();
    expect(option("Game low")).toBeEnabled();
    expect(option("Total")).toBeDisabled();
    expect(option("Rate")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(onSearch).toHaveBeenLastCalledWith(
      expect.objectContaining({ metric, calculation: "average" }),
    );
  }
  change("Measure", "pts");
  expect(option("Total")).toBeEnabled();
  change("Measure", "fg_pct");
  expect(option("Rate")).toBeEnabled();
});

it("reports contextual win percentages without a totals column or a fake opening-game rate", () => {
  const record = answer({
    request: { ...request, metric: "pregame_pct" },
    unit: "Pregame win %",
    excluded: 1,
    complete: true,
    note_info: [{ code: "excluded_context", count: 1 }],
    notes: ["Excluded 1 row without a prior record in this competition."],
    rows: [
      {
        ...answer().rows[0],
        value: 0.546875,
        rank: 1,
        sample: { ...sample, total: null, average: 0.546875 },
      },
    ],
  });
  const { rerender } = render(
    <GameAnswer result={record} onPage={vi.fn()} onOpen={vi.fn()} />,
  );
  const card = screen.getByLabelText("Query result");
  expect(card).toHaveTextContent("Average per team game");
  expect(card).toHaveTextContent("54.69% Pregame win rate");
  expect(card).toHaveTextContent("Rank 1");
  expect(card).not.toHaveTextContent("Partial coverage");
  expect(
    screen.queryByRole("columnheader", { name: /Total|Basis/ }),
  ).not.toBeInTheDocument();
  rerender(
    <GameAnswer
      result={{
        ...record,
        matched: { ...record.matched, performances: 0 },
        qualified: { ...record.qualified, performances: 0 },
        rows: [],
        group_count: 0,
        has_more: false,
      }}
      onPage={vi.fn()}
      onOpen={vi.fn()}
    />,
  );
  expect(card).toHaveTextContent("No defined pregame win percentage");
  expect(card).not.toHaveTextContent("0 matching");
});

it("combines statistical and player context conditions on the named opponent", () => {
  const onSearch = vi.fn();
  render(
    <SearchForm
      initial={{
        ...newRequest(),
        subject: "team",
        group_by: "all",
        calculation: "games",
        rank: null,
      }}
      onEdit={vi.fn()}
      onSearch={onSearch}
      busy={false}
    />,
  );
  const change = (label: string, value: string, index = 0) =>
    fireEvent.change(screen.getAllByLabelText(label)[index], {
      target: { value },
    });
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  click("+ Participation");
  change("Player", "1642844");
  change("Side", "opponent");
  const contexts = [
    { field: "role", value: "bench" },
    { field: "position", value: "G" },
    { field: "rookie", value: "yes" },
  ];
  contexts.forEach(({ field, value }, index) => {
    click("+ Player context");
    const menu = screen.getAllByLabelText("Player context")[index];
    expect(
      within(menu)
        .getAllByRole("option")
        .map((item) => item.textContent),
    ).toEqual(["Role", "Position", "Rookie"]);
    change("Player context", field, index);
    change("Matches", value, index);
  });
  click("+ Player stat");
  change("Value", "14");
  expect(screen.getAllByLabelText("Side")).toHaveLength(1);
  expect(
    within(screen.getByLabelText("Participation")).getByRole("option", {
      name: "Without",
    }),
  ).toBeDisabled();
  click("Search");
  expect(onSearch).toHaveBeenCalledWith(
    expect.objectContaining({
      steps: [
        {
          player_id: 1642844,
          side: "opponent",
          conditions: [...contexts, { stat: "pts", min_value: 14 }],
        },
      ],
    }),
  );
});

it("edits columns, thresholds, peer groups and the analytical cutoff independently", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  const submit = vi.fn(),
    edit = vi.fn();
  render(
    <SearchForm
      initial={newRequest()}
      onEdit={edit}
      onSearch={submit}
      busy={false}
    />,
  );
  await user.click(screen.getByRole("button", { name: "Build a stat line" }));
  await user.selectOptions(screen.getByLabelText("Add measure"), "fg3_pct");
  await user.selectOptions(screen.getByLabelText("Add split"), "team");
  await user.click(screen.getByRole("button", { name: "+ Calculated cutoff" }));
  await user.selectOptions(screen.getByLabelText("Column 1"), "avg_reb");
  fireEvent.change(screen.getByLabelText("Cutoff 1"), {
    target: { value: "5.25" },
  });
  fireEvent.change(screen.getByLabelText("Minimum 1"), {
    target: { value: "20" },
  });
  const checks = screen.getAllByLabelText("Team", {
    selector: 'input[type="checkbox"]',
  });
  await user.click(checks[0]);
  await user.click(checks[1]);
  await user.selectOptions(
    screen.getByLabelText("Additional category for minimum 1"),
    "opponent",
  );
  await user.selectOptions(screen.getByLabelText("Rank by"), "fg3_pct");
  fireEvent.change(screen.getByLabelText("Top ranks incl. ties"), {
    target: { value: "3" },
  });
  await user.click(screen.getByRole("button", { name: "Search" }));
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({
      group_by: ["player", "team"],
      minimum: 1,
      rank: "desc",
      analysis: {
        version: "1",
        measures: ["avg_pts", "avg_reb", "avg_ast", "fg3_pct"],
        having: [{ column: "avg_reb", op: "ge", value: 5.25 }],
        rank_by: "fg3_pct",
        top: 3,
        within: ["team"],
        minimums: [
          { by: ["player", "team", "opponent"], stat: "games", minimum: 20 },
        ],
      },
    }),
  );
  await user.click(
    screen.getByRole("button", { name: "Remove Rebounds per game" }),
  );
  expect(screen.queryByLabelText("Cutoff 1")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Remove 3P%" }));
  expect(screen.queryByLabelText("Top ranks incl. ties")).toBeNull();
  expect(edit).toHaveBeenCalled();
});

it("keeps stat-line fractions, scope, identifiers and distinctions on links and exports", async () => {
  const { shareUrl, sharedPage } = await import("../lib/answerLink");
  const { report } = await import("../lib/resultExport");
  const { parseQuestion } = await import("../storage/question");
  const q: SearchPage["request"] = {
    ...newRequest(),
    analysis: {
      version: "1",
      measures: ["avg_pts", "fg_pct", "avg_tov"],
      minimums: [],
      having: [{ column: "avg_pts", op: "gt", value: 3 }],
      within: [],
      rank_by: "fg_pct",
    },
  };
  const result = answer({
    definition_version: "1",
    qualified_group_count: 1,
    request: q,
    group_count: 1,
    has_more: false,
    rows: [
      {
        ...answer().rows[0],
        rank: 1,
        values: { avg_pts: 25, fg_pct: 17 / 30, avg_tov: null },
        rate_inputs: { fg_pct: [17, 30] },
        missing: ["avg_tov"],
      },
    ],
  });
  const link = new URL(shareUrl(result));
  expect(sharedPage(link.hash)?.request).toEqual(q);
  expect(parseQuestion({ request: q })?.request).toEqual(q);
  expect(
    parseQuestion({
      request: { ...q, analysis: { ...q.analysis, rank_by: "total_pts" } },
    }),
  ).toBeNull();
  for (const [column, value] of [
    ["fg_pct", 55],
    ["avg_pts", -1],
  ]) {
    expect(
      parseQuestion({
        request: {
          ...q,
          analysis: { ...q.analysis, having: [{ column, op: "gt", value }] },
        },
      }),
    ).toBeNull();
  }
  const csv = report(result, "csv");
  expect(csv).toContain("0.5666666666666667");
  expect(csv).toContain("avg_tov");
  expect(csv).toContain("resolved_request");
  expect(csv).toContain("fg_pct_denominator");
  expect(report(result, "txt")).toContain("Definitions v1");
  expect(report(result, "txt")).toContain("Points per game > 3");
  expect(JSON.parse(report(result, "json")).result.request).toEqual(q);
  const open = vi.fn();
  render(<GameAnswer result={result} onOpen={open} onPage={vi.fn()} />);
  expect(screen.getByText("56.7%")).toBeInTheDocument();
  expect(screen.getByText("17 FGM / 30 FGA")).toBeInTheDocument();
  expect(screen.getByText("Missing")).toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", { name: /View games for Second Player/ }),
  );
  expect(open).toHaveBeenCalledWith({
    request: q,
    generation: "local-one",
    drill: 0,
  });
});

it("distinguishes qualified groups without a rankable rate", () => {
  const result = answer({
    request: {
      ...newRequest(),
      analysis: {
        version: "1",
        measures: ["avg_pts", "ft_pct"],
        minimums: [],
        within: [],
        having: [],
        rank_by: "ft_pct",
        top: 3,
      },
    },
    rows: [],
    complete: true,
    qualified_group_count: 5,
    group_count: 0,
    has_more: false,
    note_info: [{ code: "zero_attempts", key: "ft_pct" }],
    notes: ["FT% is undefined with zero attempts."],
  });
  render(<GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByText("No defined values to rank")).toBeInTheDocument();
  expect(
    screen.getByText("FT% is undefined with zero attempts."),
  ).toBeInTheDocument();
});

it("keeps confirmed positions beside provisional cutoffs in the table and downloads", async () => {
  const { report } = await import("../lib/resultExport");
  const evidence = {
    sample_complete: true,
    uncertain_measures: [],
    eligibility_complete: true,
    membership_complete: true,
    position_complete: true,
    ties_complete: true,
    verified_rank: 1,
    verified_tied: 1,
    rank_range: null,
    value_ranges: {},
  };
  const result = answer({
    request: {
      ...newRequest(),
      rank: "desc",
      metric: "fg_pct",
      calculation: "rate",
      analysis: {
        version: "1",
        measures: ["fg_pct"],
        minimums: [],
        having: [],
        within: [],
        rank_by: "fg_pct",
        top: 2,
      },
    },
    unit: "FG%",
    group_count: 2,
    has_more: false,
    complete: false,
    membership_complete: false,
    rank_complete: false,
    possible_entrants: ["Another Player"],
    additional_possible_groups: 1,
    note_info: [{ code: "possible_additions" }],
    notes: ["Possible additions include Another Player."],
    rows: [
      {
        ...answer().rows[1],
        rank: 1,
        tied: 1,
        value: 0.75,
        values: { fg_pct: 0.75 },
        evidence,
      },
      {
        ...answer().rows[0],
        rank: null,
        value: 0.5,
        values: { fg_pct: 0.5 },
        evidence: {
          ...evidence,
          verified_rank: 2,
          membership_complete: false,
          position_complete: false,
          ties_complete: false,
          rank_range: [2, 3],
        },
      },
    ],
  });
  const open = vi.fn();
  const { rerender } = render(
    <GameAnswer result={result} onOpen={open} onPage={vi.fn()} />,
  );
  const card = screen.getByLabelText("Query result");
  expect(card).toHaveTextContent("The top 2 can change.");
  expect(card).toHaveTextContent("Possible additions include Another Player.");
  expect(screen.getByText("75.0%").closest("tr")).not.toHaveTextContent(
    "Provisional",
  );
  const second = screen.getByText("50.0%").closest("tr");
  expect(second).toHaveTextContent("May leave top 2");
  expect(second).toHaveTextContent("Provisional · 2–3");
  fireEvent.click(
    screen.getByRole("button", { name: /View games for Second Player/ }),
  );
  expect(open).toHaveBeenCalledWith({
    request: result.request,
    generation: result.generation,
    drill: 1,
  });
  const csv = report(result, "csv");
  expect(csv).toContain("verified_position");
  expect(csv).toContain("possible_entrants");
  const text = report(result, "txt");
  expect(text).toContain("rank 1");
  expect(text).not.toContain(" · rank 2 ·");
  expect(text).toContain("verified position 2");
  expect(text).toContain("membership status Uncertain");
  expect(JSON.parse(report(result, "json")).result.rows).toEqual(result.rows);

  result.rows[1].rank = 2;
  result.rows[1].evidence = {
    ...evidence,
    verified_rank: 2,
    sample_complete: false,
    uncertain_measures: ["fg_pct"],
    value_ranges: { fg_pct: [0.49, 0.5] },
  };
  const fixed = {
    ...result,
    notes: [],
    rank_complete: true,
    membership_complete: true,
    possible_entrants: [],
    additional_possible_groups: 0,
  };
  rerender(<GameAnswer result={fixed} onOpen={open} onPage={vi.fn()} />);
  expect(card).toHaveTextContent("Rankings confirmed. Some values may change.");
  expect(card).toHaveTextContent("Possible 49.00%–50.00%");
  expect(card).not.toHaveTextContent("Provisional");
  expect(report(fixed, "txt")).toContain(" · rank 2 ·");
  expect(report(fixed, "csv")).toContain("fg_pct_min");
});

it("labels a possible tie and never exports a provisional legacy position as definitive", async () => {
  const { report } = await import("../lib/resultExport");
  const result = answer({
    complete: false,
    rank_complete: false,
    membership_complete: true,
    request: { ...request, rank: "asc" },
    rows: answer().rows.map((row) => ({
      ...row,
      evidence: {
        sample_complete: true,
        uncertain_measures: [],
        eligibility_complete: true,
        membership_complete: true,
        position_complete: row.rank === 1,
        ties_complete: false,
        verified_rank: row.rank,
        verified_tied: row.tied,
        rank_range: null,
        value_ranges: {},
      },
    })),
  });
  render(<GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByRole("note")).toHaveTextContent(
    "Membership confirmed. Positions or ties may change.",
  );
  expect(screen.getByText("Tie uncertain")).toBeVisible();
  expect(screen.getByText("Provisional")).toBeVisible();
  const text = report(result, "txt");
  expect(text).toContain("verified position 3");
  expect(text).toContain("tie status Uncertain");
  expect(text).not.toContain("rank 3");
  const csv = report(result, "csv");
  // Preserve the requested direction without a definitive rank column.
  expect(csv).toContain(JSON.stringify(result.request).replaceAll('"', '""'));
  expect(csv.split("\r\n", 1)[0]).not.toMatch(/"(rank|tied)"/);
});

it("scopes a legacy display to confirmed rows and separates the wider qualification note", async () => {
  const { report } = await import("../lib/resultExport");
  const result = answer({
    complete: false,
    display_complete: true,
    rank_complete: false,
    membership_complete: false,
    request: { ...request, rank: "desc", limit: 10 },
    population_note: "Qualification can change outside this ranking.",
    notes: [],
  });
  render(<GameAnswer result={result} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.queryByText(/Partial coverage/)).toBeNull();
  const summary = screen.getByText("Wider qualifying population");
  const note = screen.getByText(/Qualification can change/);
  expect(note).not.toBeVisible();
  fireEvent.click(summary);
  expect(note).toBeVisible();
  expect(report(result, "csv")).toContain("Qualification can change");
});

it("does not mistake absent season boxes for zero performances or diagnose a data outage", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) => {
      if (url === "/health") return Response.json({ status: "ok" });
      if (url === "/freshness")
        return Response.json({ status: "unknown", seasons: [] });
      return Response.json(
        {
          ok: false,
          error: "missing_evidence",
          detail:
            "No boxes for selected player IDs in this season and competition.",
          problem: { kind: "evidence" },
        },
        { status: 422 },
      );
    }),
  );
  render(<App />);
  const input = screen.getByLabelText("Ask an NBA question");
  fireEvent.change(input, { target: { value: "Sam Wing points in 2025-26" } });
  fireEvent.submit(input.closest("form")!);
  const notice = await screen.findByRole("alert");
  expect(input).toHaveValue("Sam Wing points in 2025-26");
  expect(notice).toHaveTextContent(/box scores.*season/i);
  expect(notice).not.toHaveTextContent(
    /IDs|coverage is incomplete|0 games|0 PPG/i,
  );
});

it("never offers a venue split that would invalidate a signed comparison in a drill", () => {
  const log = answer({
    request: {
      ...request,
      rank: null,
      player_ids: [12],
      split_by_player: 9,
      split_difference: "with_minus_without",
    },
    drill: 0,
    rows: [
      {
        ...answer().rows[0],
        group: { player: 12, presence: "with" },
        value: [],
      },
    ],
  });
  const { rerender } = render(
    <GameAnswer result={log} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  expect(screen.queryByText(/by venue/)).toBeNull();
  const { split_difference, ...ordinary } = log.request;
  expect(split_difference).toBe("with_minus_without");
  rerender(
    <GameAnswer
      result={{ ...log, request: ordinary }}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  expect(
    screen.getByRole("button", { name: "Compare both groups by venue" }),
  ).toBeVisible();
});
