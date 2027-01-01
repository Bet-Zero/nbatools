import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import SampleQueries from "./SampleQueries";
import { EXAMPLES } from "./explore/examples";

it("opens every sample in one tap and keeps editing separate", () => {
  const onSelect = vi.fn(),
    onFill = vi.fn();
  render(<SampleQueries onSelect={onSelect} onFill={onFill} />);
  const menu = screen.getByRole("button", { name: "Explore sample questions" });
  expect(menu).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(menu);
  expect(menu).toHaveAttribute("aria-expanded", "true");
  expect(new Set(EXAMPLES).size).toBe(16);
  for (const query of EXAMPLES) {
    fireEvent.click(screen.getByText(query));
    expect(onSelect).toHaveBeenLastCalledWith(query);
  }
  expect(onFill).not.toHaveBeenCalled();
  fireEvent.click(
    screen.getByRole("button", { name: "Edit example " + EXAMPLES[0] }),
  );
  expect(onFill).toHaveBeenCalledWith(EXAMPLES[0]);
  expect(onSelect).toHaveBeenCalledTimes(EXAMPLES.length);
  fireEvent.click(menu);
  expect(screen.queryByText(EXAMPLES[0])).not.toBeInTheDocument();
});
