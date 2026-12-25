import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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
    expect(screen.getByRole("button", { name: "Guided search" })).toBeVisible();
    const draft = screen.getByLabelText("Ask an NBA question");
    expect(draft).toHaveValue("LeBron");
    // Save the pasted draft before pausing for an intentional name lookup.
    // The time to traverse the test DOM mustn't count as a pause in typing.
    const save = screen.getByRole("button", { name: "Save query" });
    fireEvent.change(draft, { target: { value: "Celtics record in 2024–25" } });
    fireEvent.keyDown(draft, { key: "Escape" });
    expect(draft).toHaveValue("Celtics record in 2024–25");
    await user.click(save);
    await user.type(screen.getByLabelText("Label"), "My Celtics question");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await user.click(screen.getByRole("button", { name: "Close" }));
    await user.click(screen.getByRole("button", { name: "Clear query" }));
    expect(draft).toHaveValue("");
    await user.click(screen.getByRole("button", { name: "Saved" }));
    await user.click(screen.getByLabelText("Manage My Celtics question"));
    await user.click(
      screen.getByRole("button", { name: /Load saved query into query bar/ }),
    );
    await waitFor(() => expect(draft).toHaveFocus());
    expect(draft).toHaveValue("Celtics record in 2024–25");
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
    expect(await screen.findByText("Search offline")).toBeVisible();
    expect(screen.getByLabelText("Ask an NBA question")).toBeEnabled();
  });
});

it("keeps recent English completions local and suppresses them when history is off", async () => {
  const words = "Maxey assists per game last season";
  localStorage.setItem(
    "nbatools_history_v1",
    JSON.stringify([{ query: words, timestamp: 1 }]),
  );
  const fetcher = vi.fn(async () => Response.json({ status: "ok" }));
  vi.stubGlobal("fetch", fetcher);
  const user = userEvent.setup();
  render(<App />);
  const input = screen.getByLabelText("Ask an NBA question");
  await user.click(input);
  expect(screen.getAllByRole("option")[0]).toHaveTextContent(words);
  await user.click(screen.getByRole("button", { name: "Fill " + words }));
  expect(input).toHaveValue(words);
  await user.click(screen.getByRole("button", { name: "Clear query" }));
  await user.click(screen.getByRole("button", { name: "Preferences" }));
  await user.click(screen.getByRole("button",{name:"Search",pressed:false}));
  await user.click(screen.getByLabelText("Keep recent searches"));
  await user.click(screen.getByRole("button", { name: "Done" }));
  await user.click(input);
  expect(
    screen.getAllByRole("option").every((o) => !o.textContent?.includes(words)),
  ).toBe(true);
  expect(localStorage.getItem("nbatools_history_v1")).toContain(words);
  expect(
    fetcher.mock.calls.every((args) => !JSON.stringify(args).includes(words)),
  ).toBe(true);
});
