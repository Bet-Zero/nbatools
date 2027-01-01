import type { TiedTarget } from "./tiedGames";
import { StrictMode, useState } from "react";
import { expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { pair } from "../../test/answerSamples";
import Chart from "./Chart";
import AnswerChart from "./AnswerChart";
import { answerFor } from "./answer";
import { useLogPages } from "./useGameLogs";
import type { SampleRow } from "./logs";
import type { Game } from "../../api/search";
import { seriesSource } from "./useSampleEvidence";
import {
  studyTarget,
  type StudyAppearance,
  type StudyTarget,
} from "./studyGames";

function open(view: string, fail = false) {
  const { study, game } = pair();
  const board = answerFor(game),
    research = answerFor(study);
  const rows = game.rows.map((row, i) => {
    row.line = { pts: Number(row.value) };
    return { label: row.player_name!, row, result: game, drill: i };
  });
  const targets = research.rows.map((x) => studyTarget(research, x, x.name)!);
  const calls: AbortSignal[] = [];
  function read(_: unknown, signal: AbortSignal): Promise<never> {
    calls.push(signal);
    if (fail && calls.length === 1) return Promise.reject(Error("Offline"));
    return new Promise(() => {});
  }
  function Harness() {
    const [chart, show] = useState(true);
    const g = useLogPages<SampleRow | TiedTarget, Game>(game, read);
    const s = useLogPages<StudyTarget, StudyAppearance>(study, read);
    const plots = targets.map((target) =>
      seriesSource(target, g, s, vi.fn(), "Sample"),
    );
    return (
      <>
        <button onClick={() => show(false)}>Hide chart</button>
        <button
          onClick={() =>
            view === "Board" ? g.preview(rows[0]) : s.preview(targets[0])
          }
        >
          Preview
        </button>
        {chart &&
          (view === "Board" ? (
            <Chart answer={board} rows={rows} source={g} refresh={vi.fn()} />
          ) : (
            <AnswerChart answer={research} plots={plots} />
          ))}
      </>
    );
  }
  render(
    <StrictMode>
      <Harness />
    </StrictMode>,
  );
  return calls;
}
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
for (const view of ["Board", "Research"]) {
  it(
    view +
      " releases pending chart readers on sample change, return to Compare and close",
    async () => {
      const calls = open(view);
      click("Trend");
      await waitFor(() => expect(calls).toHaveLength(1));
      fireEvent.change(screen.getByLabelText("Sample"), {
        target: { value: "1" },
      });
      await waitFor(() => expect(calls).toHaveLength(2));
      expect(calls[0].aborted).toBe(true);
      click("Distribution");
      expect(calls[1].aborted).toBe(false);
      click("Compare");
      expect(calls[1].aborted).toBe(true);
      click("Trend");
      await waitFor(() => expect(calls).toHaveLength(3));
      click("Hide chart");
      expect(calls[2].aborted).toBe(true);
    },
  );
  it(view + " can withdraw and resume a chart retry", async () => {
    const calls = open(view, true);
    click("Trend");
    await screen.findByText(/Offline/);
    click("Retry");
    await waitFor(() => expect(calls).toHaveLength(2));
    click("Hide chart");
    expect(calls[1].aborted).toBe(true);
  });
  it(
    view +
      " releases only the chart ticket when the visible log needs the same page",
    async () => {
      const calls = open(view);
      click("Preview");
      click("Trend");
      await screen.findByText(/Loading games/);
      click("Stop");
      expect(calls).toHaveLength(1);
      expect(calls[0].aborted).toBe(false);
      click("Resume");
      click("Hide chart");
      expect(calls[0].aborted).toBe(false);
      expect(calls).toHaveLength(1);
    },
  );
}
