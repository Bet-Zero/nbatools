import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { newRequest } from "../../lib/search";
import { definitionText } from "../../lib/definitionText";
import AnswerQuestion from "./AnswerQuestion";

const request = { ...newRequest(), season: "2024-25", player_ids: [123] };
const caption = "Player’s scoring in 2024–25";
function open(english?: string) {
  const ask = vi.fn();
  function Question() {
    const [editing, set] = useState(false);
    return (
      <AnswerQuestion
        title={caption}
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
  fireEvent.click(screen.getByText(caption));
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
  expect(screen.getByText(caption)).toHaveFocus();
  fireEvent.click(screen.getByText(caption));
  expect(screen.getByRole("combobox")).toHaveValue("Maxey PPG");
  fireEvent.keyDown(screen.getByRole("combobox"), { key: "Escape" });
  expect(screen.getByText(caption)).toHaveFocus();
  expect(ask).not.toHaveBeenCalled();
});
