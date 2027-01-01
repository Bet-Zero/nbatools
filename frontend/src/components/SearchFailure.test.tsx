import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import SearchFailure from "./SearchFailure";
import { newRequest } from "../lib/search";
import type { SearchInput } from "../api/search";
import type { GameStage } from "../api/study";

const err = {
  code: "missing_evidence",
  problem: { kind: "evidence" as const },
  message: "The period boxes could not be verified.",
};
it.each(["team", "player"] as const)(
  "explains missing season boxes from the coded %s subject regardless of server copy",
  (subject) => {
    render(
      <SearchFailure
        issue={{
          ...err,
          message: "Updated coverage message.",
          problem: { kind: "evidence", missing_boxes: subject },
        }}
        onRetry={() => {}}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "At least one " + subject + " in your search has no recorded box scores",
    );
    cleanup();
    render(
      <SearchFailure
        issue={{
          ...err,
          message:
            "No boxes for selected " +
            subject +
            " IDs in this season and competition.",
        }}
        onRetry={() => {}}
      />,
    );
    expect(screen.getByRole("alert")).not.toHaveTextContent(
      /At least one|Try another season|IDs/,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/box scores.*season/);
  },
);
const source = {
  season: "2024-25",
  season_type: "Playoffs" as const,
  team_ids: [1610612743],
  subject: "team" as const,
  steps: [{ field: "round" as const, value: "Finals" }],
  period: "Q2" as const,
};
const stage: GameStage = {
  ...source,
  kind: "games",
  name: "internal",
  by: ["team", "opponent", "game"],
  measures: ["total_pts"],
};
function notice(page: SearchInput, context?: { words: string }) {
  const issue = { ...err, page, context };
  render(<SearchFailure issue={issue} onRetry={() => {}} />);
  return screen.getByRole("alert");
}
it("keeps a missing period sample identifiable on a cold link through both formats", () => {
  const api = vi.fn();
  vi.stubGlobal("fetch", api);
  const text: string[] = [];
  for (const request of [
    {
      ...newRequest(),
      rank: null,
      ...source,
      metric: "pts" as const,
      calculation: "total" as const,
      group_by: ["team", "game", "opponent"] as (
        | "team"
        | "game"
        | "opponent"
      )[],
    },
    { version: "2" as const, stages: [stage] },
  ]) {
    const el = notice({ request, generation: "snapshot" });
    expect(el).toHaveTextContent(/Denver Nuggets/i);
    expect(el).toHaveTextContent(/points|PTS/i);
    expect(el).toHaveTextContent(/Q2|2nd quarter|second quarter/i);
    expect(el).toHaveTextContent(/2024[–-]25 playoffs/i);
    expect(el).toHaveTextContent(/Finals/i);
    expect(el).toHaveTextContent(/by game/i);
    expect(el).toHaveTextContent(err.message);
    expect(el).not.toHaveTextContent(
      /internal|0 games|team ×|unknown outcome|1610612743/i,
    );
    text.push(el.textContent!);
    cleanup();
  }
  expect(text[0]).toBe(text[1]);
  expect(api).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});
it("quotes unstructured attempts verbatim and does not mislabel an unresolved follow-up", () => {
  const original = "Can we see my guys’ stats?";
  expect(notice({ query: original })).toHaveTextContent(original);
  cleanup();
  const el = notice(
    { request: { version: "2", stages: [stage] } },
    { words: "Actually, their last quarter" },
  );
  expect(el).toHaveTextContent("Actually, their last quarter");
  expect(el).not.toHaveTextContent(/2nd quarter|Q2/);
});
it("identifies the affected game scope without claiming a formula input as a finding", () => {
  const el = notice({
    request: {
      version: "2",
      stages: [
        {
          ...stage,
          measures: ["total_pts", "total_minutes"],
          compute: [
            { id: "abc123", op: "ratio", args: ["total_pts", "total_minutes"] },
          ],
        },
      ],
    },
  });
  expect(el).toHaveTextContent(/Denver Nuggets/);
  expect(el).not.toHaveTextContent(/total minutes|abc123/i);
});

it.each([
  [
    "unsupported",
    "That search isn’t supported",
    "Injury status cannot be established from appearances.",
  ],
  [
    "clarification",
    "Which did you mean?",
    "Choose the player whose games you want to compare.",
  ],
  [
    "missing_evidence",
    "Coverage is incomplete",
    "The records cannot tell us whether this player appeared.",
  ],
  [
    "validation_error",
    "Check your search",
    "Set an end date on or after the start date.",
  ],
])(
  "keeps %s distinct from a count of zero and preserves the previous answer",
  (code, title, message) => {
    const onReturn = vi.fn(),
      onRetry = vi.fn();
    render(
      <SearchFailure
        issue={{ code, message }}
        onRetry={onRetry}
        onReturn={onReturn}
      />,
    );
    const alert = screen.getByRole("alert");
    expect(screen.getByRole("heading", { name: title })).toBeVisible();
    expect(alert).toHaveTextContent(message);
    expect(alert).not.toHaveTextContent(
      /did not play|0 games|0–0|no matching|missing_evidence|validation_error/i,
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Return to previous answer" }),
    );
    expect(onReturn).toHaveBeenCalledTimes(1);
    expect(onRetry).not.toHaveBeenCalled();
  },
);
