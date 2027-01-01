import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import * as views from "../answerViews";
import * as display from "../loadAnswerViews";
import { pair } from "./answerSamples";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  history.replaceState(null, "", "/");
  localStorage.clear();
});

it("only retries the answer entry from the running release", () => {
  const path = "/assets/index-kav1.js";
  const key = "src/answerViews.ts";
  const build = {
    "index.html": { isEntry: true, file: path.slice(1), dynamicImports: [key] },
    [key]: { isDynamicEntry: true, file: "assets/answerViews-a_19-d.js" },
  };
  expect(display.answerAsset(build, path)).toBe("/" + build[key].file);
  expect(display.answerAsset(build, "/assets/index-v0.js")).toBeUndefined();
  for (const file of [
    "assets/shared-v1.js",
    "assets/answerViews-v1.js?stale",
    "assets/../old.js",
    "https://example.org/answerViews-v1.js",
    "//example.org/view.js",
  ]) {
    expect(
      display.answerAsset({ ...build, [key]: { ...build[key], file } }, path),
    ).toBeUndefined();
  }
  build["index.html"].dynamicImports = [];
  expect(display.answerAsset(build, path)).toBeUndefined();
});

it("cancels a slow display and retries a failed display without replaying the calculation", async () => {
  let release!: (value: typeof views) => void;
  const late = new Promise<typeof views>((resolve) => {
    release = resolve;
  });
  const load = vi
    .spyOn(display, "loadAnswerViews")
    .mockReturnValueOnce(late)
    .mockRejectedValueOnce(Error("Interrupted"));
  const result = {
    ...pair().game,
    cutoff: "2026-04-12",
    page_size: 25,
    drill: null,
  };
  const calculate = vi.fn(() => Response.json({ ok: true, result }));
  vi.stubGlobal("fetch", async (url: string) =>
    url === "/query"
      ? calculate()
      : Response.json(
          url === "/health"
            ? { status: "ok" }
            : { status: "fresh", seasons: [] },
        ),
  );
  const { container } = render(<App />);
  const words = "Park vs Lake, average fourth quarter points";
  const input = screen.getByLabelText("Ask an NBA question");
  fireEvent.change(input, { target: { value: words } });
  expect(load).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "Enter" });
  fireEvent.click(await screen.findByRole("button", { name: "Cancel search" }));
  expect(input).toHaveFocus();
  expect(input).toHaveValue(words);
  expect(load.mock.calls[0][0].aborted).toBe(true);
  await act(async () => release(views));
  expect(container.querySelector(".answerCard")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();

  fireEvent.keyDown(input, { key: "Enter" });
  await screen.findByText(/result display could not load/i);
  expect(input).toHaveValue(words);
  expect(history.state).toBeNull();
  expect(localStorage.getItem("nbatools_history_v1")).toBeNull();
  expect(calculate).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() =>
    expect(container.querySelector(".answerCard")).toHaveTextContent(
      "North Park",
    ),
  );
  expect(calculate).toHaveBeenCalledTimes(2);
  expect(JSON.parse(localStorage.getItem("nbatools_history_v1")!)).toHaveLength(
    1,
  );
  expect(load.mock.calls.map(([, retrying]) => retrying)).toEqual([
    false,
    false,
    true,
  ]);
  expect(Object.keys(history.state)).toEqual(["nbaView"]);
});
