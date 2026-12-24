import { act, fireEvent, render, screen } from "@testing-library/react";
import { it, vi, expect } from "vitest";
import RetryButton from "./RetryButton";
it("counts down to the original retry time and never replays automatically", () => {
  vi.useFakeTimers();
  try {
    const onClick = vi.fn();
    const until = Date.now() + 3000;
    const v = render(<RetryButton onClick={onClick} until={until} />);
    expect(screen.getByRole("button", { name: "Retry in 3s" })).toBeDisabled();
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByRole("button", { name: "Retry in 1s" })).toBeDisabled();
    v.rerender(<RetryButton label="Resume" onClick={onClick} until={until} />);
    act(() => vi.advanceTimersByTime(1000));
    expect(onClick).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    expect(onClick).toHaveBeenCalledOnce();
  } finally {
    vi.useRealTimers();
  }
});
