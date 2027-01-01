import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { newRequest } from "../../lib/search";
import { definitionText } from "../../lib/definitionText";
import AnswerQuestion from "./AnswerQuestion";
import { cardText } from "./cardText";

const request = { ...newRequest(), season: "2024-25", player_ids: [123] };
const caption = "Player’s scoring in 2024–25";
function open(english?: string, label = caption) {
  const ask = vi.fn();
  function Question() {
    const [editing, set] = useState(false);
    return (
      <AnswerQuestion
        title={label}
        english={english}
        request={request}
        editing={editing}
        change={() => set(!editing)}
        quick={vi.fn()}
        edit={vi.fn()}
        ask={ask}
      />
    );
  }
  render(<Question />);
  fireEvent.click(screen.getByText(label));
  return { ask, input: screen.getByRole("combobox") };
}
it("keeps a display caption separate from the verified editable definition", () => {
  const { ask, input } = open();
  expect(input).toHaveFocus();
  expect(input).toHaveValue("");
  fireEvent.keyDown(input, { key: "Enter" });
  expect(ask).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Edit definition"));
  expect(input).toHaveValue(definitionText(request));
  fireEvent.keyDown(input, { key: "Enter" });
  expect(ask).toHaveBeenCalledWith(definitionText(request));
});
it("opens the submitted words without prompting and cancels an edit after dismissing suggestions", () => {
  const { ask, input } = open("Maxey PPG");
  expect(input).toHaveValue("Maxey PPG");
  expect(input).toHaveAttribute("aria-expanded", "false");
  fireEvent.change(input, { target: { value: "" } });
  fireEvent.change(input, { target: { value: "Max" } });
  expect(input).toHaveAttribute("aria-expanded", "true");
  fireEvent.keyDown(input, { key: "Escape" });
  expect(input).toHaveAttribute("aria-expanded", "false");
  fireEvent.keyDown(input, { key: "Escape" });
  expect(screen.getByRole("button", { name: caption })).toHaveFocus();
  fireEvent.click(screen.getByText(caption));
  expect(screen.getByRole("combobox")).toHaveValue("Maxey PPG");
  fireEvent.keyDown(screen.getByRole("combobox"), { key: "Escape" });
  expect(screen.getByRole("button", { name: caption })).toHaveFocus();
  expect(ask).not.toHaveBeenCalled();
});

it("keeps thresholds together in the question bar without changing the editable words", () => {
  const text = "3P% in wins with 6+ assists in 2025-26";
  const { input } = open(text, text);
  expect(input).toHaveValue(text);
  fireEvent.keyDown(input, { key: "Escape" });
  const closed = screen.getByRole("button", { name: text });
  expect(closed.textContent).toContain("6+\u00a0assists");
  expect(closed).toHaveAttribute("title", text);
  fireEvent.click(closed);
  expect(screen.getByRole("combobox")).toHaveValue(text);
});

it("keeps the whole question accessible inside a compact research button", () => {
  const long =
    "Who averaged at least 25 PPG and 7 assists against top-5 defenses in at least three regular seasons?";
  const { input } = open(long, long);
  fireEvent.keyDown(input, { key: "Escape" });
  const closed = screen.getByRole("button", { name: long });
  expect(closed).toHaveFocus();
  expect(closed.querySelector("span")).toHaveTextContent(long);
  fireEvent.click(closed);
  expect(screen.getByRole("combobox")).toHaveValue(long);
});
it("keeps an opponent ranking together in card copy", () => {
  expect(cardText("In 4 matchups · 14 opponents qualified")).toBe(
    "In 4\u00a0matchups · 14\u00a0opponents qualified",
  );
  expect(cardText("In 4 seasons")).toBe("In 4\u00a0seasons");
  expect(cardText("Against the top 5 defenses")).toBe(
    "Against the top\u00a05 defenses",
  );
});

it("keeps a threshold together with a break before its number when space runs out", () => {
  const { container } = render(
    <p>
      {cardText("3 games with exactly 10 rebounds and at least 5 assists.")}
    </p>,
  );
  const phrases = Array.from(
    container.querySelectorAll("span"),
    (n) => n.textContent,
  );
  expect(phrases).toEqual([
    "exactly 10\u00a0rebounds",
    "at\u00a0least 5\u00a0assists.",
  ]);
  expect(container).toHaveTextContent(
    "3 games with exactly 10 rebounds and at least 5 assists.",
  );
});

it("allows a long per-unit phrase to wrap before the number at high zoom", () => {
  const { container } = render(
    <p>{cardText("Teams ranked by fewest points per 100 possessions.")}</p>,
  );
  expect(container.textContent).toContain("per 100\u00a0possessions.");
});

it("never separates a shooting denominator from its numerator for a line break", () => {
  const { container } = render(
    <p>{cardText("from three (179 of 274 attempts) in 17 games")}</p>,
  );
  expect(container.querySelector("span")?.textContent).toBe(
    "(179\u00a0of\u00a0274 attempts)",
  );
});

it("keeps a season with its opening parenthesis on narrow screens", () => {
  const { container } = render(
    <p>{cardText("on Apr 12, 2026 (2025–26 regular season)")}</p>,
  );
  expect(container.querySelector("span")?.textContent).toBe("(2025–26");
});
