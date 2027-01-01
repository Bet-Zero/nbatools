import { expect, it, vi } from "vitest";
import { focusGame } from "./gameFocus";

it("allows native scroll restoration first and respects subsequent keyboard focus", () => {
  const first = document.createElement("button");
  const next = document.createElement("button");
  document.body.append(first, next);
  const frame = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(1);
  const scroll = (next.scrollIntoView = vi.fn());
  try {
    focusGame(first, false);
    expect(frame).not.toHaveBeenCalled();
    focusGame(next);
    expect(next).toHaveFocus();
    expect(scroll).not.toHaveBeenCalled();
    frame.mock.calls[0][0](0);
    expect(scroll).toHaveBeenCalledTimes(1);
    focusGame(next);
    first.focus();
    frame.mock.calls[1][0](0);
    expect(scroll).toHaveBeenCalledTimes(1);
  } finally {
    frame.mockRestore();
    first.remove();
    next.remove();
  }
});
