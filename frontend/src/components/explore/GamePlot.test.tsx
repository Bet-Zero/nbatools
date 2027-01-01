import { expect, it, vi } from "vitest";
import { fireEvent, render, within } from "@testing-library/react";
import type { Game } from "../../api/search";
import { solo } from "../../test/answerSamples";
import GamePlot from "./GamePlot";

function example(view: string) {
  const { game } = solo(false, false);
  const sample = [1, 2, 3].map((i) => ({
    game_id: "002250000" + i,
    game_date: "2025-10-2" + i,
    player_id: 9,
    team_id: 1,
    opponent_team_id: 2,
    team_abbr: "BOS",
    opponent_team_abbr: "ATL",
    wl: "W",
    venue: "home",
    pts: i * 2,
    reb: 2,
    ast: 7,
    stats: { fgm: i, fga: 4, fg_pct: i / 4, team_pts: 121, opp_pts: 110 },
  })) as Game[];
  const plot = (records: Game[], generation = "edition") => (
    <GamePlot
      origin={{ ...game, generation }}
      records={records}
      view={view}
      metric="fg_pct"
      wantRolling={false}
      roll={vi.fn()}
    />
  );
  const { container, rerender } = render(plot(sample));
  const ui = within(container);
  const selected = () =>
    Array.from(container.querySelectorAll("[data-game]")).map((x) =>
      x.getAttribute("data-game"),
    );
  const btn = () =>
    container.querySelector<HTMLButtonElement>(
      view === "Trend"
        ? ".trendLines button:not(:disabled)"
        : ".buckets button:not(:disabled)",
    )!;
  return {
    selected,
    btn,
    sample,
    ui,
    rerender: (records: Game[], generation?: string) =>
      rerender(plot(records, generation)),
  };
}

it.each(["Trend", "Distribution"])(
  "keeps the selected %s evidence attached to its game when the same rates are projected again",
  (view) => {
    const { selected, btn, sample, ui, rerender } = example(view);
    fireEvent.click(btn());
    expect(selected()).toEqual([sample[0].game_id]);
    const rebuilt = structuredClone(sample).reverse();
    rerender(rebuilt);
    expect(btn()).toHaveAttribute("aria-pressed", "true");
    expect(selected()).toEqual([sample[0].game_id]);
    if (view === "Trend")
      expect(ui.getByLabelText("Inspect game")).toHaveValue(sample[0].game_id);
    rerender(rebuilt.slice(0, 2));
    expect(selected()).toEqual([]);
  },
);
it.each(["Trend", "Distribution"])(
  "does not carry a stale %s selection to other evidence or a changed generation",
  (view) => {
    const { btn, sample, selected, rerender } = example(view);
    fireEvent.click(btn());
    rerender(structuredClone(sample), "later");
    expect(selected()).toEqual([]);
    fireEvent.click(btn());
    expect(selected()).toHaveLength(1);
    const other = structuredClone(sample);
    other[0].stats!.fg_pct = 0;
    other[0].stats!.fgm = 0;
    rerender(other, "later");
    expect(selected()).toEqual([]);
  },
);
