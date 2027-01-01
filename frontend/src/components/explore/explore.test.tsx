import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { newRequest } from "../../lib/search";
import { follow } from "./split";
import Preferences from "./Preferences";
import { Settings, usePreferences } from "../../hooks/preferences";
import Columns from "./Columns";

it("edits one condition without dropping an unrelated appearance or guessing unknown words", () => {
  const q = {
    ...newRequest(),
    steps: [{ player_id: 11, state: "without" as const }, { wl: "L" as const }],
  };
  const wins = follow(q, "Wins only");
  expect(wins).toEqual({ ...q, steps: [q.steps[0], { wl: "W" }] });
  expect(follow(wins!, "Assists")).toEqual({ ...wins, metric: "ast" });
  expect(follow(q, "wins excluding close games")).toBeNull();
  expect(q.steps[1]).toEqual({ wl: "L" });
});
it("persists theme-specific colors and resets preferences independently of saved questions", () => {
  localStorage.setItem("nbatools_saved_queries_v1", "saved");
  function Form() {
    return (
      <Settings.Provider value={usePreferences()}>
        <Preferences close={() => {}} />
      </Settings.Provider>
    );
  }
  const ui = render(<Form />);
  const pick = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  const tone = () => screen.getByRole("switch", { name: "Use team colors" });
  fireEvent.click(tone());
  pick("Light");
  expect(tone()).toBeChecked();
  pick("Results");
  pick("50");
  pick("Roomy");
  pick("Search");
  pick("Nothing");
  ui.unmount();
  render(<Form />);
  expect(
    screen.getByRole("button", { name: "Light", pressed: true }),
  ).toBeVisible();
  pick("Black");
  expect(tone()).not.toBeChecked();
  pick("Results");
  expect(
    screen.getByRole("button", { name: "50", pressed: true }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Roomy", pressed: true }),
  ).toBeVisible();
  pick("Search");
  expect(
    screen.getByRole("button", { name: "Nothing", pressed: true }),
  ).toBeVisible();
  pick("Restore defaults");
  pick("Confirm reset preferences only");
  expect(
    screen.getByRole("button", { name: "Examples", pressed: true }),
  ).toBeVisible();
  pick("Appearance");
  expect(tone()).toBeChecked();
  expect(localStorage.getItem("nbatools_saved_queries_v1")).toBe("saved");
  localStorage.clear();
});
it("keeps the column draft local until apply", () => {
  const initial = ["pts", "reb"];
  let applied: string[] = [];
  render(
    <Columns
      initial={initial}
      options={[...initial, "ast"]}
      apply={(x) => (applied = x)}
      cancel={() => {}}
    />,
  );
  fireEvent.click(screen.getByText("Reorder"));
  fireEvent.click(screen.getByLabelText("Move RPG up"));
  fireEvent.click(screen.getByText("Pick stats"));
  expect(initial).toEqual(["pts", "reb"]);
  expect(applied).toEqual([]);
  fireEvent.click(screen.getByLabelText("APG"));
  fireEvent.click(screen.getByLabelText("Apply columns"));
  expect(applied).toEqual(["reb", "pts", "ast"]);
});

it("numbers only the extras and keeps the pinned stat's saved place on other tables", () => {
  let applied: string[] = [];
  render(
    <Columns
      initial={["reb", "pts", "ast"]}
      featured={[{ metric: "pts", title: "PPG" }]}
      apply={(x) => (applied = x)}
      cancel={() => {}}
    />,
  );
  expect(screen.queryByRole("button", { name: "PPG" })).toBeNull();
  const option = (key: string) => screen.getByRole("button", { name: key });
  expect(option("APG")).toHaveTextContent("APG2");
  fireEvent.click(option("RPG"));
  fireEvent.click(option("TS%"));
  expect(option("APG")).toHaveTextContent("APG1");
  expect(option("TS%")).toHaveTextContent("TS%2");
  fireEvent.click(option("Apply columns"));
  expect(applied).toEqual(["pts", "ast", "ts_pct"]);
});
