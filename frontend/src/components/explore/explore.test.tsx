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
        <Preferences />
      </Settings.Provider>
    );
  }
  const ui = render(<Form />);
  fireEvent.click(screen.getByLabelText("Team colors on Black"));
  fireEvent.change(screen.getByLabelText("Theme"), {
    target: { value: "Light" },
  });
  expect(screen.getByLabelText("Team colors on Light")).toBeChecked();
  ui.unmount();
  render(<Form />);
  expect(screen.getByLabelText("Theme")).toHaveValue("Light");
  fireEvent.change(screen.getByLabelText("Theme"), {
    target: { value: "Black" },
  });
  expect(screen.getByLabelText("Team colors on Black")).not.toBeChecked();
  fireEvent.click(screen.getByText("Reset preferences"));
  fireEvent.click(screen.getByText("Confirm reset preferences only"));
  expect(screen.getByLabelText("Team colors on Black")).toBeChecked();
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
  fireEvent.click(screen.getByLabelText("Move reb up"));
  expect(initial).toEqual(["pts", "reb"]);
  expect(applied).toEqual([]);
  fireEvent.click(screen.getByLabelText("APG"));
  fireEvent.click(screen.getByText("Apply columns"));
  expect(applied).toEqual(["reb", "pts", "ast"]);
});
