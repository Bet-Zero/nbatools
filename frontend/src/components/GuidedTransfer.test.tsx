import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { it, expect, vi, beforeEach } from "vitest";
import { interpretQuestion } from "../api/client";
import { ApiRequestError } from "../api/requestError";
import { newRequest } from "../lib/search";
import GuidedTransfer from "./GuidedTransfer";
import { useGuidedTransfer, withoutClause } from "../hooks/useGuidedTransfer";
vi.mock("../api/client", () => ({ interpretQuestion: vi.fn() }));

const draft = "Maxey PPG without Embiid in 2025-26 on dunk touchdowns";
const revision = "Maxey PPG without Embiid in 2025-26 on";
const problem = new ApiRequestError(
  "Could not resolve dunk touchdowns",
  "unsupported",
  422,
  undefined,
  undefined,
  { kind: "wording", clause: "dunk touchdowns" },
);
const open = vi.fn(),
  revise = vi.fn();
const proposal = {
  ...newRequest(),
  season: "2025-26",
  player_ids: [1],
  steps: [{ player_id: 2, state: "without" as const }],
};
const interpret = vi.mocked(interpretQuestion);
function Transfer() {
  return (
    <GuidedTransfer
      draft={draft}
      open={open}
      revise={revise}
      transfer={useGuidedTransfer()}
    />
  );
}
beforeEach(() => vi.resetAllMocks());
it("keeps unknown wording intact and blocks the original form until removal", async () => {
  interpret.mockRejectedValueOnce(problem).mockResolvedValueOnce(proposal);
  render(<Transfer />);
  fireEvent.click(screen.getByText("Use my question in Guided"));
  expect(await screen.findByText("Recognized wording")).toBeVisible();
  expect(screen.getByText(revision)).toBeVisible();
  expect(screen.getByText(/Original question/)).toHaveTextContent(draft);
  expect(interpret.mock.calls.map(([q]) => q)).toEqual([draft, revision]);
  expect(open).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText(/Remove .* and review in Guided/));
  expect(open).toHaveBeenCalledWith(proposal);
  fireEvent.click(screen.getByText("Return to original wording"));
  expect(revise).toHaveBeenCalledWith(draft);
});
it("cancels a pending proposal without overwriting the separate draft", async () => {
  let finish!: (value: typeof proposal) => void;
  const promise = new Promise<typeof proposal>((resolve) => {
    finish = resolve;
  });
  interpret.mockRejectedValueOnce(problem).mockReturnValueOnce(promise);
  render(<Transfer />);
  fireEvent.click(screen.getByText("Use my question in Guided"));
  await waitFor(() => expect(interpret).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByText("Keep my independent draft"));
  expect(interpret.mock.calls[1][1].aborted).toBe(true);
  await act(async () => finish(proposal));
  expect(screen.queryByText("Recognized wording")).toBeNull();
  expect(open).not.toHaveBeenCalled();
});
it("never modifies substrings, repeated clauses or a marked definition", () => {
  expect(withoutClause("Maxey pts", "Max")).toBeUndefined();
  expect(
    withoutClause("when Maxey plays without Maxey", "maxey"),
  ).toBeUndefined();
  expect(
    withoutClause("Search NBA games\nMetric = pts", "pts"),
  ).toBeUndefined();
  expect(withoutClause("Maxey  Ast*  on   Mondays", "ast*")).toBe(
    "Maxey on   Mondays",
  );
  expect(
    withoutClause("Jokić points when riding trains", "joki"),
  ).toBeUndefined();
});
