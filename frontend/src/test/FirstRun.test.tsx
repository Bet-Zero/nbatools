import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
  localStorage.clear();
});

describe("Local drafts", () => {
  it("does not send private drafts or links just by loading and saving them", async () => {
    window.history.replaceState(
      null,
      "",
      "/?q=LeBron&route=retired&kwargs={}&debug=true",
    );
    const requests = vi.fn(async (url: string) =>
      Response.json(
        url === "/health"
          ? { status: "ok" }
          : { status: "unknown", seasons: [] },
      ),
    );
    vi.stubGlobal("fetch", requests);
    const user = userEvent.setup();
    render(<App />);
    expect(screen.getByRole("form", { name: "Build a search" })).toBeVisible();
    const draft = screen.getByLabelText("Draft an NBA question");
    expect(draft).toHaveValue("LeBron");
    await user.clear(draft);
    await user.type(draft, "Celtics record in 2024–25");
    expect(draft).toHaveValue("Celtics record in 2024–25");
    await user.click(screen.getByRole("button", { name: "Save query" }));
    await user.type(screen.getByLabelText("Label"), "My Celtics question");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await user.clear(draft);
    await user.click(
      screen.getByRole("button", { name: /Load saved query into query bar/ }),
    );
    expect(draft).toHaveValue("Celtics record in 2024–25");
    expect(screen.queryByRole("button", { name: /Run/ })).toBeNull();
    await waitFor(() =>
      expect(requests.mock.calls.map(([url]) => url)).toEqual([
        "/health",
        "/freshness",
      ]),
    );
  });

  it("allows local drafts without an API connection", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("Offline")));
    render(<App />);
    expect(await screen.findByText("API offline")).toBeVisible();
    expect(screen.getByLabelText("Draft an NBA question")).toBeEnabled();
  });
});
