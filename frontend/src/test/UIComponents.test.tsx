import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import Loading from "../components/Loading";
import ErrorBox from "../components/ErrorBox";

describe("Loading", () => {
  it("renders loading text", () => {
    render(<Loading />);
    expect(screen.getByText("Searching NBA data\u2026")).toBeInTheDocument();
    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveAttribute("aria-busy", "true");
  });

  it("renders a compact result-preview skeleton", () => {
    render(<Loading />);
    expect(screen.getByLabelText("Loading result preview")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Loading result metadata"),
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText("Loading summary preview"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Loading result rows")).toBeInTheDocument();
  });
});

describe("ErrorBox", () => {
  it("renders error message", () => {
    render(<ErrorBox message="Connection refused" />);
    expect(screen.getByText("Connection refused")).toBeInTheDocument();
    expect(screen.getByText("Search interrupted")).toBeInTheDocument();
    expect(screen.getByLabelText("Failure details")).toBeInTheDocument();
  });

  it("renders retry action when provided", () => {
    const onRetry = vi.fn();
    render(
      <ErrorBox
        message="Network request failed"
        onRetry={onRetry}
        retryLabel="Retry query"
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry query" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("renders offline messaging distinctly", () => {
    render(<ErrorBox message="Failed to fetch" apiOnline={false} />);
    expect(screen.getByText("Search is offline")).toBeInTheDocument();
    expect(screen.queryByText("Search interrupted")).toBeNull();
  });
});
